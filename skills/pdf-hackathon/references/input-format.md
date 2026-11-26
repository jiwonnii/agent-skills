# 입력 형식

`assets/example-project.json`을 복사해 내용을 바꾼다. 텍스트는 HTML 없는 일반 문자열이며 줄바꿈은 `\n`이다.

## 최상위

- `title`, `subtitle`: 표지 제목과 목표. 제목은 짧게 작성한다.
- `document_label`: 문서 종류. 기본 `HACKATHON PROJECT PLAN`.
- `team`, `version`, `date_label`: 실제 값 또는 `미정`. 날짜를 자동 생성하지 않는다.
- `assumptions`: 가정 문자열 배열.
- `overview`: `summary` 문자열, `facts` 2열 행 배열, `outcome` 문자열. 항상 첫 본문이다.
- `sections`: `title`, `blocks`를 가진 장 배열. `placement: "after_schedule"`인 장만 일정 뒤로 간다.
- `sources`: 출처 객체 배열(선택). 있으면 문서 맨 뒤에 참고자료 장을 생성한다. 기존 입력은 이 필드 없이도 동작한다.
- `schedule`: `total_hours` 양수, `label` 문자열(선택), `tasks` 배열.
- `page_size`: `A4`(기본) 또는 `LETTER`.

## 블록

```json
{"type":"paragraph", "text":"설명 문단"}
{"type":"heading", "text":"소제목"}
{"type":"callout", "title":"핵심 결정", "text":"강조할 내용"}
{"type":"table", "caption":"표 제목", "headers":["항목","내용"], "rows":[["입력","회의 메모"]], "widths":[1,3]}
{"type":"flow", "steps":["입력","정리","검증","결과"]}
```

표 `widths`는 양수 비율이며 헤더 개수와 같다. 생략하면 균등하다. 보통 2~5열을 사용한다. 흐름은 최대 5단계이며 라벨을 짧게 쓴다.

새 입력은 설명에 `paragraph`를 사용하고 비교·일정은 `table`로 작성한다. 글머리표를 쓰는 `bullets` 블록은 새로 만들지 않는다. 기존 입력과의 호환을 위해 `bullets`는 계속 읽되 PDF와 Markdown에서는 기호 없는 개별 문단으로 출력한다. 제목·소개 문구에도 문체 규칙을 적용하며 쉼표로 행동을 연속 나열하지 않는다.

## 출처와 서비스 비교

유사 서비스 비교는 개요 뒤의 `sections`에 일반 `table` 블록으로 작성한다. 예를 들어 열은 `서비스·핵심 경험`, `공식 확인 기능 [S1]`, `제안 차별점`, `MVP 증거`로 구성한다. 본문·표에 [S1]처럼 출처 ID를 표기하고, 같은 ID를 `sources`에 등록한다.

```json
{"id":"S1", "title":"실제로 열어 확인한 자료 제목", "publisher":"발행 주체", "url":"https://example.org/product", "accessed_at":"2026-11-25", "supports":"본문에서 이 자료로 뒷받침하는 내용"}
```

위 주소·날짜는 입력 형식 예시이며 실제 기획서의 근거로 쓰지 않는다. 웹 출처에는 http/https 직접 URL을 넣는다. 사용자 제공 자료는 `url` 대신 `location`에 실제 파일명·쪽 등 확인 위치를 적는다. 둘 중 하나만 사용한다. `accessed_at`은 실제 확인일이며 `id`는 문서 안에서 고유하다. PDF의 URL은 클릭 가능한 링크, Markdown에서는 제목 링크로 출력된다. 기존 본문의 모든 `[S숫자]` 참조가 출처 목록에 있는지 검사한다.

## 작업

```json
{"id":"W01","title":"MVP 범위 확정","owners":["기획"],"start":0,"end":1,"depends_on":[],"deliverable":"요구사항 1쪽","done":"필수 흐름과 제외 범위 합의"}
```

`owners`는 고유한 사람·역할 식별자다. 여러 사람을 `개발`로 합치지 않는다. 산출물 단위로 작업을 나눈다. PDF의 WBS와 타임라인, Markdown에 같은 데이터가 반영된다.

```powershell
python -X utf8 scripts/build_pdf.py --input assets/example-project.json --output output/example.pdf --source output/example.md
```

검증만 할 때는 `--validate-only`를 사용하고 `--output`은 생략한다. 기본 폰트가 없으면 `--font-regular <path.ttf> --font-bold <path.ttf>`를 지정한다. 단일 표 행이 한 페이지보다 길거나 표지가 넘치면 내용을 줄여 재생성한다.
