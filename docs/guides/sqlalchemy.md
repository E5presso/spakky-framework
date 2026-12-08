# 데이터베이스 (SQLAlchemy)

> `spakky-data` 계약을 SQLAlchemy table, repository, transaction으로 구현하는 방법을 설명합니다.

`spakky-data`는 Repository와 Transaction의 추상 계약을 제공합니다. 실제 SQLAlchemy
engine, session, table mapping, repository 구현체는 `spakky-sqlalchemy` 플러그인이
등록합니다.

일반적인 데이터 접근 흐름은 다음과 같습니다.

1. 도메인 Aggregate를 정의합니다.
2. `AbstractMappableTable[T]`와 `@Table(T)`로 SQLAlchemy table을 도메인에 매핑합니다.
3. `AbstractAsyncGenericRepository[T, ID]` 또는 `AbstractGenericRepository[T, ID]`를
   상속한 Repository Pod를 등록합니다.
4. Command UseCase에 Repository를 주입하고 `@Transactional()`을 붙입니다.
5. 복잡한 조회는 Repository에 메서드를 추가하지 않고 QueryUseCase에서 SQLAlchemy session을
   직접 사용합니다.

---

## 설치

```bash
pip install spakky-data spakky-sqlalchemy
```

Spakky extras를 사용한다면 다음처럼 설치할 수 있습니다.

```bash
pip install spakky[sqlalchemy]
```

PostgreSQL 예제를 그대로 따라간다면 driver까지 포함하는 extra를 쓰면 됩니다.

```bash
pip install "spakky[database-postgres]"
```

---

## 설정

연결·세션·풀 설정은 `SQLAlchemyConnectionConfig`가 `SPAKKY_SQLALCHEMY__` 접두사로 읽습니다.
비동기 지원 여부는 상위 `spakky-data`의 `DataConfig`가 소유하는 공통 설정입니다.

```bash
export SPAKKY_SQLALCHEMY__CONNECTION_STRING="postgresql+psycopg://user:pass@localhost/mydb"
export SPAKKY_SQLALCHEMY__ECHO="false"
export SPAKKY_SQLALCHEMY__AUTOCOMMIT="true"
export SPAKKY_DATA__SUPPORT_ASYNC_MODE="true"
```

주요 설정은 다음과 같습니다. 전체 field는 [`spakky-sqlalchemy` API Reference](../api/plugins/spakky-sqlalchemy.md)의 `SQLAlchemyConnectionConfig`를 기준으로 확인합니다.

| 환경변수 | 의미 | 기본값 |
| --- | --- | --- |
| `SPAKKY_SQLALCHEMY__CONNECTION_STRING` | SQLAlchemy database URL | 필수 |
| `SPAKKY_SQLALCHEMY__SYNC_CONNECTION_STRING` | 동기 `ConnectionManager`만 쓰는 database URL. 생략하면 `CONNECTION_STRING`을 사용 | 없음 |
| `SPAKKY_SQLALCHEMY__ECHO` | SQL statement logging | `false` |
| `SPAKKY_SQLALCHEMY__ECHO_POOL` | pool checkout/checkin logging | `false` |
| `SPAKKY_SQLALCHEMY__POOL_SIZE` | persistent pool connection 수 | `5` |
| `SPAKKY_SQLALCHEMY__POOL_MAX_OVERFLOW` | pool size 초과 허용 connection 수 | `10` |
| `SPAKKY_SQLALCHEMY__POOL_TIMEOUT` | pool 고갈 시 대기 시간(초) | `30.0` |
| `SPAKKY_SQLALCHEMY__POOL_RECYCLE` | connection recycle 초, `-1`은 비활성 | `-1` |
| `SPAKKY_SQLALCHEMY__POOL_PRE_PING` | checkout 전 liveness check | `false` |
| `SPAKKY_SQLALCHEMY__ASYNC_POOL_MODE` | 비동기 엔진의 pool 방식. `queue` 또는 `null`(`NullPool`) | `queue` |
| `SPAKKY_SQLALCHEMY__SESSION_AUTOFLUSH` | query 전 pending change flush | `true` |
| `SPAKKY_SQLALCHEMY__SESSION_EXPIRE_ON_COMMIT` | commit 후 ORM object expire | `true` |
| `SPAKKY_SQLALCHEMY__AUTOCOMMIT` | transaction context 종료 시 자동 commit | `true` |
| `SPAKKY_DATA__SUPPORT_ASYNC_MODE` | Data Aspect와 provider의 공통 비동기 지원 여부 | `true` |

