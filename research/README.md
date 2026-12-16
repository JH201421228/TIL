# 단층 논리게이트 MNIST 실험

프로젝트 폴더에서 다음 명령으로 가상환경을 활성화한 CMD를 열고 실험을 실행한다.

```bat
cmd /K .venv\Scripts\activate.bat
python gates16\numpy_flat.py
python qtable\torch_lilogic.py
```

| 입력 | NumPy 실행 파일 | PyTorch 실행 파일 |
|---|---|---|
| 0~1 회색조 784개 | numpy_flat.py | torch_flat.py |
| 임계값 0.25로 이진화한 픽셀 784개 | numpy_lilogic.py | torch_lilogic.py |

두 폴더에 같은 이름의 파일이 있다. `gates16`은 노드마다 두 입력에 가능한 16가지 불 함수에 대한 softmax 가중치를 학습한다. `qtable`은 입력 조합 00, 01, 10, 11에 대응하는 네 출력값을 독립적인 sigmoid로 학습한다. 연속 입력에서는 네 진리표 값을 쌍선형 보간한다.

### 따라 쓰는 순서

한 폴더에서 `vanilla_flat.py → numpy_flat.py → torch_flat.py` 순서로 같은 모델을 따라 쓴다. 이진 입력은 세 파일의 `flat`을 `lilogic`으로 바꿔 실행한다. 예를 들어 `python gates16\vanilla_lilogic.py`로 첫 단층 이진 입력 실험을 시작한다.

바닐라 파일에서 `encode`는 한 장을 입력으로 바꾸고, `input_terms`는 두 픽셀이 진리표 네 칸에 주는 가중치를 계산한다. `make_table`은 학습 파라미터를 진리표로 바꾼다. `forward`는 게이트들의 표를 클래스별로 모아 점수를 구하고, `train_one`은 정답과 비교해 파라미터를 한 번 갱신한다.

바닐라 실습은 각 파일의 `Config`에서 설정한다. 기본값은 너비 100, 학습 1,024장, 2 epoch, 한 장씩 SGD 갱신이며 테스트는 10,000장 전체를 사용한다. 아래 NumPy·PyTorch 실험은 미니배치 Adam을 사용하므로 기본 정확도에는 구현 도구 외에 학습 조건의 차이도 반영된다.

기본 단층 너비는 1,000이다. 노드마다 서로 다른 두 픽셀에 무작위로 고정 연결하고 클래스마다 100개 출력을 합산한다. 학습 점수는 클래스별 게이트 수의 제곱근으로 나눈다. NumPy는 직접 계산한 기울기, PyTorch는 자동미분을 사용하며 둘 다 Adam으로 갱신한다.

`data/`의 `train_images.npy`, `train_labels.npy`, `test_images.npy`, `test_labels.npy`를 각각 읽는다. 예를 들어 프로젝트 폴더에서 `np.load("data/train_images.npy")[0]`을 실행하면 첫 손글씨의 28×28 밝기 배열을 볼 수 있다(NumPy를 `np`로 import). `mnist.npz`는 네 배열을 ZIP(DEFLATE)으로 묶은 원본이고, 각 `.npy`는 압축을 풀어 둔 배열이다.

각 실행 파일은 자체 `Config`, 데이터 로딩, 모델, 학습 및 평가 코드를 담는다. 짧게 실행하려면 해당 파일 상단 `Config`의 `epochs`를 1, `train_limit`을 1024로 바꾼다. 너비, 배치 크기, 학습률, 시드는 각각 `width`, `batch_size`, `learning_rate`, `seed`로 지정한다.

학습 60,000장으로 기본 5 epoch 학습한 뒤 테스트 10,000장에 대한 정확도를 출력한다. `soft`는 학습한 연속 게이트를 사용하고, `discrete`는 가장 높은 가중치의 게이트 또는 0.5에서 이진화한 진리표를 사용한다. 두 평가 모두 해당 실험의 입력 인코딩을 유지한다.

### 기본 설정의 테스트 정확도

시드 42, 너비 1,000, 배치 크기 128, 학습률 0.03에서 측정했다. NumPy와 PyTorch의 결과가 소수점 둘째 자리까지 일치해 같은 행에 표시했다.

| 게이트 학습 방식 | 입력 | soft | discrete |
|---|---|---:|---:|
| 16개 후보 | 회색조 | 74.67% | 72.16% |
| 16개 후보 | 이진 | 75.37% | 73.41% |
| 진리표 네 값 | 회색조 | 74.80% | 69.83% |
| 진리표 네 값 | 이진 | 75.49% | 72.69% |

전처리 비교에는 LILogic Net §3.3의 MNIST 이진 입력 인코딩을 적용했다. 두 입력 조건 모두 원본 이미지를 사용하며 학습 데이터 증강은 생략했다. [Fojcik et al., CVPR Workshops 2026](https://openaccess.thecvf.com/content/CVPR2026W/ECV/papers/Fojcik_LILogic_Net_Compact_Logic_Gate_Networks_with_Learnable_Connectivity_for_CVPRW_2026_paper.pdf)
