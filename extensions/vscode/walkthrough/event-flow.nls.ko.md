## 이벤트 따라가기

**Event Flow** 패널은 커서가 있는 메서드의 앞뒤에서 일어나는 일을 보여줍니다:

```text
PlaceOrderUseCase.run
   └─ OrderPlaced 발행
        ├─ ReserveStockHandler.reserve ── StockReserved 발행
        └─ ChargeHandler.charge
              └─ 실패하면: @on_fault → RefundHandler.refund
```

- **Spakky: 여기의 이벤트 흐름 보기** 명령, 에디터의 컨텍스트 메뉴, 핸들러 위의 CodeLens로 엽니다.
- 패널은 커서를 따라옵니다. 다른 핸들러로 옮기면 다시 그립니다.
- 단계를 누르면 그 줄이 열립니다.

이벤트 클래스 위의 CodeLens에는 그 이벤트를 발행하는 곳의 수와 받는 핸들러의 수가 적힙니다.
