import math

targets = [0.0, 1.0, 1.0, 0.0]

gate_values = [[(k >> (3 - r)) & 1 for r in range(4)] for k in range(16)]

theta = [0.0] * 16
learning_rate = 2.0

def soft_max(values):
    m = max(values)
    exp_values = [math.exp(v-m) for v in values]
    total = sum(exp_values)
    
    return [v / total for v in exp_values]


for step in range(1_000):
    p = soft_max(theta)
    gradient = [0.0] * 16
    loss = 0.0
    for r, target in enumerate(targets):
        h = sum(p[k] * gate_values[k][r] for k in range(16))