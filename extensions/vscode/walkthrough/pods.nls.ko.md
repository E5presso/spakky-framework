## Pod 찾기

Spakky 사이드바의 **Pods** 뷰는 워크스페이스의 Pod를 보여줍니다:

```text
billing            apps · Pod 14개 · 문제 1개
  컨트롤러          2
  유스케이스        5 · 문제 1개
    SendInvoiceUseCase     UseCase · 문제 1개
      받는 Pod             3
      주입되는 곳          1
  리포지토리        3
audit              apps · Pod 9개
```

- **서비스**는 가장 가까운 `pyproject.toml`이 있는 폴더입니다.
- Pod 아래의 **받는 Pod**는 그 Pod가 주입받는 Pod이고, **주입되는 곳**은 그 Pod를 받는 생성자입니다. 누르면 그 줄이 열립니다.
- 뷰 제목의 플라스크 버튼으로 테스트와 예제에 선언한 Pod를 보이거나 숨깁니다.

**Spakky: Pod 찾기...**는 어디서든 Pod를 이름, 종류, 서비스로 찾아 엽니다.

상태 표시줄에는 Pod 수와 Spakky의 오류·경고 수가 나옵니다. 누르면 이 뷰가 열립니다.