`postgresql+psycopg://` URL은 `psycopg` driver가 필요합니다. `spakky[database]`와
`spakky[sqlalchemy]`는 특정 DB driver를 강제로 설치하지 않습니다. PostgreSQL을 쓴다면
`spakky[database-postgres]`를 선택하거나 프로젝트 의존성에 `psycopg[binary]`를 직접 추가하세요.
`spakky-sqlalchemy`는 `sqlalchemy[asyncio]`를 의존성으로 두므로 SQLAlchemy asyncio 확장이 요구하는
`greenlet`은 따로 설치하지 않아도 됩니다. URL이 가리키는 driver가 없으면 애플리케이션 시작이
`ModuleNotFoundError: No module named 'psycopg'`처럼 빠진 모듈 이름을 담은 오류로 실패합니다.

`POOL_SIZE`, `POOL_MAX_OVERFLOW`, `POOL_TIMEOUT`은 URL의 기본 pool 클래스가 받는 것만 엔진에 넘깁니다.
파일 SQLite와 PostgreSQL은 `QueuePool`을 쓰므로 셋 다 적용됩니다. 인메모리 SQLite는 다릅니다.
`sqlite:///:memory:`는 `SingletonThreadPool`이라 `POOL_SIZE`만 적용되고,
`sqlite+aiosqlite:///:memory:`는 `StaticPool`이라 셋 다 적용되지 않습니다.

애플리케이션은 플러그인을 로드한 뒤 도메인, ORM table, Repository, UseCase가 들어 있는
패키지를 scan해야 합니다.

```python
from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext

import apps

app = (
    SpakkyApplication(ApplicationContext())
    .load_plugins()
    .scan(apps)
    .start()
)
```

`SPAKKY_DATA__SUPPORT_ASYNC_MODE=false`이면 Data의 `AsyncTransactionalAspect`와
SQLAlchemy의 `AsyncConnectionManager`, `AsyncSessionManager`,
`AsyncTransaction`, `AsyncSqlAlchemyOutboxStorage`가 등록되지 않습니다. async driver를
쓰지 않는 서비스에서는 false로 둘 수 있고, async Repository를 쓰는 서비스에서는 true가
필요합니다. 이전 `SPAKKY_SQLALCHEMY__SUPPORT_ASYNC_MODE`는 제거됐으므로
기존 배포 환경변수도 Data의 공통 변수로 변경해야 합니다.

### 여러 event loop에서 비동기 엔진 사용

HTTP와 ApplicationContext background service처럼 같은 `AsyncConnectionManager`를
서로 다른 event loop가 사용하면 `SPAKKY_SQLALCHEMY__ASYNC_POOL_MODE=null`을 설정합니다.

```bash
export SPAKKY_SQLALCHEMY__ASYNC_POOL_MODE="null" # queue(기본) 또는 null
```

- `null` 모드는 SQLAlchemy `NullPool`을 씁니다. checkout마다 연결을 만들고 반환할 때 닫으므로 loop에 묶인 연결을
  다른 loop와 공유하지 않습니다. 이 모드에서는 `POOL_SIZE`, `POOL_MAX_OVERFLOW`, `POOL_TIMEOUT`이 비동기 엔진에
  적용되지 않습니다. 동시 연결 상한은 DB 서버나 외부 pooler에서 제한합니다.
- `null` 모드의 `AsyncConnectionManager`는 `start_async()`에서 한 번 연결해 dialect의 최초 연결 초기화를 마치고,
  `stop_async()`에서 엔진을 dispose합니다. manager를 직접 구성하는 코드도 `await manager.start_async()`를 먼저 호출합니다.
- 기본 `queue` 모드는 단일 loop용 bounded pool입니다. 이 모드에서는 `start_async()`/`stop_async()`가 연결을 열거나
  닫지 않으므로, 연결을 사용한 loop에서 `dispose()`를 호출합니다.
- 동기 `ConnectionManager`의 pool 설정은 `ASYNC_POOL_MODE`와 무관합니다.

### 별도 동기 driver URL

