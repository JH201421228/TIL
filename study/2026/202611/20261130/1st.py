import math


def softmax(values):
    m = max(values)
    values = [math.exp(v-m) for v in values]
    total = sum(values)
    return [v/total for v in values]


def main():
    answer = [0.0, 1.0, 1.0, 0.0]
    theta = [0.0] * 16
    gate_values = [[(k >> (3-r)) & 1 for r in range(4)] for k in range(16)]
    lr = 1.0
    
    for step in range(10_000):
        p = softmax(theta)
        gradients = [0.0] * 16
        
        for r, y in enumerate(answer):
            q = sum(p[i] * gate_values[i][r] for i in range(16))
            
            for i in range(16):
                gradients[i] += 0.25 * (q - y) * (gate_values[i][r] - q) * p[i]
                
        theta = [t - lr * g for t, g in zip(theta, gradients)]
        
    print(max(range(16), key=lambda x: softmax(theta)[x]))
    print(softmax(theta))
    
    return


if __name__ == "__main__":
    main()