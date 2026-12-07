## See which pod is injected

After each constructor parameter of a pod, the editor writes the pod the container injects:

```python
@UseCase()
class SendInvoiceUseCase:
    def __init__(
        self,
        clock: IClock,              ← SystemClock
        mailers: list[IMailer],     ← all 2 pods of IMailer
        ledger: ILedger,            ← 2 pods, none chosen
    ) -> None: ...
```

- **Ctrl/Cmd-click** the name after the arrow to open that pod.
- **Hover** the parameter to read why that pod was chosen: the only candidate, the `@Primary` one, or the one whose name equals the parameter name.
- **Go to Implementations** on the parameter lists every candidate.

Above a pod, a CodeLens says where it is injected: `pod: injected into 3 places`.

The hints need the editor setting `editor.inlayHints.enabled`, the CodeLens needs `editor.codeLens`. The setting `spakky.injections.display` moves the injected pod to a CodeLens above the parameter instead.
