from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np
import torch


DATA_DIR = Path(__file__).resolve().parents[4] / "data"
TRUTH = np.array(list(product((0, 1), repeat=4)), dtype=np.float32)


@dataclass
class Config:
    epochs: int = 10
    width: int = 1_000
    batch_size: int = 128
    seed: int = 42
    lr: float = .03
    limit: int = 60_000
    
    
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


class GateMixture:
    parameters_per_gate = 16
    
    def __init__(self, weights, a, b):
        self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        self.weights = torch.nn.Parameter(torch.as_tensor(weights, device=self.device))
        self.a = torch.as_tensor(a, device=self.device)
        self.b = torch.as_tensor(b, device=self.device)
        self.truth = torch.as_tensor(TRUTH, device=self.device)
        self.optimizer = None
        
    def table(self, hard):
        if hard:
            return self.truth[self.weights.argmax(1)]
        return self.weights.softmax(1) @ self.truth
    
    def forward(self, images, hard):
        inputs = torch.as_tensor(images, device=self.device)
        return scores(basis(inputs, self.a, self.b), self.table(hard))
    
    def train_batch(self, images, labels, rate):
        if self.optimizer is None:
            self.optimizer = torch.optim.Adam([self.weights], lr=rate)
        self.optimizer.zero_grad()
        target = torch.as_tensor(labels, dtype=torch.long, device=self.device)
        loss = torch.nn.functional.cross_entropy(self.forward(images, False), target)
        loss.backward()
        self.optimizer.step()
        
    @torch.no_grad()
    def predict(self, images, hard):
        return self.forward(images, hard).argmax(1).cpu().numpy()
    
    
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
        for start in range(0, len(order), config.batch_size):
            indices = order[start:start + config.batch_size]
            inputs = encode(images[indices])
            model.train_batch(inputs, labels[indices], config.lr)
        print(f"epoch {epoch+1}/{config.epochs}", flush=True)
        
    for hard in (False, True):
        correct = 0
        for start in range(0, len(test_images), config.batch_size):
            batch = slice(start, start + config.batch_size)
            predicted = model.predict(encode(test_images[batch]), hard)
            correct += np.count_nonzero(predicted == test_labels[batch])
        print(f"{'discrete' if hard else 'soft'} test accuracy: {correct / len(test_labels):.2%}")
        
    return


if __name__ == "__main__":
    main()