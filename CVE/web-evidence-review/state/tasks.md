# SQLite 작업 처리

검토 대상의 작업 폴더에서 Python으로 스킬의 `scripts/work.py`를 실행한다. 동작 이름은 첫 인수로, 아래 필드는 표준 입력으로 JSON 객체 하나에 담아 전달한다. 입력 형식이 필요할 때만 해당 동작 뒤에 `--example`을 붙인다.

1. 새 검토는 `start`에 question, scope, tasks를 준다. scope에 환경·빌드·자료 목록을 담는다. 작업마다 id, refs, version을 지정한다. id는 행 번호 대신 고정 식별자, refs는 파일과 줄 위치, version은 입력 버전이다. 반환된 run을 유지한다. 재개라면 이 단계를 건너뛴다.
2. `next`에 run을 주고 반환된 한 건만 검토한다. wait이면 다른 작업자의 저장을 기다린다. paused이면 중단하고 done 또는 partial이면 보고 단계로 간다.
3. `finish`에 run, id, owner, result를 준다. result에는 판정과 출처를 넣는다. 커밋을 확인한 뒤 2단계로 돌아간다. 점유가 만료됐으면 이전 결과를 버린다. 오래 걸리면 `renew`로 점유를 연장한다.

필수 자료를 읽을 수 없으면 result 대신 reason과 state를 보낸다. 자료 부족은 blocked, 일시 오류는 retry, 복구할 수 없는 오류는 failed다. 저장 자체가 실패하면 멈추고 오류를 알린다.