`SPAKKY_SQLALCHEMY__SYNC_CONNECTION_STRING`은 `ConnectionManager`에만 적용됩니다. 생략하면 `CONNECTION_STRING`을
그대로 씁니다. `postgresql+psycopg`처럼 driver 하나가 동기와 비동기를 모두 지원하면 설정할 필요가 없습니다.
SQLite에서는 `CONNECTION_STRING`을 `sqlite+aiosqlite:///...`, `SYNC_CONNECTION_STRING`을 같은 파일의
`sqlite+pysqlite:///...`로 지정하면 비동기와 동기 코드를 함께 쓸 수 있습니다.

---

## 도메인 Aggregate

Repository는 도메인 Aggregate의 영속화 전용 포트입니다. 아래 예제의 `User`는
`spakky-domain`의 `AbstractAggregateRoot`를 상속합니다.

```python
from typing import Self
from uuid import UUID

from spakky.core.common.mutability import Immutable
from spakky.core.utils.uuid import uuid7
from spakky.domain.models.aggregate_root import AbstractAggregateRoot


class User(AbstractAggregateRoot[UUID]):
    username: str
    email: str
    password_hash: str

    @classmethod
    def next_id(cls) -> UUID:
        return uuid7()

    @classmethod
    def create(cls, username: str, email: str, password_hash: str) -> Self:
        return cls(
            uid=cls.next_id(),
            username=username,
            email=email,
            password_hash=password_hash,
        )

    def validate(self) -> None:
        return
```

---

## ORM 테이블 매핑

도메인 Aggregate와 DB table 사이의 변환은 `AbstractMappableTable[T]`가 담당합니다.
`@Table(User)`는 table을 `SchemaRegistry`에 등록하므로 Repository가 도메인 타입만으로
table을 찾을 수 있습니다.

```python
from datetime import datetime
from typing import Self
from uuid import UUID

from sqlalchemy import DateTime, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from spakky.plugins.sqlalchemy.orm.table import AbstractMappableTable, Table


@Table(User)
class UserTable(AbstractMappableTable[User]):
    __tablename__ = "users"

    uid: Mapped[UUID] = mapped_column(Uuid(), primary_key=True)
    version: Mapped[UUID] = mapped_column(Uuid(), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(True), nullable=False)
    username: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    email: Mapped[str] = mapped_column(String(255), nullable=False, unique=True)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    @classmethod
    def from_domain(cls, domain: User) -> Self:
        return cls(
            uid=domain.uid,
            version=domain.version,
            created_at=domain.created_at,
            updated_at=domain.updated_at,
            username=domain.username,
            email=domain.email,
            password_hash=domain.password_hash,
        )

    def to_domain(self) -> User:
        return User(
            uid=self.uid,
            version=self.version,
            created_at=self.created_at,
            updated_at=self.updated_at,
            username=self.username,
            email=self.email,
            password_hash=self.password_hash,
        )
```

도메인 매핑이 없는 인프라 table은 `AbstractTable`을 직접 상속합니다. 예를 들어 Outbox
table은 도메인 Aggregate Repository의 대상이 아니므로 mappable table로 만들지 않습니다.

---

## Repository 구현

`spakky-data`의 `IAsyncGenericRepository`는 계약이고, `spakky-sqlalchemy`의
`AbstractAsyncGenericRepository`는 그 계약을 SQLAlchemy session으로 구현한 기본 클래스입니다.

```python
from uuid import UUID

from spakky.data.stereotype.repository import Repository
from spakky.plugins.sqlalchemy.persistency.repository import (
    AbstractAsyncGenericRepository,
    AbstractGenericRepository,
)


@Repository()
class UserRepository(AbstractGenericRepository[User, UUID]):
    pass


@Repository()
class AsyncUserRepository(AbstractAsyncGenericRepository[User, UUID]):
    pass
```

기본 Repository는 다음 연산만 제공합니다.

| 메서드 | 용도 |
|--------|------|
| `get(id)` | ID로 Aggregate 조회, 없으면 `EntityNotFoundError` |
| `get_or_none(id)` | ID로 Aggregate 조회, 없으면 `None` |
| `contains(id)` | ID 존재 여부 확인 |
| `range(ids)` | ID 목록으로 여러 Aggregate 조회 |
| `save(aggregate)` | Aggregate 저장 |
| `save_all(aggregates)` | 여러 Aggregate 저장 |
| `delete(aggregate)` | Aggregate 삭제 |
| `delete_all(aggregates)` | 여러 Aggregate 삭제 |

