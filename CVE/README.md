# CVE 에이전트 스킬

## [web-evidence-review](web-evidence-review/SKILL.md)

자체 프로젝트의 로컬 자료를 바탕으로 화면 경로와 JS 번들의 연결, 인증 기록, 배포 전후의 차이를 검토합니다. 검토 결과와 진행 상태를 SQLite에 저장해 중단한 작업을 이어갈 수 있습니다.

[스킬 파일 전체 보기](web-evidence-review/) · [CVE 작업 브랜치](https://github.com/jiwonnii/agent-skills/tree/cve-agent-skill/CVE)

## [cve-evidence-review](cve-evidence-review/SKILL.md)

공개 CVE 권고문과 실제 배포본의 구성 요소 버전을 대조합니다. 검토를 중단해도 SQLite에 저장한 결과를 이어서 확인할 수 있습니다.

Codex에서 사용하려면 [스킬 폴더](cve-evidence-review/) 전체를 `~/.codex/skills/cve-evidence-review/`에 복사합니다. 결과 저장에는 Python 3의 기본 SQLite 모듈을 사용합니다. 로컬 화면이나 배포 파일을 직접 확인할 때는 해당 MCP 서버가 연결되어 있어야 합니다.

> $cve-evidence-review 첨부한 권고문과 B17의 배포 기록, SBOM을 비교해 영향 여부와 수정 배포 상태를 알려 줘.

[Playwright로 로컬 화면 확인하기](cve-evidence-review/references/playwright.md) · [REA로 배포 파일 식별하기](cve-evidence-review/references/rea.md)
