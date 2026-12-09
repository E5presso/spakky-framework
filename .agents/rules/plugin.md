---
paths:
  - "plugins/**/*.py"
---

# 플러그인 개발 규칙

## 구조

```
plugins/spakky-<name>/
├── src/spakky/plugins/<name>/
│   ├── __init__.py
│   ├── main.py  ← initialize 함수 (엔트리 포인트)
│   └── spakky-plugin.toml  ← `spakky` CLI가 읽는 플러그인 정보
├── tests/{unit,integration}/
└── pyproject.toml
```

## main.py 패턴

```python
from spakky.core.application.application import SpakkyApplication

def initialize(app: SpakkyApplication) -> None:
    """Register Pods and Post-Processors for this plugin."""
    pass
```

## 의존성 방향

| 종류 | 최하위 의존 |
|------|-----------|
| UI (HTTP/CLI), 유틸리티 | `spakky` |
| 인프라 (ORM) | `spakky-data` |
| 트랜스포트 (MQ) | `spakky-event` |
| 태스크 브로커 (Celery) | `spakky-task` |

플러그인 → 다른 플러그인 직접 의존 **금지**. 절대 import(`spakky.plugins.x`)와 상대 cross-plugin import 모두 포함한다.

## pyproject.toml 필수 항목

```toml
[project.entry-points."spakky.plugins"]
spakky-<name> = "spakky.plugins.<name>.main:initialize"

[tool.pytest.ini_options]
markers = ["known_issue(reason): 알려진 버그"]
```

## spakky-plugin.toml

`spakky catalog`, `spakky add`, `.env.example`에 쓰는 정보다. entry point가 가리키는 모듈(`main.py`) 옆에 둔다. 모듈 폴더 안에 있어서 wheel에 함께 들어가고, `pyproject.toml`은 고치지 않는다. `core/*` 패키지도 같은 파일을 둔다(`category = "core"`).

```toml
schema = 1
category = "data"            # web, cli, data, messaging, security, observability, agent, other
needs_service = "redis"      # 시작할 때 연결하는 서버가 있을 때만
core = ["spakky-cache"]      # 애플리케이션 코드가 함께 import하는 코어 패키지
dependencies = []            # `spakky add`가 함께 넣고 `spakky remove`가 함께 빼는 그 밖의 패키지

[description]
en = "Redis backend for the application data cache"
ko = "애플리케이션 데이터 캐시의 Redis 백엔드"

[[env]]                      # `.env.example`에 적을 변수와 예시 값
name = "SPAKKY_REDIS__HOST"
example = "localhost"
# set = true                 # 기본값이 있어도 주석 없이 적을 때
```

- `description`은 `en`과 `ko`를 둘 다 적는다. `[env_note]`(`.env.example`의 그 구간 위에 적는 주석)도 `en`, `ko` 줄 목록이다.
- 배포 패키지 이름과 짧은 이름은 적지 않는다. `pyproject.toml`의 `[project] name`에서 읽는다.
- 변수가 필수인지는 적지 않는다. 설정 클래스에서 기본값이 없는 필드를 읽는다. 기본값이 없는 필드는 `[[env]]`에 예시 값과 함께 반드시 적는다.
- 이 파일, 설정 클래스의 필드, 패키지 목록을 고쳤으면 저장소 루트에서 `uv run python scripts/build_plugin_catalog.py`를 실행하고 `extensions/spakky-cli/plugins.json`을 함께 커밋한다. CI가 `--check`로 확인한다.

### 저장소 밖에서 만드는 플러그인

`spakky` CLI가 내려받는 목록은 PyPI에서 다음 두 조건을 모두 만족하는 프로젝트를 찾는다.

1. 배포 패키지 이름이 `spakky-`로 시작한다.
2. 최신 릴리스의 wheel에 `spakky.plugins` entry point가 있다.

`spakky-plugin.toml`을 넣으면 카테고리, 설명, 환경 변수가 목록에 나오고, 없으면 `[project] description`만 나온다. 저장소 밖의 플러그인은 `publisher`가 `community`이고 `category = "core"`를 쓸 수 없다. `[project] keywords`에 `spakky`를 넣기를 권한다. PyPI 검색에 쓰이는 값이고, 목록에 드는 조건은 아니다.

## 금지 사항

- `__init__.py`에 공개 API 직접 노출 금지
- `initialize`에서 동기 I/O 금지
- 다른 플러그인 직접 import 금지 (절대·상대 import 모두)