`find_by_email`, `search_by_status` 같은 조회 메서드는 Repository에 추가하지 않습니다.
Repository는 Aggregate 저장소 역할만 하고, 조회 모델은 QueryUseCase에서 별도로 다룹니다.

---

## 낙관적 lock

`AbstractMappableTable[T]`의 `T`가 `AbstractAggregateRoot`이고 table에 `version` column이
있으면, 그 column이 SQLAlchemy mapper의 `version_id_col`로 자동 설정됩니다
(`version_id_generator=False`). 별도 설정은 필요 없습니다.

Aggregate는 비즈니스 필드가 바뀔 때마다 `version`을 새로 만들고, 불러올 때의 version은
`persisted_version`으로 기억합니다. Repository의 `save`/`save_all`/`delete`/`delete_all`은
이 값을 사용합니다.

1. `persisted_version`을 담은 table 객체로 `merge()`합니다. 저장된 행의 version과 다르면 여기서 충돌입니다.
2. 병합된 객체에 Aggregate의 새 `version`을 기록하고 `flush()`합니다. `UPDATE ... WHERE version = <불러온 version>`이 0행이면 충돌입니다.
3. 충돌은 `VersionConflictError`로 올라옵니다. 성공하면 `aggregate.mark_persisted()`가 호출되어 같은 인스턴스를 다시 변경·저장할 수 있습니다.

```python
from spakky.data.persistency.repository import VersionConflictError

try:
    await user_repo.save(user)
except VersionConflictError:
    ...  # 다시 조회해 재시도하거나 호출자에게 충돌을 알립니다
```

알아 둘 점:

- `to_domain()`은 저장된 `version`을 그대로 생성자에 넘겨야 합니다. 넘기지 않으면 매번 새 version이 만들어져 모든 저장이 충돌합니다.
- 조회하지 않고 이미 존재하는 `uid`로 새로 만든 Aggregate를 `save`하면 덮어쓰지 않고 `VersionConflictError`가 발생합니다.
- `save_all`/`delete_all`의 일괄 `flush()`에서 난 충돌은 어느 행인지 SQLAlchemy가 알려 주지 않으므로, 오류 인자에 대상 `uid` 전체가 담깁니다.
- `mark_persisted()`는 `flush()` 직후 호출됩니다. 이후 트랜잭션이 rollback되면 그 인스턴스는 버리고 다시 조회하세요.
- 자동 잠금은 `version` 컬럼의 Python 타입이 `UUID`일 때만 적용됩니다. 문자열이나 정수 등 다른 타입의 `version` 컬럼은 프레임워크가 건드리지 않으며 잠금도 걸리지 않습니다. `version_id_col`과 SQLAlchemy의 `version_id_generator`를 직접 선언한 테이블은 SQLAlchemy의 동작을 그대로 따르고, 충돌은 똑같이 `VersionConflictError`로 보고됩니다.
- `save_all()`과 `delete_all()`에 같은 인스턴스를 여러 번 넣으면 한 번만 처리합니다.
- 조회한 뒤 변경한 집합체를 `spakky.core.common.mutability.replace()`로 복사하면 복사본은 읽어 온 버전을 잃습니다. 원래 인스턴스를 저장하거나 다시 조회하세요.
- 기존 table에 `version` column이 이미 있다면 schema migration은 필요 없습니다. mapper 설정만 달라지고 DDL은 같습니다. 달라지는 것은 동작입니다. 지금까지 조용히 덮어쓰던 동시 저장이 `VersionConflictError`가 됩니다.
- column 이름이 `version`이 아니거나 Aggregate가 아닌 entity의 table(relationship으로 딸린 자식 table 포함)은 자동 대상이 아닙니다. 다른 column을 쓰려면 `__mapper_args__`에 `version_id_col`과 `version_id_generator=False`를 직접 지정합니다.
- table에 `__mapper_args__`를 직접 정의하면 SQLAlchemy 규칙대로 기본값을 대체합니다. `__mapper_args__ = {}`는 검사를 끕니다. 다른 mapper 인자를 쓰면서 검사를 유지하려면 `"version_id_col": version, "version_id_generator": False`를 함께 넣습니다.

### 이미 있는 유일 키 { #entity-already-exists }

새 Aggregate의 `INSERT`가 유일 제약(기본 키 포함)과 부딪히면 `save`/`save_all`은
`EntityAlreadyExistsError`를 올립니다. 같은 유일 키의 Aggregate를 두 트랜잭션이 함께 만들 때
늦은 쪽이 받는 오류입니다. `VersionConflictError`와는 별개 클래스입니다.

