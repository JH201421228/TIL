# 03 · 자동미분으로 검산하기

[← 미니배치와 누적 기울기](02_numpy.md) · [전체 과정](README.md) · [전체 코드](03_autograd.py) · [진리표 네 칸을 직접 학습하기 →](04_qtable.md)

**오늘의 질문**　손으로 계산하던 어느 부분을 PyTorch에 맡겼을까?

## 02와 나란히 읽기

`GateLayer.__init__`은 NumPy의 난수 생성기를 그대로 써 두 구현에서 연결과 가중치가 같은 순서로 생성된다. `a`, `b`, `truth`는 `register_buffer`로 등록한다. 모델과 함께 장치로 이동하지만 Adam이 갱신하지 않는다. `weights`는 `nn.Parameter`이므로 `model.parameters()`에 포함된다.

`GateNet.forward`에서 첫 층의 출력은 [B,1000]이고 곧바로 두 번째 층의 입력이 된다. 두 층의 파라미터는 독립적이다. 기본 설정에서는 $2\times1000\times16=32,000$개를 학습한다. 00에서 바뀐 핵심은 투표 전에 은닉 게이트를 한 번 더 통과한다는 점이다.

## 배치 한 번의 생명주기

1. `zero_grad()`가 이전 배치의 기울기를 비운다.
2. `model(inputs)`가 연속 표로 클래스 점수 [B,10]을 만든다.
3. `F.cross_entropy`에는 정규화 전 점수와 정수형 정답 [B]를 준다. 내부에서 로그 확률을 계산하므로 먼저 softmax를 넣으면 목적함수가 달라진다.
4. `loss.backward()`가 점수 합산, 두 번째 표, 인덱싱, 첫 번째 표의 순서로 미분한다. 중복 인덱스의 합산도 여기에 포함된다.
5. `step()`이 두 층의 파라미터를 갱신한다.

## 직접 검산하기

`loss.backward()` 바로 다음에 아래 두 줄을 잠깐 넣는다. 첫 번째 축은 게이트이고 두 번째 축은 후보 함수다.

```python
print(model.first.weights.grad.shape, model.second.weights.grad.shape)
print(model.first.weights.grad.sum(1).abs().max().item())
```

두 모양은 [1000,16]이고 두 번째 출력은 0에 가까워야 한다. 한 행의 모든 로짓에 같은 값을 더해도 softmax가 변하지 않기 때문이다. 02의 `self.dw.sum(1)`도 같은 성질을 가진다.

## 평가에서 헷갈리는 두 스위치

`model.eval()`은 모듈을 평가 상태로 놓는다. `@torch.no_grad()`는 미분 기록을 끈다. 연속 표를 쓸지 하나를 고를지는 별도 인자 `hard`가 정한다. 현재 모델에서 `eval()`만 호출해도 게이트가 저절로 이산화되지는 않는다. 09부터는 BatchNorm 때문에 평가 상태 전환도 중요해진다.

## 직접 실행

가상환경에서 이 폴더로 이동해 `python 03_autograd.py`를 실행한다. 기본값은 너비 1,000, 학습 60,000장, 10 epoch, 배치 128, Adam, 학습률 0.03이다. 시드는 42다. 회색조 입력으로 테스트 10,000장을 연속과 이산 두 방식으로 평가한다.

처음에는 파일 위쪽 `Config`에서 `limit=1024`, `test_limit=256`, `epochs=1`로 줄인다. `binary=True`로 바꾸면 원본 밝기 64부터 1이 된다. 축소 실행은 흐름을 확인하는 용도다.
