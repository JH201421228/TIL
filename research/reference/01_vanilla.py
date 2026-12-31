"""두 층을 손으로 미분하기 — 표준 라이브러리만 사용하는 MNIST 실습 01."""

import ast
import math
import random
from dataclasses import dataclass
from itertools import product
from pathlib import Path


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
TRUTH = list(product((0, 1), repeat=4))


@dataclass
class Config:
    width: int = 100
    limit: int = 1_024
    test_limit: int = 10_000
    seed: int = 42
    epochs: int = 2
    lr: float = 0.3
    binary: bool = False


def read_array(filename, shape):
    # 프로젝트의 NPY 1.0, C 순서, uint8 배열만 지원한다.
    with (DATA_DIR / filename).open("rb") as stream:
        if stream.read(8) != b"\x93NUMPY\x01\x00":
            raise ValueError(f"{filename}의 NPY 버전을 확인하세요.")
        size = int.from_bytes(stream.read(2), "little")
        header = ast.literal_eval(stream.read(size).decode("latin1"))
        if header["descr"] != "|u1" or header["fortran_order"] or header["shape"] != shape:
            raise ValueError(f"{filename}의 배열 형식을 확인하세요.")
        data = stream.read()
    if len(data) != math.prod(shape):
        raise ValueError(f"{filename}의 데이터 길이가 맞지 않습니다.")
    return data


def load_split(split, count):
    n = {"train": 60_000, "test": 10_000}[split]
    if not 1 <= count <= n:
        raise ValueError(f"{split} 장수를 확인하세요.")
    images = read_array(f"{split}_images.npy", (n, 28, 28))
    labels = read_array(f"{split}_labels.npy", (n,))
    return [images[i * 784:(i + 1) * 784] for i in range(count)], labels[:count]


def encode(image, binary):
    return [float(p >= 64) if binary else p / 255 for p in image]


def softmax(values):
    m = max(values)
    exps = [math.exp(v - m) for v in values]
    total = sum(exps)
    return [v / total for v in exps]


def dot(xs, ys):
    return sum(x * y for x, y in zip(xs, ys))


class GateLayer:
    def __init__(self, n_in, width, rng):
        self.pairs = [rng.sample(range(n_in), 2) for _ in range(width)]
        self.weights = [[rng.gauss(0, 0.1) for _ in TRUTH] for _ in self.pairs]

    def tables(self, hard):
        if hard:
            return [TRUTH[max(range(16), key=w.__getitem__)] for w in self.weights]
        self.probs = [softmax(w) for w in self.weights]
        columns = list(zip(*TRUTH))
        return [[dot(p, column) for column in columns] for p in self.probs]

    def forward(self, x, tables):
        self.x, self.q = x, tables
        self.terms, self.votes = [], []
        for (left, right), q in zip(self.pairs, tables):
            a, b = x[left], x[right]
            t = [(1 - a) * (1 - b), (1 - a) * b, a * (1 - b), a * b]
            self.terms.append(t)
            self.votes.append(dot(t, q))
        return self.votes

    def backward(self, upstream):
        dx = [0.0] * len(self.x)
        self.dw = []
        for j, (left, right) in enumerate(self.pairs):
            g = upstream[j]
            a, b = self.x[left], self.x[right]
            q00, q01, q10, q11 = self.q[j]
            # 같은 은닉 노드를 여러 게이트가 참조할 수 있으므로 더한다.
            dx[left] += g * ((1 - b) * (q10 - q00) + b * (q11 - q01))
            dx[right] += g * ((1 - a) * (q01 - q00) + a * (q11 - q10))
            row = []
            for p, gate in zip(self.probs[j], TRUTH):
                candidate = dot(self.terms[j], gate)
                row.append(g * p * (candidate - self.votes[j]))
            self.dw.append(row)
        return dx

    def step(self, lr):
        for w, grad in zip(self.weights, self.dw):
            for k in range(16):
                w[k] -= lr * grad[k]


def scores(votes):
    m = len(votes) // 10
    return [sum(votes[c * m:(c + 1) * m]) / math.sqrt(m) for c in range(10)]


def train_one(x, label, first, second, lr):
    h = first.forward(x, first.tables(False))
    v = second.forward(h, second.tables(False))
    logits = scores(v)
    error = softmax(logits)
    error[label] -= 1
    m = len(v) // 10
    dv = [error[j // m] / math.sqrt(m) for j in range(len(v))]
    dh = second.backward(dv)
    first.backward(dh)
    # 두 층 모두 같은 시점의 가중치로 미분한 뒤 갱신한다.
    first.step(lr)
    second.step(lr)
    return math.log(sum(math.exp(z) for z in logits)) - logits[label]


def main(cfg=None):
    cfg = cfg or Config()
    if min(cfg.width, cfg.epochs, cfg.lr) <= 0 or cfg.width % 10:
        raise ValueError("설정값은 양수이고 width는 10의 배수여야 합니다.")
    images, labels = load_split("train", cfg.limit)
    test_images, test_labels = load_split("test", cfg.test_limit)
    print(cfg, flush=True)
    rng = random.Random(cfg.seed)
    first = GateLayer(784, cfg.width, rng)
    second = GateLayer(cfg.width, cfg.width, rng)
    shuffle = random.Random(cfg.seed)
    order = list(range(cfg.limit))
    for epoch in range(cfg.epochs):
        shuffle.shuffle(order)
        total = 0.0
        for i in order:
            x = encode(images[i], cfg.binary)
            total += train_one(x, labels[i], first, second, cfg.lr)
        print(f"epoch={epoch + 1}/{cfg.epochs} loss={total / len(order):.4f}", flush=True)

    for hard in (False, True):
        q1, q2 = first.tables(hard), second.tables(hard)
        correct = 0
        for image, label in zip(test_images, test_labels):
            h = first.forward(encode(image, cfg.binary), q1)
            logits = scores(second.forward(h, q2))
            correct += max(range(10), key=logits.__getitem__) == label
        mode = "discrete" if hard else "soft"
        print(f"{mode} test accuracy: {correct}/{len(test_labels)} = {correct / len(test_labels):.2%}")


if __name__ == "__main__":
    main()