```python
from spakky.data import EntityAlreadyExistsError

try:
    async with transaction:
        await user_repo.save(user)
except EntityAlreadyExistsError:
    async with transaction:
        ...  # 새 트랜잭션에서 이미 있는 Aggregate를 읽습니다(유일 키 조회는 QueryUseCase)
```

- 오류 인자는 `save`에서는 그 Aggregate의 `uid`, `save_all`에서는 새로 넣으려던 Aggregate의 `uid` 목록입니다. 일괄 `flush()`는 어느 행이 부딪혔는지 알려 주지 않습니다. 원래 `IntegrityError`는 `__cause__`에 있습니다.
- `flush()`가 실패한 트랜잭션은 더 쓸 수 없습니다. `VersionConflictError`와 마찬가지로 트랜잭션 경계 밖에서 받고, 새 트랜잭션에서 기존 Aggregate를 읽으세요.
- 이미 저장된 행을 고치는 `UPDATE`의 유일 위반, 그리고 외래 키·NOT NULL·CHECK 위반은 바꾸지 않고 SQLAlchemy `IntegrityError` 그대로 올립니다.
- 유일 위반 판별은 PostgreSQL(드라이버가 `sqlstate` 또는 `pgcode`로 주는 SQLSTATE `23505`)과 SQLite에서 동작합니다. psycopg 3과 SQLite로 검증했습니다. 그 밖의 백엔드에서는 `IntegrityError`가 그대로 올라옵니다.
- 낙관적 lock이 켜진 table에서, 조회 시점에 이미 보이는 `uid`로 새 Aggregate를 저장하면 `INSERT`까지 가지 않고 위의 `VersionConflictError`가 납니다.

---

## Command UseCase와 트랜잭션

`@Transactional()`은 메서드가 성공하면 commit하고 예외가 발생하면 rollback합니다. 비동기
메서드에는 `AsyncTransactionalAspect`, 동기 메서드에는 `TransactionalAspect`가 자동 적용됩니다.

```python
from spakky.core.stereotype.usecase import UseCase
from spakky.data.aspects.transactional import Transactional


@UseCase()
class CreateUserUseCase:
    def __init__(self, user_repo: AsyncUserRepository) -> None:
        self._user_repo = user_repo

    @Transactional()
    async def execute(self, username: str, email: str, password_hash: str) -> User:
        user = User.create(
            username=username,
            email=email,
            password_hash=password_hash,
        )
        return await self._user_repo.save(user)
```

괄호 없는 shorthand가 필요하면 `@transactional`을 사용할 수 있습니다.

```python
from spakky.data.aspects.transactional import transactional


@UseCase()
class TouchUserUseCase:
    def __init__(self, user_repo: AsyncUserRepository) -> None:
        self._user_repo = user_repo

    @transactional
    async def execute(self, user_id: UUID) -> User:
        user = await self._user_repo.get(user_id)
        return await self._user_repo.save(user)
```

### 중첩된 UseCase 호출 (propagation)

`@Transactional()` 메서드 안에서 다른 `@Transactional()` 메서드를 부르면 기본값
`Propagation.JOIN`에 따라 안쪽이 바깥 트랜잭션에 합쳐집니다. 같은 session을 쓰고,
commit과 session 닫기는 가장 바깥에서 한 번만 합니다. 안쪽에서 예외가 올라가면 전체가 rollback되며,
바깥이 그 예외를 잡고 정상으로 끝나면 commit 대신 rollback한 뒤 `TransactionRollbackOnlyError`를 냅니다.

안쪽을 바깥과 따로 commit해야 하면 `Propagation.SEPARATE`를 씁니다. `JOIN`은 Spring의 `REQUIRED`, `SEPARATE`는 `REQUIRES_NEW`에 해당합니다.

```python
from spakky.data.aspects.transactional import Propagation, Transactional


@UseCase()
class CloseSessionUseCase:
    @Transactional(propagation=Propagation.SEPARATE)
    async def execute(self, session_id: UUID) -> None: ...
```

- `SessionManager` / `AsyncSessionManager`는 실행 context(`ContextVar`)마다 session stack을 둡니다. 각 session은 자기
  physical transaction에 묶입니다. `SEPARATE`는 새 session(새 DB 연결)을 위에 올리고, 끝나면 그 session만 commit 또는
  rollback하고 닫은 뒤 바깥 session으로 돌아갑니다. 합친 scope는 합친 transaction의 session을 씁니다.
