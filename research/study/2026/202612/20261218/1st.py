import math
import random
from dataclasses import dataclass
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parents[4] / "data"


@dataclass
class Config:
    width: int = 1_000
    epochs: int = 5
    train_limits: int = 1_000
    lr: float = .3
    seed: int = 42
    
    
GATES = [[(k>>(3-r))&1 for r in range(4)] for k in range(16)]


def read_pixels(filename):
    with(DATA_DIR / filename).open("rb") as s:
        s.read(8)
        header_size = int.from_bytes(s.read(2), "little")
        s.read(header_size)
        res = s.read()
    return res


def load_split(split):
    pixels = read_pixels(f"{split}_images.npy")
    labels = read_pixels(f"{split}_labels.npy")
    images = [pixels[start:start+784]for start in range(0, len(pixels), 784)]
    return images, labels


def encode(image):
    return [pixel / 255.0 for pixel in image]


def softmax(values):
    m = max(values)
    weights = [math.exp(v-m) for v in values]
    total = sum(weights)
    return [w / total for w in weights]


def input_terms(pixels, a, b):
    a, b = pixels[a], pixels[b]
    return [(1-a)*(1-b), (1-a)*b , a*(1-b), a*b]


def make_table(theta, hard=False):
    if hard:
        m = max(range(16), key=lambda x : theta[x])
        return GATES[m]
    probabilities = softmax(theta)
    return [sum(p * gate[r] for p, gate in zip(probabilities, GATES)) for r in range(4)]


def forward(terms, tables):
    gates_per_class = len(tables) // 10
    scores = [0.0] * 10
    for node, (inputs, table) in enumerate(zip(terms, tables)):
        vote = sum(w * o for w, o in zip(inputs, table))
        scores[node // gates_per_class] += vote
    return [s / math.sqrt(gates_per_class) for s in scores]


def train_one(terms, label, parameter, rate):
    tables = [make_table(theta) for theta in parameter]
    scores = forward(terms, tables)
    score_gradient = softmax(scores)
    score_gradient[label] -= 1
    gate_per_class = len(parameter) // 10
    for node, theta in enumerate(parameter):
        vote_gradient = score_gradient[node // gate_per_class] / math.sqrt(gate_per_class)
        probabilities = softmax(theta)
        inputs = terms[node]
        vote = sum(weight * output for weight, output in zip(inputs, tables[node]))
        for idx, gate in enumerate(GATES):
            candidate = sum(w * b for w, b in zip(inputs, gate))
            gradient = vote_gradient * probabilities[idx] * (candidate - vote)
            theta[idx] -= rate * gradient
            
            
def main():
    config = Config()
    
    train_images, train_labels = load_split("train")
    test_images, test_labels = load_split("test")
    rng = random.Random(config.seed)
    wiring = [rng.sample(range(784), 2) for _ in range(config.width)]
    parameters = [[rng.gauss(0, .1) for _ in range(16)] for _ in range(config.width)]
    
    order = list(range(min(config.train_limits, len(train_images))))
    shuffle = random.Random(config.seed)
    for epoch in range(config.epochs):
        shuffle.shuffle(order)
        for idx in order:
            pixels = encode(train_images[idx])
            terms = [input_terms(pixels, a, b) for a, b in wiring]
            train_one(terms, train_labels[idx], parameters, config.lr)
        print(f"epoch {epoch+1}/{config.epochs}", flush=True)
        
    for hard in (False, True):
        tables = [make_table(theta, hard) for theta in parameters]
        correct = 0
        for image, label in zip(test_images, test_labels):
            pixels = encode(image)
            terms = [input_terms(pixels, a, b) for a, b in wiring]
            scores = forward(terms, tables)
            prediction = max(range(10), key=lambda x : scores[x])
            correct += prediction == label
        print(f"{'discrete' if hard else 'soft'} test accuracy: {correct / len(test_labels):.2%}")
        
        
if __name__ == "__main__":
    main()