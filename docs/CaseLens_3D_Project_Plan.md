# CaseLens 3D
## Evidence-Grounded Interactive 3D Brain Tumor Case Tutor

**실제 뇌종양 MRI와 의학적 근거를 연결하는 대화형 3D 의료영상 교육 플랫폼**

- 프로젝트 유형: AI Agent + RAG + 3D Medical Imaging
- 브랜드 의미: Case(실제 증례) + Lens(의료영상과 근거 문서로 탐색하는 관점)
- 주요 사용자: 의과대학생, 신경외과 전공의, 의료영상·의공학 학습자
- 개발 목표: 실제 증례 기반 의료영상 학습 지원
- 최종 형태: 웹 기반 인터랙티브 교육 플랫폼
- 임상적 범위: 교육·연구용. 진단 및 수술 의사결정 대체 목적이 아님

---

# 1. 프로젝트 개요

## 1.1 프로젝트 배경

뇌종양을 이해하기 위해서는 MRI 영상뿐 아니라 뇌의 해부학적 구조, 종양의 위치, 질환의 특징, 치료 과정 및 수술 결과에 대한 지식이 필요하다.

하지만 일반적인 학습 과정에서는 이러한 정보가 서로 분리되어 있다.

예를 들어 학습자는 다음 자료를 개별적으로 확인해야 한다.

- 2D MRI 영상
- 3D 해부학 모델
- 뇌종양 관련 논문
- 증례 보고서
- 수술 전후 영상
- 진단 및 치료 관련 설명

이 과정에서 학습자는 MRI에서 관찰한 특정 구조가 문헌에서 설명하는 어떤 내용과 연결되는지 직접 판단해야 한다.

특히 3D 공간 구조에 익숙하지 않은 초보 학습자는 종양의 위치와 주변 구조를 입체적으로 이해하는 데 어려움을 겪을 수 있다.

또한 일반적인 LLM은 뇌종양에 대한 의학적 지식을 설명할 수 있지만, 현재 학습자가 보고 있는 실제 MRI 증례와 연결된 정보를 반드시 가지고 있는 것은 아니다.

따라서 특정 증례의 의료영상과 확인 가능한 의학적 근거를 연결해 설명하고, 그 설명에 맞춰 3D 화면까지 조작해 주는 학습 환경이 필요하다.

## 1.2 해결하려는 문제

**학습자는 실제 뇌종양 MRI에서 관찰한 내용을 관련 의학적 근거와 연결하고, 이를 3차원 공간에서 이해하기 어렵다.**

CaseLens 3D는 이 문제를 해결하기 위해 의료영상, 증례 정보, 관련 문헌, 대화형 AI Agent를 하나의 웹 환경에 통합한다.

---

# 2. 프로젝트 목표

## 2.1 최종 목표

실제 뇌종양 MRI를 3D로 탐색하면서 AI Agent에게 질문하면, AI가 해당 증례의 근거 자료를 검색하고 설명과 연동하여 3D 뷰어를 조작하는 교육 플랫폼을 개발한다.

사용자는 의학적 설명을 읽는 데 그치지 않고 설명에 해당하는 해부학적 구조를 화면에서 직접 확인할 수 있어야 한다.

## 2.2 핵심 가치

### ① Case-Based Learning

실제 MRI 증례를 중심으로 학습한다.

### ② Evidence-Grounded Explanation

해당 증례의 확인된 정보와 관련 의학 문헌을 근거로 설명한다.

### ③ Agent-Controlled 3D Visualization

AI Agent가 질문의 맥락에 따라 3D 뷰어를 조작한다.

### ④ Interactive Exploration

학습자가 영상의 특정 위치를 클릭하거나 질문하면서 탐색한다.

### ⑤ Explainable Learning Experience

AI의 답변이 어떤 자료에서 나왔는지 보여주고, 설명하는 내용을 영상에서 확인하도록 돕는다.

---

# 3. 주요 사용자

## Primary Target

**의과대학생 및 신경외과 교육 초기 단계의 전공의**

주요 학습 목적:

- 뇌종양의 해부학적 위치 이해
- MRI 시퀀스별 특징 학습
- 종양 관련 구조 구별
- 질환 및 치료 과정 이해
- 실제 증례와 의학적 지식 연결
- 수술 전후 영상의 변화 이해

## Secondary Target

의공학, 의료영상 AI, 생명공학 및 관련 연구 분야의 학습자.

