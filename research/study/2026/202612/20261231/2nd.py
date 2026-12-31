from dataclasses import dataclass
from itertools import product
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.nn import functional as F


DATA_DIR = Path("/content/drive/MyDrive/Colab Notebooks/research/data/mnist")
TRUTH = torch.tensor(list(product((0., 1.), repeat=4)))


@dataclass
class Config:
    width: int = 1_000
    limit: int = 60_000
    valid_limit: int = 5_000
    split_seed: int = 42
    test_limit: int = 10_000
    epochs: int = 10
    ste_epochs: int = 3
    batch_size: int = 128
    seed: int = 42
    lr: float = .03
    threads: int = 4
    candidates: int = 8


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


def split_train(train, cfg):
    x, y = train
    order = np.random.default_rng(cfg.split_seed).permutation(len(y))
    valid_idx = order[:cfg.valid_limit]
    train_idx = order[cfg.valid_limit:]
    return (x[train_idx], y[train_idx], x[valid_idx], y[valid_idx])

    
def train_model(train, cfg):
    x, y, x_val, y_val = split_train(train, cfg)
    seed = cfg.seed
    torch.manual_seed(seed)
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
            total += loss.item() * len(idx)
        soft, hard = evaluate(model, x_val, y_val, cfg)
        print(f"seed={seed} epoch={epoch + 1}/{cfg.epochs} ste={use_ste} "
              f"loss={total / len(y):.4f} valid soft={soft:.2%} hard={hard:.2%} "
              f"gap={(soft - hard) * 100:.2f}%p", flush=True)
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


def evaluate(model, x_val, y_val, cfg):
    scores = []
    for hard in (False, True):
        predictions = predict(model, x_val, cfg.batch_size, hard)
        correct = (predictions == y_val).sum().item()
        scores.append(correct / len(y_val))
    return scores


def main(cfg=None):
    cfg = cfg or Config()
    torch.set_num_threads(cfg.threads)
    print(cfg, flush=True)
    print(f"train={cfg.limit - cfg.valid_limit} valid={cfg.valid_limit}", flush=True)
    for binary in (False, True):
        train = load_split("train", cfg.limit, binary)
        images, labels = load_split("test", cfg.test_limit, binary)
        model = train_model(train, cfg)
        soft, hard = evaluate(model, images, labels, cfg)
        print(f"test n={len(labels)} binary={binary} soft={soft:.2%} hard={hard:.2%}")
    return

if __name__ == "__main__":
    main()
    
# Config(width=1000, limit=60000, valid_limit=5000, split_seed=42, test_limit=10000, epochs=10, ste_epochs=3, batch_size=128, seed=42, lr=0.03, threads=4, candidates=8)
# train=55000 valid=5000
# seed=42 epoch=1/10 ste=False loss=0.8296 valid soft=87.36% hard=87.32% gap=0.04%p
# seed=42 epoch=2/10 ste=False loss=0.4621 valid soft=88.62% hard=88.60% gap=0.02%p
# seed=42 epoch=3/10 ste=False loss=0.4371 valid soft=88.92% hard=89.00% gap=-0.08%p
# seed=42 epoch=4/10 ste=False loss=0.4264 valid soft=89.10% hard=88.94% gap=0.16%p
# seed=42 epoch=5/10 ste=False loss=0.4195 valid soft=89.24% hard=89.18% gap=0.06%p
# seed=42 epoch=6/10 ste=False loss=0.4154 valid soft=89.22% hard=89.26% gap=-0.04%p
# seed=42 epoch=7/10 ste=False loss=0.4129 valid soft=89.42% hard=89.34% gap=0.08%p
# seed=42 epoch=8/10 ste=True loss=0.4111 valid soft=89.50% hard=89.44% gap=0.06%p
# seed=42 epoch=9/10 ste=True loss=0.4095 valid soft=89.78% hard=89.62% gap=0.16%p
# seed=42 epoch=10/10 ste=True loss=0.4078 valid soft=89.76% hard=89.56% gap=0.20%p
# test n=10000 binary=False soft=91.08% hard=90.88%
# seed=42 epoch=1/10 ste=False loss=0.7865 valid soft=87.72% hard=87.76% gap=-0.04%p
# seed=42 epoch=2/10 ste=False loss=0.4172 valid soft=89.10% hard=88.82% gap=0.28%p
# seed=42 epoch=3/10 ste=False loss=0.3911 valid soft=89.70% hard=89.64% gap=0.06%p
# seed=42 epoch=4/10 ste=False loss=0.3804 valid soft=89.76% hard=89.64% gap=0.12%p
# seed=42 epoch=5/10 ste=False loss=0.3746 valid soft=89.80% hard=89.82% gap=-0.02%p
# seed=42 epoch=6/10 ste=False loss=0.3704 valid soft=89.92% hard=90.12% gap=-0.20%p
# seed=42 epoch=7/10 ste=False loss=0.3670 valid soft=89.94% hard=90.14% gap=-0.20%p
# seed=42 epoch=8/10 ste=True loss=0.3655 valid soft=90.16% hard=90.16% gap=0.00%p
# seed=42 epoch=9/10 ste=True loss=0.3640 valid soft=90.30% hard=90.30% gap=0.00%p
# seed=42 epoch=10/10 ste=True loss=0.3626 valid soft=90.26% hard=89.98% gap=0.28%p
# test n=10000 binary=True soft=91.76% hard=91.51%