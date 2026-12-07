## 분석기 설치

프로젝트의 `pyproject.toml`이 있는 폴더에서 실행하세요:

```bash
uv add --dev spakky-analyzer
```

확장은 `spakky-analyzer`를 이 순서로 찾습니다:

1. 설정 `spakky.languageServer.command`
2. 워크스페이스 폴더의 가상 환경 `.venv/bin/spakky-analyzer`
3. 확장에 들어 있는 실행 파일
4. `PATH`

Python 파일의 언어 상태(상태 표시줄에서 언어 이름 옆의 `{}`)에 서버가 실행 중인지 나옵니다. 실행 중이 아니면 **Spakky: 출력 보기**에 이유가 있습니다.
