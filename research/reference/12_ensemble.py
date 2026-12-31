"""여러 모델의 확률 평균하기 — MNIST 실습 12."""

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
    width: int = 256
    limit: int = 60_000
    test_limit: int = 10_000
    batch_size: int = 256
    seed: int = 42
    epochs: int = 12
    lr: float = 0.003
    binary: bool = False  # True면 밝기 0.25 이상을 1로 바꾼다.
    shift: float = 2.0  # 최대 이동 픽셀 수
    degrees: float = 10.0
    members: int = 3
    threads: int = 4


def load_split(split, count, binary):
    images = np.load(DATA_DIR / f"{split}_images.npy")
    labels = np.load(DATA_DIR / f"{split}_labels.npy")
    if not 1 <= count <= len(labels) or images.shape != (len(labels), 28, 28):
        raise ValueError(f"{split} 배열 크기와 요청한 장수를 확인하세요.")
    x = torch.from_numpy(images[:count]).unsqueeze(1).float() / 255
    if binary:
        x = (x >= 0.25).float()
    return x, torch.from_numpy(labels[:count]).long()


def augment(x, cfg):
    # 각 이미지마다 다른 회전각과 이동량을 뽑는다. 좌표는 [-1, 1] 단위다.
    angle, dx, dy = 2 * torch.rand(3, len(x), device=x.device) - 1
    angle = angle * cfg.degrees * torch.pi / 180
    c, s = angle.cos(), angle.sin()
    tx, ty = dx * (2 * cfg.shift / 28), dy * (2 * cfg.shift / 28)
    theta = torch.stack([c, -s, tx, s, c, ty], dim=1).reshape(-1, 2, 3)
    grid = F.affine_grid(theta, x.size(), align_corners=False)
    mode = "nearest" if cfg.binary else "bilinear"
    return F.grid_sample(x, grid, mode=mode, padding_mode="zeros", align_corners=False)


class Residual(nn.Module):
    def __init__(self, channels):
        super().__init__()
        self.branch = nn.Sequential(
            nn.Conv2d(channels, channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(channels),
            nn.ReLU(),
            nn.Conv2d(channels, channels, 3, padding=1, bias=False),
            nn.BatchNorm2d(channels),
        )

    def forward(self, x):
        # 두 경로의 채널 수와 공간 크기가 같아서 바로 더할 수 있다.
        return F.relu(x + self.branch(x))


class GateNet(nn.Module):
    def __init__(self, cfg):
        super().__init__()
        # 28×28 → 14×14 → 7×7. 작은 필터 하나를 모든 위치에 공유한다.
        self.features = nn.Sequential(
            nn.Conv2d(1, 16, 3, padding=1, bias=False),
            nn.BatchNorm2d(16),
            nn.ReLU(),
            nn.MaxPool2d(2),
            nn.Conv2d(16, 32, 3, padding=1, bias=False),
            nn.BatchNorm2d(32),
            nn.ReLU(),
            nn.MaxPool2d(2),
            Residual(32),
            nn.Flatten(),
        )
        self.project = nn.Linear(32 * 7 * 7, 2 * cfg.width)
        self.register_buffer("truth", TRUTH)
        # AND, OR, NAND, NOR를 번갈아 선호하게 시작한다.
        preferred = torch.tensor([1, 7, 14, 8])[torch.arange(cfg.width) % 4]
        self.weights = nn.Parameter(4.0 * F.one_hot(preferred, 16).float())
        self.readout = nn.Linear(cfg.width, 10)

    def forward(self, x, hard=False):
        x = self.features(x)
        a, b = self.project(x).sigmoid().chunk(2, dim=1)
        if hard:
            tables = self.truth[self.weights.argmax(1)]
        else:
            tables = self.weights.softmax(1) @ self.truth
        q00, q01, q10, q11 = tables.unbind(1)
        votes = ((1 - a) * (1 - b) * q00 + (1 - a) * b * q01
                 + a * (1 - b) * q10 + a * b * q11)
        return self.readout(votes)


def train_member(cfg, train, seed):
    x, y = train
    torch.manual_seed(seed)
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = GateNet(cfg).to(device)
    model.to(memory_format=torch.channels_last)
    optimizer = torch.optim.AdamW(model.parameters(), lr=cfg.lr, weight_decay=0.01)
    schedule = torch.optim.lr_scheduler.CosineAnnealingLR(optimizer, T_max=cfg.epochs)
    shuffle = np.random.default_rng(seed)
    for epoch in range(cfg.epochs):
        model.train()
        order = shuffle.permutation(len(y))
        total = 0.0
        for start in range(0, len(y), cfg.batch_size):
            idx = order[start:start + cfg.batch_size]
            inputs, target = x[idx].to(device), y[idx].to(device)
            inputs = augment(inputs, cfg)
            optimizer.zero_grad()
            logits = model(inputs)
            loss = F.cross_entropy(logits, target)
            loss.backward()
            optimizer.step()
            total += loss.item() * len(idx)
        print(f"seed={seed} epoch={epoch + 1}/{cfg.epochs} loss={total / len(y):.4f} lr={schedule.get_last_lr()[0]:.6f}", flush=True)
        schedule.step()
    return model


@torch.no_grad()
def predict_proba(model, images, batch_size, hard):
    model.eval()
    device = next(model.parameters()).device
    results = []
    for batch in images.split(batch_size):
        logits = model(batch.to(device), hard=hard)
        results.append(logits.softmax(1).cpu())
    return torch.cat(results)


def main(cfg=None):
    cfg = cfg or Config()
    if min(cfg.epochs, cfg.width, cfg.batch_size, cfg.lr, cfg.threads, cfg.members) <= 0:
        raise ValueError("설정값은 양수여야 합니다.")
    if min(cfg.shift, cfg.degrees) < 0:
        raise ValueError("증강 범위는 음수가 될 수 없습니다.")
    torch.set_num_threads(cfg.threads)
    train = load_split("train", cfg.limit, cfg.binary)
    images, labels = load_split("test", cfg.test_limit, cfg.binary)
    print(cfg, flush=True)
    # 모델을 하나씩 학습해 CPU에 확률만 누적한다.
    sums = {hard: torch.zeros(len(labels), 10) for hard in (False, True)}
    for member in range(cfg.members):
        model = train_member(cfg, train, cfg.seed + member)
        for hard in sums:
            sums[hard] += predict_proba(model, images, cfg.batch_size, hard)
        del model
    for hard, total in sums.items():
        predictions = (total / cfg.members).argmax(1)
        correct = (predictions == labels).sum().item()
        mode = "discrete" if hard else "soft"
        print(f"{mode} test accuracy: {correct}/{len(labels)} = {correct / len(labels):.2%}")


if __name__ == "__main__":
    main()
