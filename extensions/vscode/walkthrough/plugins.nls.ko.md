## 플러그인 추가하기

Spakky 사이드바의 **플러그인** 뷰는 프로젝트의 패키지를 보여줍니다:

```text
설치됨             3
  웹               1
    fastapi        16.0.0 · FastAPI controllers
추가 가능          28
  데이터           2
    sqlalchemy     SQLAlchemy repositories and transactions
```

- **추가 가능** 아래 행의 **+** 버튼은 그 플러그인으로 `spakky add`를 실행합니다. 설치된 플러그인의 휴지통 버튼은 `spakky remove`를 실행합니다.
- **Spakky: 플러그인 추가...**는 여러 개를 한 번에 추가합니다.
- 플러그인을 제거하면 `pyproject.toml`과 `.env.example`이 바뀝니다. 소스에 있는 그 플러그인의 import는 그대로 남고, 알림에서 그 import를 검색할 수 있습니다.

플러그인과 함께 들어온 코어 패키지는 플러그인을 제거해도 남습니다. 알림에 그 이름이 나옵니다.
