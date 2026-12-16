import ast
import math
import random
from dataclasses import dataclass
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parents[4] / "data"


@dataclass
class Config:
    width: int = 1_000
    epochs: int = 5
    train_limit: int = 60_000
    learning_rate: float = 0.3
    seed: int = 42
    
    
GATES = [[(idx >> shift) & 1 for shift in (3, 2, 1, 0)] for idx in range(16)]

def read_pixels(filename):
    with (DATA_DIR / filename).open("rb") as stream:
        stream.read(8)
        header_size = int.from_bytes(stream.read(2), "little")
        stream.read(header_size)
        payload = stream.read()
    return payload


def load_split(split):
    count = {"train": 60_000, "test": 10_000}[split]
    pixels = read_pixels(f"{split}_images.npy")
    labels = read_pixels(f"{split}_labels.npy")
    images = [pixels[start : start + 784] for start in range(0, len(pixels), 784)]
    return images, labels


def encode(image):
    return [pixel / 255.0 for pixel in image]


def softmax(values):
    largest = max(values)
    weights = [math.exp(value - largest) for value in values]
    total = sum(weights)
    return [weight / total for weight in weights]


def input_terms(pixels, left, right):
    first, second = pixels[left], pixels[right]
    return [(1 - first) * (1 - second), (1 - first) * second, first * (1 - second), first * second]


def make_table(theta, hard=False):
    if hard:
        best = max(range(16), key=theta.__getitem__)
        return GATES[best]
    probabilities = softmax(theta)
    return [sum(prob * gate[row] for prob, gate in zip(probabilities, GATES)) for row in range(4)]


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
    score_gradient = softmax(scores)
    score_gradient[label] -= 1
    gates_per_class = len(parameters) // 10
    for node, theta in enumerate(parameters):
        vote_gradient = score_gradient[node // gates_per_class] / math.sqrt(gates_per_class)
        probabilities = softmax(theta)
        inputs = terms[node]
        vote = sum(weight * output for weight, output in zip(inputs, tables[node]))
        for index, gate in enumerate(GATES):
            candidate = sum(weight * bit for weight, bit in zip(inputs, gate))
            gradient = vote_gradient * probabilities[index] * (candidate - vote)
            theta[index] -= rate * gradient


def main():
    config = Config()
    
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
        print(f"epoch {epoch+1}/{config.epochs}", flush=True)
        
    for hard in (False, True):
        tables = [make_table(theta, hard) for theta in parameters]
        correct = 0
        for image, label in zip(test_images, test_labels):
            pixels = encode(image)
            terms = [input_terms(pixels, left, right) for left, right in wiring]
            scores = forward(terms, tables)
            prediction = max(range(10), key=scores.__getitem__)
            correct += prediction == label
        print(f"{'discrete' if hard else "soft"} test accuracy: {correct / len(test_labels):.2%}")
    
    return


if __name__ == "__main__":
    main()