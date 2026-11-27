import math


def softmax(values):
    m = max(values)
    values = [math.exp(v - m) for v in values]
    total = sum(values)
    return [v / total for v in values]


def main():
    theta = [0.0] * 16
    gate_values = [[(k >> (3-r) & 1) for r in range(4)] for k in range(16)]
    lr = 2.0
    answer = [0.0, 1.0, 1.0, 0.0]
    
    for step in range(10_000):
        gradients = [0.0] * 16
        p = softmax(theta)
        
        for r, ans in enumerate(answer):
            h = sum(p[k] * gate_values[k][r] for k in range(16))
            
            for k in range(16):
                gradients[k] += 0.25 * p[k] * (h - ans) * (gate_values[k][r] - h)
                
        theta = [t - lr * g for t, g in zip(theta, gradients)]
        
        if not step % 100:
            print(f"step {step}: p: {max(softmax(theta))}")
    
    return


if __name__ == "__main__":
    main()