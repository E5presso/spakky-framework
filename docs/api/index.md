# API 레퍼런스

> 이 섹션은 각 패키지의 실제 공개 모듈을 mkdocstrings로 렌더링하는 참조 문서입니다.

이 섹션은 Spakky Framework의 모든 패키지에 대한 API 문서를 자동 생성하여 제공합니다.

소스 코드의 docstring을 기반으로 작성되며, 각 클래스·함수·데코레이터의 시그니처와 사용법을 확인할 수 있습니다.

## 코어

- [spakky](core/spakky.md) — DI 컨테이너, AOP, 부트스트랩
- [spakky-domain](core/spakky-domain.md) — DDD 빌딩 블록
- [spakky-auth](core/spakky-auth.md) — 인증/인가 공통 모델
- [spakky-data](core/spakky-data.md) — Repository, Transaction 추상화
- [spakky-event](core/spakky-event.md) — 이벤트 계약·발행·handler 제공자 검증
- [spakky-task](core/spakky-task.md) — 태스크 추상화
- [spakky-agent](core/spakky-agent.md) — runner, multimodal content/checkpoint, retrieval/memory, evaluation, pricing/telemetry 계약
- [spakky-tracing](core/spakky-tracing.md) — 분산 트레이싱 추상화
- [spakky-outbox](core/spakky-outbox.md) — Outbox 패턴
- [spakky-saga](core/spakky-saga.md) — 코리오그래피 사가 (`Fault`, `@on_fault`)
- [spakky-actuator](core/spakky-actuator.md) — Actuator 상태/정보 계약
- [spakky-cache](core/spakky-cache.md) — 애플리케이션 데이터 캐시 계약과 AOP 어노테이션

## 플러그인

- [spakky-logging](plugins/spakky-logging.md) — 구조화된 로깅
- [spakky-fastapi](plugins/spakky-fastapi.md) — FastAPI 통합
- [spakky-rabbitmq](plugins/spakky-rabbitmq.md) — RabbitMQ 통합
- [spakky-cryptography](plugins/spakky-cryptography.md) — 암호화, auth snapshot, password 검증 provider
- [spakky-policy](plugins/spakky-policy.md) — 정책 문서 기반 인가 평가기
- [spakky-oidc](plugins/spakky-oidc.md) — OIDC/OAuth bearer 인증 provider
- [spakky-oauth](plugins/spakky-oauth.md) — 외부 API 호출용 OAuth 2.0 client
- [spakky-openfga](plugins/spakky-openfga.md) — OpenFGA 관계 검사 인가 provider
- [spakky-typer](plugins/spakky-typer.md) — Typer CLI 통합
- [spakky-kafka](plugins/spakky-kafka.md) — Kafka 통합
- [spakky-mediator](plugins/spakky-mediator.md) — 선택적인 인프로세스 domain event consumer·dispatcher
- [spakky-sqlalchemy](plugins/spakky-sqlalchemy.md) — SQLAlchemy 통합
- [spakky-celery](plugins/spakky-celery.md) — Celery 통합
- [spakky-opentelemetry](plugins/spakky-opentelemetry.md) — TraceContext propagation과 privacy-safe Agent span 브릿지
- [spakky-grpc](plugins/spakky-grpc.md) — gRPC 통합
- [spakky-redis](plugins/spakky-redis.md) — Redis 캐시 백엔드
- [spakky-llm](plugins/spakky-llm.md) — logical routing, fallback/resilience/cache/media safety, provider/platform ports와 Google embedding
- [spakky-agui](plugins/spakky-agui.md) — AG-UI multimodal inbound와 SSE/HTTP/WebSocket/stdio 어댑터
- [spakky-a2a](plugins/spakky-a2a.md) — A2A multimodal inbound, AgentCard, task, delegation 어댑터
- [spakky-mcp](plugins/spakky-mcp.md) — 외부 MCP 서버 도구를 Agent run에 lazy search/call 도구로 연결하는 어댑터
