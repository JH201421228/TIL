"""10 · 공간을 유지하고 논리 커널과 OR 풀링 적용하기"""

from dataclasses import dataclass, replace
from itertools import product
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


# 이전 로컬 경로
# ROOT = next(p for p in Path(__file__).resolve().parents if (p / "data/train_images.npy").is_file())
# DATA_DIR = ROOT / "data"
# Colab에서는 Drive를 먼저 마운트한다. 로컬에서는 파일 위쪽의 data 폴더를 찾는다.
DRIVE_ROOT = Path("/content/drive/MyDrive/Colab Notebooks/research")
if DRIVE_ROOT.is_dir():
    DATA_DIR = DRIVE_ROOT / "data" / "mnist"
else:
    here = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
    root = next((p for p in (here, *here.parents) if (p / "data").is_dir()), Path.cwd())
    DATA_DIR = root / "data"
TRUTH = torch.tensor(list(product((0., 1.), repeat=4)))


@dataclass
class Config:
    width: int = 1_000
    depth: int = 2
    residual_init: bool = True
    local: bool = True  # 공유 커널을 끄면 09의 지역 연결을 쓴다.
    shared: bool = True
    channels: int = 8
    limit: int = 60_000
    valid_limit: int = 5_000
    split_seed: int = 42
    test_limit: int = 10_000
    run_test: bool = False  # 설정을 확정한 뒤에만 True
    epochs: int = 30
    ste_epochs: int = 10
    cosine: bool = True
    min_lr: float = .003
    patience: int = 5  # 0이면 조기 종료를 끈다.
    batch_size: int = 128
    seed: int = 42
    lr: float = .03
    threads: int = 4
    candidates: int = 8
    fixed: bool = False  # True이면 각 목록의 첫 입력으로 고정한다.
    save_dir: str = str(DRIVE_ROOT / "runs") if DRIVE_ROOT.is_dir() else "runs"
    run_name: str = "first"  # 비교 실험마다 다른 이름을 쓴다.
    resume: bool = False
    binary: bool = True  # False이면 원래의 회색조 입력


def load_split(split, count, binary, shared=False):
    images = np.load(DATA_DIR / f"{split}_images.npy")
    labels = np.load(DATA_DIR / f"{split}_labels.npy")
    if not 1 <= count <= len(labels) or images.shape != (len(labels), 28, 28):
        raise ValueError(f"{split} 데이터 수와 모양을 확인하세요.")
    x = torch.from_numpy(images[:count]).float() / 255
    if not shared:
        x = x.flatten(1)
    # 입력 이진화는 배선과 게이트의 hard 선택과 별개다.
    if binary:
        x = (x >= .25).float()
    return x, torch.from_numpy(labels[:count]).long()


