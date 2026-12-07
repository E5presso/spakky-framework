## Follow an event

The **Event Flow** panel shows what happens around the method under the cursor:

```text
PlaceOrderUseCase.execute
   └─ emits OrderPlaced
        ├─ ReserveStockHandler.reserve ── emits StockReserved
        └─ ChargeHandler.charge
              └─ when it gives up: @on_fault → RefundHandler.refund
```

- Open it with **Spakky: Show Event Flow Here**, from the editor's context menu, or from the lens above a handler.
- The panel follows the cursor: move to another handler and it redraws.
- A click on a step opens its line.

Above an event class, a CodeLens says who emits it and how many handlers receive it.
