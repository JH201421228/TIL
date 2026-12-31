"""이산 선택으로 순전파하기 — MNIST 실습 06."""

from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


# 이전 로컬 경로
# DATA_DIR = Path(__file__).resolve().parents[4] / "data"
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
    batch_size: int = 128
    seed: int = 42
    epochs: int = 10
    lr: float = 0.03
    binary: bool = False  # True면 밝기 0.25 이상을 1로 바꾼다.
    candidates: int = 8  # 왼쪽과 오른쪽 각각의 후보 수
    ste_epochs: int = 3  # 마지막 몇 epoch에 이산 순전파를 쓸지 지정한다.
    threads: int = 4


def load_split(split, count, binary):
    images = np.load(DATA_DIR / f"{split}_images.npy")
    labels = np.load(DATA_DIR / f"{split}_labels.npy")
    if not 1 <= count <= len(labels) or images.shape != (len(labels), 28, 28):
        raise ValueError(f"{split} 배열 크기와 요청한 장수를 확인하세요.")
    x = torch.from_numpy(images[:count]).flatten(1).float() / 255
    if binary:
        x = (x >= 0.25).float()
    return x, torch.from_numpy(labels[:count]).long()


class GateLayer(nn.Module):
    def __init__(self, n_in, cfg, rng):
        super().__init__()
        # 한 게이트 안에서 좌우 후보가 겹치지 않도록 총 2K개를 뽑는다.
        k = cfg.candidates
        choices = np.stack([rng.choice(n_in, 2 * k, replace=False)
                            for _ in range(cfg.width)])
        self.register_buffer("left", torch.from_numpy(choices[:, :k].copy()))
        self.register_buffer("right", torch.from_numpy(choices[:, k:].copy()))
        logits = rng.normal(0, 0.1, (2, cfg.width, k))
        self.routes = nn.Parameter(torch.tensor(logits, dtype=torch.float32))
        self.register_buffer("truth", TRUTH)
        weights = rng.normal(0, 0.1, (cfg.width, 16))
        self.weights = nn.Parameter(torch.tensor(weights, dtype=torch.float32))

    @staticmethod
    def select(logits, hard, ste):
        soft = logits.softmax(1)
        if not (hard or ste):
            return soft
        one_hot = F.one_hot(logits.argmax(1), logits.size(1)).float()
        # 순전파 값은 one_hot이고 역전파는 soft의 미분을 따른다.
        return one_hot + (soft - soft.detach()) if ste else one_hot

    def route(self, x, indices, logits, hard, ste):
        p = self.select(logits, hard, ste)
        return (x[:, indices] * p).sum(2)

    def forward(self, x, hard=False, ste=False):
        a = self.route(x, self.left, self.routes[0], hard, ste)
        b = self.route(x, self.right, self.routes[1], hard, ste)
        tables = self.select(self.weights, hard, ste) @ self.truth
        # 00, 01, 10, 11의 순서를 진리표와 맞춘다.
        q00, q01, q10, q11 = tables.unbind(1)
        return ((1 - a) * (1 - b) * q00 + (1 - a) * b * q01
                + a * (1 - b) * q10 + a * b * q11)


class GateNet(nn.Module):
    def __init__(self, cfg, rng):
        super().__init__()
        self.first = GateLayer(784, cfg, rng)
        self.second = GateLayer(cfg.width, cfg, rng)

    def forward(self, x, hard=False, ste=False):
        hidden = self.first(x, hard, ste)
        votes = self.second(hidden, hard, ste)
        per_class = votes.size(1) // 10
        return votes.reshape(len(x), 10, per_class).sum(2) / per_class ** 0.5


def train_model(cfg, train):
    x, y = train
    seed = cfg.seed
    torch.manual_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = GateNet(cfg, np.random.default_rng(seed)).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=cfg.lr)
    shuffle = np.random.default_rng(seed)
    for epoch in range(cfg.epochs):
        model.train()
        use_ste = epoch >= cfg.epochs - cfg.ste_epochs
        order = shuffle.permutation(len(y))
        total = 0.0
        for start in range(0, len(y), cfg.batch_size):
            idx = order[start:start + cfg.batch_size]
            inputs, target = x[idx].to(device), y[idx].to(device)
            optimizer.zero_grad()
            logits = model(inputs, ste=use_ste)
            loss = F.cross_entropy(logits, target)
            loss.backward()
            optimizer.step()
            total += loss.item() * len(idx)
        print(f"seed={seed} epoch={epoch + 1}/{cfg.epochs} loss={total / len(y):.4f} ste={use_ste}", flush=True)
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
    if min(cfg.epochs, cfg.width, cfg.batch_size, cfg.lr, cfg.threads) <= 0 or cfg.width % 10:
        raise ValueError("설정값은 양수이고 width는 10의 배수여야 합니다.")
    if not 1 <= 2 * cfg.candidates <= min(784, cfg.width):
        raise ValueError("후보를 중복 없이 뽑을 수 있도록 candidates를 줄이세요.")
    if not 0 <= cfg.ste_epochs <= cfg.epochs:
        raise ValueError("ste_epochs는 0 이상 epochs 이하여야 합니다.")
    torch.set_num_threads(cfg.threads)
    train = load_split("train", cfg.limit, cfg.binary)
    images, labels = load_split("test", cfg.test_limit, cfg.binary)
    print(cfg, flush=True)
    model = train_model(cfg, train)
    for hard in (False, True):
        predictions = predict(model, images, cfg.batch_size, hard)
        correct = (predictions == labels).sum().item()
        mode = "discrete" if hard else "soft"
        print(f"{mode} test accuracy: {correct}/{len(labels)} = {correct / len(labels):.2%}")


if __name__ == "__main__":
    main()
