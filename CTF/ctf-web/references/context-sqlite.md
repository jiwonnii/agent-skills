# 질문 중심 컨텍스트와 SQLite 증거 원장

긴 대화 대신 질문, 가설, 실험, 증거, 자원을 연결한다. 총괄만 SQLite에 쓴다. 담당자는 정제한 결과와 증거 ID를 반환한다. 원본 HAR, 쿠키, 토큰, 비밀번호, 인증 응답 전문은 DB에 넣지 않는다. 플래그는 필요하면 별도 결과 파일에 두고 원장에는 상태와 출처만 둔다.

## 기록 단위

`run`은 하나의 대상·팀·인스턴스·시간 범위다. `question`은 판별 가능한 한 질문이다. `hypothesis`는 경쟁 설명과 반증 조건이다. `experiment`는 기준 입력, 바꾸는 변수 하나, 예상 두 결과, 실제 결과, 중단 이유다. `evidence`는 환경·시간대·수집 방식·파일 별칭 또는 레코드 위치·해시·정제 여부·관찰을 담는다. `resource`는 로컬 프로세스·포트·세션의 소유 작업과 종료 상태다.

최소 스키마 예시는 다음과 같다. 경로와 필드의 실제 값은 문제별로 정한다.

```sql
CREATE TABLE runs (run_id TEXT PRIMARY KEY, scope_json TEXT NOT NULL, goal TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE questions (run_id TEXT NOT NULL, q_id TEXT NOT NULL, question TEXT NOT NULL, owner TEXT, state TEXT NOT NULL, next_check TEXT, PRIMARY KEY(run_id,q_id));
CREATE TABLE hypotheses (run_id TEXT NOT NULL, h_id TEXT NOT NULL, q_id TEXT NOT NULL, claim TEXT NOT NULL, falsifier TEXT, state TEXT NOT NULL, PRIMARY KEY(run_id,h_id));
CREATE TABLE evidence (run_id TEXT NOT NULL, e_id TEXT NOT NULL, environment TEXT NOT NULL, observed_at TEXT NOT NULL, source_locator TEXT NOT NULL, sha256 TEXT, redacted INTEGER NOT NULL, observation TEXT NOT NULL, PRIMARY KEY(run_id,e_id));
CREATE TABLE experiments (run_id TEXT NOT NULL, x_id TEXT NOT NULL, q_id TEXT NOT NULL, input_summary TEXT NOT NULL, prediction TEXT NOT NULL, result TEXT, evidence_ids_json TEXT NOT NULL, stop_reason TEXT, PRIMARY KEY(run_id,x_id));
CREATE TABLE resources (run_id TEXT NOT NULL, r_id TEXT NOT NULL, owner_q_id TEXT, kind TEXT NOT NULL, locator TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(run_id,r_id));
CREATE TABLE handoffs (run_id TEXT NOT NULL, handoff_id TEXT NOT NULL, created_at TEXT NOT NULL, summary_json TEXT NOT NULL, PRIMARY KEY(run_id,handoff_id));
```

## 질문 형식과 인계

각 질문은 `Q / H1 / H2 / E / R / D / N` 형식으로 한 화면에 요약한다. Q는 구분할 질문, H는 경쟁 가설, E는 예측과 실제 관찰, R은 증거 ID, D는 결정, N은 다음 최소 확인이다. 결과가 사소해도 실험 레코드와 증거 위치를 남긴다. 반응이 없었다는 사실도 조건과 시간을 붙이면 증거가 된다.

인계에는 범위, 플래그 상태, 완료·보류 질문, 강한 가설과 반증 조건, 마지막으로 검증한 증거 ID, 남은 요청·시간 예산, 열려 있는 자원 ID와 정리 책임자를 포함한다. 새 세션은 인계 요약만 믿지 말고 원장의 해당 ID와 자원 상태를 확인한다. 입력이 바뀐 질문만 다시 평가한다.
