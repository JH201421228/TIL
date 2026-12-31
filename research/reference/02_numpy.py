"""미니배치와 누적 기울기 — MNIST 실습 02."""

from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np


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
TRUTH = np.array(list(product((0, 1), repeat=4)), dtype=np.float32)


@dataclass
class Config:
    width: int = 1_000
    limit: int = 60_000
    test_limit: int = 10_000
    batch_size: int = 128
    seed: int = 42
    epochs: int = 10
    lr: float = 0.03
    binary: bool = False


def load_split(split, count, binary):
    images = np.load(DATA_DIR / f"{split}_images.npy")
    labels = np.load(DATA_DIR / f"{split}_labels.npy")
    if not 1 <= count <= len(labels) or images.shape != (len(labels), 28, 28):
        raise ValueError(f"{split} 배열 크기와 요청한 장수를 확인하세요.")
    x = images[:count].reshape(count, 784).astype(np.float32) / 255
    if binary:
        x = (x >= 0.25).astype(np.float32)
    return x, labels[:count]


def softmax(z):
    exp = np.exp(z - z.max(axis=1, keepdims=True))
    return exp / exp.sum(axis=1, keepdims=True)


class GateLayer:
    def __init__(self, n_in, width, rng):
        self.a = rng.integers(n_in, size=width)
        self.b = (self.a + rng.integers(1, n_in, size=width)) % n_in
        self.weights = rng.normal(0, 0.1, (width, 16)).astype(np.float32)
        self.m = np.zeros_like(self.weights)
        self.v = np.zeros_like(self.weights)
        self.t = 0

    def forward(self, x, hard=False):
        self.x = x
        a, b = x[:, self.a], x[:, self.b]
        self.terms = [(1 - a) * (1 - b), (1 - a) * b, a * (1 - b), a * b]
        if hard:
            self.q = TRUTH[self.weights.argmax(1)]
        else:
            self.p = softmax(self.weights)
            self.q = self.p @ TRUTH
        return sum(term * self.q[:, r] for r, term in enumerate(self.terms))

    def backward(self, upstream, need_input=True):
        # 배치 축을 합치면 각 게이트의 진리표 기울기 4개가 남는다.
        dq = np.stack([(upstream * t).sum(0) for t in self.terms], axis=1)
        dp = dq @ TRUTH.T
        self.dw = self.p * (dp - (self.p * dp).sum(1, keepdims=True))
        if not need_input:
            return None

        a, b = self.x[:, self.a], self.x[:, self.b]
        q00, q01, q10, q11 = self.q.T
        da = upstream * ((1 - b) * (q10 - q00) + b * (q11 - q01))
        db = upstream * ((1 - a) * (q01 - q00) + a * (q11 - q10))
        # 중복 인덱스도 빠짐없이 더한다. 전치하면 첫 축이 노드 번호다.
        dx = np.zeros_like(self.x)
        np.add.at(dx.T, self.a, da.T)
        np.add.at(dx.T, self.b, db.T)
        return dx

    def step(self, lr):
        self.t += 1
        self.m = 0.9 * self.m + 0.1 * self.dw
        self.v = 0.999 * self.v + 0.001 * self.dw ** 2
        m_hat = self.m / (1 - 0.9 ** self.t)
        v_hat = self.v / (1 - 0.999 ** self.t)
        self.weights -= lr * m_hat / (np.sqrt(v_hat) + 1e-8)


def scores(votes):
    m = votes.shape[1] // 10
    return votes.reshape(len(votes), 10, m).sum(2) / m ** 0.5


def train_batch(x, y, first, second, lr):
    h = first.forward(x)
    v = second.forward(h)
    logits = scores(v)
    shifted = logits - logits.max(1, keepdims=True)
    rows = np.arange(len(y))
    loss = np.log(np.exp(shifted).sum(1)) - shifted[rows, y]
    error = softmax(logits)
    error[rows, y] -= 1
    m = v.shape[1] // 10
    dv = np.repeat(error, m, axis=1) / (len(y) * m ** 0.5)
    dh = second.backward(dv)
    first.backward(dh, need_input=False)
    first.step(lr)
    second.step(lr)
    return loss.mean()


def main(cfg=None):
    cfg = cfg or Config()
    if min(cfg.width, cfg.epochs, cfg.lr, cfg.batch_size) <= 0 or cfg.width % 10:
        raise ValueError("설정값은 양수이고 width는 10의 배수여야 합니다.")
    x, y = load_split("train", cfg.limit, cfg.binary)
    images, labels = load_split("test", cfg.test_limit, cfg.binary)
    print(cfg, flush=True)
    rng = np.random.default_rng(cfg.seed)
    first = GateLayer(784, cfg.width, rng)
    second = GateLayer(cfg.width, cfg.width, rng)
    shuffle = np.random.default_rng(cfg.seed)
    for epoch in range(cfg.epochs):
        order = shuffle.permutation(len(y))
        total = 0.0
        for start in range(0, len(y), cfg.batch_size):
            idx = order[start:start + cfg.batch_size]
            total += float(train_batch(x[idx], y[idx], first, second, cfg.lr)) * len(idx)
        print(f"epoch={epoch + 1}/{cfg.epochs} loss={total / len(y):.4f}", flush=True)

    for hard in (False, True):
        correct = 0
        for start in range(0, len(labels), cfg.batch_size):
            batch = slice(start, start + cfg.batch_size)
            h = first.forward(images[batch], hard)
            logits = scores(second.forward(h, hard))
            correct += np.count_nonzero(logits.argmax(1) == labels[batch])
        mode = "discrete" if hard else "soft"
        print(f"{mode} test accuracy: {correct}/{len(labels)} = {correct / len(labels):.2%}")


if __name__ == "__main__":
    main()