초기 MVP에서는 전문적인 임상 판단 훈련보다 MRI와 해부학 구조를 올바르게 이해하는 데 집중한다.

---

# 4. 전체 시스템 구조

## Input

1. Brain MRI
   - T1
   - T1ce
   - T2
   - FLAIR

2. Brain Tumor Segmentation Mask
   - NETC
   - SNFH
   - ET
   - RC 등 데이터셋별 확인된 라벨

3. Case-Linked Documents
   - 데이터셋 논문
   - 해당 증례에 실제로 연결된 임상 메타데이터
   - 공개된 증례 보고서
   - 사용 권한이 확보된 수술 관련 기록

4. General Medical Knowledge
   - 뇌 해부학 자료
   - 뇌종양 관련 논문
   - 의료영상 해설 문헌
   - 신경외과 교육용 참고자료

5. User Questions
   - 텍스트 기반 질문
   - 3D 구조 클릭을 통한 질문
   - 선택한 MRI 단면에 대한 질문

## Processing

**Case Selection → MRI Visualization → Question Understanding → Evidence Retrieval → Response Generation → Viewer Action → User Feedback**

## Output

- 출처가 포함된 AI 설명
- 질문과 연동되는 3D 뇌 모델 조작
- MRI 단면 자동 이동
- 관련 종양 영역 강조
- 동일 증례의 관련 문서 표시
- 문헌 근거 및 출처 링크
- 증례별 학습 기록
- 선택적 퀴즈 및 학습 리포트

---

# 5. 핵심 기능

## Feature 1. 3D Brain Tumor Case Viewer

### 목적

학습자가 특정 뇌종양 증례를 입체적으로 관찰한다.

### 주요 기능

- MRI 데이터 로딩
- 3D 뇌 표면 시각화
- 종양 Segmentation 시각화
- 라벨별 색상 구분
- 뇌 표면 투명도 조절
- 3D 회전, 확대, 이동
- Axial, Coronal, Sagittal 단면 표시
- T1, T1ce, T2, FLAIR 전환
- 종양 부피 및 기초 정보 표시
- 3D 위치와 2D MRI 단면 연동

### 현재 상태

기존 NeuroPath 3D(이전 프로젝트명) Phase 1에서 주요 기능이 이미 구현되어 있으므로 재사용한다.

기존 가상 접근 방향 A/B/C 분석 기능은 삭제하지 않고 별도의 탐색·실험 도구로 유지한다.

단, 프로젝트의 핵심 목적에서 수술 경로 최적화는 제외한다.

---

## Feature 2. Case Knowledge Base

### 목적

특정 MRI 증례와 실제로 관련된 정보를 연결한다.

### 저장 정보

- Case ID
- 환자 비식별 식별자
- 영상 촬영 시점
- MRI 종류
- 종양 관련 라벨
- 데이터셋 이름
- 데이터 출처
- 확인된 진단 정보
- 수술 전후 여부
- 연결된 임상 메타데이터
- 관련 연구 논문
- 실제로 확인된 증례별 문서

### 주요 설계 원칙

**개별 환자에게 직접 연결된 정보와 일반적인 의학 지식을 반드시 구분한다.**

예를 들어 어떤 데이터셋에 대한 논문이 있다고 하더라도, 그 논문에서 설명한 모든 치료 결과를 데이터셋의 특정 환자가 경험했다고 가정하지 않는다.

증례별 문서가 존재하지 않는 경우에는 해당 정보를 알 수 없다고 표시한다.

### Output

환자별 Case Profile과 검증 가능한 문서 목록.

---

## Feature 3. Medical RAG System

### 목적

AI가 질문에 답하기 전에 관련 의료 문헌을 검색하여 근거를 확보한다.

### 기본 파이프라인

1. 의료 문서 수집
2. 문서 형식 정규화
3. 문서 분할 및 메타데이터 부착
4. Embedding 생성
5. Vector Database 저장
6. 사용자 질문 수신
7. 현재 Case ID를 기준으로 증례 자료 검색
8. 필요하면 일반 의학 문헌 추가 검색
9. 관련 근거를 기반으로 답변 생성
10. 문서 출처 표시

### 핵심 규칙

RAG 자료를 다음 세 계층으로 관리한다.

**Level 1 — Patient-Specific Evidence**

해당 증례에 직접 연결된 MRI, 판독 정보, 임상 기록, 수술 관련 자료.

**Level 2 — Dataset / Case Context**

해당 데이터셋의 라벨 정의, 수집 방식, 진단 범주 및 연구 논문.

