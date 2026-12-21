from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np


DATA_DIR = Path(__file__).resolve().parents[4] / "data"
TRUTH = np.array(list(product((0, 1), repeat=4)), dtype=np.float32)


@dataclass
class Config:
    epochs: int = 10
    limit: int = 60_000
    lr: float = .03
    seed: int = 42
    batch_size: int = 128
    width: int = 1_000
    
    
def encode(images):
    pixels = images.reshape(-1, 784)
    return pixels.astype(np.float32) / 255


def basis(images, a, b):
    a, b = images[:, a], images[:, b]
    return [(1 - a) * (1 - b), (1 - a) * b, a * (1 - b), a * b]


def scores(terms, table):
    votes = sum(term * table[:, index] for index, term in enumerate(terms))
    gates_per_class = len(table) // 10
    class_vote = votes.reshape(len(votes), 10, gates_per_class).sum(2)
    return class_vote / gates_per_class ** .5


def softmax(values):
    weights = np.exp(values - values.max(axis=-1, keepdims=True))
    return weights / weights.sum(axis=-1, keepdims=True)


class GateMixture:
    parameters_per_gate = 16
    
    def __init__(self, weights, a, b):
        self.weights = weights
        self.a, self.b = a, b
        self.first = np.zeros_like(weights)
        self.second = np.zeros_like(weights)
        self.step = 0
        
    def table(self, hard):
        weights = softmax(self.weights)
        if hard:
            return TRUTH[weights.argmax(1)], weights
        return weights @ TRUTH, weights
    
    def backward(self, gradient, weights):
        projected = gradient @ TRUTH.T
        return weights * (projected - (projected * weights).sum(1, keepdims=True))
    
    def train_batch(self, images, labels, rate):
        terms = basis(images, self.a, self.b)
        table, state = self.table(False)
        error = softmax(scores(terms, table))
        error[np.arange(len(labels)), labels] -= 1 # [:, labels]랑 뭐가 다른거지...
        per_class = len(table) // 10
        upstream = np.repeat(error, per_class, axis=1) / (len(labels) * per_class ** .5)
        grad_table = np.stack([(upstream * term).sum(0) for term in terms], axis=1)
        gradient = self.backward(grad_table, state)
        self.update_adam(gradient, rate)
        
    def update_adam(self, gradient, rate):
        self.step += 1
        self.first = 0.9 * self.first + 0.1 * gradient
        self.second = 0.999 * self.second + 0.001 * gradient ** 2
        mean = self.first / (1 - 0.9 ** self.step)
        varience = self.second / (1 - 0.999 ** self.step)
        self.weights -= rate * mean / (varience ** 0.5 + 1e-8)
        
    def predict(self, images, hard):
        table, _ = self.table(hard)
        return scores(basis(images, self.a, self.b), table).argmax(1)
    
    
def main():
    config = Config()
    
    images = np.load(DATA_DIR / "train_images.npy")[:config.limit]
    labels = np.load(DATA_DIR / "train_labels.npy")[:config.limit]
    test_images = np.load(DATA_DIR / "test_images.npy")
    test_labels = np.load(DATA_DIR / "test_labels.npy")
    
    rng = np.random.default_rng(config.seed)
    a = rng.integers(784, size=config.width)
    b = (a + rng.integers(1, 784, size=config.width)) % 784
    weights = rng.normal(0, .1, (config.width, GateMixture.parameters_per_gate))
    model = GateMixture(weights.astype(np.float32), a, b)
    
    shuffle = np.random.default_rng(config.seed)
    for epoch in range(config.epochs):
        order = shuffle.permutation(len(images))
        for start in range(0, len(images), config.batch_size):
            indices = order[start:start + config.batch_size]
            inputs = encode(images[indices])
            model.train_batch(inputs, labels[indices], config.lr)
        print(f"epoch {epoch+1}/{config.epochs}", flush=True)
        
    for hard in (False, True):
        correct = 0
        for start in range(0, len(test_labels), config.batch_size):
            batch = slice(start, start + config.batch_size) # slice는 뭘까...?
            predicted = model.predict(encode(test_images[batch]), hard)
            correct += np.count_nonzero(predicted == test_labels[batch])
        print(f"{'discrete' if hard else 'soft'} test accuracy: {correct / len(test_labels):.2%}")
        

if __name__ == "__main__":
    main()