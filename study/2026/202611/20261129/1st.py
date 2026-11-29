import math


def softmax(values):
    m = max(values)
    values = [math.exp(v-m) for v in values]
    total = sum(values)
    return [v/total for v in values]


def main():
    theta = [0.0] * 16
    gate_values = [[(k >> (3-r)) & 1 for r in range(4)] for k in range(16)]
    answer = [0.0, 1.0, 1.0, 0.0]
    lr = 1.0
    
    for step in range(10_000):
        gradients = [0.0] * 16
        p = softmax(theta)
        
        for r, y in enumerate(answer):
            q = sum(p[i] * gate_values[i][r] for i in range(16))
            
            for i in range(16):
                gradients[i] += 0.25 * (y - q) * (q - gate_values[i][r]) * p[i]
                
        theta = [t - lr * g for t, g in zip(theta, gradients)]
        
    print(max(range(16), key= lambda x: softmax(theta)[x]))
    print(softmax(theta))
    
    return


if __name__ == "__main__":
    main()