**Level 3 — General Medical Literature**

뇌종양, 신경해부학, MRI 및 신경외과 관련 일반 연구 문헌.

AI 답변은 각각 어떤 계층의 정보를 사용하는지 구별해야 한다.

특정 환자의 실제 수술 방법이나 결과를 일반 문헌만으로 추측하지 않는다.

### 주요 기술 후보

- Python
- FastAPI
- LLM API 또는 승인된 로컬 모델
- Embedding Model
- FAISS 또는 Chroma
- PDF 및 문서 파서
- Reranking
- Metadata-Based Retrieval

초기에는 복잡한 멀티에이전트 구조보다 하나의 Agent와 검증 가능한 검색 도구로 시작한다.

---

## Feature 4. AI Case Tutor

### 목적

학습자가 현재 보고 있는 MRI와 관련된 질문을 자연어로 할 수 있도록 한다.

### 질문 예시

- 이 종양은 뇌의 어느 부분에 위치하나요?
- NETC, SNFH, ET는 각각 무엇인가요?
- T1ce에서 밝게 나타나는 이유는 무엇인가요?
- 이 환자의 종양 부피는 얼마나 되나요?
- 이 종양과 관련해서 어떤 해부학적 구조를 공부해야 하나요?
- 해당 환자의 수술 전후 정보가 있나요?
- 이 증례와 관련된 논문은 무엇인가요?
- 이 종양과 비슷한 사례에서는 어떤 의학적 요소를 고려하나요?

### 응답 유형

**Case Facts**

현재 영상이나 연결된 증례 자료에서 확인할 수 있는 정보.

**General Explanation**

의학 문헌을 바탕으로 한 일반적인 해설.

**Not Available**

현재 자료만으로 확인할 수 없는 정보.

### 특별 요구사항

LLM이 영상 자체에서 종양 위치, 수술 경로, 진단을 임의로 추측하지 않도록 한다.

영상에 대한 수치와 공간 정보는 검증된 영상 처리 알고리즘 및 데이터 메타데이터를 통해 얻는다.

해부학적 영역 이름은 확인된 Atlas나 주석이 있을 때만 환자별 위치 정보로 표시한다.

---

## Feature 5. AI Agent-Controlled 3D Viewer

### 목적

이 프로젝트의 핵심 차별화 기능이다.

AI Agent가 자연어 설명과 동시에 3D 뷰어를 조작할 수 있도록 한다.

### 지원할 뷰어 명령

- `focus_tumor`
- `rotate_camera`
- `set_camera_view`
- `set_modality`
- `set_slice_position`
- `highlight_segmentation`
- `set_brain_opacity`
- `show_structure`
- `hide_structure`
- `reset_view`

위 명령은 설계상 예시이며 기존 코드에 실제로 존재하는 API 이름은 아니다.

### 사용 예시 A

**질문:** "이 종양의 조영증강 영역을 보여줘."

Agent 동작:

1. 현재 증례의 Segmentation 라벨 확인
2. T1ce 영상 선택
3. ET 라벨 표시
4. 해당 영역에 카메라 초점 이동
5. ET에 관한 의학적 설명 제공
6. 라벨 정의 및 참고 문헌 제시

### 사용 예시 B

**질문:** "이 종양을 위쪽에서 보여줘."

Agent 동작:

1. 현재 카메라 상태 확인
2. Superior View로 변경
3. 종양이 잘 보이도록 뇌 표면 투명도 조절
4. 변경 결과 확인
5. 간단한 설명 제공

### 사용 예시 C

**질문:** "이 환자는 수술 후 어떻게 되었나요?"

Agent 동작:

1. 해당 Case ID의 수술 후 자료 확인
2. 연결된 문서 검색
3. 수술 후 MRI 존재 여부 확인
4. 관련 자료가 있다면 해당 시점으로 전환
5. 실제 기록을 인용하여 설명
6. 자료가 없다면 확인할 수 없음을 안내

### 기술적 구조

LLM이 임의의 JavaScript 코드를 작성해 실행하는 방식이 아니라, 사전에 정의한 안전한 Viewer Tool API만 호출하도록 설계한다.

Viewer는 실제 존재하는 라벨과 좌표만 사용해야 한다.

Agent가 요청한 조작이 성공했는지 확인하는 기능을 포함한다.

### Output

**Text Explanation + Evidence + Viewer Action**

설명 문장과 3D 화면 변화가 서로 연결되어 있어야 한다.

