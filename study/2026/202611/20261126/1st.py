import math


def softmax(values):
    m = max(values)
    
    values = [math.exp(v - m) for v in values]
    total = sum(values)
    
    values = [v / total for v in values]
    
    return values


def main():
    answer = [0.0, 1.0, 1.0, 0.0]
    gate_values = [[(k >> (3-r) & 1) for r in range(4)] for k in range(16)]
    
    theta = [0.0] * 16
    
    lr = 2.0
    
    for step in range(10_000):
        p = softmax(theta)
        gradients = [0.0] * 16
        loss = 0.0 # 지금은 안씀
        
        for r, ans in enumerate(answer):
            h = sum(p[k] * gate_values[k][r] for k in range(16))
            
            for k in range(16):
                gradients[k] += 0.25 * (ans - h) * p[k] * (h - gate_values[k][r])
                
        theta = [t - lr * g for t, g in zip(theta, gradients)]

        if not step % 100: print(f"This is p when step: {step} {max(softmax(theta))}")
    
    # print(softmax(theta))
    
    return



if __name__ == "__main__":
    main()