class GateLayer(nn.Module):
    def __init__(self, n_in, cfg, rng, local=False):
        super().__init__()
        k = cfg.candidates
        # 후보 번호는 고정하고, 그 안에서 선택할 확률을 학습한다.
        choices = np.stack([rng.choice(n_in, 2 * k, replace=False) for _ in range(cfg.width)])
        if local:
            # 지역 후보를 별도 난수로 뽑아 이후 층의 초기값은 바꾸지 않는다.
            local_rng = np.random.default_rng(cfg.seed)
            # 좌표로 이웃을 정한 뒤, 기존 route가 읽을 수 있는 픽셀 번호로 바꾼다.
            grid = np.arange(784).reshape(28, 28)
            for i in range(cfg.width):
                r, c = divmod(i % 784, 28)
                top, left = min(max(r - 2, 0), 23), min(max(c - 2, 0), 23)
                patch = grid[top:top + 5, left:left + 5].flatten()
                choices[i] = local_rng.choice(patch, 2 * k, replace=False)
        self.register_buffer("left", torch.tensor(choices[:, :k]))
        self.register_buffer("right", torch.tensor(choices[:, k:]))
        logits = rng.normal(0, .1, (2, cfg.width, k))
        self.fixed = cfg.fixed
        if self.fixed:
            # 후보 생성과 난수 사용량을 유지하고 입력 두 개만 직접 읽는다.
            self.register_buffer("routes", torch.zeros(2, cfg.width, k))
        else:
            self.routes = nn.Parameter(torch.tensor(logits, dtype=torch.float32))
        weights = rng.normal(0, .1, (cfg.width, 16))
        if cfg.residual_init:
            # TRUTH[3] = [0, 0, 1, 1]이므로 입력 A를 통과시킨다.
            weights.fill(0.)
            weights[:, 3] = 5.
        self.weights = nn.Parameter(torch.tensor(weights, dtype=torch.float32))
        self.register_buffer("truth", TRUTH)

    @staticmethod
    def select(logits, hard, ste):
        soft = logits.softmax(1)
        if not (hard or ste):
            return soft
        one_hot = F.one_hot(logits.argmax(1), logits.size(1)).float()
        # STE는 순전파에 one_hot, 역전파에 soft의 기울기를 쓴다.
        return one_hot + (soft - soft.detach()) if ste else one_hot

    def route(self, x, indices, logits, hard, ste):
        if self.fixed:
            return x[:, indices[:, 0]]
        p = self.select(logits, hard, ste)
        return (x[:, indices] * p).sum(2)

    def export(self):
        # argmax는 후보 안의 위치다. 실제 입력 번호는 left와 right에서 찾는다.
        # 고정 배선은 모든 값이 0이므로 첫 번째 위치가 선택된다.
        pos = self.routes.argmax(2)
        left = self.left.gather(1, pos[0, :, None]).squeeze(1)
        right = self.right.gather(1, pos[1, :, None]).squeeze(1)
        gates = self.weights.argmax(1)
        return left.cpu(), right.cpu(), self.truth[gates].byte().cpu()

    def forward(self, x, hard=False, ste=False):
        a = self.route(x, self.left, self.routes[0], hard, ste)
        b = self.route(x, self.right, self.routes[1], hard, ste)
        tables = self.select(self.weights, hard, ste) @ self.truth
        q00, q01, q10, q11 = tables.unbind(1)
        return ((1 - a) * (1 - b) * q00 + (1 - a) * b * q01 + a * (1 - b) * q10 + a * b * q11)


def patches(x):
    # [B, 28, 28] → [B, 12, 12, 5, 5] → [B*144, 25]
    return x.unfold(1, 5, 2).unfold(2, 5, 2).reshape(-1, 25)


def pool(x, batch_size):
    # 2×2 영역에서 하나라도 1이면 1이다. 연속 모드에서는 최댓값을 쓴다.
    x = x.reshape(batch_size, 6, 2, 6, 2, -1)
    return x.amax(dim=(2, 4)).flatten(1)


class GateNet(nn.Module):
    def __init__(self, cfg, rng):
        super().__init__()
        self.shared = cfg.shared
        if self.shared:
            # 한 세트의 게이트를 144개 위치에서 함께 사용한다.
            first = GateLayer(25, replace(cfg, width=cfg.channels), rng)
            n_in = 6 * 6 * cfg.channels
        else:
            first = GateLayer(784, cfg, rng, local=cfg.local)
            n_in = cfg.width
        self.layers = nn.ModuleList([first])
        for _ in range(cfg.depth - 1):
            self.layers.append(GateLayer(n_in, cfg, rng))
            n_in = cfg.width

    def forward(self, x, hard=False, ste=False):
        hidden = patches(x) if self.shared else x
        for i, layer in enumerate(self.layers):
            hidden = layer(hidden, hard, ste)
            if self.shared and i == 0:
                hidden = pool(hidden, len(x))
        votes = hidden
        per_class = votes.size(1) // 10
        return votes.reshape(len(votes), 10, per_class).sum(2) / per_class ** .5


def split_train(train, cfg):
    x, y = train
    if not 0 < cfg.valid_limit < len(y):
        raise ValueError("검증 장수는 전체 학습용 장수보다 작아야 합니다.")
    # 모델 시드를 바꿔도 검증에 쓰는 이미지는 같다.
    order = np.random.default_rng(cfg.split_seed).permutation(len(y))
    valid_idx = order[:cfg.valid_limit]
    train_idx = order[cfg.valid_limit:]
    return (x[train_idx], y[train_idx]), (x[valid_idx], y[valid_idx])