---

## Feature 6. Interactive Visual Explanation

### 목적

설명을 단계적으로 시각화한다.

예를 들어 AI가 BBB와 조영증강의 관계를 설명한다면 다음 흐름을 사용할 수 있다.

1. T1 영상 표시
2. 동일 위치의 T1ce 영상 표시
3. ET 라벨 강조
4. 두 시퀀스의 차이 설명
5. 관련 참고자료 제시

학습자가 이전 단계로 돌아가거나 해당 구조를 직접 다시 확인할 수 있도록 한다.

후속 기능으로 설명 단계별 카메라 이동 및 애니메이션을 지원한다.

---

## Feature 7. Case Timeline

### 목적

동일 환자의 여러 진료 시점 데이터를 연결해 학습한다.

예상 구성:

**Initial MRI → Diagnosis → Preoperative Imaging → Surgery → Postoperative Imaging → Follow-up**

실제로 확보한 시점과 기록만 표시한다.

### 주요 기능

- 시점 선택
- 해당 시점 MRI 표시
- 관련 임상 문서 표시
- AI의 시점별 정보 설명
- 전후 영상 비교
- 변경된 종양 영역 시각화

수술 전후 영상을 비교할 때는 촬영 조건과 영상 정합 상태를 확인해야 한다.

### 개발 우선순위

MVP에서는 선택적 기능으로 두고, 연결된 다중 시점 증례를 확보한 후 개발한다.

---

## Feature 8. Learning Mode

### 목적

단순한 정보 제공을 넘어 실제 학습 경험을 제공한다.

### 주요 기능

- AI 튜터의 질문 생성
- MRI 시퀀스 구별 문제
- 종양 라벨 구별 문제
- 영상에서 특정 구조 찾기
- 해부학적 개념 확인
- 문헌에 근거한 이해도 확인
- 학습 세션 기록

### 예시

AI: "이 환자의 T1ce 영상에서 조영증강되는 영역을 찾아보세요."

사용자가 3D 뷰어에서 위치를 선택한다.

AI는 실제 Segmentation 라벨과 비교하여 교육용 피드백을 제공한다.

이때 정답 마스크를 평가 기준으로 사용한다는 사실을 명시하고, 이를 임상적 진단 능력 평가로 해석하지 않는다.

### Output

- 문제별 응답
- 정답 여부 또는 교육용 피드백
- 학습 시간
- 추가로 학습할 내용
- 학습 세션 요약

---

# 6. 데이터셋 전략

## 6.1 현재 보유 데이터

기존 NeuroPath 3D 코드베이스에는 BraTS 2024 GLI 계열 MRI와 종양 Segmentation 데이터가 있다.

현재 확인된 데이터:

- 1,350개 케이스 폴더
- 613명으로 구분된 환자
- T1n, T1c, T2w, T2f 영상
- NETC, SNFH, ET, RC 라벨

이 데이터는 MRI 시각화, 종양 라벨 설명, 일반적인 영상 해부학 학습에 활용할 수 있다.

다만 해당 환자의 실제 수술 결과서 또는 상세 진료 기록까지 확보되어 있다고 가정해서는 안 된다.

## 6.2 추가 검토 데이터셋

### ReMIND

수술 전·수술 중 영상 및 관련 임상 정보가 포함된 공개 뇌종양 데이터셋.

우선 한 증례의 MRI, 분할 마스크, 연결 가능한 문서·메타데이터 범위를 확인한다.

### UPENN-GBM

뇌종양 MRI, 분할 정보, 임상 및 분자정보를 함께 활용하는 증례 학습의 후보.

### UCSF-PDGM

수술 전 뇌종양 MRI와 관련 임상·영상 데이터를 이용하는 후속 교육 사례의 후보.

## 6.3 데이터 선택 기준

- 실제 MRI 확보 가능
- 종양 마스크 확보 가능
- 증례별 식별자 존재
- 관련 임상 메타데이터 존재
- 참고 가능한 공개 문헌 존재
- 데이터 사용 및 재배포 조건 확인
- 영상과 문서의 연결 관계 확인 가능

**첫 MVP에서는 실제로 연결 가능한 자료가 확인된 환자 한 명만 선택한다.**

---

# 7. 시스템 아키텍처

## Frontend

기존 NeuroPath 3D 웹 뷰어를 재사용한다.

주요 UI:

- Case Selection
- 3D Brain Viewer
- MRI 3-Axis Viewer
- Anatomy Layer Controls
- AI Tutor Chat
- Evidence Panel
- Case Information
- Optional Timeline