- `asyncio.gather`/`create_task`로 만든 자식 task와 context를 복사한 thread는 바깥의 session stack을 이어받습니다.
  자식의 `SEPARATE`는 자식 context에만 쌓이므로 동시에 연 여러 `SEPARATE`가 서로의 session을 쓰거나 닫지 않습니다.
  자식의 `JOIN`은 바깥 session을 함께 쓰고, 자식의 실패는 바깥을 rollback-only로 만듭니다.
  session 하나는 동시 사용에 안전하지 않으므로 자식들이 동시에 DB를 쓰면 각자 `SEPARATE`를 쓰세요.
- transaction은 commit 또는 rollback을 마친 순간(session을 닫기 전) 끝납니다. 끝난 transaction의 session은 그 뒤에
  누구에게도 내주지 않고, 아래 다른 transaction의 session으로 넘어가지도 않습니다(`TransactionAlreadyFinishedError`).
  - 기다리지 않고 띄운 자식 task가 바깥이 끝난 뒤 `@Transactional()`(`JOIN`)을 시작하면 새 session을 열어 자기 쓰기를
    commit합니다. 끝난 안쪽(`SEPARATE`) 아래에 살아 있는 바깥이 있으면 바깥에 합쳐 바깥 session을 쓰고, 그 aggregate도
    바깥의 buffer에 들어가 바깥이 commit해야 발행됩니다.
  - 끝나기 전에 이미 합쳐져 있던 자식은 그 뒤 session을 조회하면 `TransactionAlreadyFinishedError`를 받고, 그 scope가 끝날 때도
    같은 오류를 냅니다. 그 쓰기는 어느 transaction에도 들어가지 않습니다.
  - 바깥보다 오래 걸릴 수 있는 자식은 `SEPARATE`로 두거나 바깥이 끝나기 전에 기다리세요.
- 안쪽은 바깥이 아직 commit하지 않은 변경을 보지 못합니다. 바깥이 잠근 행을 안쪽이 쓰면 서로 기다릴 수 있습니다(PostgreSQL 행 lock).
- 연결을 둘 쓰므로 `pool_size`(기본 5)와 `pool_max_overflow`(기본 10)를 그만큼 고려합니다.
- 도메인 이벤트는 실제로 commit한 physical transaction마다 그 뒤에 발행됩니다. 합쳐진 안쪽이 끝날 때는 발행하지 않습니다.

---

## QueryUseCase에서 직접 조회

복잡한 query는 Repository에 추가하지 않고 SQLAlchemy session을 직접 사용합니다. 이렇게 하면
Command 모델은 Aggregate Repository에 머물고, 조회 모델은 DTO 중심으로 독립시킬 수 있습니다.

```python
from uuid import UUID

from sqlalchemy import select

from spakky.core.common.mutability import Immutable
from spakky.core.stereotype.usecase import UseCase
from spakky.domain.application.query import AbstractQuery, IAsyncQueryUseCase
from spakky.plugins.sqlalchemy.persistency.session_manager import AsyncSessionManager


class FindUserByEmailQuery(AbstractQuery):
    email: str


class UserDTO(Immutable):
    uid: UUID
    username: str
    email: str


@UseCase()
class FindUserByEmailUseCase(
    IAsyncQueryUseCase[FindUserByEmailQuery, UserDTO | None]
):
    def __init__(self, session_manager: AsyncSessionManager) -> None:
        self._session_manager = session_manager

    async def run(self, query: FindUserByEmailQuery) -> UserDTO | None:
        result = await self._session_manager.session.execute(
            select(UserTable).where(UserTable.email == query.email)
        )
        table = result.scalar_one_or_none()
        if table is None:
            return None
        return UserDTO(
            uid=table.uid,
            username=table.username,
            email=table.email,
        )
```

QueryUseCase가 session을 쓰려면 트랜잭션 경계 안에서 실행되어야 합니다. 조회 전용 작업도
일관된 session lifecycle이 필요하면 `@Transactional()`을 붙여 같은 방식으로 관리합니다.

---

## SchemaRegistry와 메타데이터

