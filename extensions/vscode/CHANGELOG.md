# Changelog

Spakky VS Code 확장과 `spakky-analyzer`의 변경 내역입니다. 두 도구는 같은 버전으로 함께 릴리스하고, 프레임워크 패키지의 버전과는 따로 올립니다.

## 0.1.1

- VS Code Marketplace에 게시하는 첫 버전입니다. 기능은 0.1.0과 같습니다.

## 0.1.0

- 생성자 위 CodeLens와 hover로 어떤 Pod가 주입되는지, 그 이유를 보여줍니다.
- 주입할 Pod가 없거나 후보가 여럿인 곳, Pod 순환, 이벤트 순환을 진단으로 알립니다.
- **Pods** 뷰에서 프로젝트의 Pod를 stereotype별로 찾아봅니다.
- **Event Flow** 패널이 핸들러의 앞 단계와 뒤 단계, 실패했을 때 실행되는 `@on_fault` 핸들러를 보여줍니다.
- `spakky-analyzer events <폴더>`가 같은 이벤트 흐름을 JSON으로 냅니다.
