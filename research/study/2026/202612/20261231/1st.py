from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


# DRIVE_ROOT = Path("/content/drive/MyDrive/Colab Notebooks/research")
# DATA_DIR = DRIVE_ROOT / "data" / "mnist"
DATA_DIR = Path(__file__).resolve().parents[4] / "data"
TRUTH = torch.tensor(list(product((0., 1.), repeat=4)))


@dataclass
class Config:
    width: int = 1_000
    limit: int = 60_000
    test_limit: int = 10_000
    epochs: int = 10
    ste_epochs: int = 3
    lr: float = .03
    seed: int = 42
    batch_size: int = 128
    candidates: int = 8
    threads: int = 4
    binary: bool = False
    
    
def load_split(split, count, binary):
    images = np.load(DATA_DIR / f"{split}_images.npy")
    labels = np.load(DATA_DIR / f"{split}_labels.npy")
    x = torch.from_numpy(images[:count]).flatten(1).float() / 255
    if binary:
        x = (x >= .25).float()
    return x, torch.from_numpy(labels[:count]).long()


class GateLayer(nn.Module):
    def __init__(self, n_in, cfg, rng):
        super().__init__()
        k = cfg.candidates
        choices = np.stack([rng.choice(n_in, 2 * k, replace=False) for _ in range(cfg.width)])
        self.register_buffer("left", torch.tensor(choices[:, :k]))
        self.register_buffer("right", torch.tensor(choices[:, k:]))
        logits = rng.normal(0, .1, (2, cfg.width, k))
        self.routes = nn.Parameter(torch.tensor(logits, dtype=torch.float32))
        weights = rng.normal(0, .1, (cfg.width, 16))
        self.weights = nn.Parameter(torch.tensor(weights, dtype=torch.float32))
        self.register_buffer("truth", TRUTH)
        
    @staticmethod
    def select(logits, hard, ste):
        soft = logits.softmax(1)
        if not (hard or ste):
            return soft
        one_hot = F.one_hot(logits.argmax(1), logits.size(1)).float()
        return one_hot + (soft - soft.detach()) if ste else one_hot
    
    def route(self, x, indices, logits, hard, ste):
        p = self.select(logits, hard, ste)
        return (x[:, indices] * p).sum(2)
    
    def forward(self, x, hard=False, ste=False):
        a = self.route(x, self.left, self.routes[0], hard, ste)
        b = self.route(x, self.right, self.routes[1], hard, ste)
        tables = self.select(self.weights, hard, ste) @ self.truth
        q00, q01, q10, q11 = tables.unbind(1)
        return ((1 - a) * (1 - b) * q00 + (1 - a) * b * q01 + a * (1 - b) * q10 + a * b * q11)
    
    
class GateNet(nn.Module):
    def __init__(self, cfg, rng):
        super().__init__()
        self.first = GateLayer(784, cfg, rng)
        self.second = GateLayer(cfg.width, cfg, rng)
        
    def forward(self, x, hard=False, ste=False):
        hidden = self.first(x, hard, ste)
        votes = self.second(hidden, hard, ste)
        per_class = votes.size(1) // 10
        return votes.reshape(len(votes), 10, per_class).sum(2) / per_class ** .5
    
    
def train_model(train, cfg):
    x, y = train
    seed = cfg.seed
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    model = GateNet(cfg, np.random.default_rng(seed)).to(device)
    optimizer = torch.optim.Adam(model.parameters(), lr=cfg.lr)
    shuffle = np.random.default_rng(seed)
    for epoch in range(cfg.epochs):
        model.train()
        order = shuffle.permutation(len(y))
        use_ste = epoch >= cfg.epochs - cfg.ste_epochs
        total = 0
        for s in range(0, len(y), cfg.batch_size):
            idx = order[s:s + cfg.batch_size]
            inputs, target = x[idx].to(device), y[idx].to(device)
            optimizer.zero_grad()
            logits = model(inputs, ste=use_ste)
            loss = F.cross_entropy(logits, target)
            loss.backward()
            optimizer.step()
            total += loss.item() * (len(idx))
        print(f"seed={seed} epoch={epoch + 1}/{cfg.epochs} ste={use_ste} loss={total / len(y):.4f}", flush=True)
    return model


@torch.no_grad()
def predict(model, images, batch_size, hard):
    model.eval()
    device = next(model.parameters()).device
    results = []
    for batch in images.split(batch_size):
        logits = model(batch.to(device), hard=hard)
        results.append(logits.argmax(1).cpu())
    return torch.cat(results)


def main(cfg=None):
    cfg = cfg or Config()
    torch.set_num_threads(cfg.threads)
    train = load_split("train", cfg.limit, cfg.binary)
    print(cfg, flush=True)
    model = train_model(train, cfg)
    
    for binary in (False, True):
        images, labels = load_split("test", cfg.test_limit, binary)
        for hard in (False, True):
            predictions = predict(model, images, cfg.batch_size, hard)
            correct = (predictions == labels).sum().item()
            mode = "discrete" if hard else "soft"
            print(f"binary={binary} {mode} test accuracy: {correct}/{len(labels)} = {correct / len(labels):.2%}")

    return


if __name__ == "__main__":
    main()