`SchemaRegistry`는 `@Table`로 등록된 table과 domain 타입의 매핑을 보관합니다. migration,
테스트 schema 생성, metadata inspection이 필요한 코드에서 주입받을 수 있습니다.

```python
from sqlalchemy import MetaData

from spakky.core.pod.annotations.pod import Pod
from spakky.plugins.sqlalchemy.orm.schema_registry import SchemaRegistry


@Pod()
class MigrationMetadataProvider:
    def __init__(self, schema_registry: SchemaRegistry) -> None:
        self._schema_registry = schema_registry

    def get_metadata(self) -> MetaData:
        return self._schema_registry.metadata
```

---

## Outbox Contribution

SQLAlchemy 기반 Outbox storage/table은 `spakky-sqlalchemy` base plugin 본체가 아니라
`spakky.contributions.spakky.outbox` contribution에서 등록됩니다. 이 contribution은
`spakky-outbox` feature와 `spakky-sqlalchemy` provider가 모두 active일 때 base plugin
이후 로드됩니다. `load_plugins(include=...)`를 사용한다면 두 plugin을 모두 include set에
넣어야 합니다. 설치 시에는 `spakky-outbox`를 별도로 추가하거나
`spakky-sqlalchemy[outbox]` extra를 사용하세요. `save()`는 현재 transactional session을 사용하므로 비즈니스 데이터와
Outbox 메시지가 같은 DB transaction 안에서 commit 또는 rollback됩니다.

```python
from spakky.plugins.sqlalchemy.outbox.storage import AsyncSqlAlchemyOutboxStorage

storage = app.container.get(type_=AsyncSqlAlchemyOutboxStorage)
```

발행을 마친 행은 `purge_published(older_than)`으로 정리합니다. `published_at`이 `older_than`보다
이른 행만 지우고 지운 수를 반환합니다. 독립 세션에서 실행하고 바로 commit합니다. 미발행 행과
발행 포기(`abandoned_at`) 행은 남습니다.

```python
from datetime import UTC, datetime, timedelta

deleted = await storage.purge_published(datetime.now(UTC) - timedelta(days=7))
```

`fetch_pending()`은 미전송 메시지를 `SELECT ... FOR UPDATE SKIP LOCKED`로 claim합니다.
릴레이를 두 개 이상 띄우려면 이 구문을 지원하는 백엔드(PostgreSQL 9.5+, MySQL 8.0+)를
써야 합니다. 지원하지 않는 백엔드에서는 릴레이를 단일 인스턴스로 운영하세요 — 그러지
않으면 같은 메시지를 여러 인스턴스가 동시에 발행합니다. claim 쿼리 자체는 특정 방언
전용 구문(`DISTINCT ON` 등)을 쓰지 않으므로 같은 결과를 어느 백엔드에서나 냅니다.

`release_claim(message)`는 릴레이가 보내지 못한 메시지의 `claimed_at`을 독립 세션에서
비웁니다. `fetch_pending`이 돌려준 `claimed_at`이 그대로일 때만 풀므로, claim timeout 뒤 다른 인스턴스가 다시 잡은 claim은 건드리지 않습니다. 발행 완료·발행 포기 행은 건드리지 않습니다. 그 메시지는 `claim_timeout_seconds`를
기다리지 않고 다음 읽기에서 다시 claim됩니다.

---

## Event Contribution (멱등 소비 저장소)

`spakky-event`의 멱등 소비(`@Idempotent()`)가 쓰는 처리 기록 저장소를 SQLAlchemy로 제공합니다.

```bash
pip install "spakky-sqlalchemy[event]"
```

```toml
[project.entry-points."spakky.contributions.spakky.event"]
spakky-sqlalchemy = "spakky.plugins.sqlalchemy.contributions.event:initialize"
```

이 contribution은 `spakky-event` feature와 `spakky-sqlalchemy` provider가 모두 active일 때 로드되어 다음을 등록합니다. 비동기 저장소는 `SPAKKY_DATA__SUPPORT_ASYNC_MODE`가 켜져 있을 때만 등록됩니다.

| 구성 요소 | 역할 |
| --- | --- |
| `ProcessedEventTable` | `spakky_event_inbox` 테이블. 기본 키는 `(subscriber, handler, event_id)`이고 `processed_at`에 인덱스가 있습니다 |
| `SqlAlchemyProcessedEventStore` | `IProcessedEventStore` 구현 |
| `AsyncSqlAlchemyProcessedEventStore` | `IAsyncProcessedEventStore` 구현 |

