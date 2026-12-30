# 2nd.py 다음 단계 · MNIST부터 CIFAR-10까지 5주

**주 8시간 × 5주** · [내가 작성한 2nd.py](../study/2026/202612/20261230/2nd.py) → [첫 실습](levelup/01_binary.py) · [Colab 노트북](../colab_gate.ipynb)

마지막에는 중단한 학습을 이어서 실행하고, 배선·깊이·초기화를 바꿔 검증한 뒤, 이미지의 이웃 관계를 쓰는 모델까지 직접 작성한다. 한 주에 2시간씩 네 번을 잡는다. **이전 파일에서 바뀐 부분을 먼저 직접 쓰고 나서 레퍼런스와 대조한다.** 각 파일은 원본처럼 단독 실행된다.

| 주 | 두 시간씩 진행할 순서 | 완료 기준 |
|---|---|---|
| 1주 | ① 입력·이산화 ② 검증 분할 ③ 최고 모델 저장 ④ 중단·재개 | 중간에 끊어도 다음 epoch의 배치와 학습 상태가 이어진다. |
| 2주 | ① cosine ② 조기 종료 ③ 진리표 추출 ④ 정수 추론 | STE 구간까지 학습하고 이산 예측과 정수 예측이 일치한다. |
| 3주 | ① 고정 배선 ② 학습 배선 ③ 가변 깊이 ④ 초기화 | 배선의 영향과 깊이에 따른 기울기 변화를 구분한다. |
| 4주 | ① 좌표와 이웃 ② 지역 배선 ③ 공유 커널 ④ OR 풀링과 검산 | 같은 패치가 다른 위치에서도 같은 출력을 내는지 확인한다. |
| 5주 | ① CIFAR-10 읽기 ② 회색조 모델 ③ RGB 모델 ④ 채널별 이진화 비교 | 같은 사진에서 색상 정보와 이진화가 각각 어떤 변화를 주는지 설명한다. |

## 1주 · 제대로 비교하고 다시 시작하기

- [01_binary.py](levelup/01_binary.py) · `Config.binary`와 `main`만 먼저 본다. 밝기 64 이상을 1로 바꾸고, 학습 후 첫 128장에서 두 층의 0·1 이외 값 개수를 센다. 회색조와 이진 입력 각각에 `hard=False/True`를 적용한다. 이진 입력과 이산 선택을 함께 썼을 때만 항상 0·1이 된다. 원본처럼 테스트 결과도 출력하므로 이 단계는 동작 이해에 쓴다.
- [02_validation.py](levelup/02_validation.py) · `split_train`과 `evaluate`를 추가한다. 60,000장을 55,000/5,000으로 분리하고 매 epoch 연속·이산 검증 정확도와 차이를 읽는다. `split_seed`는 그대로 두고 `seed`만 바꿔 본다. 여기부터 `run_test=False`가 기본이다.
- [03_checkpoint.py](levelup/03_checkpoint.py) · 먼저 `best.pt` 저장 부분을 작성하고 다음 회차에 `last.pt` 복구를 붙인다. `epochs=4, ste_epochs=2`로 끝까지 돌린 후 새 `run_name`으로 같은 계획을 시작한다. 2번째 epoch 저장 후 중단하고 `resume=True`로 실행한다. 처음부터 epoch 상한을 2로 바꾸면 STE 시작점도 바뀐다.

## 2주 · 학습 제어와 추론 분리하기

- [04_schedule.py](levelup/04_schedule.py) · Adam 0.03, 30 epoch 중 마지막 10 epoch는 STE다. `patience=0`에서 `cosine=False/True`를 먼저 비교한다. 그다음 `patience=5`로 둔다. STE 구간의 이산 검증 점수가 5회 연속 개선되지 않으면 멈춘다. 반환하는 모델은 전체 구간에서 가장 좋았던 모델이다.
- [05_integer.py](levelup/05_integer.py) · `GateLayer.export`의 `argmax`는 후보 목록 안의 위치다. 실제 입력 번호를 찾은 뒤 `2*a+b`로 진리표 열을 고른다. 먼저 Python으로 한 게이트를 계산하고 NumPy 한 배치를 거쳐 `predict_integer`와 대조한다. 0·1을 uint8에 담아 정수로 집계한다. 비트 패킹은 생략했다.

## 3주 · 배선과 깊이 조절하기

