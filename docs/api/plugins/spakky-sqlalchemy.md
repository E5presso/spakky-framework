# spakky-sqlalchemy

SQLAlchemy 통합 - ORM, Repository, Transaction, Outbox Contribution

`spakky-sqlalchemy`는 `spakky-data`의 Repository/Transaction 계약을 SQLAlchemy engine과
session으로 구현하는 플러그인입니다. 처음 사용하는 경우에는
[데이터베이스 가이드](../../guides/sqlalchemy.md)에서 도메인 Aggregate, ORM table,
Repository, `@Transactional()` UseCase를 한 흐름으로 확인하세요.

Outbox storage/table은 base plugin 본체가 아니라
`spakky.contributions.spakky.outbox` contribution으로 등록됩니다. `load_plugins(include=...)`
사용 시 `spakky-outbox`와 `spakky-sqlalchemy`가 모두 include set에 있어야 이
contribution이 로드됩니다. 설치 시에는 `spakky-outbox`를 별도로 추가하거나
`spakky-sqlalchemy[outbox]` extra를 사용하세요.

멱등 소비의 처리 기록 저장소는 `spakky.contributions.spakky.event` contribution으로
등록됩니다. `spakky-event`와 `spakky-sqlalchemy[event]`를 함께 설치하고 두 plugin을 모두
active 상태로 로드하면 `ProcessedEventTable`(`spakky_event_inbox`)과
`SqlAlchemyProcessedEventStore`, `AsyncSqlAlchemyProcessedEventStore`가 등록됩니다.

Agent state/signal/evidence persistence도 base plugin 본체가 아니라
`spakky.contributions.spakky.agent` contribution으로 등록됩니다. Durable `@Agent`
execution을 운영에서 사용하려면 `spakky-agent`와 `spakky-sqlalchemy[agent]`를
함께 설치하고 두 plugin을 모두 active 상태로 로드해야 합니다. 이 contribution은
`SqlAlchemyAgentStateRepository`, `SqlAlchemyAgentSignalRepository`,
`SqlAlchemyAgentEvidenceRepository`, `SqlAlchemyAgentTaskStore`(`ITaskStore`)와
`AgentStateTable`, `AgentSignalTable`, `AgentEvidenceTable`,
`AgentEvidenceOriginTable`, `AgentConversationTurnTable`을 등록합니다. 운영용 in-memory fallback은 제공하지 않습니다.

## 메인

::: spakky.plugins.sqlalchemy.main
    options:
      show_root_heading: false

## 설정

::: spakky.plugins.sqlalchemy.common.config
    options:
      show_root_heading: false

## ORM

::: spakky.plugins.sqlalchemy.orm.table
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.orm.schema_registry
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.orm.error
    options:
      show_root_heading: false

## 영속성

::: spakky.plugins.sqlalchemy.persistency.repository
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.persistency.transaction
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.persistency.session_manager
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.persistency.connection_manager
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.persistency.error
    options:
      show_root_heading: false

## Outbox

::: spakky.plugins.sqlalchemy.contributions.outbox
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.outbox.storage
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.outbox.table
    options:
      show_root_heading: false

## 멱등 소비 처리 기록

::: spakky.plugins.sqlalchemy.contributions.event
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.event.store
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.event.table
    options:
      show_root_heading: false

## Agent Persistence

::: spakky.plugins.sqlalchemy.contributions.agent
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.agent.repository
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.agent.table
    options:
      show_root_heading: false

## 에러

::: spakky.plugins.sqlalchemy.error
    options:
      show_root_heading: false

## 추가 모듈

::: spakky.plugins.sqlalchemy.agent.error
    options:
      show_root_heading: false

::: spakky.plugins.sqlalchemy.common.constants
    options:
      show_root_heading: false
