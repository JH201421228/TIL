import math


def softmax(values):
    m = max(values)
    values = [math.exp(v-m) for v in values]
    total = sum(values)
    return [v/total for v in values]


def main():
    theta = [0.0] * 16
    gate_values = [[(k >> (3-r)) & 1 for r in range(4)] for k in range(16)]
    lr = 1.0
    answer = [0.0, 1.0, 1.0, 0.0]
    
    for step in range(1_000):
        p = softmax(theta)
        gradients = [0.0] * 16
        
        for r, y in enumerate(answer):
            q = sum(p[k] * gate_values[k][r] for k in range(16))
            
            for k in range(16):
                gradients[k] += 0.25 * (q - y) * (gate_values[k][r] - q) * p[k]
                
        theta = [t - lr * g for t, g in zip(theta, gradients)]
        
    print(softmax(theta))

    return


if __name__ == "__main__":
    main()