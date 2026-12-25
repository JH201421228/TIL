from dataclasses import dataclass
from pathlib import Path
import random
import math


DATA_DIR = Path(__file__).resolve().parents[4] / "data"
GATES = [[(k >> (3 - r)) & 1 for r in range(4)] for k in range(16)]


@dataclass
class Config:
    epochs: int = 5
    width: int = 1_000
    seed: int = 42
    lr: float = .3
    limit: int = 1_000
    
    
def read_pixels(filename):
    with (DATA_DIR / filename).open("rb") as s:
        s.read(8)
        h_s = int.from_bytes(s.read(2), "little")
        s.read(h_s)
        res = s.read()
    return res


def load_split(split):
    images = read_pixels(f"{split}_images.npy")
    labels = read_pixels(f"{split}_labels.npy")
    pixels = [images[s:s + 784] for s in range(0, len(images), 784)]
    return pixels, labels


def encode(pixels):
    return [p / 255.0 for p in pixels]


def softmax(values):
    m = max(values)
    values = [math.exp(v - m) for v in values]
    t = sum(values)
    return [v / t for v in values]


def input_terms(pixels, a, b):
    a, b = pixels[a], pixels[b]
    return [(1 - a) * (1 - b), (1 - a) * b, a * (1 - b), a * b]


def make_table(theta, hard=False):
    if hard:
        return GATES[max(range(16), key=lambda x: theta[x])]
    probs = softmax(theta)
    return [sum(p * g[r] for p, g in zip(probs, GATES)) for r in range(4)]


def forward(terms, tables):
    gates_per_class = len(tables) // 10
    scores = [0.0] * 10
    for n, (term, table) in enumerate(zip(terms, tables)):
        scores[n // gates_per_class] += sum(p * q for p, q in zip(term, table))
    return [s / math.sqrt(gates_per_class) for s in scores]


def train_one(terms, label, parameters, rate):
    tables = [make_table(theta) for theta in parameters]
    scores = forward(terms, tables)
    score_gradient = softmax(scores)
    score_gradient[label] -= 1
    gates_per_class = len(terms) // 10
    for n, theta in enumerate(parameters):
        vote_gradient = score_gradient[n // gates_per_class] / math.sqrt(gates_per_class)
        vote = sum(s * q for s, q in zip(terms[n], tables[n]))
        probs = softmax(theta)
        for i, g in enumerate(GATES):
            candidate = sum(s * q for s, q in zip(terms[n], g))
            gradient = vote_gradient * probs[i] * (candidate - vote)
            theta[i] -= rate * gradient
            
    return


def main():
    config = Config()
    
    train_images, train_labels = load_split("train")
    test_images, test_labels = load_split("test")
    rng = random.Random(config.seed)
    wiring = [rng.sample(range(784), 2) for _ in range(config.width)]
    parameters = [[rng.gauss(0, .1) for _ in range(16)] for _ in range(config.width)]
    order = list(range(config.limit))
    
    shuffle = random.Random(config.seed)
    for epoch in range(config.epochs):
        shuffle.shuffle(order)
        for i in order:
            pixels = encode(train_images[i])
            label = train_labels[i]
            terms = [input_terms(pixels, a, b) for a, b in wiring]
            train_one(terms, label, parameters, config.lr)
        print(f"epoch {epoch + 1}/{config.epochs}", flush=True)
        
    for hard in (False, True):
        correct = 0
        tables = [make_table(theta, hard) for theta in parameters]
        for image, label in zip(test_images, test_labels):
            pixels = encode(image)
            terms = [input_terms(pixels, a, b) for a, b in wiring]
            score = forward(terms, tables)
            correct += label == max(range(10), key=lambda x: score[x])
        print(f"{'discrete' if hard else 'soft'} test accuracy: {correct / len(test_labels):.2%}")
        
    return


if __name__ == "__main__":
    main()