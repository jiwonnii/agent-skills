# SQLite 작업 큐와 Markdown 인계

실행별로 작업 큐를 관리하고, 같은 작업을 이어갈 때 필요한 내용만 Markdown으로 압축한다. 총괄만 SQLite에 쓴다. 담당자는 정제한 결과와 증거 ID를 반환한다. 원본 HAR, 쿠키, 토큰, 비밀번호, 인증 응답 전문은 DB·초안·인계 파일에 넣지 않는다. 플래그는 필요하면 별도 결과 파일에 두고 원장에는 상태와 출처만 둔다.

## 기록 단위

`run`은 하나의 대상·팀·인스턴스·시간 범위다. `question`은 판별 가능한 한 질문이다. `hypothesis`는 경쟁 설명과 반증 조건이다. `experiment`는 기준 입력, 바꾸는 변수 하나, 예상 두 결과, 실제 결과, 중단 이유다. `evidence`는 환경·시간대·수집 방식·파일 별칭 또는 레코드 위치·해시·정제 여부·관찰을 담는다. `account_fact`는 사용자가 제공하거나 확인한 사이트·문제별 비밀 아닌 아이디, 출처, 확인 시점과 유효 상태다. `action_queue`는 다음 작업의 순서, 담당자와 진행 상태다. `resource`는 로컬 프로세스·포트·세션의 소유 작업과 종료 상태다.

모든 관찰을 질문 형태로 연결한다. `Q`: 무엇이 설명되지 않았는가, `H1/H2`: 경쟁 설명은 무엇인가, `X`: 한 변수와 두 예상 결과는 무엇인가, `E`: 정상·실패·무반응 중 실제로 무엇을 보았는가, `D`: 유지·기각·보류 중 무엇이며 다음 판별은 무엇인가. 읽기만 한 파일에도 질문과 출처 ID를 붙인다. 실험을 시작하기 전에 Q·H·X를 기록하고 각 시도 직후 E를 추가한다. 사소한 음성 결과도 삭제하지 않는다. 인계 요약에서는 질문·가설·증거 ID의 연결을 유지한다.

작업 폴더에서 [ledger.py](../scripts/ledger.py)의 `init`을 실행해 `.context/ledger.sqlite3`에 다음 스키마를 만든다. 이미 있는 표나 기록은 초기화하지 않는다. [handoff.py](../scripts/handoff.py)는 `markdown_handoffs`에만 기록한다.

```sql
CREATE TABLE IF NOT EXISTS runs (run_id TEXT PRIMARY KEY, scope_json TEXT NOT NULL, goal TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS questions (run_id TEXT NOT NULL, q_id TEXT NOT NULL, question TEXT NOT NULL, owner TEXT, state TEXT NOT NULL, next_check TEXT, PRIMARY KEY(run_id,q_id));
CREATE TABLE IF NOT EXISTS hypotheses (run_id TEXT NOT NULL, h_id TEXT NOT NULL, q_id TEXT NOT NULL, claim TEXT NOT NULL, falsifier TEXT, state TEXT NOT NULL, PRIMARY KEY(run_id,h_id));
CREATE TABLE IF NOT EXISTS evidence (run_id TEXT NOT NULL, e_id TEXT NOT NULL, environment TEXT NOT NULL, observed_at TEXT NOT NULL, source_locator TEXT NOT NULL, sha256 TEXT, redacted INTEGER NOT NULL, observation TEXT NOT NULL, PRIMARY KEY(run_id,e_id));
CREATE TABLE IF NOT EXISTS experiments (run_id TEXT NOT NULL, x_id TEXT NOT NULL, q_id TEXT NOT NULL, input_summary TEXT NOT NULL, prediction TEXT NOT NULL, result TEXT, evidence_ids_json TEXT NOT NULL, stop_reason TEXT, PRIMARY KEY(run_id,x_id));
CREATE TABLE IF NOT EXISTS account_facts (fact_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, platform TEXT NOT NULL, challenge TEXT, field TEXT NOT NULL, value TEXT NOT NULL, source_ref TEXT NOT NULL, confirmed_at TEXT NOT NULL, state TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS action_queue (run_id TEXT NOT NULL, item_id TEXT NOT NULL, position INTEGER NOT NULL, priority INTEGER NOT NULL, q_id TEXT, action TEXT NOT NULL, owner TEXT, state TEXT NOT NULL, PRIMARY KEY(run_id,item_id));
CREATE TABLE IF NOT EXISTS resources (run_id TEXT NOT NULL, r_id TEXT NOT NULL, owner_q_id TEXT, kind TEXT NOT NULL, locator TEXT NOT NULL, state TEXT NOT NULL, PRIMARY KEY(run_id,r_id));
CREATE TABLE IF NOT EXISTS markdown_handoffs (handoff_id INTEGER PRIMARY KEY, run_id TEXT NOT NULL, created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP, summary_md TEXT NOT NULL);
```

`python "<ledger-script>" init`으로 시작한다. `runs`와 `questions`부터 비밀을 제거한 JSON 파일로 `python "<ledger-script>" add runs <json-file>`, `python "<ledger-script>" add questions <json-file>` 형태로 한 행씩 추가한다. `hypotheses`, `experiments`, `evidence`, `action_queue`, `resources`도 같은 방식이다. 기존 행을 덮어쓰지 않으며 증거 행은 검토 후 `redacted: 1`을 명시해야 한다. 상태가 바뀌면 `python "<ledger-script>" state resources <run_id> <r_id> closed`처럼 해당 실행의 행만 갱신한다. `python "<ledger-script>" summary <run_id>`에서 열린 자원과 대기 작업을 대조한다. CLI는 비밀을 자동 탐지·제거하지 않으므로 입력 JSON을 먼저 정제한다. 원본 로그나 인증값은 넣지 않는다.