def train_model(train, valid, cfg):
    x, y = train
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"device={device}")
    seed = cfg.seed
    torch.manual_seed(seed)
    model = GateNet(cfg, np.random.default_rng(seed)).to(device)
    print(f"parameters={sum(p.numel() for p in model.parameters())}")
    optimizer = torch.optim.Adam(model.parameters(), lr=cfg.lr)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(
        optimizer, T_max=cfg.epochs, eta_min=cfg.min_lr
    )
    shuffle = np.random.default_rng(seed)

    stage = Path(__file__).stem if "__file__" in globals() else "10_shared"
    folder = Path(cfg.save_dir) / stage / cfg.run_name
    folder.mkdir(parents=True, exist_ok=True)
    last, best = folder / "last.pt", folder / "best.pt"
    start, best_score = 0, -1.
    wait, phase_best = 0, -1.
    if cfg.resume:
        # CPU에서 읽으면 난수 상태도 원래의 CPU 텐서로 복원된다.
        state = torch.load(last, map_location="cpu", weights_only=True)
        for key, value in state["config"].items():
            if key not in ("resume", "run_test", "save_dir", "run_name") and getattr(cfg, key) != value:
                raise ValueError(f"저장 당시와 {key} 설정이 다릅니다.")
        model.load_state_dict(state["model"])
        optimizer.load_state_dict(state["optimizer"])
        schedule.load_state_dict(state["schedule"])
        wait, phase_best = state["wait"], state["phase_best"]
        shuffle.bit_generator.state = state["shuffle"]
        torch.set_rng_state(state["rng"])
        if device.type == "cuda" and state["cuda_rng"] is not None:
            torch.cuda.set_rng_state(state["cuda_rng"])
        start, best_score = state["epoch"], state["best_score"]
    elif last.exists() or best.exists():
        raise FileExistsError(f"{folder}에 결과가 있습니다. run_name을 바꾸거나 resume=True로 설정하세요.")

    for epoch in range(start, cfg.epochs):
        if cfg.patience and wait >= cfg.patience:
            print(f"early stop after {epoch} epochs")
            break
        lr = optimizer.param_groups[0]["lr"]
        model.train()
        order = shuffle.permutation(len(y))
        use_ste = epoch >= cfg.epochs - cfg.ste_epochs
        total = 0
        for s in range(0, len(y), cfg.batch_size):
            idx = order[s:s + cfg.batch_size]
            inputs, target = x[idx].to(device), y[idx].to(device)
            optimizer.zero_grad()
            logits = model(inputs, ste=use_ste)
            loss = F.cross_entropy(logits, target)
            loss.backward()
            if s == 0:
                # 각 층에서 첫 배치의 함수 선택 기울기를 같은 척도로 비교한다.
                rms = [layer.weights.grad.square().mean().sqrt().item() for layer in model.layers]
                print("gate grad RMS:", " ".join(f"{v:.2e}" for v in rms))
            optimizer.step()
            total += loss.item() * len(idx)
        soft, hard = evaluate(model, valid, cfg)
        print(f"seed={seed} epoch={epoch + 1}/{cfg.epochs} ste={use_ste} "
              f"lr={lr:.5f} loss={total / len(y):.4f} valid soft={soft:.2%} hard={hard:.2%} "
              f"gap={(soft - hard) * 100:.2f}%p", flush=True)

        if cfg.cosine:
            schedule.step()
        # STE 전환 전에 멈추지 않도록 마지막 학습 단계에서만 기다린다.
        if use_ste or cfg.ste_epochs == 0:
            if hard > phase_best:
                phase_best, wait = hard, 0
            else:
                wait += 1

        # 최고 모델은 평가용, 마지막 상태는 다음 epoch 재개용이다.
        if hard > best_score:
            best_score = hard
            torch.save(model.state_dict(), folder / "best.tmp")
            (folder / "best.tmp").replace(best)
        state = {
            "config": vars(cfg), "epoch": epoch + 1, "best_score": best_score,
            "model": model.state_dict(), "optimizer": optimizer.state_dict(),
            "schedule": schedule.state_dict(), "wait": wait, "phase_best": phase_best,
            "shuffle": shuffle.bit_generator.state, "rng": torch.get_rng_state(),
            "cuda_rng": torch.cuda.get_rng_state() if device.type == "cuda" else None,
        }
        torch.save(state, folder / "last.tmp")
        (folder / "last.tmp").replace(last)

    model.load_state_dict(torch.load(best, map_location=device, weights_only=True))
    print(f"best valid hard={best_score:.2%} path={best}")
    return model


