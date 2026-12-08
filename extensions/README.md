# extensions

Spakky 프레임워크 전용 개발 도구를 두는 곳입니다. `core/`와 `plugins/`는 애플리케이션이 실행 중에 쓰는 패키지이고, `extensions/`는 개발자가 코드를 쓰는 동안 터미널과 에디터에서 쓰는 패키지입니다.

| 경로 | 언어 | 하는 일 |
|------|------|---------|
| `spakky-cli/` | Rust | 명령줄 도구 `spakky`입니다. 프로젝트를 만들고(`spakky init`), 플러그인을 넣고 빼고(`spakky add`, `spakky remove`), 클래스와 테스트를 만들고(`spakky generate`), 애플리케이션과 테스트를 실행하고(`spakky run`, `spakky test`), 컨테이너 이미지를 만들고(`spakky image`), Pod 의존 관계와 이벤트 흐름과 엔드포인트를 분석해 줄 단위 진단(`spakky check`), JSON(`spakky pods`, `spakky events`, `spakky routes`, `spakky info`), LSP(`spakky serve`)로 답합니다. 에디터 확장은 이 서버를 씁니다. PyPI에 `spakky-cli`로 올립니다(`uv add --dev spakky-cli`). |
| `spakky-analyzer/` | — | `spakky-cli`의 옛 PyPI 이름입니다. PyPI는 프로젝트 이름을 바꿀 수 없어서, 코드 없이 `spakky-cli`에 의존하기만 하는 0.3.0을 이 이름으로 한 번 올립니다. 그 뒤로는 버전을 올리지 않습니다. |
| `vscode/` | TypeScript | `spakky` 실행 파일을 함께 넣어 띄우고 결과를 보여주는 VS Code 확장입니다. 플랫폼마다 `.vsix`를 따로 만들어 GitHub Release, VS Code Marketplace, Open VSX에 올립니다. |

## 에디터를 더할 때

분석과 판단은 모두 `spakky-cli`에 있습니다. 프로젝트를 만들거나 코드를 만드는 명령도 에디터에서는 `spakky`를 실행해 `--json` 출력을 읽으면 됩니다. 애플리케이션을 띄우거나 디버그할 때는 `spakky run --print --json`이 내는 명령(`program`, `args`, `env_file`, `directory`, `module`, `module_args`)을 쓰고, 엔드포인트 목록은 `spakky routes --json`에서 읽습니다. 새 에디터를 지원하려면 그 에디터의 LSP 클라이언트 설정만 `extensions/<에디터>/`에 추가합니다.

- 표준 LSP 요청(`textDocument/implementation`, `textDocument/references`, `textDocument/codeLens`, 진단)은 클라이언트 코드 없이 동작합니다.
- CodeLens를 누르면 실행되는 `spakky.showLocations`, `spakky.showEventFlow`와 서버 알림 `spakky/analyzed`, 커스텀 요청 `spakky/pods`, `spakky/eventflow/focus`는 에디터마다 화면에 붙이는 코드가 필요합니다. 형식은 `spakky-cli/README.md`에 있습니다.

## 버전과 배포

두 도구는 프레임워크 패키지가 아니라 개발을 돕는 도구라서 프레임워크의 통합 버전을 따르지 않습니다. 둘이 같은 버전을 쓰고(`spakky-cli/Cargo.toml`, `spakky-cli/pyproject.toml`, `vscode/package.json`), 버전은 PR에서 직접 올립니다. 빌드와 게시는 `.github/workflows/release-tools.yml`이 하고, PR 검사는 `.github/workflows/ci.yml`의 `extensions` job들이 합니다. 릴리스 방법과 처음 게시하기 전에 저장소 소유자가 할 일은 `CONTRIBUTING.md`의 "개발 도구의 릴리스"에 있습니다.
