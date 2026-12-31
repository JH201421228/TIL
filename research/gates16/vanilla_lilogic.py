"""16개 불 함수의 선택 확률을 학습하는 단층 MNIST 분류기 (이진 입력)."""

import ast
import math
import random
from dataclasses import dataclass
from pathlib import Path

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


@dataclass
class Config:
    width: int = 100          # 숫자 하나당 게이트 10개
    epochs: int = 2
    train_limit: int = 1024   # 전체 학습셋은 60000장
    learning_rate: float = 0.3
    seed: int = 42


# 후보 0부터 15까지의 진리표. 열 순서는 00, 01, 10, 11이다.
GATES = [[(index >> shift) & 1 for shift in (3, 2, 1, 0)] for index in range(16)]


def read_pixels(filename, shape):
    with (DATA_DIR / filename).open("rb") as stream:
        # 이 데이터는 NPY 1.0이다. 헤더 다음부터 픽셀 또는 라벨이 한 바이트씩 들어 있다.
        if stream.read(8) != b"\x93NUMPY\x01\x00":
            raise ValueError(f"{filename}: NPY 1.0 형식을 확인하세요.")
        header_size = int.from_bytes(stream.read(2), "little")
        header = ast.literal_eval(stream.read(header_size).decode("latin1"))
        if header["descr"] != "|u1" or header["fortran_order"] or header["shape"] != shape:
            raise ValueError(f"{filename}: MNIST 배열 형식을 확인하세요.")
        payload = stream.read()
    if len(payload) != math.prod(shape):
        raise ValueError(f"{filename}: 배열 길이가 헤더와 다릅니다.")
    return payload


def load_split(split):
    count = {"train": 60000, "test": 10000}[split]
    pixels = read_pixels(f"{split}_images.npy", (count, 28, 28))
    labels = read_pixels(f"{split}_labels.npy", (count,))
    images = [pixels[start:start + 784] for start in range(0, len(pixels), 784)]
    return images, labels


def encode(image):
    # 입력 한 장은 행 순서로 펼쳐진 밝기 784개다.
    return [float(pixel >= 64) for pixel in image]


def softmax(values):
    largest = max(values)
    weights = [math.exp(value - largest) for value in values]
    total = sum(weights)
    return [weight / total for weight in weights]


def input_terms(pixels, left, right):
    first, second = pixels[left], pixels[right]
    return [(1 - first) * (1 - second), (1 - first) * second,
            first * (1 - second), first * second]


def make_table(theta, hard=False):
    if hard:
        best = max(range(16), key=theta.__getitem__)
        return GATES[best]
    probabilities = softmax(theta)
    return [sum(prob * gate[row] for prob, gate in zip(probabilities, GATES))
            for row in range(4)]


def forward(terms, tables):
    gates_per_class = len(tables) // 10
    scores = [0.0] * 10
    for node, (inputs, table) in enumerate(zip(terms, tables)):
        vote = sum(weight * output for weight, output in zip(inputs, table))
        scores[node // gates_per_class] += vote
    return [score / math.sqrt(gates_per_class) for score in scores]


def train_one(terms, label, parameters, rate):
    tables = [make_table(theta) for theta in parameters]
    scores = forward(terms, tables)
    # 교차 엔트로피를 점수로 미분하면 예측 확률에서 정답 원핫 벡터를 뺀 값이다.
    score_gradient = softmax(scores)
    score_gradient[label] -= 1
    gates_per_class = len(parameters) // 10
    for node, theta in enumerate(parameters):
        vote_gradient = score_gradient[node // gates_per_class] / math.sqrt(gates_per_class)
        probabilities = softmax(theta)
        inputs = terms[node]
        vote = sum(weight * output for weight, output in zip(inputs, tables[node]))
        # softmax의 미분: 후보의 선택 확률 × (그 후보의 출력 - 현재 가중평균 출력).
        for index, gate in enumerate(GATES):
            candidate = sum(weight * bit for weight, bit in zip(inputs, gate))
            gradient = vote_gradient * probabilities[index] * (candidate - vote)
            theta[index] -= rate * gradient


def main():
    config = Config()
    if config.width <= 0 or config.width % 10 or min(config.epochs, config.train_limit, config.learning_rate) <= 0:
        raise ValueError("설정값은 양수이고 width는 10의 배수여야 합니다.")
    train_images, train_labels = load_split("train")
    test_images, test_labels = load_split("test")
    rng = random.Random(config.seed)
    wiring = [rng.sample(range(784), 2) for _ in range(config.width)]
    parameters = [[rng.gauss(0, 0.1) for _ in range(16)] for _ in wiring]

    order = list(range(min(config.train_limit, len(train_images))))
    shuffle = random.Random(config.seed)
    for epoch in range(config.epochs):
        shuffle.shuffle(order)
        for index in order:
            pixels = encode(train_images[index])
            terms = [input_terms(pixels, left, right) for left, right in wiring]
            train_one(terms, train_labels[index], parameters, config.learning_rate)
        print(f"epoch {epoch + 1}/{config.epochs}", flush=True)

    for hard in (False, True):
        tables = [make_table(theta, hard) for theta in parameters]
        correct = 0
        for image, label in zip(test_images, test_labels):
            pixels = encode(image)
            terms = [input_terms(pixels, left, right) for left, right in wiring]
            scores = forward(terms, tables)
            prediction = max(range(10), key=scores.__getitem__)
            correct += prediction == label
        print(f"{'discrete' if hard else 'soft'} test accuracy: {correct / len(test_labels):.2%}")


if __name__ == "__main__":
    main()
