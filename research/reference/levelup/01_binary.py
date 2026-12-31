"""01 · 입력 이진화와 이산 선택을 구분하기"""

from dataclasses import dataclass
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
    limit: int = 60_000
    test_limit: int = 10_000
    epochs: int = 10
    ste_epochs: int = 3
    batch_size: int = 128
    seed: int = 42
    lr: float = .03
    threads: int = 4
    candidates: int = 8
    binary: bool = True  # False이면 원래의 회색조 입력


def load_split(split, count, binary):
    images = np.load(DATA_DIR / f"{split}_images.npy")
    labels = np.load(DATA_DIR / f"{split}_labels.npy")
    if not 1 <= count <= len(labels) or images.shape != (len(labels), 28, 28):
        raise ValueError(f"{split} 데이터 수와 모양을 확인하세요.")
    x = torch.from_numpy(images[:count]).flatten(1).float() / 255
    # 입력 이진화는 배선과 게이트의 hard 선택과 별개다.
    if binary:
        x = (x >= .25).float()
    return x, torch.from_numpy(labels[:count]).long()


class GateLayer(nn.Module):
    def __init__(self, n_in, cfg, rng):
        super().__init__()
        k = cfg.candidates
        # 후보 번호는 고정하고, 그 안에서 선택할 확률을 학습한다.
        choices = np.stack([rng.choice(n_in, 2 * k, replace=False) for _ in range(cfg.width)])
        self.register_buffer("left", torch.tensor(choices[:, :k]))
        self.register_buffer("right", torch.tensor(choices[:, k:]))
        logits = rng.normal(0, .1, (2, cfg.width, k))
        self.routes = nn.Parameter(torch.tensor(logits, dtype=torch.float32))
        weights = rng.normal(0, .1, (cfg.width, 16))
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
        p = self.select(logits, hard, ste)
        return (x[:, indices] * p).sum(2)

    def forward(self, x, hard=False, ste=False):
        a = self.route(x, self.left, self.routes[0], hard, ste)
        b = self.route(x, self.right, self.routes[1], hard, ste)
        tables = self.select(self.weights, hard, ste) @ self.truth
        q00, q01, q10, q11 = tables.unbind(1)
        return ((1 - a) * (1 - b) * q00 + (1 - a) * b * q01 + a * (1 - b) * q10 + a * b * q11)


class GateNet(nn.Module):
    def __init__(self, cfg, rng):
        super().__init__()
        self.first = GateLayer(784, cfg, rng)
        self.second = GateLayer(cfg.width, cfg, rng)

    def forward(self, x, hard=False, ste=False):
        hidden = self.first(x, hard, ste)
        votes = self.second(hidden, hard, ste)
        per_class = votes.size(1) // 10
        return votes.reshape(len(votes), 10, per_class).sum(2) / per_class ** .5


def train_model(train, cfg):
    x, y = train
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"device={device}")
    seed = cfg.seed
    torch.manual_seed(seed)
    model = GateNet(cfg, np.random.default_rng(seed)).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=cfg.lr)
    shuffle = np.random.default_rng(seed)
    for epoch in range(cfg.epochs):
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
            optimizer.step()
            total += loss.item() * len(idx)
        print(f"seed={seed} epoch={epoch + 1}/{cfg.epochs} ste={use_ste} loss={total / len(y):.4f}", flush=True)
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


def main(cfg=None):
    cfg = cfg or Config()
    if cfg.width <= 0 or cfg.width % 10 or not 1 <= 2 * cfg.candidates <= min(784, cfg.width):
        raise ValueError("너비는 10의 배수이고 각 층의 입력 수는 2K 이상이어야 합니다.")
    if not 0 <= cfg.ste_epochs <= cfg.epochs or min(cfg.epochs, cfg.batch_size, cfg.lr) <= 0:
        raise ValueError("epoch, STE 기간, 배치 크기, 학습률을 확인하세요.")
    torch.set_num_threads(cfg.threads)
    train = load_split("train", cfg.limit, cfg.binary)
    # 첫 실습은 학습 데이터에서 128장만 떼어 동작을 확인한다.
    images = train[0][:128]
    print(cfg, flush=True)
    model = train_model(train, cfg)
    device = next(model.parameters()).device
    with torch.no_grad():
        for hard in (False, True):
            hidden = model.first(images.to(device), hard=hard)
            votes = model.second(hidden, hard=hard)
            for name, t in (("hidden", hidden), ("votes", votes)):
                count = ((t != 0) & (t != 1)).sum().item()
                print(f"hard={hard} {name} 0과 1 이외의 값={count}/{t.numel()}")
                if cfg.binary and hard:
                    assert count == 0

    images, labels = load_split("test", cfg.test_limit, cfg.binary)
    for hard in (False, True):
        predictions = predict(model, images, cfg.batch_size, hard)
        correct = (predictions == labels).sum().item()
        mode = "discrete" if hard else "soft"
        print(f"{mode} test accuracy: {correct}/{len(labels)} = {correct / len(labels):.2%}")
    return


if __name__ == "__main__":
    main()