- [06_wiring.py](levelup/06_wiring.py) · `fixed=True`는 좌우 목록의 첫 입력만 읽는다. `False`는 원본처럼 각 8개 후보에서 선택을 학습한다. 첫 층이 최종 선택한 고유 픽셀 수, 학습 파라미터 수와 이산 검증 정확도를 함께 본다.
- [07_depth.py](levelup/07_depth.py) · 여기서 처음으로 `first, second`를 `nn.ModuleList`로 바꾼다. 깊이 2에서 이전 출력을 먼저 확인한 뒤 4층으로 늘리고 첫 배치의 층별 기울기 RMS를 비교한다. 너비를 고정하면 전체 게이트 수도 변한다.
- [08_init.py](levelup/08_init.py) · `residual_init=False`는 표준편차 0.1인 원본이다. `True`는 입력 A를 통과시키는 `TRUTH[3] = [0, 0, 1, 1]`에만 로짓 5를 준다. [초기화 원리 §3.2](https://arxiv.org/pdf/2411.04732)를 참고해 같은 깊이에서 첫 층의 기울기와 검증 결과를 대조한다.

## 4주 · 이미지의 이웃 관계 살리기

- [09_local.py](levelup/09_local.py) · `local=True`면 첫 층이 5×5 창 안에서 좌우 후보 16개를 뽑는다. 모서리에서는 창 전체를 안쪽으로 옮긴다. 평탄화한 번호도 `divmod(i, 28)`로 좌표를 찾을 수 있다. `False`로 되돌려 차이를 확인한다.
- [10_shared.py](levelup/10_shared.py) · `shared=True`면 처음부터 [B,28,28]을 유지한다. `patches`가 5×5 창을 간격 2로 펼치고 같은 게이트를 12×12 위치에 쓴다. `pool`은 2×2 최댓값을 취한다. 이진 입력의 이산 모드에서는 OR와 같다. 6×6×채널을 다음 게이트 층으로 전달한다. `shared=False`면 09로 돌아간다. 공유를 켜면 첫 층 게이트 수와 출력 개수도 달라진다.

## 5주 · 32×32 컬러 사진으로 옮기기

1. **데이터 확인** · [토론토대 공식 CIFAR-10](https://www.cs.toronto.edu/~kriz/cifar.html)의 학습 50,000장 중 45,000장은 학습, 5,000장은 검증에 쓴다. 테스트 10,000장은 설정을 고른 후에만 평가한다. 11과 12는 최초 실행 시 원본이 필요하면 내려받고 `data/cifar10/`에 [N, 3, 32, 32] 이미지와 라벨을 .npy로 저장한다. 기존 MNIST 파일은 유지된다.
2. **회색조** · [11_cifar_gray.py](levelup/11_cifar_gray.py)의 `load_split`에서 R·G·B를 밝기 하나로 바꾼다. 먼저 `binary=False`로 동작을 확인한다. 입력 크기가 바뀌면서 5×5 패치 수가 12×12에서 14×14로, 풀링 결과가 6×6에서 7×7로 변한다.
3. **RGB** · [12_cifar_rgb.py](levelup/12_cifar_rgb.py)의 `rgb=False`로 11과 같은 결과를 확인한 뒤 `True`로 바꾼다. `patches`가 같은 위치의 채널을 모으므로 한 패치에서 선택 가능한 값은 25개에서 75개로 늘어난다. 여전히 한 게이트가 고르는 실제 입력은 두 개다.
4. **검산** · `rgb`와 `binary`를 각각 켜고 끈 네 조건을 같은 시드로 비교한다. 기본 임계값은 0.5다. 이진 RGB는 픽셀당 3비트, 이진 회색조는 1비트다. 이산 검증 정확도와 연속 평가와의 차이를 적는다. RGB에서 정수 추론을 할 때도 채널 순서가 일치하는지 확인한다.

10~12의 공유 커널은 패딩 없이 5×5 창을 간격 2로 움직여 마지막 행과 열이 빠진다. `shared=False`로 두면 모든 픽셀에서 후보를 뽑을 수 있다.

## 실행할 때

- `research`에서 `venv\Scripts\python.exe reference\levelup\01_binary.py`로 시작한다. 새 날짜 폴더에 복사해도 상위의 `data/`를 찾는다. 학습 조건은 파일 상단 `Config`에서 바꾼다.
- 처음에는 `width=40, limit=194, epochs=2, ste_epochs=1, batch_size=128, test_limit=65`로 확인한다. 02부터 `valid_limit=65`도 지정한다. 학습 129장, 검증 65장이다. 이 작은 결과로 성능을 판단하지 않는다.
- 03부터 결과는 기본적으로 실행 위치 아래 `runs/파일명/run_name/`에 저장된다. 새 비교는 `run_name`을 바꾸고 재개는 같은 이름과 계획을 유지한다. 분할은 같은 원본과 `split_seed`로 복원한다. 최종 평가만 할 때는 완료된 설정에 `resume=True, run_test=True`를 준다.
- 한 번에 한 조건만 바꾼다. 매 단계 전체 학습은 선택이다. 먼저 작은 실행으로 확인하고 비교하고 싶은 두 조건에 GPU 시간을 쓴다.

## 부록 A · 일반 딥러닝과 CNN 3주

| 기간 | 실습 | 완료 기준 |
|---|---|---|
| 선택 1주 | [07 실수 분류기](07_readout.md) → [08 투영](08_projection.md). 하나씩 추가한다. 별도로 작은 MLP를 만들어 교차 엔트로피, 초기화, 미니배치 학습을 검산한다. | 같은 입력에서 어떤 연산부터 실수가 필요해지는지 표시한다. |
| 선택 2주 | [09 CNN](09_cnn.md)에서 합성곱·풀링을 따라 쓴다. 별도로 `Conv → ReLU → Pool` 두 블록과 선형 분류기만 둔 CNN을 만든 뒤 [10 잔차 연결](10_residual.md)을 실험한다. | 28→14→7 텐서 크기와 채널 수를 손으로 계산하고, 같은 데이터에서 혼합 모델과 일반 CNN을 비교한다. |
| 선택 3주 | [11 증강과 스케줄](11_augment.md)에서 증강, AdamW, cosine을 하나씩 비교한다. GPU 프로파일링 후 AMP를 시험한다. 여유가 있으면 [12 앙상블](12_ensemble.md)을 추가한다. | 단일 모델과 앙상블의 검증 정확도, 추론 시간, 메모리, 오분류 사례를 비교한다. 순수 논리 게이트 결과와 별도 표를 쓴다. |

## 부록 B · Colab GPU

1. VS Code에서 [colab_gate.ipynb](../colab_gate.ipynb) 탭을 연다. **노트북 본문 위 도구 모음의 맨 오른쪽**에 있는 **커널 선택(Select Kernel)** 또는 현재 커널 이름을 클릭한다. 보이지 않으면 노트북을 클릭하고 **Ctrl+Shift+P**를 눌러 **Notebook: Select Notebook Kernel** 또는 **커널 선택**을 검색한다. **다른 커널 선택(Select Another Kernel)**이 보이면 들어간 뒤 **Colab → New Colab Server**에서 GPU를 선택한다. 요청이 뜨면 Google 인증을 마친다. [Google 공식 가이드](https://github.com/googlecolab/colab-vscode/wiki/User-Guide)
2. 탐색기에서 `data/mnist.npz`와 실행할 파일 하나를 각각 **Upload to Colab**으로 올린다. 첫 기본 파일은 `reference/levelup/01_binary.py`다. 서버 `/content` 바로 아래에 두 파일이 있어야 한다. [공식 사용법](https://github.com/googlecolab/colab-vscode/wiki/User-Guide#uploading-files-to-colab-servers)
3. 노트북의 `REL`을 올린 파일의 프로젝트 내 상대 경로로 맞추고 전체 실행한다. GPU 이름·계산 결과, 파일 해시와 설정을 확인한다. `RUN_TRAINING=True`로 바꾸고 다시 실행하면 학습한다. 파일을 고치면 다시 전송한다. 5주차는 MNIST 원본 없이 .py만 전송한다. 예를 들어 `REL = Path("reference/levelup/12_cifar_rgb.py")`로 쓰면 CIFAR-10을 자동으로 준비한다.
4. [런타임은 종료될 수 있다](https://research.google.com/colaboratory/faq.html). 03부터 장기 학습 전 `Colab: Mount Google Drive to Server...`로 Drive를 연결하고 `save_dir`을 실제 마운트된 경로(예: `/content/drive/MyDrive/gate-runs`)로 지정한다. 로그인이나 Drive 연결이 자동으로 이루어지지는 않는다.

## 실험 한 건의 기록 양식

```text
날짜 / 코드 버전 / 연구 질문 / 바꾼 변수 하나
동작 확인·축소 비교·본실험 중 구분 / 대조군 / 사전 성공 기준
데이터와 학습·검증·테스트 수 / 분할 시드 / 모델 시드 / 입력 비트·임계값 / 증강
층별 너비 / 후보 규칙·K / 초기화 / 학습 로짓 수 / 이산 게이트 수
Adam 설정 / 배치 / LR 일정 / 계획·실제 epoch / 총 step / STE 시작 / 종료 사유
GPU / PyTorch·CUDA / 초당 이미지 / 최대 메모리 / 체크포인트 경로
선택 epoch / 검증 soft·hard / 최종 테스트 soft·hard 또는 미평가 / 시드별 결과
예상과 달랐던 점 / 가능한 원인 / 다음에 바꿀 변수 하나
```
