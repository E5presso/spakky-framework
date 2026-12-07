# 아키텍처 결정 기록 (ADR)

> 이 디렉토리는 Spakky Framework의 주요 아키텍처 의사결정을 기록합니다.

## ADR이란?

ADR은 소프트웨어 아키텍처에 영향을 미치는 **주요 설계 결정**을 구조화된 형식으로 기록한 문서입니다.
각 ADR은 결정의 맥락, 고려한 대안, 최종 선택과 그 근거를 포함합니다.

## 상태 정의

| 상태           | 의미                               |
| -------------- | ---------------------------------- |
| **Proposed**   | 제안됨 — 검토 및 논의 필요         |
| **Accepted**   | 채택됨 — 구현 진행                 |
| **Superseded** | 대체됨 — 새 ADR로 교체 (링크 포함) |
| **Deprecated** | 폐기됨 — 더 이상 유효하지 않음     |

## ADR 목록

| #                                         | 제목                                                      | 상태     | 날짜       |
| ----------------------------------------- | --------------------------------------------------------- | -------- | ---------- |
| [ADR-0001](0001-event-system-redesign.md) | 이벤트 시스템 재설계 — 단일 진입점, EventBus/EventTransport 분리, Outbox Seam | Accepted | 2026-03-06 |
| [ADR-0002](0002-outbox-plugin-architecture.md) | Outbox 플러그인 아키텍처 — 추상화와 구현체 분리 | Accepted | 2026-03-10 |
| [ADR-0003](0003-task-schedule-decorator-split.md) | @task / @schedule 데코레이터 분리 — 온디맨드 디스패치와 정기 실행 분리 | Accepted | 2026-03-15 |
| [ADR-0004](0004-distributed-tracing-architecture.md) | 분산 트레이싱 아키텍처 — `spakky-tracing` 코어 + OTel 플러그인 분리 | Accepted | 2026-03-15 |
| [ADR-0005](0005-merge-outbox-sqlalchemy-into-sqlalchemy.md) | Outbox SQLAlchemy 구현체를 spakky-sqlalchemy에 통합 | Accepted | 2026-03-15 |
| [ADR-0006](0006-move-outbox-to-core.md) | spakky-outbox를 core 패키지로 승격 | Accepted | 2026-03-15 |
| [ADR-0007](0007-spakky-saga-plan.md) | spakky-saga — 분산 트랜잭션 사가 오케스트레이션 코어 패키지 | Superseded ([ADR-0027](0027-choreography-saga-with-event-faults.md)) | 2026-04-13 |
| [ADR-0008](0008-type-safety-hardening.md) | 타입 안전성 강화 — pyrefly ignore 박멸과 구조적 개선 | Accepted | 2026-04-13 |
| [ADR-0009](0009-agentic-hexagonal-architecture.md) | Agentic Hexagonal Architecture — agent runtime 논의 보존 | Accepted | 2026-05-04 |
| [ADR-0010](0010-feature-contribution-policy.md) | Feature Contribution Policy — core feature별 plugin contribution 로딩 정책 | Accepted | 2026-05-05 |
| [ADR-0011](0011-auth-contribution-routing-boundary.md) | Auth Contribution Routing Boundary — 인증/인가 contribution routing 범위 경계 | Proposed | 2026-05-15 |
| [ADR-0012](0012-contribution-routing-policy.md) | Contribution 라우팅 정책 — 복수 contribution 탐지와 선택 정책 | Proposed | 2026-05-10 |
| [ADR-0013](0013-declarative-agent-loop-ownership.md) | 선언형 Agent — 루프 소유·프로토콜 중립 코어 (one-request 제한은 ADR-0017이 대체) | Accepted | 2026-06-24 |
| [ADR-0014](0014-ai-pr-review-auto-approval-policy.md) | AI PR 리뷰 자동 승인 정책 — provenance-bound exact-head receipt와 봇 formal Approve | Accepted | 2026-06-26 |
| [ADR-0015](0015-multi-provider-llm-official-sdk-adapters.md) | Multi-provider LLM official SDK adapters — provider-native SDK 경계 (routing 일부는 ADR-0016이 대체) | Accepted | 2026-08-22 |
| [ADR-0016](0016-operator-owned-model-catalog.md) | Operator-owned model catalog — opaque `model_ref`, route capability; multimodal/execution policy는 ADR-0021이 확장 | Accepted | 2026-08-22 |
| [ADR-0017](0017-bounded-iterative-agent-loop.md) | Bounded iterative model/tool loop — cost limit는 ADR-0020, content/checkpoint는 ADR-0021이 확장 | Accepted | 2026-08-23 |
| [ADR-0018](0018-typed-agent-output-and-context.md) | Typed agent output과 composed execution context — strict materialization, static/dynamic context, safe resume identity | Accepted | 2026-08-23 |
| [ADR-0019](0019-minimal-retrieval-runtime.md) | Minimal retrieval runtime — one `IRetriever`, classic context, agentic tool, optional vector/reranker seams | Accepted | 2026-08-23 |
| [ADR-0020](0020-agent-memory-evaluation-cost-telemetry.md) | Semantic memory, evaluation, pricing과 Agent telemetry — transcript separation, exact cost, body-free OTel bridge | Accepted | 2026-08-23 |
| [ADR-0021](0021-multimodal-model-content-and-llm-execution-policy.md) | Multimodal model content와 explicit LLM execution policy — media authority, fallback/cache/resilience, durable identity | Accepted | 2026-08-23 |

| [ADR-0022](0022-optional-domain-event-mediator-provider.md) | 로컬 domain event mediator의 명시적 플러그인 분리 | Accepted | 2026-10-28 |
| [ADR-0023](0023-live-per-run-signal-mailbox.md) | 실행별 신호 메일박스와 control·steering 두 차선 — 커밋 후 게시, 시작 시 1회 재생, 폴링 제거 | Accepted | 2026-11-08 |
| [ADR-0024](0024-subscriber-delivery-contract.md) | 구독자별 전달 계약(실패 격리·재시도·dead-letter·다시 넣기)과 멱등 소비, 메모리 통합 이벤트 구현체 | Accepted | 2026-11-14 |
| [ADR-0025](0025-application-custom-agent-events.md) | 애플리케이션 정의 Agent 이벤트 — 중립 `CustomEvent`, `ContextVar` 채널, adapter가 감싸는 병합 스트림 | Accepted | 2026-11-14 |
| [ADR-0026](0026-full-json-schema-2020-12-structured-output.md) | 구조화 출력과 도구 스키마의 JSON Schema 2020-12 전체 지원 — `jsonschema-rs` 검증, 공급자별 wire 사본 | Accepted | 2026-11-25 |
| [ADR-0027](0027-choreography-saga-with-event-faults.md) | 사가를 이벤트의 `Fault`와 `@on_fault` 핸들러로 다시 만들고 오케스트레이터 삭제 — 원인 사슬, `spakky-event` 전달 훅 | Accepted | 2026-12-07 |

## 새 ADR 작성 가이드

1. 다음 번호로 파일 생성: `NNNN-<slug>.md`
2. [ADR 템플릿](TEMPLATE.md)을 복사하여 작성
3. 위 목록에 항목 추가
4. PR 또는 커밋으로 제출
