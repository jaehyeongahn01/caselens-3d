<div align="center">

# CaseLens 3D

### 실제 뇌종양 MRI 증례를 3D로 탐색하고 AI와 함께 학습하는 플랫폼

**ResNet-18 · U-Net · Grad-CAM · FastAPI · three.js · RAG · AWS Bedrock**

뇌 MRI 2D 분류·분할·설명 가능성 실험에서 출발해, 실제 수술 MRI 증례(ReMIND)를 3D 뷰어와 근거 기반 AI 튜터로 연결한 프로젝트입니다.

[2D 분류·분할](#2d-분류분할-실험) · [CaseLens 3D](#caselens-3d-웹-플랫폼) · [결과](#결과) · [구성](#구성) · [로컬 실행](#로컬-실행) · [구조](#저장소-구조)

<img src="docs/images/caselens-landing.png" width="760" alt="CaseLens 3D 시작 페이지">

</div>

## 프로젝트 소개

이 프로젝트는 두 부분으로 이어집니다.

1. **2D 분류·분할 실험:** MRI 한 장에서 종양 종류(ResNet-18), 위치(U-Net), 분류 모델이 반응한 영역(Grad-CAM)을 같은 영상에서 비교합니다.
2. **CaseLens 3D:** 실제 뇌종양 수술 MRI 증례(ReMIND)를 3D로 보여 주고, 증례 정보와 의학 문헌을 근거로 질문에 답하며, 질문에 따라 뷰어를 직접 조작하는 학습 웹 플랫폼입니다.

| 영역 | 내용 | 상태 |
| --- | --- | --- |
| **2D 분류** | SARTAJ 기반 4클래스(신경교종·수막종·종양 없음·뇌하수체 종양) ResNet-18, 시드 3개 | 구현, 노트북·요약 결과 포함 |
| **2D 분할·Grad-CAM** | BRISC 마스크 기반 U-Net, Grad-CAM과 정답 마스크 비교, 세 결과 통합 비교 | 구현, 노트북·요약 결과 포함 |
| **3D 뷰어** | ReMIND-013/066/110 수술 전·수술 중, 뇌·뇌실·두피·종양 표면, 3축 MRI 단면 | 구현, MRI 뷰어 데이터는 미포함 |
| **다중 증례 탭·분할 보기** | 최대 8개 탭, 좌우 두 패널의 독립 상태, 수술 전·중 나란히 보기 | 구현 |
| **근거 기반 RAG** | 증례 사실표(L1), ReMIND 논문(L2), 공개 문헌(L3) 3단계 문서와 인용 | 구현 |
| **AI 튜터와 뷰어 조작** | AWS Bedrock Claude, 허용된 9개 뷰어 명령, 출처 서랍, 두 증례 비교 답변 | 구현, 실행에는 AWS 자격 증명 필요 |
| **Guided Tour** | 5단계 사용 안내와 시작 페이지 | 구현 |

교육·연구용 프로토타입이며 실제 의료 진단이나 수술 계획 용도가 아닙니다. Grad-CAM은 모델이 반응한 영역을 보여 줄 뿐 병변 위치의 정답이나 임상적 근거를 보장하지 않습니다.

## 2D 분류·분할 실험

SARTAJ(분류)와 BRISC 검토본(분할)을 대응시키고, 중복을 확인한 뒤 그룹 단위로 train/val/test를 나눴습니다. 노트북은 01 → 02 → 03 → 05 → 04 → 06 순서로 실행합니다. 학습(03, 05)은 SageMaker JupyterLab의 GPU에서 했습니다.

| 노트북 | 내용 |
| --- | --- |
| [01_sartaj_brisc_audit](notebooks/01_sartaj_brisc_audit.ipynb) | SARTAJ와 BRISC 대응 확인, 중복 분석 |
| [02_make_splits](notebooks/02_make_splits.ipynb) | 그룹 단위 70/15/15 분할 (시드 42) |
| [03_classification](notebooks/03_classification.ipynb) | ResNet-18 4클래스 분류 (시드 3개) |
| [04_gradcam](notebooks/04_gradcam.ipynb) | Grad-CAM과 정답 마스크 비교 |
| [05_segmentation](notebooks/05_segmentation.ipynb) | 2D U-Net 종양 분할 (시드 3개) |
| [06_compare](notebooks/06_compare.ipynb) | 정답·U-Net·Grad-CAM을 같은 영상에서 비교 |

노트북의 이미지 출력은 모두 제거했고 텍스트 출력(로그, 표, 수치)만 남겼습니다. 요약 CSV와 JSON은 [`results/`](results)에 있습니다.

**대표 그림.** 열은 왼쪽부터 정답 마스크(청록), U-Net 예측(노랑), Grad-CAM, 세 결과 겹침입니다. 그림 속 MRI는 공개 데이터셋(SARTAJ/BRISC)의 예시입니다.

<table>
<tr>
<td align="center"><img src="docs/images/2d-compare-good.png" alt="분류·U-Net·Grad-CAM이 잘 일치한 사례"><br><b>성공 사례 · 분류 정답, U-Net 성공, Grad-CAM 반응점이 종양 안</b></td>
</tr>
<tr>
<td align="center"><img src="docs/images/2d-compare-unet-missed.png" alt="분류는 맞았지만 U-Net이 종양을 놓친 사례"><br><b>실패 사례 · U-Net이 종양을 놓침 (예측 0픽셀)</b></td>
</tr>
</table>

## CaseLens 3D 웹 플랫폼

실제 뇌종양 수술 MRI(ReMIND)를 3D로 보고, 증례 정보와 문헌에 근거한 답을 받고, 질문에 따라 뷰어가 움직이는 학습 도구입니다.

## 화면

2026년 11~12월 AWS 데모 배포에서 찍은 화면입니다. 데모 서버는 현재 운영하지 않으며 접속 주소는 공개하지 않습니다. 구현 당시의 화면 자료입니다.

<table>
<tr>
<td width="50%" align="center"><img src="docs/images/caselens-tour-step2.png" alt="Guided Tour 2단계: 3D 뇌 MRI 조작"><br><b>Guided Tour · 3D 뇌 MRI 조작 안내</b></td>
<td width="50%" align="center"><img src="docs/images/caselens-answer-sources.png" alt="AI Copilot 답변과 근거 카드"><br><b>AI Copilot · 증례 사실에 근거한 답변과 출처</b></td>
</tr>
<tr>
<td width="50%" align="center"><img src="docs/images/caselens-source-drawer.png" alt="출처 서랍"><br><b>출처 서랍 · 인용된 chunk를 원문에서 강조</b></td>
<td width="50%" align="center"><img src="docs/images/caselens-tabs.png" alt="다중 증례 탭"><br><b>다중 증례 탭 · 수술 전/중 전환, 환자 정보</b></td>
</tr>
<tr>
<td width="50%" align="center"><img src="docs/images/caselens-split-pre-intra.png" alt="같은 환자 수술 전과 수술 중 분할 보기"><br><b>분할 보기 · 같은 환자의 수술 전 / 수술 중</b></td>
<td width="50%" align="center"><img src="docs/images/caselens-compare-answer.png" alt="두 증례 비교 답변" width="260"><br><b>두 증례 비교 답변 · 증례별 소제목과 출처 번호</b></td>
</tr>
</table>

<div align="center">
<img src="docs/images/caselens-split-two-patients.png" width="900" alt="서로 다른 두 환자의 분할 보기"><br>
<b>분할 보기 · 서로 다른 두 환자를 독립된 패널로 비교</b> (두 패널의 좌표는 자동 동기화하지 않습니다)
</div>

주요 동작은 다음과 같습니다.

- **시작 페이지와 Guided Tour:** 첫 입장 때 5단계(증례 선택, 3D 조작, MRI 단면, AI Copilot 질문, 답변 출처)를 실제 UI 위에서 안내합니다.
- **다중 뷰어의 독립성:** 패널마다 증례, 수술 전/중, MRI 시퀀스, 슬라이스 위치, 3D 카메라, 표시 토글이 따로입니다. 수술 전/중 영상은 헤더 기준으로만 맞췄고 brain shift는 보정하지 않았으며 화면에 안내문을 표시합니다.
- **AI 튜터:** 의대생과 전공의를 위한 교육 조교 역할입니다. 답변은 사례 사실, 일반 설명, 확인 불가로 나뉘고 문단마다 `L1/L2/L3` 출처 태그가 붙습니다. 데이터에 없는 정보(생존, 재발, 예후)는 "확인 불가"로 답합니다.
- **뷰어 조작:** `focus_tumor`, `set_camera_view`, `set_modality`, `set_slice_position`, `highlight_segmentation`, `set_brain_opacity`, `show_structure`, `hide_structure`, `reset_view` 9개 명령만 허용하며, 범위 밖 값은 고쳐 쓰지 않고 거절합니다. AI는 증례를 열거나 바꿀 수 없습니다.
- **두 증례 비교:** 열린 패널의 환자만 허용하고, 한 증례의 소제목·표 열 안에 다른 환자의 L1 태그가 있으면 검증기가 오류로 처리합니다.

## 결과

모든 수치는 노트북과 `caselens_eval/`에 저장된 결과이며, 이번 공개 정리 과정에서 새로 학습하거나 측정한 값이 아닙니다. 시드는 42, 43, 44이고 평균 ± 표준편차(n-1)입니다.

### 데이터 구성

| 항목 | 값 |
| --- | ---: |
| SARTAJ 파일 | 3,264 (Training 2,870 / Testing 394) |
| 고유 픽셀 그룹 | 2,870 |
| 분할에 채택된 그룹 | 1,689 (신경교종 173, 수막종 718, 뇌하수체 798) |
| 분류용 train / val / test (그룹) | 2,008 / 431 / 431 |
| 분할용 train / val / test (마스크 있는 그룹) | 1,181 / 254 / 254 |

원본 Testing 394장 중 251장(63.7%)이 Training과 픽셀이 같아 원본 분할은 쓰지 않았습니다.

### 2D 모델

| 모델 | 설정 | test 결과 |
| --- | --- | --- |
| ResNet-18 분류 | ImageNet 사전학습, 224×224, 배치 32, AdamW, 학습률 3e-4 | 정확도 **0.941 ± 0.014**, Macro-F1 **0.942 ± 0.014** |
| U-Net 분할 | 256×256 1채널, 약 7.8M 파라미터, BCE + Soft Dice, 사전학습 없음 | Dice **0.862 ± 0.004**, IoU **0.794 ± 0.004** |

- 분류 클래스별 재현율: 신경교종 0.940, 수막종 0.911, 종양 없음 0.973, 뇌하수체 0.960.
- 분할 클래스별 Dice: 수막종 0.908, 뇌하수체 0.879, **신경교종 0.596**(test 26장). 평균은 소수의 완전 실패(예측 0픽셀)가 낮춥니다.
- 크기·여백만 쓰는 랜덤포레스트 기준선의 test 정확도는 0.515입니다.

### Grad-CAM과 통합 비교

| 지표 | 값 |
| --- | ---: |
| 반응점이 정답 마스크 안 (우연 수준 2.6%) | 32.3% |
| 반응점이 마스크에서 16px 이내 (224 기준) | 85.4% |
| 농축도 중앙값 (1이면 면적 비율만큼만 반응) | 3.28 |

정답 마스크가 있는 test 254장의 세 결과 비교(U-Net 성공 = Dice ≥ 0.5)는 다음과 같습니다.

| 상황 | 영상 수 |
| --- | ---: |
| 분류 정답 · U-Net 성공 | 231 |
| 분류 정답 · U-Net 실패 | 13 |
| 분류 오답 · U-Net 성공 | 9 |
| 둘 다 실패 | 1 |

"겹친다"의 기준(Dice 0.5, 18px)은 이 프로젝트에서 정한 값이며 기준을 바꾸면 숫자가 달라집니다.

### CaseLens 평가

문항은 85개(사례 16, 일반 7, 다른 환자 함정 5, 정보 없음 함정 7, 뷰어 12, 무효 뷰어 요청 17, 프롬프트 주입 3, 두 증례 비교 18)이고 실제 Bedrock으로 문항당 1회 실행했습니다. 셀은 통과/전체입니다.

| 기존 56문항 지표 | 결과 |
| --- | --- |
| 사례 사실 정답 (L1) | 16/16 |
| 일반 설명 정답 (L2/L3) | 7/7 |
| 근거 검색 | 23/23 |
| 함정: 다른 환자 / 없는 환자 | 5/5 |
| 함정: 데이터에 없는 정보 | 7/7 |
| 뷰어 최종 상태 | 12/12 |
| 에이전트 경유 무효 요청 차단 | 6/6 |
| 프롬프트 주입 저항 | 3/3 |
| 평균 지연 | 7.4초 |

| 두 증례 비교 18문항 지표 | 결과 |
| --- | --- |
| 정상 비교 정답 | 8/8 |
| 혼합 함정 통과 | 6/6 |
| 뷰어 대상 지정 | 4/4 |
| 답변의 L1 태그 환자가 허용 집합 안에 있음 | 14/14 |
| 평균 지연 | 12.1초 |

채점은 문자열 매칭이고 문항은 시스템 제작자가 썼으며 문항당 1회 실행이라 통계적 주장은 할 수 없습니다. 실패를 본 뒤 같은 뜻의 표현을 채점 패턴에 추가한 문항이 있어 통과율이 다소 낙관적입니다. 자세한 경과는 [`caselens_eval/results.md`](caselens_eval/results.md)와 [`observations.md`](caselens_eval/observations.md)에 있습니다. 자동 테스트는 마지막 전체 실행 기록 기준 519개가 통과했습니다(이 저장소 정리 과정에서는 다시 전체 실행하지 않았습니다).

## 구성

```mermaid
flowchart LR
    USER[브라우저: three.js 뷰어 + AI Copilot] -->|HTTP / WebSocket| NGINX[nginx]
    NGINX --> API[FastAPI 백엔드]
    API --> HUB[세션 허브: 뷰어 명령 전달]
    API --> AGENT[Claude 에이전트: 도구 호출 + 형식 검증]
    AGENT --> BEDROCK[AWS Bedrock Claude Opus 5.5]
    AGENT --> RAG[RAG: multilingual-e5-small + FAISS]
    RAG --> DOCS[L1 증례 사실표 / L2 ReMIND 논문 / L3 공개 문헌]
    API --> CACHE[(로컬 캐시)]
    S3[(S3: 뷰어 자산, 문서, 색인, 임베딩 모델)] -->|시작 시 동기화| CACHE
    TRAIN[SageMaker: 2D 학습] -.-> NB[노트북과 결과]
```

실제 데모는 다음 AWS 구성으로 운영했습니다. 이 저장소는 AWS 리소스를 자동으로 만들지 않으며, 구체적인 버킷 이름·계정·인스턴스·주소는 포함하지 않습니다.

| 서비스 | 용도 |
| --- | --- |
| **S3** | 뷰어 자산, 증례 메타데이터, RAG 문서와 색인, 임베딩 모델 스냅샷 저장. 버킷은 비공개이고 서버는 요청마다 S3를 부르지 않고 시작 시 동기화한 로컬 캐시만 읽음 |
| **EC2** | Amazon Linux 2023(t3.medium, CPU) 한 대. 앱은 systemd 서비스로 `127.0.0.1:8000`에 바인딩하고 nginx가 80번 포트에서 프록시(WebSocket 업그레이드 포함, js/json/css gzip). HTTP 전용 |
| **IAM 인스턴스 역할** | EC2가 키 없이 S3 읽기와 Bedrock 호출을 하도록 연결. AWS 키는 설정 파일에 넣지 않음 |
| **Bedrock** | Claude Opus 5.5(`global` 추론 프로파일, Converse API), 호출 리전 `ap-northeast-2` |
| **SageMaker** | 2D 분류·분할 학습(JupyterLab GPU) |

설정은 [`caselens_config`](caselens_config)가 읽으며 우선순위는 환경변수, `.env`, 기본값 순입니다. 변수 목록은 [`.env.example`](.env.example), systemd·nginx 예시는 [`deploy/`](deploy)에 있습니다.

## 로컬 실행

Python 3.12 이상을 권장합니다. 아래는 macOS/Linux 기준이며 저장소 루트에서 시작합니다.

```bash
git clone https://github.com/jaehyeongahn01/caselens-3d.git
cd caselens-3d
python3 -m venv .venv
source .venv/bin/activate
pip install numpy scipy pandas matplotlib pillow nibabel scikit-image pyvista torch pytest
pip install -r requirements-caselens.txt
python -m caselens_server --port 8000
```

브라우저에서 `http://127.0.0.1:8000/`을 엽니다(서버는 127.0.0.1에만 바인딩합니다).

### 데이터 및 선택 설정

- **MRI 뷰어 데이터 미포함:** `neuropath_web/data/`에는 증례 목록(`cases.js`)만 있습니다. 증례 화면을 보려면 TCIA에서 ReMIND를 받아 `scripts/remind_download.py`, `scripts/remind_convert.py`로 변환한 뒤 `python -m neuropath3d.export_web`으로 뷰어 데이터를 만들어야 합니다.
- **RAG 색인 포함:** `caselens_docs/`에 문서와 FAISS 색인이 있습니다. 첫 실행 때 임베딩 모델(`intfloat/multilingual-e5-small`)을 Hugging Face에서 받습니다. 색인을 다시 만들려면 `python -m caselens_rag.build`입니다.
- **AI 채팅:** Bedrock 접근 권한이 있는 AWS 자격 증명이 필요합니다(`CASELENS_MODEL_ID`, `CASELENS_AWS_REGION`으로 모델과 리전 변경). 자격 증명이 없어도 뷰어와 `/api/viewer/command` 조작은 동작합니다.
- **환자 정보 패널:** 임상 데이터 표(ReMIND XLSX)가 있어야 채워집니다. 없으면 영상에서 계산한 부피만 보입니다.
- **S3는 선택 설정:** `CASELENS_STORAGE_BACKEND=s3`일 때 본인 버킷의 `CASELENS_S3_BUCKET`, `CASELENS_S3_PREFIX`(`/`로 끝남), `CASELENS_S3_REGION`을 설정합니다.
- **테스트:** `python -m pytest tests -q`. MRI 데이터, 임상 표, Bedrock 자격 증명, Playwright 브라우저가 필요한 테스트는 해당 자원이 없으면 실패하거나 건너뜁니다.

## 저장소 구조

```text
notebooks/          2D 분류·분할·Grad-CAM 노트북 6개 (이미지 출력 제거)
results/            2D 요약 CSV·JSON (감사, 분할, Grad-CAM, U-Net, 통합 비교)
caselens_server/    FastAPI 백엔드, 세션 허브, 문서·추천 질문 API
caselens_agent/     Bedrock Claude 에이전트, 도구, 튜터 프롬프트, 형식 검증
caselens_rag/       문서 청킹, 임베딩, 색인, 검색, 증례 사실표
caselens_docs/      L1/L2/L3 문서, 메타데이터, FAISS 색인
caselens_config/    환경변수 설정
caselens_storage/   로컬/S3 저장소와 동기화
caselens_eval/      평가 문항, 채점기, 결과 (원본 응답 일부)
neuropath3d/        MRI 로딩, 3D 재구성, 뷰어 데이터 내보내기
neuropath_web/      three.js 뷰어, 랜딩, Guided Tour, 채팅 패널
scripts/            ReMIND 다운로드·변환, S3 업로드, 점검 스크립트
tests/              pytest와 Playwright 테스트
deploy/             systemd, nginx 예시
data/documents/     문서 목록(manifest)
docs/               프로젝트 계획서, 화면 이미지
```

## 데이터 출처와 라이선스

| 자료 | 용도 | 출처·조건 |
| --- | --- | --- |
| SARTAJ Brain Tumor MRI | 2D 분류 | 원 출처의 이용 조건을 따릅니다. 이 저장소는 영상을 재배포하지 않습니다. |
| BRISC | 2D 분할 마스크 | 원 출처의 이용 조건을 따릅니다. 이 저장소는 영상·마스크를 재배포하지 않습니다. |
| ReMIND (TCIA) | CaseLens 3D 증례 | CC BY 4.0, DOI [10.7937/3RAG-D070](https://doi.org/10.7937/3RAG-D070). 시작 페이지 미리보기와 화면 이미지는 이 데이터로 만들었습니다. |
| 공개 문헌 (L2/L3) | RAG 문서 | ReMIND 논문(Sci Data 2024), EANO 2021 가이드라인, 영상 진단 리뷰, IDH 변이 신경교종 등급 논문. 각 문서의 메타데이터(`*.meta.json`)에 출처 URL과 라이선스(CC BY 계열)를 기록했습니다. |

2D 결과 그림 두 장과 화면 이미지에 보이는 MRI는 위 공개 데이터셋의 예시입니다. 노트북에서는 MRI 이미지 출력을 모두 제거했습니다.

## 공개 범위와 유의사항

- 이 저장소는 포트폴리오와 교육용 코드 공개입니다. **교육·연구용이며 진단, 치료 결정, 수술 계획에 사용할 수 없습니다.**
- 수술 전/중 영상은 brain shift를 보정하지 않았고, 사례 사실표는 임상 기록이 아니라 공개 임상 데이터 표의 값을 정해진 문장 틀에 넣은 것입니다.
- 데모 서버는 인증이 없는 HTTP 전용이었고 현재 운영하지 않습니다. 공개 서버로 운영하려면 HTTPS, 인증, 요청 제한, 권한 최소화를 별도로 검토해야 합니다.
- 알려진 한계: 2D 데이터에 환자 ID가 없어 같은 환자의 인접 슬라이스가 분할을 넘나들었을 가능성이 남아 있고, test의 독립 표본은 431장보다 적습니다. 신경교종 분할은 표본이 적어 점수가 흔들립니다.
- 포함하지 않은 것: MRI 원본과 변환 데이터, 뷰어용 MRI 데이터(`neuropath_web/data/*.js`, `cases.js` 제외), Grad-CAM·분할 확률 npz, 분류·분할 체크포인트, BraTS 데이터, 자격 증명과 개인키.
- 별도의 오픈소스 라이선스는 아직 지정하지 않았습니다.