## Backend

Python + FastAPI를 기본 후보로 한다.

주요 서비스:

**Case Manager**

환자별 영상과 문서 연결 관리.

**Medical Imaging Service**

영상 메타데이터, 3D 구조, 위치 및 측정값 제공.

**Retrieval Service**

환자별 문서와 의학 문헌 검색.

**AI Agent Orchestrator**

질문에 적합한 도구를 선택하고 실행.

**Viewer Action Service**

3D 뷰어 조작 명령 생성·검증.

**Session Manager**

대화 맥락과 학습 세션 관리.

## Data Storage

- MRI 및 Mask: 파일 저장소 또는 Object Storage
- Case Metadata: SQLite 또는 PostgreSQL
- Medical Documents: 파일 저장소
- Vector Index: FAISS 또는 Chroma
- Learning Logs: Database

초기에는 로컬 개발 환경으로 시작하고, 필요할 때 서버 배포로 확장한다.

현재 웹 뷰어는 정적 파일 기반이므로 AI Agent 연동을 위해 백엔드 연결 구조를 추가해야 한다.

---

# 8. AI Agent의 Tool 설계

AI Agent는 다음 종류의 도구를 사용한다.

| Tool | 목적 |
|---|---|
| `get_case_info` | 현재 증례 정보 확인 |
| `search_case_documents` | 증례별 문서 검색 |
| `search_medical_literature` | 일반 의학 문헌 검색 |
| `get_tumor_statistics` | 종양 부피 등 수치 확인 |
| `get_segmentation_labels` | 라벨 정의 확인 |
| `get_viewer_state` | 현재 MRI·시점·표시 상태 확인 |
| `control_viewer` | 허용된 3D 뷰어 명령 실행 |
| `get_case_timeline` | 확인된 진료 시점 검색 |
| `generate_learning_question` | 교육용 질문 생성 |

각 도구는 구조화된 결과를 반환한다.

Agent는 문서 검색 결과와 실제 영상 데이터에서 확인한 정보를 구분하여 사용한다.

허용된 도구 외의 임의 코드 실행, 파일 수정, 의료기록 변경 기능은 제공하지 않는다.

---

# 9. 개발 로드맵

## Phase 1 — Existing 3D Viewer

**상태: 주요 기능 구현 완료**

기존 개발 내용 유지.

- MRI 로딩
- 3D 종양 재구성
- 종양 라벨 표시
- 3축 MRI 단면
- 뇌 투명도 조절
- 카메라 시점 변경
- 가상 접근 방향 분석

추가적으로 실제 사용자 조작과 데이터 정확성 검증을 진행한다.

## Phase 2 — Case Data & Knowledge Base

**목표: MRI와 근거 문서를 연결**

개발할 기능:

1. 공개 증례 한 건 선정
2. MRI 및 분할 마스크 확보
3. 연결 가능한 문서 수집
4. Case ID 기반 데이터 구조 생성
5. 문서 파싱 및 Chunking
6. Embedding 및 Vector DB 구축
7. 증례별 검색과 일반 문헌 검색 분리
8. 검색 결과 출처 검증

### 완료 기준

해당 증례에 대해 질문했을 때 연결된 자료에서 실제 근거를 검색하고 출처를 반환할 수 있다.

## Phase 3 — Medical AI Tutor

**목표: 증례 기반 질의응답**

개발할 기능:

1. LLM 연결
2. RAG Tool 연결
3. Case Context 전달
4. 증례별 답변 생성
5. 일반 의학 정보와 증례 정보 구분
6. 근거 인용 표시
7. 확인 불가능한 질문 처리
8. 대화 기록 유지

### 완료 기준

현재 선택된 증례에 대해 근거가 있는 질문에 답하고, 자료가 없으면 명확히 안내한다.

## Phase 4 — AI-Controlled 3D Viewer

**프로젝트 핵심 개발 단계**

개발할 기능:

1. Viewer Tool API 정의
2. Frontend와 Backend 통신
3. 카메라 이동 도구
4. MRI 시퀀스 전환
5. 종양 라벨 강조
6. MRI 단면 자동 이동
7. Agent 설명과 Viewer Action 동기화
8. 실행 결과 검증
9. 잘못된 좌표 및 구조 명령 차단

### 완료 기준

AI에게 자연어로 질문하면 설명과 관련된 MRI 단면 또는 3D 종양 구조가 자동으로 표시된다.

