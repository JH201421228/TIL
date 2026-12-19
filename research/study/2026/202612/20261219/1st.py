import math
import random
from dataclasses import dataclass
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parents[4] / "data"


@dataclass
class Config:
    seed: int = 42
    
    
GATES = []


def read_pixels(filename):
    return


def load_split(split):
    return


def encode(image):
    return


def softmax(values):
    return


def input_terms(pixels, a, b):
    return


def make_table(theta, hard=False):
    return


def forward(terms, tables):
    return


def train_one(terms, label, parameter, rate):
    return


def main():
    return


if __name__ == "__main__":
    main()