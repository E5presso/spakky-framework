# spakky-analyzer

이 패키지는 0.3.0부터 [`spakky-cli`](https://pypi.org/project/spakky-cli/)로 이름이 바뀌었습니다. 실행 파일 이름도 `spakky-analyzer`에서 `spakky`로 바뀌었습니다.

PyPI는 프로젝트 이름을 바꾸는 기능이 없습니다. 그래서 `spakky-analyzer` 0.3.0은 코드 없이 `spakky-cli`에 의존하기만 합니다. `spakky-analyzer`를 설치하면 `spakky-cli`가 함께 설치되고, `spakky` 실행 파일이 생깁니다. `spakky-analyzer`라는 실행 파일은 더 이상 생기지 않습니다.

## 옮기는 방법

```bash
uv remove --dev spakky-analyzer
uv add --dev spakky-cli
```

- 스크립트와 CI에서 `spakky-analyzer pods`를 `spakky pods`로, `spakky-analyzer events`를 `spakky events`로 바꿉니다.
- VS Code 설정 `spakky.languageServer.command`에 `spakky-analyzer` 경로를 적어 두었다면 `spakky` 경로로 바꿉니다.

사용법은 [`spakky-cli`의 README](https://github.com/E5presso/spakky-framework/tree/main/extensions/spakky-cli)와 [개발 도구 가이드](https://framework.spakky.com/guides/developer-tools/)에 있습니다.

이 이름으로는 0.3.0 뒤에 새 버전이 나오지 않습니다.