@torch.no_grad()
def predict(model, images, batch_size, hard):
    model.eval()
    device = next(model.parameters()).device
    results = []
    for batch in images.split(batch_size):
        logits = model(batch.to(device), hard=hard)
        results.append(logits.argmax(1).cpu())
    return torch.cat(results)


@torch.no_grad()
def predict_integer(model, images, batch_size):
    # 이진 입력만 사용한다. 각 층은 0과 1을 uint8로 저장한다.
    if not ((images == 0) | (images == 1)).all():
        raise ValueError("정수 추론에는 이진 입력이 필요합니다.")
    layers = [layer.export() for layer in model.layers]
    results = []
    for batch in images.split(batch_size):
        x = batch.byte()
        if model.shared:
            x = patches(x)
        for i, (left, right, tables) in enumerate(layers):
            # 00, 01, 10, 11은 진리표의 0, 1, 2, 3번 열이다.
            col = 2 * x[:, left] + x[:, right]
            x = tables[torch.arange(len(left)), col.long()]
            if model.shared and i == 0:
                x = pool(x, len(batch))
        votes = x.reshape(len(x), 10, -1).sum(2)
        results.append(votes.argmax(1))
    return torch.cat(results)


def evaluate(model, data, cfg):
    images, labels = data
    scores = []
    for hard in (False, True):
        predictions = predict(model, images, cfg.batch_size, hard)
        correct = (predictions == labels).sum().item()
        scores.append(correct / len(labels))
    return scores


def main(cfg=None):
    cfg = cfg or Config()
    if cfg.shared and (cfg.channels < 1 or cfg.depth < 2):
        raise ValueError("공유 커널은 채널 1개와 층 2개 이상이 필요합니다.")
    if (cfg.local or cfg.shared) and 2 * cfg.candidates > 25:
        raise ValueError("5×5 창에서는 좌우 후보를 합쳐 25개까지 뽑을 수 있습니다.")
    if cfg.depth < 1:
        raise ValueError("depth는 1 이상이어야 합니다.")
    if cfg.width <= 0 or cfg.width % 10 or not 1 <= 2 * cfg.candidates <= min(784, cfg.width):
        raise ValueError("너비는 10의 배수이고 각 층의 입력 수는 2K 이상이어야 합니다.")
    if not 0 <= cfg.ste_epochs <= cfg.epochs or min(cfg.epochs, cfg.batch_size, cfg.lr) <= 0:
        raise ValueError("epoch, STE 기간, 배치 크기, 학습률을 확인하세요.")
    if cfg.patience < 0 or (cfg.cosine and not 0 <= cfg.min_lr <= cfg.lr):
        raise ValueError("patience와 min_lr를 확인하세요.")
    torch.set_num_threads(cfg.threads)
    train = load_split("train", cfg.limit, cfg.binary, cfg.shared)
    train, valid = split_train(train, cfg)
    print(cfg, flush=True)
    print(f"train={len(train[1])} valid={len(valid[1])}")
    model = train_model(train, valid, cfg)
    left, right, _ = model.layers[0].export()
    pixels = torch.cat((left, right)).unique().numel()
    if cfg.shared:
        print(f"selected positions per patch={pixels}/25")
    else:
        print(f"selected pixels={pixels}/784")
    if cfg.binary:
        images, labels = valid
        integer = predict_integer(model, images, cfg.batch_size)
        hard = predict(model, images, cfg.batch_size, hard=True)
        assert torch.equal(integer, hard), "정수 추론과 이산 예측이 다릅니다."
        print(f"integer == hard: {len(labels)}/{len(labels)}")
    if cfg.run_test:
        test = load_split("test", cfg.test_limit, cfg.binary, cfg.shared)
        soft, hard = evaluate(model, test, cfg)
        print(f"test n={len(test[1])} soft={soft:.2%} hard={hard:.2%}")
    return model


if __name__ == "__main__":
    main()
