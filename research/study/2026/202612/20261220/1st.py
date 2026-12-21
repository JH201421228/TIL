import math
import random
from dataclasses import dataclass
from pathlib import Path


DATA_DIR = Path(__file__).resolve().parents[4] / "data"


@dataclass
class Config:
    width: int = 1_000
    epochs: int = 5
    limit: int = 1_000
    seed: int = 42
    lr: float = .3
    
    
GATES = [[] for k in range(16)]