## Phase 5 — Interactive Education

**목표: 교육 경험 완성**

개발할 기능:

- Guided Case Exploration
- 단계별 시각적 설명
- 학생 질문 기록
- MRI 구조 선택 문제
- 학습 피드백
- 학습 세션 요약

### 완료 기준

사용자가 증례 한 건을 선택한 후 AI 튜터와 대화하면서 하나의 학습 세션을 완료할 수 있다.

## Phase 6 — Evaluation & Research

**목표: 시스템의 정확성과 교육적 유용성 평가**

- RAG 검색 정확도
- 답변의 증거 충실도
- 환자 정보 혼동 여부
- 3D Viewer 조작 정확도
- 질문과 화면의 일치도
- 사용자 학습 효과
- 시스템 사용성 평가

---

# 10. 핵심 연구 질문

## RQ1. Evidence Grounding

환자별 자료와 일반 의학 문헌을 구분하는 RAG 시스템이 LLM 답변의 근거 충실도를 개선할 수 있는가?

## RQ2. Visual Grounding

AI Agent가 설명 내용에 맞춰 3D 의료영상 뷰어를 조작했을 때, 사용자 질문과 화면의 일치도를 얼마나 높일 수 있는가?

## RQ3. Educational Effectiveness

AI Agent의 3D 시각화 연동이 일반 텍스트 기반 의학 학습보다 해부학적 이해도 향상에 도움이 되는가?

## RQ4. Case-Specific Reliability

현재 선택한 증례에 대한 질문에서, AI가 다른 환자의 정보나 일반 문헌의 내용을 특정 환자의 사실로 잘못 설명하는 빈도를 얼마나 줄일 수 있는가?

---

# 11. 실험 설계

## Experiment 1 — RAG Answer Evaluation

비교 조건:

- 일반 LLM
- 일반 의료 문헌 RAG
- 증례별 메타데이터와 일반 문헌을 구분하는 CaseLens RAG

평가 지표:

- 정답 정확도
- 근거 문서와 답변의 일치도
- 출처 정확도
- 근거 없는 답변 비율
- 근거 부족 시 적절히 답변을 보류하는 비율

평가용 질문과 정답 근거는 사람이 사전에 검토한다.

## Experiment 2 — Viewer Action Accuracy

질문과 기대되는 뷰어 상태를 사전에 정의한다.

예시:

질문: "ET 영역을 보여줘."

기대 결과:

- T1ce 선택
- ET 라벨 표시
- 관련 위치로 화면 이동
- 올바른 데이터 출처 안내

평가 지표:

- Viewer Action 성공률
- 요청한 구조의 정확한 선택률
- 카메라 및 단면 위치 정확도
- 설명과 Viewer 상태의 일치도
- 잘못된 명령 차단률

## Experiment 3 — Learning Effectiveness

비교 그룹:

A. 3D Viewer + 일반 문헌

B. 3D Viewer + 텍스트 AI 튜터

C. 3D Viewer + Viewer-Control AI 튜터

평가 항목:

- MRI 시퀀스 이해도
- 종양 라벨 이해도
- 해부학적 위치 찾기 정확도
- 학습 전후 평가
- 과제 해결 시간
- 사용성 및 만족도

시스템이 교육 효과를 실제로 향상시키는지는 실험으로 검증한다.

---

# 12. 예상 최종 UI

## 왼쪽 — Case Explorer

- 증례 선택
- MRI 시퀀스 선택
- Segmentation Label
- Brain Opacity
- 데이터 출처
- 시점별 영상 선택

## 중앙 — Interactive 3D Viewer

- 3D 뇌 모델
- 종양 구조
- AI가 강조한 영역
- 카메라 회전 및 확대
- 3축 MRI 단면
- 영상 내 위치 선택

## 오른쪽 — AI Case Tutor

- 자연어 질문 입력
- AI 답변
- 관련 근거 문서
- 현재 증례 정보
- Viewer Action 기록
- 추가 학습 질문

## 하단 또는 별도 패널 — Evidence & Timeline

- 논문 근거
- 증례 관련 문서
- 문서 내 인용 위치
- 확인된 진료 시점
- 학습 기록

---

# 13. 최종 Output

## Output 1. Interactive 3D Explanation

AI의 설명과 함께 움직이는 3D 의료영상.

## Output 2. Evidence-Grounded Answer

증례별 정보와 일반 문헌을 구별하고 출처를 표시하는 답변.