```python
from spakky.data.aspects.transactional import Transactional
from spakky.event.idempotency import Idempotent
from spakky.event.stereotype.event_handler import EventHandler, on_event


@EventHandler(subscriber="billing")
class BillingHandler:
    @on_event(OrderPlaced)
    @Transactional()
    @Idempotent()
    async def charge(self, event: OrderPlaced) -> None: ...
```

- 저장소는 `@Transactional()`이 연 현재 세션으로 기록하므로, 처리 기록과 처리기의 업무 변경이 같은 트랜잭션에서 commit 또는 rollback됩니다. 트랜잭션 없이 호출하면 `SessionNotInitializedError`가 납니다.
- 같은 이벤트가 동시에 두 번 전달되면 나중 쪽의 기록이 기본 키 충돌로 `DuplicateProcessedEventError`가 되고 그 트랜잭션은 롤백됩니다. 이 오류는 유예(`EventDeferredError`)라서 시도 횟수를 세지 않고 다시 전달되며, 다시 전달된 쪽은 커밋된 기록을 보고 건너뜁니다.
- 테이블은 `SchemaRegistry` 메타데이터에 포함됩니다. 마이그레이션 도구를 쓴다면 `spakky_event_inbox` 테이블 생성을 마이그레이션에 추가하세요.
- 오래된 기록은 트랜잭션 안에서 `store.purge(older_than)`으로 지웁니다. 보존 기간은 브로커가 같은 메시지를 다시 전달할 수 있는 기간보다 길게 잡습니다.

자세한 전달 규칙은 [이벤트 시스템 — Integration Event 전달 계약](events.md#integration-event)을 참고하세요.

---

## Agent Persistence Contribution

`spakky-agent`의 state, signal, evidence repository와 `ITaskStore`의 SQLAlchemy 구현은
`spakky.contributions.spakky.agent` contribution이 등록합니다. `spakky-agent`와 `spakky-sqlalchemy`가 모두 active일 때
로드됩니다.

```bash
pip install "spakky-sqlalchemy[agent]"
```

| 구성 요소 | 역할 |
| --- | --- |
| `SqlAlchemyAgentStateRepository` | `IAgentStateRepository` 구현 |
| `SqlAlchemyAgentSignalRepository` | `IAgentSignalRepository` 구현 |
| `SqlAlchemyAgentEvidenceRepository` | `IAgentEvidenceRepository` 구현 |
| `SqlAlchemyAgentTaskStore` | `ITaskStore` 구현 |
| `AgentStateTable`, `AgentSignalTable`, `AgentEvidenceTable`, `AgentEvidenceOriginTable`, `AgentConversationTurnTable` | `spakky_agent_state`, `spakky_agent_signal`, `spakky_agent_evidence`, `spakky_agent_evidence_origin`, `spakky_agent_conversation_turn` 테이블 |

네 구현 모두 동기 `SessionManager`의 현재 transactional session을 사용합니다. 테이블은 `SchemaRegistry` 메타데이터에
포함되므로 마이그레이션 도구를 쓴다면 테이블 생성을 마이그레이션에 추가하세요. Agent 쪽 사용법은
[AI Agent 심화](agents-advanced.md)를 참고하세요.

---

## 선택 기준

| 작업 | 권장 위치 |
|------|-----------|
| Aggregate 저장, 삭제, ID 조회 | Repository |
| 이메일, 상태, 기간, join 기반 검색 | QueryUseCase + SQLAlchemy session |
| 외부 REST/gRPC/legacy system 조회 | `spakky-data` External Proxy |
| 여러 Aggregate와 외부 시스템을 잇는 장기 흐름 | `@on_event` 핸들러와 `spakky-saga`의 `@on_fault` 핸들러 |
| 이벤트와 DB 변경의 원자적 저장 | `spakky-outbox` + `spakky-sqlalchemy` |

## 같은 앱의 여러 요청

세션 매니저는 현재 실행 context(`ContextVar`)의 session stack에서 세션을 조회합니다. 요청마다 task(또는 thread)가 따로 실행되므로 동일 매니저를 공유해도 다른 요청의 open/close가 현재 요청의 세션을 바꾸거나 닫지 않습니다. 유스케이스의 `@transactional`이 세션을 열고 닫으며, 사용한 비동기 엔진은 연결을 사용한 이벤트 루프에서 dispose합니다.
