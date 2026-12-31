"""16개 불 함수의 선택 확률을 학습하는 단층 MNIST 분류기 (이진 입력)."""

from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np


# 이전 로컬 경로
# DATA_DIR = Path(__file__).resolve().parents[1] / "data"
# Colab에서는 Drive를 먼저 마운트한다. 로컬에서는 파일 위쪽의 data 폴더를 찾는다.
DRIVE_ROOT = Path("/content/drive/MyDrive/Colab Notebooks/research")
if DRIVE_ROOT.is_dir():
    DATA_DIR = DRIVE_ROOT / "data" / "mnist"
else:
    here = Path(__file__).resolve().parent if "__file__" in globals() else Path.cwd()
    root = next((p for p in (here, *here.parents) if (p / "data").is_dir()), Path.cwd())
    DATA_DIR = root / "data"
# 한 행은 게이트 하나, 네 열은 입력 00, 01, 10, 11에 대한 출력이다.
# 예를 들어 AND의 행은 [0, 0, 0, 1]이고 XOR의 행은 [0, 1, 1, 0]이다.
TRUTH = np.array(list(product((0, 1), repeat=4)), dtype=np.float32)


@dataclass
class Config:
    epochs: int = 5
    width: int = 1000        # 한 층에 있는 게이트 수. 열 개 클래스가 같은 수로 나눠 갖는다.
    batch_size: int = 128
    seed: int = 42
    learning_rate: float = 0.03
    train_limit: int = 60000  # 빠른 실습에서는 앞의 1024장만 사용할 수 있다.


def encode(images):
    pixels = images.reshape(-1, 784)
    # 원본 밝기 64는 정규화 밝기 0.25를 넘는 첫 정수 값이다.
    return (pixels >= 64).astype(np.float32)



def basis(images, left, right):
    """게이트마다 두 입력으로 진리표 네 칸의 보간 가중치를 구한다."""
    first = images[:, left]
    second = images[:, right]
    return ((1 - first) * (1 - second), (1 - first) * second,
            first * (1 - second), first * second)


def scores(terms, table):
    # 이진 픽셀은 진리표 한 칸을 선택하고, 회색조 픽셀은 네 칸을 가중합한다.
    votes = sum(term * table[:, index] for index, term in enumerate(terms))
    gates_per_class = len(table) // 10
    class_votes = votes.reshape(len(votes), 10, gates_per_class).sum(2)
    return class_votes / gates_per_class ** 0.5


def softmax(values):
    weights = np.exp(values - values.max(axis=-1, keepdims=True))
    return weights / weights.sum(axis=-1, keepdims=True)


class GateMixture:
    """게이트마다 16개 진리표를 섞는 비율을 학습한다."""

    parameters_per_gate = 16

    def __init__(self, weights, left, right):
        self.weights = weights
        self.left, self.right = left, right
        self.first = np.zeros_like(weights)
        self.second = np.zeros_like(weights)
        self.step = 0

    def table(self, hard):
        weights = softmax(self.weights)
        if hard:
            return TRUTH[weights.argmax(1)], weights
        return weights @ TRUTH, weights

    def backward(self, gradient, weights):
        # 진리표 네 칸의 기울기를 16개 후보로 되돌린 뒤 softmax를 미분한다.
        projected = gradient @ TRUTH.T
        return weights * (projected - (projected * weights).sum(1, keepdims=True))

    def train_batch(self, images, labels, rate):
        terms = basis(images, self.left, self.right)
        table, state = self.table(False)
        # 교차 엔트로피를 클래스 점수로 미분하면 예측 확률 - 정답 원핫 벡터가 된다.
        error = softmax(scores(terms, table))
        error[np.arange(len(labels)), labels] -= 1
        per_class = len(table) // 10
        # 같은 클래스의 모든 게이트는 합산에 똑같이 기여하므로 같은 기울기를 받는다.
        upstream = np.repeat(error, per_class, axis=1) / (len(labels) * per_class ** 0.5)
        grad_table = np.stack([(upstream * term).sum(0) for term in terms], axis=1)
        gradient = self.backward(grad_table, state)
        self.update_adam(gradient, rate)

    def update_adam(self, gradient, rate):
        # 기울기와 기울기 제곱의 이동평균을 구한 뒤 초기값 0에 따른 편향을 보정한다.
        self.step += 1
        self.first = 0.9 * self.first + 0.1 * gradient
        self.second = 0.999 * self.second + 0.001 * gradient ** 2
        mean = self.first / (1 - 0.9 ** self.step)
        variance = self.second / (1 - 0.999 ** self.step)
        self.weights -= rate * mean / (variance ** 0.5 + 1e-8)

    def predict(self, images, hard):
        table, _ = self.table(hard)
        return scores(basis(images, self.left, self.right), table).argmax(1)


def main():
    config = Config()
    if config.width % 10 != 0:
        raise ValueError("width는 클래스 수 10의 배수여야 합니다.")
    if min(config.width, config.batch_size, config.epochs, config.train_limit, config.learning_rate) <= 0:
        raise ValueError("너비, 배치 크기, 학습 횟수, 데이터 수, 학습률은 양수여야 합니다.")

    images = np.load(DATA_DIR / "train_images.npy")[:config.train_limit]
    labels = np.load(DATA_DIR / "train_labels.npy")[:config.train_limit]
    test_images = np.load(DATA_DIR / "test_images.npy")
    test_labels = np.load(DATA_DIR / "test_labels.npy")

    # 배선은 한 번만 뽑는다. 1~783의 간격을 더해 같은 픽셀끼리 연결되는 것을 막는다.
    rng = np.random.default_rng(config.seed)
    left = rng.integers(784, size=config.width)
    right = (left + rng.integers(1, 784, size=config.width)) % 784
    weights = rng.normal(0, 0.1, (config.width, GateMixture.parameters_per_gate))
    model = GateMixture(weights.astype(np.float32), left, right)

    # 셔플용 난수 생성기를 분리하면 파라미터 개수가 달라도 같은 배치 순서로 비교한다.
    shuffle = np.random.default_rng(config.seed)
    for epoch in range(config.epochs):
        order = shuffle.permutation(len(images))
        for start in range(0, len(order), config.batch_size):
            indices = order[start:start + config.batch_size]
            inputs = encode(images[indices])
            model.train_batch(inputs, labels[indices], config.learning_rate)
        print(f"epoch {epoch + 1}/{config.epochs}", flush=True)

    # 동일한 학습 결과를 연속 진리표(soft)와 이산 진리표(discrete)로 각각 평가한다.
    for hard in (False, True):
        correct = 0
        for start in range(0, len(test_images), config.batch_size):
            batch = slice(start, start + config.batch_size)
            predicted = model.predict(encode(test_images[batch]), hard)
            correct += np.count_nonzero(predicted == test_labels[batch])
        print(f"{'discrete' if hard else 'soft'} test accuracy: {correct / len(test_labels):.2%}")


if __name__ == "__main__":
    main()