## Output 3. Case Knowledge Profile

환자별로 연결된 MRI, 종양 라벨, 확인 가능한 진단 및 문서 정보.

## Output 4. AI Viewer Action Trace

AI가 어떤 질문에 어떤 도구를 호출했고, 어떤 3D 구조를 표시했는지에 대한 기록.

## Output 5. Educational Session Report

질문 내용, 탐색한 구조, 학습 결과 및 이해도 평가 기록.

---

# 14. 기존 NeuroPath 3D 코드베이스와의 관계

## 유지할 기능

- 3D MRI 로딩
- 종양 Mesh 생성
- 종양 4라벨 표시
- MRI 단면 확인
- 카메라 조작
- 종양 통계
- 기존 경로 분석 엔진
- 웹 기반 시각화

## 핵심에서 제외할 기능

- 직접 종양 Segmentation 모델 학습
- Segmentation Uncertainty 중심 연구
- Path-Specific Geometric Reliability 분석
- 자동 최적 수술 경로 추천
- 신경섬유 및 혈관 변형 시뮬레이션

제외한 기능은 기존에 구현되어 있거나 후속 연구로 유용한 경우 별도 보존할 수 있다.

## 새로 추가할 기능

- Case-Document Linking
- Medical RAG
- AI Agent
- Viewer Tool API
- Agent-Controlled 3D Visualization
- Evidence Panel
- Interactive Case Education
- Learning Report

---

# 15. 후속 연구 — Hospital Data Integration

초기 프로젝트는 공개된 비식별 의료영상과 관련 문헌을 기반으로 개발한다.

향후 병원 협력이 이루어지고 데이터 활용 승인을 확보한다면 다음 정보로 확장할 수 있다.

- EMR
- 수술 보고서
- MRI 판독 보고서
- 병리 보고서
- 수술 전후 MRI
- 추적 관찰 기록
- 수술 관련 영상 및 주석

## 확장 목표

**Patient-Specific Multimodal Medical Record Exploration**

의료진 또는 승인된 교육 사용자가 환자별 MRI와 관련 의료기록을 연결하여 탐색할 수 있도록 한다.

### 후속 기능

- 환자별 EMR 검색
- 수술 보고서 기반 설명
- 수술 전후 MRI 비교
- Case Timeline 자동 구성
- 의료기록에 기재된 구조와 3D 영상 연결
- 문서와 영상 사이의 근거 추적

### 필수 조건

실제 병원 데이터 사용 시 다음 사항을 충족해야 한다.

- 기관의 정식 데이터 사용 승인
- IRB 및 관련 법령 검토
- 개인정보 최소화와 접근 통제
- 승인된 모델 및 데이터 처리 환경
- 외부 LLM API 전송 제한 검토
- 감사 로그
- 환자별 데이터 접근 권한
- AI 답변의 근거 검증
- 의료진의 전문적 검토

승인되지 않은 원본 의료기록을 공개 웹 서비스나 외부 API에 직접 업로드하지 않는다.

병원 데이터 통합은 초기 MVP의 필수 조건이 아닌 장기 확장 목표이다.

---

# 16. 프로젝트의 차별화 방향

기존 기술에는 다음과 같은 기능들이 존재한다.

- 3D 의료영상 시각화
- 의료용 RAG 챗봇
- AI 기반 의료영상 분석
- 대화형 3D 뷰어 제어

따라서 각 기능 자체를 최초로 개발했다고 주장하지 않는다.

CaseLens 3D에서 검증하고자 하는 차별화 요소는 다음과 같다.

### 1. Case-Specific Evidence Grounding

현재 선택된 환자와 실제로 연결된 자료를 중심으로 설명한다.

### 2. Answer-to-Visualization Synchronization

AI가 설명하는 구조를 3D 화면에 직접 표시한다.

### 3. Interactive Medical Learning

사용자의 질문과 영상 탐색 행동에 따라 설명이 달라진다.

### 4. Traceable AI Explanation

답변의 근거뿐 아니라 3D 뷰어의 조작 이력까지 확인할 수 있다.

### 5. Extensible Multimodal Architecture

향후 MRI, 임상 기록, 수술 보고서 등 여러 종류의 의료정보를 통합할 수 있는 구조를 갖춘다.

이러한 통합 방식의 차별성은 기존 제품·연구와 비교하고 실제 평가를 통해 검증해야 한다.

---

# 17. MVP 범위 및 완료 기준

초기에는 기능을 지나치게 확대하지 않는다.

