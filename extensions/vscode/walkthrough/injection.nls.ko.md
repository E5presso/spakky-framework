## 주입되는 Pod 보기

Pod의 생성자 인자마다, 컨테이너가 주입하는 Pod를 에디터가 인자 뒤에 적습니다:

```python
@UseCase()
class SendInvoiceUseCase:
    def __init__(
        self,
        clock: IClock,              ← SystemClock
        mailers: list[IMailer],     ← IMailer Pod 2개 전부
        ledger: ILedger,            ← 후보 2개, 고를 수 없음
    ) -> None: ...
```

- 화살표 뒤의 이름을 **Ctrl/Cmd-클릭**하면 그 Pod가 열립니다.
- 인자에 **마우스를 올리면** 그 Pod를 고른 이유가 나옵니다: 후보가 하나뿐이거나, `@Primary`가 붙었거나, Pod 이름이 인자 이름과 같은 경우입니다.
- 인자에서 **구현으로 이동**을 실행하면 후보가 모두 나옵니다.

Pod 위에는 그 Pod가 주입되는 곳의 수가 CodeLens로 적힙니다: `pod: 3곳에 주입`.

인레이 힌트는 에디터 설정 `editor.inlayHints.enabled`가, CodeLens는 `editor.codeLens`가 켜져 있어야 보입니다. 설정 `spakky.injections.display`로 주입되는 Pod를 인자 윗줄의 CodeLens로 옮길 수 있습니다.