로컬 HTTP 비교에는 [local_probe.py](../scripts/local_probe.py)를 사용한다. 등록된 `run_id`와 `q_id`가 있어야 하며 각 시도를 `experiments`와 `evidence`에 별도 저장한다. 중간에 종료되어 결과가 없는 실험 행은 다음 인계에서 미완료 시도로 조사한다. 수동 실험과 원격 관찰은 총괄이 같은 Q/H/X/E/D 계약으로 추가한다.

## 작업 큐

작업마다 `action_queue`에 고유한 `item_id`를 부여한다. 상태가 바뀔 때마다 `pending`(대기), `running`(진행), `blocked`(보류), `done`(완료) 중 하나로 갱신한다. 우선순위가 높은 작업부터, 같은 우선순위에서는 등록 순서대로 정렬한다(`priority DESC, position ASC, item_id ASC`). 보류 사유를 남기고 완료한 작업은 대기열에 다시 넣지 않는다. 사소한 결과도 출처와 함께 원장에 남긴다.

사용자가 제공한 플랫폼 공통 계정 식별자와 문제별 식별자를 구분해 기록한다. `platform`에는 플랫폼을, `challenge`에는 해당 플랫폼에서 문제를 구별할 수 있는 문제 ID 또는 문제명을 적는다. 플랫폼 공통 계정은 `challenge`를 비워 둔다. `field`와 `value`에는 식별자의 종류와 값을, `source_ref`와 `confirmed_at`에는 출처와 확인 시점을 기록한다. 로그인용 이메일과 비밀값은 저장하지 않는다. 식별자의 용도를 확인하지 못하면 `state=unverified`로, 상충하거나 오래된 값은 `stale`로 표시한다.

## Markdown으로 압축

대화를 압축하거나 새 채팅으로 넘기기 전에 원장 변경을 커밋한다. 반복 설명과 원문 로그를 빼고, 바뀐 결론은 최신 값과 근거만 남긴다. 아래 항목으로 한 화면 분량의 UTF-8 초안을 작성한다. 내용이 없으면 ‘없음’으로 표시한다.

```markdown
# 인계 메모
## 범위
작업 목표, 플랫폼과 문제 ID 또는 문제명, run_id, SQLite 경로
## 확인한 정보
사이트 공통 아이디와 문제별 아이디, 각각의 출처와 확인 상태
## 진행 상황
완료 사항, 현재 결론과 미확정 사항, 질문·가설·실험·증거 ID의 연결과 출처
## 작업 큐
우선순위와 순서, 작업 ID, 상태, 담당자, 다음 할 일 또는 보류 사유
## 남은 조건
시간과 요청 예산, 열린 자원 ID와 정리 담당자
```

## 파일 저장과 복원 검증

같은 작업 폴더에서 [handoff.py](../scripts/handoff.py)를 Python 3.9 이상으로 실행한다. `<script>`는 설치된 스킬의 스크립트 경로다. `<run_id>`는 소문자 영문 또는 숫자로 시작하고 소문자 영문·숫자·밑줄·하이픈으로 구성한 1~64자 식별자다. 실제 값으로 치환한다. `.context/`는 로컬 전용으로 두고 공유하거나 커밋하지 않는다.

1. **저장** 초안을 `.context/draft-<run_id>.md`에 쓴 뒤 `python "<script>" save <run_id> .context/draft-<run_id>.md`를 실행한다. 도구는 Markdown 본문을 SQLite에 추가하고 새 연결에서 같은 버전과 내용을 읽어 검증한다. 성공하면 `.context/handoffs/run-<run_id>.md`를 임시 파일로 교체하고 바이트를 대조한다. 이전 버전은 DB에 남는다.
2. **인계** 저장 성공을 확인하고 작업 폴더, `run_id`, `handoff_id`와 인계 파일 경로를 다음 채팅에 전달한다. 압축 후에도 이 위치 정보와 확인된 비밀 아닌 아이디를 남긴다.
3. **복원** 같은 작업을 재개할 때 `python "<script>" restore <run_id>`를 먼저 실행한다. 해당 실행의 최신 버전으로 인계 파일을 다시 만든다. 출력된 버전을 확인하고 파일을 읽는다. 원장의 현재 계정 정보, 작업 큐, 증거와 자원 상태를 대조한다. 유효한 아이디는 다시 묻지 않는다. 누락·충돌·만료가 있을 때만 필요한 항목을 확인한다.
4. **실패** 명령이 실패하거나 버전이 다르면 복원 완료로 처리하지 않는다. 남아 있는 파일과 원장 중 무엇을 읽을 수 있었는지, 어떤 정보가 빠졌는지 명시한다. 다른 실행의 기록으로 대체하지 않는다.

도구는 명령 실행 후 Markdown 저장·재조회·파일 복원을 자동으로 처리한다. 초안 작성과 개별 원장 표 갱신은 기록 담당자가 수행한다. 채팅 전환을 감지하는 기능은 없다.

저장소 루트에서 `python CTF/ctf-web/scripts/test_handoff.py -v`를 실행하면 임시 작업 폴더에서 별도 프로세스로 저장과 복원을 검증한다. 실제 작업 기록은 건드리지 않는다.