## MVP에 반드시 포함할 기능

1. 공개 뇌종양 MRI 증례 1건
2. 해당 증례의 3D 시각화
3. 실제 연결 가능한 증례 정보 및 관련 문헌
4. 증례별 RAG 검색
5. AI 튜터 질의응답
6. 근거 출처 표시
7. AI Agent의 3D Viewer 조작
8. MRI 시퀀스 전환 및 종양 라벨 강조
9. 질문과 Viewer Action 일치 여부 검증

## MVP 시연 시나리오

사용자가 CaseLens 3D를 실행한다.

1. 증례를 선택한다.
2. 3D 뇌종양 모델을 확인한다.
3. "이 종양의 조영증강 영역을 보여줘"라고 질문한다.
4. AI가 T1ce 영상과 ET 라벨을 표시한다.
5. AI가 조영증강 원리를 설명한다.
6. 관련 문헌과 라벨 정의 출처를 제시한다.
7. 사용자가 "이 증례에서 확인된 진단 정보는 무엇인가요?"라고 질문한다.
8. AI는 실제 연결된 증례 자료만 검색해 답한다.
9. 자료가 없으면 확인할 수 없다고 안내한다.

이 시연이 정상적으로 작동하면 1차 MVP를 완료한 것으로 판단한다.

---

# 18. 예상 한계

- 공개 MRI에 환자별 상세 수술 기록이 없을 수 있다.
- MRI와 논문이 동일 환자의 자료인지 확인하기 어려울 수 있다.
- LLM이 문헌의 내용을 잘못 해석할 수 있다.
- RAG가 잘못된 환자의 정보를 검색할 수 있다.
- 현재 3D Brain Mask는 정밀한 해부학적 분할을 의미하지 않는다.
- 종양 라벨만으로 기능영역과 실제 수술 접근의 적절성을 알 수 없다.
- 뇌 영역의 정확한 명칭을 표시하려면 추가 주석 또는 검증된 Atlas 정합이 필요하다.
- AI가 3D 화면을 올바르게 조작하더라도 의학적 설명의 정확성을 별도로 검증해야 한다.
- 실제 의학교육 효과는 사용자 평가가 필요하다.
- 의료진의 실제 임상 판단을 대체하지 않는다.

---

# 19. 기대 결과

CaseLens 3D는 단순히 MRI를 3D로 보여주거나 의료 질문에 답하는 기능을 넘어, **의료영상과 검증 가능한 의학적 지식을 하나의 공간에서 연결하는 학습 환경**을 구현하고자 한다.

학습자는 특정 뇌종양 증례를 직접 탐색하면서 질문할 수 있으며, AI Agent는 질문에 필요한 자료를 검색하고 그 내용을 3D MRI와 연결하여 설명한다.

장기적으로는 적절하게 승인된 병원 데이터와 연결해, 신경외과 증례 학습 및 의료영상 기반 임상 교육을 보조하는 연구 플랫폼으로 발전시킬 수 있다.

---

# 20. 최종 프로젝트 정의

**CaseLens 3D: Evidence-Grounded Interactive Brain Tumor Case Tutor**

> 실제 뇌종양 MRI와 연결된 의학적 근거를 활용하여, AI Agent가 사용자의 질문에 답하고 3D 의료영상 뷰어를 직접 조작하며 설명하는 대화형 의료영상 교육 플랫폼.

**핵심 기술:** 3D Medical Imaging + Case-Based RAG + Tool-Using AI Agent + Interactive Medical Education

**핵심 Output:** 근거 기반 답변과 동기화된 3D 의료영상 설명

**장기 비전:** 승인된 병원 의료기록과 연결되는 환자별 멀티모달 증례 학습 시스템

---

# 부록. 프로젝트명 변경 및 코드 이전 원칙

- 새 제품명 및 대외 명칭: **CaseLens 3D**
- 이전 프로젝트명: **NeuroPath 3D** (기존 Phase 1 코드와 파일에서 확인되는 명칭)
- 새 제품의 목표는 증례 기반 3D 의료영상 교육이며, 기존 불확실성 평가 계획을 핵심 개발 범위에 다시 포함하지 않는다.
- 기획안에서 제품명은 CaseLens 3D로 사용하되, 코드 저장소·모듈명·실행 명령은 실제 리팩터링 및 테스트 전까지 자동으로 변경된 것으로 간주하지 않는다.
- 배포 전 서비스명·도메인·상표 중복 여부를 확인한다.
