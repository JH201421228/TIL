import math
import random
from dataclasses import dataclass
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parents[4] / "data"


@dataclass
class Config:
    width: int = 1_000
    epochs: int = 5
    lr: float = .3
    train_limits: int = 1_000
    seed: int = 42
    
    
GATES = [[(k>>(3-r))&1 for r in range(4)] for k in range(16)]


def read_pixels(filename):
    with(DATA_DIR/filename).open("rb") as s:
        s.read(8)
        h_s = int.from_bytes(s.read(2), "little")
        s.read(h_s)
        res = s.read()
    return res


def load_split(split):
    pixels = read_pixels(f"{split}_images.npy")
    labels = read_pixels(f"{split}_labels.npy")
    images = [pixels[start:start+784] for start in range(0, len(pixels), 784)]
    return images, labels


def encode(image):
    return [i/255.0 for i in image]


def softmax(values):
    m = max(values)
    values = [math.exp(v-m) for v in values]
    t = sum(values)
    return [v/t for v in values]


def input_terms(image, a, b):
    a, b = image[a], image[b]
    return [(1-a)*(1-b), (1-a)*b, a*(1-b), a*b]


def make_table(theta, hard=False):
    if hard:
        m = max(range(16), key=lambda x : theta[x])
        return GATES[m]
    probs = softmax(theta)
    return [sum(p*g[r] for p, g in zip(probs, GATES)) for r in range(4)]


def forward(terms, tables):
    gate_per_class = len(tables) // 10
    scores = [0.0] * 10
    for node, (term, table) in enumerate(zip(terms, tables)):
        vote = sum(s*q for s, q in zip(term, table))
        scores[node // gate_per_class] += vote
    return [s / math.sqrt(gate_per_class) for s in scores]


def train_one(terms, label, parameter, rate):
    tables = [make_table(theta) for theta in parameter]
    scores = forward(terms, tables)
    score_gradient = softmax(scores)
    score_gradient[label] -= 1
    gate_per_class = len(parameter) // 10
    for node, theta in enumerate(parameter):
        vote_gradient = score_gradient[node // gate_per_class] / math.sqrt(gate_per_class)
        probs = softmax(theta)
        vote = sum(s*q for s, q in zip(terms[node], tables[node]))
        for idx, gate in enumerate(GATES):
            candidate = sum(s*q for s, q in zip(terms[node], gate))
            gradient = vote_gradient*probs[idx]*(candidate-vote)
            theta[idx] -= rate*gradient
            
            
def main():
    config = Config()
    
    train_images, train_labels = load_split("train")
    print(len(train_labels))
    test_images, test_labels = load_split("test")
    print(len(test_labels))
    rng = random.Random(config.seed)
    wiring = [rng.sample(range(784), 2) for _ in range(config.width)]
    parameters = [[rng.gauss(0, .1) for _ in range(16)] for _ in range(config.width)]
    
    order = list(range(config.train_limits))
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
            pred = max(range(10), key=lambda x : scores[x])
            correct += label == pred
        print(f"{'discrete' if hard else 'soft'} test accuracy: {correct/len(test_labels):.2%}")
        
        
if __name__ == "__main__":
    main()