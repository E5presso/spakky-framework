# spakky-language-server

Spakky 프로젝트의 Pod 의존 관계와 이벤트 흐름을 에디터에 보여주는 언어 서버입니다. 코드를 실행하지 않고 `ast`로 읽습니다.

LSP(Language Server Protocol)로 말하므로 에디터에 묶이지 않습니다. VS Code와 그 포크(Cursor 등)는 `extensions/vscode`의 확장이 이 서버를 띄웁니다.

```bash
pip install spakky-language-server
spakky-language-server   # 표준 입출력으로 LSP를 주고받습니다
```

## 에디터에서 보이는 것

| 기능 | LSP 요청 | 내용 |
|------|----------|------|
| 주입될 Pod로 이동 | `textDocument/implementation`, `textDocument/references` | 생성자 인자에서 그 인자에 주입될 Pod 선언으로, Pod 선언에서 그 Pod가 주입되는 인자로 이동합니다. |
| 이벤트 발행과 핸들러 사이 이동 | 같은 요청 | `send(...)`·`publish(...)`·`add_event(...)` 줄에서 그 이벤트를 받는 `@on_event` 메서드로, 핸들러에서 발행 줄로 이동합니다. |
| CodeLens | `textDocument/codeLens` | Pod 선언 위에 "주입되는 곳 N개", 생성자 인자 위에 "인자 ← 주입될 Pod", 발행 줄 위에 "받는 핸들러 N개", 핸들러 위에 "실패하면 되돌리는 핸들러 N개"를 붙입니다. |
| 경고 | `textDocument/publishDiagnostics` | 후보 Pod가 여럿인데 `@Primary`가 없는 인자, 제공하는 Pod가 없는 인자, Pod 순환 의존, 이벤트 순환, 받는 핸들러가 없는 이벤트를 표시합니다. |
| Pod 목록 | `spakky/pods` | 모든 Pod와 각 Pod가 받는 것, 주입되는 곳을 돌려줍니다. |
| 흐름 미리보기 | `spakky/eventflow/focus` | 한 줄이 속한 핸들러의 앞뒤 흐름, 되돌리는 순서, 순환을 돌려줍니다. |

## Pod를 고르는 규칙

`ApplicationContext`가 후보를 고르는 순서를 따릅니다.

1. 인자 타입과 같거나 그 타입을 상속한 Pod가 후보입니다.
2. 후보가 하나면 그 Pod입니다.
3. 후보 중 `@Primary`가 하나면 그 Pod입니다.
4. Pod의 `name=`이 인자 이름과 같은 후보가 하나면 그 Pod입니다.
5. 그 밖에는 고를 수 없으므로 오류로 표시합니다.

`Annotated[T, Qualifier(...)]`는 실행해야 알 수 있으므로 후보만 보여줍니다. `list[T]`·`tuple[T, ...]`·`dict[str, T]`는 후보 전부가 주입됩니다. 타입이 워크스페이스 밖(설치된 패키지)에 선언돼 있으면 "워크스페이스 밖에서 제공"으로 표시하고 경고하지 않습니다.
