# 질문 중심 컨텍스트와 SQLite 증거 원장

긴 대화 대신 질문, 가설, 실험, 증거, 대기 작업, 계정 식별자와 자원을 연결한다. 총괄만 SQLite에 쓴다. 담당자는 정제한 결과와 증거 ID를 반환한다. 원본 HAR, 쿠키, 토큰, 비밀번호, 인증 응답 전문은 DB에 넣지 않는다. 플래그는 필요하면 별도 결과 파일에 두고 원장에는 상태와 출처만 둔다.

## 기록 단위

`run`은 하나의 대상·팀·인스턴스·시간 범위다. `question`은 판별 가능한 한 질문이다. `hypothesis`는 경쟁 설명과 반증 조건이다. `experiment`는 기준 입력, 바꾸는 변수 하나, 예상 두 결과, 실제 결과, 중단 이유다. `evidence`는 환경·시간대·수집 방식·파일 별칭 또는 레코드 위치·해시·정제 여부·관찰을 담는다. `account_fact`는 사용자가 제공하거나 확인한 사이트·문제별 비밀 아닌 아이디, 출처, 확인 시점과 유효 상태다. `action_queue`는 다음 작업의 순서, 담당자와 진행 상태다. `resource`는 로컬 프로세스·포트·세션의 소유 작업과 종료 상태다.

최소 스키마 예시는 다음과 같다. 경로와 필드의 실제 값은 문제별로 정한다.

```sql
CREATE TABLE runs (run_id TEXT PRIMARY KEY, scope_json TEXT NOT NULL, goal TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE questions (run_id TEXT NOT NULL, q_id TEXT NOT NULL, question TEXT NOT NULL, owner TEXT, state TEXT NOT NULL, next_check TEXT, PRIMARY KEY(run_id,q_id));
CREATE TABLE hypotheses (run_id TEXT NOT NULL, h_id TEXT NOT NULL, q_id TEXT NOT NULL, claim TEXT NOT NULL, falsifier TEXT, state TEXT NOT NULL, PRIMARY KEY(run_id,h_id));
CREATE TABLE evidence (run_id TEXT NOT NULL, e_id TEXT NOT NULL, environment TEXT NOT NULL, observed_at TEXT NOT NULL, source_locator TEXT NOT NULL, sha256 TEXT, redacted INTEGER NOT NULL, observation TEXT NOT NULL, PRIMARY KEY(run_id,e_id));
CREATE TABLE experiments (run_id TEXT NOT NULL, x_id TEXT NOT NULL, q_id TEXT NOT NULL, input_summary TEXT NOT NULL, prediction TEXT NOT NULL, result TEXT, evidence_ids_json TEXT NOT NULL, stop_reason TEXT, PRIMARY KEY(run_id,x_id));
CREATE TABLE account_facts (fact_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, platform TEXT NOT NULL, challenge TEXT, field TEXT NOT NULL, value TEXT NOT NULL, source_ref TEXT NOT NULL, confirmed_at TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE action_queue (run_id TEXT NOT NULL, item_id TEXT NOT NULL, position INTEGER NOT NULL, priority INTEGER NOT NULL, q_id TEXT, action TEXT NOT NULL, owner TEXT, state TEXT NOT NULL, PRIMARY KEY(run_id,item_id));
CREATE TABLE resources (run_id TEXT NOT NULL, r_id TEXT NOT NULL, owner_q_id TEXT, kind TEXT NOT NULL, locator TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(run_id,r_id));
CREATE TABLE handoffs (run_id TEXT NOT NULL, handoff_id TEXT NOT NULL, created_at TEXT NOT NULL, summary_json TEXT NOT NULL, PRIMARY KEY(run_id,handoff_id));
```

## 질문 형식과 인계

각 질문은 `Q / H1 / H2 / E / R / D / N` 형식으로 한 화면에 요약한다. Q는 구분할 질문, H는 경쟁 가설, E는 예측과 실제 관찰, R은 증거 ID, D는 결정, N은 다음 최소 확인이다. 결과가 사소해도 실험 레코드와 증거 위치를 남긴다. 반응이 없었다는 사실도 조건과 시간을 붙이면 증거가 된다.

사용자가 사이트와 `GRID FLAG` 같은 문제에서 알려 준 사용자 아이디·핸들·숫자 ID는 `platform`, `challenge`, `field`, `value`, `source_ref`, `confirmed_at`을 구분해 기록한다. 사이트 공통 계정이면 `challenge`를 비우고, 문제 전용 계정이면 문제명을 넣는다. 아이디를 토큰이나 비밀번호로 취급하지 않되, 로그인용 이메일이나 비밀값을 이 표에 넣지 않는다. ID의 역할을 아직 모르더라도 값과 출처를 버리지 말고 `state=unverified`로 기록한다. 상충하거나 오래된 값은 `stale`로 표시한다.

대화 컨텍스트를 요약·압축하거나 새 채팅으로 넘기기 전에는 아직 남은 작업을 `action_queue`에 `pending`, `running`, `blocked`, `done` 중 하나로 갱신하고, 우선순위와 순서를 함께 저장한다. 인계에는 범위, 플래그 상태, 완료·보류 질문, 강한 가설과 반증 조건, 마지막으로 검증한 증거 ID, 계정 식별자와 출처, 대기 작업의 순서, 남은 요청·시간 예산, 열려 있는 자원 ID와 정리 책임자, SQLite 경로와 `run_id`를 포함한다. 요약이 짧아져도 사이트와 문제를 구분하는 아이디를 생략하지 않는다.

새 세션은 인계 요약을 받은 뒤 SQLite 파일과 해당 `run_id`를 열어 계정 식별자, 대기 작업, 증거 ID와 자원 상태를 먼저 대조한다. 같은 사이트·문제에 현재 유효한 사용자 아이디가 있으면 그대로 사용하고 다시 요청하지 않는다. 기록이 없거나 값이 충돌·만료됐거나 파일에 접근할 수 없을 때만 필요한 항목을 묻는다. 입력이 바뀐 질문만 다시 평가한다. SQLite 파일을 실제로 만들지 못한 실행은 사용한 인계 문서와 미보존 항목을 명시한다.
