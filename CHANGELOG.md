## v16.4.4 (2026-12-27)

### Fix

- **core**: scan()이 import에 실패한 모듈을 건너뛰지 않고 오류를 올립니다 (#622)

## v16.4.3 (2026-12-17)

### Fix

- **kafka**: 브로커가 답하지 않아도 정지가 producer_close_timeout 한 번 안팎에 끝납니다 (#619)

## v16.4.2 (2026-12-17)

### Fix

- **kafka**: 브로커가 답하지 않아도 보내기와 배치 flush가 설정한 시간 안에 끝납니다 (#617)

## v16.4.1 (2026-12-17)

### Fix

- **kafka**: 브로커가 답하지 않아도 정지가 설정한 시간 안에 끝납니다 (#615)

## v16.4.0 (2026-12-17)

### Feat

- **oauth**: 밖에서 받은 authorization code와 code_verifier를 토큰으로 교환합니다 (#613)

## v16.3.2 (2026-12-12)

### Fix

- **core**: 서비스를 시작한 순서의 역순으로 멈춥니다 (#611)
- **extensions**: 워크스페이스 안의 git worktree는 프로젝트로 읽지 않습니다 (#610)

## v16.3.1 (2026-12-09)

### Fix

- 네트워크에 열린 앱은 live hover 경로를 켜지 않고, 지원하지 않는 메서드는 지표에 세지 않습니다 (#609)

## v16.3.0 (2026-12-09)

### Feat

- 에디터에서 띄운 앱의 Pod·라우트 정보와 요청 지표를 hover에 보입니다 (#608)

### Fix

- **extensions**: spakky-cli의 Linux aarch64 wheel을 manylinux_2_28에서 빌드합니다 (#607)

## v16.2.0 (2026-12-09)

### Feat

- **extensions**: VS Code 확장에 spakky CLI의 화면을 더하고 플러그인 목록을 패키지에서 만듭니다 (#606)

## v16.1.0 (2026-12-08)

### Feat

- **extensions**: spakky CLI에 프로젝트 생성, 실행, 검사 명령을 더합니다 (#604)

### Fix

- 구현 없이도 앱이 시작되게 하고 v16.0.0의 결함을 고칩니다 (#605)

## v16.0.0 (2026-12-08)

### BREAKING CHANGE

- spakky.core.common.mutability의 mutable, immutable,
IDataclass를 삭제했습니다. 데코레이터를 지우고, 도메인 기반 클래스를 상속하지
않는 클래스는 Mutable이나 Immutable을 상속하세요. 필드 설정은 같은 모듈의
field()로 하고, dataclasses.fields()/replace()/asdict()/is_dataclass() 대신
같은 모듈의 fields()와 replace()를 쓰세요. 불변 인스턴스에 대입하면
dataclasses.FrozenInstanceError 대신 같은 모듈의 FrozenInstanceError가 납니다.
pydantic 직렬화에는 생성자가 받는 필드만 들어갑니다.

### Feat

- **extensions**: 개발 도구의 실행 파일을 spakky로, PyPI 패키지를 spakky-cli로 바꾸고 0.3.0으로 올립니다 (#603)
- **core**: @mutable과 @immutable을 기반 클래스 Mutable과 Immutable로 바꿉니다 (#602)
- Python 3.15를 지원합니다 (#601)

## v15.0.0 (2026-12-08)

### BREAKING CHANGE

- Propagation.REQUIRED와 Propagation.REQUIRES_NEW가 없어졌습니다. Propagation.JOIN과 Propagation.SEPARATE로 바꿔 쓰세요.

### Feat

- **data**: Propagation 옵션 이름을 JOIN과 SEPARATE로 바꿉니다 (#600)
- **extensions**: 시작하기 화면의 본문을 한국어로 보여주고 개발 도구를 0.2.1로 올립니다 (#597)
- **extensions**: 주입될 Pod를 인레이 힌트로 보여주고 Pods 뷰를 서비스와 종류별로 정리하며 한국어를 지원합니다 (#595)

### Fix

- **extensions**: 주입 후보를 애플리케이션별로 세고 개발 도구를 0.2.2로 올립니다 (#598)
- **extensions**: 테스트와 예제의 Pod를 애플리케이션 코드의 주입 후보에서 빼고 개발 도구를 0.1.2로 올립니다 (#594)

## v14.1.0 (2026-12-07)

### Feat

- **core**: 스테레오타입과 Pod 어노테이션을 괄호 없이 쓰고 도메인 이벤트 핸들러에도 @idempotent를 씁니다 (#592)

## v14.0.0 (2026-12-07)

### BREAKING CHANGE

- spakky-saga의 오케스트레이터 API가 없어졌습니다. 흐름을 @on_event와 @on_fault 핸들러로 다시 써야 합니다.

### Feat

- **saga**: 오케스트레이터를 지우고 Fault와 @on_fault로 되돌리며 분석기와 VS Code 확장을 넣습니다 (#590)

## v13.3.0 (2026-11-27)

### Feat

- **agent**: 실행기가 저장소를 event loop 밖에서 부르고 모델 단계 재시작을 공개 오류로 받습니다 (#588)

## v13.2.0 (2026-11-25)

### Feat

- **llm**: 구조화 출력과 도구 스키마가 JSON Schema 2020-12 전체를 받습니다 (#586)

## v13.1.1 (2026-11-25)

### Fix

- **llm**: JSON Schema의 type 목록 표기를 검증하고 공급자에 맞게 보냅니다 (#584)
- **fastapi**: 닫힌 loop에서도 종료 신호를 마저 전하고 SSE 종료의 한계를 문서에 적습니다 (#582)

## v13.1.0 (2026-11-19)

### Feat

- **fastapi**: 서버가 종료를 시작하면 열린 @sse stream을 정상으로 끝냅니다 (#581)
- **llm**: Responses 공급자가 docx·xlsx 등 OpenAI input_file 문서 형식을 받습니다 (#580)
- **oauth**: confidential client와 직접 저장한 token의 갱신·폐기를 지원합니다 (#579)

## v13.0.0 (2026-11-19)

### BREAKING CHANGE

- IOutboxStorage와 IAsyncOutboxStorage에 abstract release_claim(message: OutboxMessage)가 추가되어, 저장소 밖의 custom storage 구현은 이 메서드를 구현해야 합니다. OutboxEventBus/AsyncOutboxEventBus 생성자는 propagator 다음 위치 인자로 synchronization과 wakeup을 받으므로, auth_snapshot_headers를 세 번째 위치 인자로 넘기던 코드는 바뀌어야 합니다. outbox relay 두 개는 마지막 인자로 wakeup을, TransactionalAspect/AsyncTransactionalAspect는 synchronization을 더 받습니다. 플러그인 initialize가 새 Pod를 등록하므로 플러그인으로 로딩하는 앱은 바뀌지 않습니다.
- TransactionalAspect / AsyncTransactionalAspect 생성자가
AggregateCollector를 필수로 받습니다(수동으로 aspect만 등록하던 컨텍스트는
AggregateCollector도 등록해야 합니다). 이벤트 발행 aspect의 after /
after_async advice가 제거되었습니다. AbstractTransaction의
__enter__/__exit__, AbstractAsyncTransaction의 __aenter__/__aexit__가
@final이 되어 하위 클래스가 재정의할 수 없습니다. SessionManager /
AsyncSessionManager는 ApplicationContext ID가 아니라 실행 context
(ContextVar)로 session을 찾습니다. context를 이어받지 않은 별도 task·thread는
같은 context ID라도 session을 공유하지 않고, context를 이어받은 자식
task·thread는 바깥 session을 봅니다.
- SessionManager/AsyncSessionManager.open()이 묶을
PhysicalTransaction을 받고, AggregateCollector.begin_transaction()이
PhysicalTransaction을 받습니다. AbstractTransaction.joins()를 제거했습니다.
initialize()는 scope 밖에서 직접 부를 수 없습니다(current_frame이 없음).
끝난 transaction의 session·buffer는 dispose() 안에서도 쓸 수 없습니다.

### Feat

- **event**: subscriber마다 RetryPolicy를 줄 수 있게 합니다 (#572)
- **data**: @Transactional에 중첩 transaction(propagation)을 추가합니다 (#571)
- **kafka**: consumer 설정을 배포 설정으로 덧붙일 수 있게 합니다 (#569)
- **llm**: 요청마다 모델·자격·추가 인자를 주고 지난 reasoning을 다시 싣습니다 (#570)

### Fix

- **outbox**: commit 직후 전송하고, relay 중단과 실패한 claim 묶임을 고칩니다 (#573)

## v12.2.0 (2026-11-18)

### Feat

- **fastapi**: coroutine @sse 메서드가 stream을 열기 전에 판정할 수 있게 합니다 (#563)

## v12.1.0 (2026-11-17)

### Feat

- 동적 tenant, 비동기 role checker, outbox purge, EntityAlreadyExistsError를 추가합니다 (#562)

## v12.0.0 (2026-11-13)

### BREAKING CHANGE

- IIntegrationEventConsumer.register가 subscriber와
handler_name 키워드 인자를 받습니다. Kafka 설정 max_handler_retries는
retry(RetryPolicy)로, RabbitMQ 설정 malformed_payload_action은 제거되어
역직렬화 실패가 dead-letter로 갑니다. 한 구독에 동기·비동기 처리기를 섞으면
기동 시 MixedSubscriptionModeError가 납니다. RabbitMQ 소비자의 기본
prefetch가 큐당 1이 됩니다.

### Feat

- **agent**: 애플리케이션 정의 custom event를 agent event stream에 추가합니다 (#559)
- **event**: 구독자별 전달 계약, 멱등 소비, 메모리 구현체를 추가합니다 (#558)
- 낙관적 lock 수정, SQLAlchemy ITaskStore, FastAPI @sse를 추가합니다 (#557)

## v11.1.0 (2026-11-13)

### Feat

- **oauth**: OAuth 2.0 client 플러그인 spakky-oauth를 추가합니다 (#554)
- **llm**: OpenAI Responses 공급자와 호출 시점 자격 증명 포트를 추가합니다 (#553)

## v11.0.0 (2026-11-09)

### BREAKING CHANGE

- spakky_agent_state.metadata, spakky_agent_signal.payload,
spakky_agent_evidence.payload JSON 열이 다시 필요하고 spakky_agent_json_node 표를
쓰지 않습니다. 10.0.0을 적용한 서비스는 값 행을 이 열로 옮기는 migration이 필요합니다.

### Feat

- **agent**: agent 문서의 값 행 저장을 없애고 자유 형식 값을 JSON 열로 되돌립니다 (#552)

## v10.0.0 (2026-11-08)

### BREAKING CHANGE

- spakky_agent_state.metadata, spakky_agent_signal.payload,
spakky_agent_evidence.payload 열을 없앴습니다. 기존 DB는 값을
spakky_agent_json_node로 옮기고 새 열(spakky_agent_evidence.model_step)과
테이블(spakky_agent_evidence_origin, spakky_agent_json_node)을 만들어야 합니다.

### Feat

- **agent**: 문맥 배치·타입 확장을 추가하고 agent 문서를 JSON 열 대신 값 행으로 저장합니다 (#551)

## v9.1.1 (2026-11-08)

### Fix

- **domain**: 값 객체 비교·해시에서 깊은 복사를 없앱니다 (#550)

## v9.1.0 (2026-11-08)

### Feat

- **agent**: 실행별 신호 메일박스와 control·steering 두 차선을 도입합니다 (#549)

## v9.0.0 (2026-10-29)

### BREAKING CHANGE

- local event consumption now requires explicitly installing and loading spakky-mediator; concrete mediator imports move to spakky.plugins.mediator.

### Feat

- **event**: extract the optional mediator provider (#547)

## v8.5.1 (2026-10-27)

### Fix

- **agent**: make per-step sampling explicit without default output cap

## v8.5.0 (2026-10-27)

### Feat

- **agent**: support revisioned in-run steering

### Fix

- **agent**: preserve captured revision in tool candidate frames
- **agui**: prevent integration tests from hanging on run errors

## v8.4.0 (2026-10-27)

### Feat

- **llm**: allow profiles without request timeouts

### Fix

- **agent**: declare structured output runtime dependency

## v8.3.0 (2026-10-27)

### Feat

- **agent**: allow unset execution step and tool limits

## v8.2.0 (2026-10-21)

### Feat

- **agent**: add multimodal resilient model platform
- **agent**: add memory, evaluation, cost, and telemetry
- **agent**: add composable retrieval runtime
- **agent**: wire typed output and context
- **agent**: add bounded iterative tool loop
- **llm**: add operator model catalog and Vertex routing

### Fix

- **event**: 커밋 후 후속 작업 발행과 요청별 저장 상태 격리
- **data**: 비동기 지원 설정을 Data 계층으로 통합
- **agent**: align protocol smoke with iterative tool loop

## v8.1.0 (2026-08-22)

### Feat

- **llm**: add multi-provider SDK adapters

## v8.0.0 (2026-08-01)

### BREAKING CHANGE

- delivery moves from at-most-once to at-least-once, so the
same event can reach a handler more than once and handlers must be
idempotent. `KafkaConnectionConfig.configuration_dict` is replaced by the
four purpose-specific properties.
- `GrpcServerSpec.build()`가 `build_async()` 코루틴으로
바뀐다. 표준 서비스 등록 콜백이 serving 이벤트 루프에서 헬스 상태를
보고해야 하므로 registrar가 awaitable이 되었다.

### Feat

- add exact-head review fast path (#527) (#528)
- **domain,event,outbox,kafka,sqlalchemy**: route integration event partition key to broker (#492) (#504)
- **grpc**: add TLS, server options, health, reflection and client helper (#497) (#500)

### Fix

- **harness**: define sync-docs delivery contract (#524) (#525)
- **harness**: honor configured review bot logins (#516) (#521)
- **harness**: align terminal return issue identifiers (#523)
- **outbox**: distinguish record rejection from transport failure (#513) (#519)
- **harness**: align review delegate persona context (#514) (#518)
- **harness**: filter informational monitor cache updates (#515)
- **outbox,sqlalchemy**: 릴레이가 파티션 키 단위 순서를 보전하도록 수정 (#502) (#510)
- stop excluding real code from the coverage gate (#507) (#511)
- **harness**: align pyrefly invocation form with actual pre-commit configs (#509)
- **grpc**: reject messageless @rpc declarations at controller registration (#508)
- **kafka**: keep one async producer for the application lifetime (#495) (#505)
- **kafka**: make event delivery at-least-once (#493) (#503)
- **kafka**: route failed messages to a dead-letter topic (#494) (#501)

## v7.2.0 (2026-06-29)

### Feat

- **domain**: validate events after initialization (#489)

## v7.1.1 (2026-06-28)

### Fix

- **kafka**: propagate async producer security config (#484) (#485)

## v7.1.0 (2026-06-26)

### Feat

- **mcp**: finalize lazy external tool selection

## v7.0.0 (2026-06-26)

### BREAKING CHANGE

- spakky-mcp no longer exports MCPServer, MCPToolServer, McpToolServerConfig, build_agent_tool_server, serve_stdio, McpConfig.tool_server, or server registry/stereotype APIs. Build MCP servers separately with FastMCP, the official MCP SDK, or another MCP-compatible server framework, then attach them to Agent runs through McpConfig.servers or RunAgentInput.metadata["mcp"]["servers"].

### Feat

- **mcp**: make external servers lazy plug-and-play

## v6.13.0 (2026-06-26)

### Feat

- **agent**: support runtime model and MCP tool selection

## v6.12.0 (2026-06-26)

### Feat

- add acronym-compatible agent plugin APIs

## v6.11.0 (2026-06-26)

### Feat

- **agent**: add declarative adapter plugin wiring

## v6.10.1 (2026-06-26)

### Fix

- **agent**: promote agent adapter fixes to main

## v6.10.0 (2026-06-25)

### Feat

- **agent**: add first-class HITL pause events (#461)
- **a2a**: add teammate delegation client wiring (#460)
- **agui**: add CLI stdio protocol boundary (#459)
- **a2a**: add rest transport (#458)
- **agui**: add HTTP streaming endpoint (#457)
- **a2a**: add grpc transport (#456)
- **agui**: add WebSocket AG-UI endpoint (#455)
- **a2a**: add A2A server adapter (#454)
- **agui**: add AG-UI SSE adapter (#453)
- **agent**: add declarative signal hooks (#451)
- **mcp**: MCP 서버로 에이전트 도구 노출 (#417) (#447)
- **mcp**: MCP 클라이언트 어댑터로 외부 서버 도구를 카탈로그에 합류 (#416) (#444)
- **agent**: pluggable CompactionStrategy 포트 + 내장 전략 4종 (#445)
- **agent**: AgentRunner emits neutral AgentEvent taxonomy for lossless adapter mapping (#443)
- **agent**: 멀티턴 세션/이력 + TaskStore 영속성 포트 (#411) (#442)
- **agent**: AgentRunner owns execution loop with auto-provided execute() and HITL (#440)
- **grpc**: validate explicit ProtoField numbers (reserved/range/duplicate) (#439)
- **agent**: ModelCapability descriptor + IAgentModel 스트림 계약 확장 (#404) (#437)
- **agent**: extend AgentExecutionSpec with instructions/output_type/teammates/compaction (#435)
- **agent**: AgentToolDispatcher 자동 도구 디스패치 (#406) (#434)
- **agent**: add protocol-neutral event taxonomy (#433)
- **grpc**: 이름 해시 기반 안정 필드 번호 변환 엔진 + ProtoField 선택화 (#427)

### Fix

- **agent**: add tool-call message linkage to event taxonomy (#438)
- **harness**: type-check src and tests in worktree pre-commit pyrefly (#431)

## v6.9.1 (2026-06-20)

### Fix

- restore pyrefly CI compatibility

## v6.9.0 (2026-06-20)

### Feat

- provide default app pods for cli and celery

### Fix

- **release**: tolerate partial publish recovery

## v6.8.0 (2026-06-15)

### Feat

- improve framework integration defaults

## v6.7.0 (2026-06-14)

### Feat

- align plugin configuration and docs DX

## v6.6.1 (2026-06-14)

### Fix

- align auth provider dx and docs

## v6.6.0 (2026-06-14)

### Feat

- **core**: add curated package extras
- add new authentication and authorization plugins
- **celery**: add auth snapshot task boundary (#292) (#326)
- **rabbitmq**: add auth snapshot consumer boundary (#294) (#325)
- **kafka**: add auth snapshot consumer boundary (#324)
- **openfga**: add OpenFGA auth provider (#287) (#317)
- **task**: add auth-aware direct task execution (#322)
- **saga**: add auth snapshot protected step enforcement (#296) (#321)
- **event**: propagate signed auth snapshots (#320)
- **policy**: add authz policy evaluator (#319)
- **typer**: integrate auth boundary enforcement (#318)
- **fastapi**: integrate auth boundary seeding (#316)
- **oidc**: add bearer auth provider (#285)
- **grpc**: add auth boundary integration (#289) (#314)
- **cryptography**: add auth snapshot provider (#310)
- **harness**: add shared runtime gates
- **adr**: add ADR-0012 for contribution routing policy
- **auth**: add capability startup validation (#309)
- **auth**: add auth decorator metadata and enforcement (#308)
- **auth**: define provider port contracts (#281) (#307)
- **auth**: define core auth semantic model (#280) (#306)
- **auth**: register spakky-auth package (#279) (#305)
- **vllm**: pass through chat template kwargs
- **agent**: add inbound adapter stream examples (#238) (#270)
- **agent**: add CodeAssistant building-block demo (#237) (#269)
- **agent**: add bounded streaming redaction audit (#268)
- **agent**: add sensitive metadata guards (#266)
- **agent**: add cancellation cleanup lifecycle contracts (#264)
- **agent**: add risk-boundary approval workflow (#265)
- **agent**: add context optimization signals (#263)
- **vllm**: constrain tool structured outputs (#262)
- **agent**: add action boundary resume contracts (#224) (#261)
- **agent**: bind structured tool invocation payloads (#219) (#260)
- **agent**: add delegation contracts (#232) (#255)
- **agent**: add tool execution metadata contracts (#220) (#256)
- **vllm**: implement streaming model calls (#259)
- **agent**: generate agent tool schemas (#258)
- **agent**: enforce durable persistence contribution (#257)
- **agent**: add non-blocking signal consumption (#254)
- **vllm**: add vLLM model adapter plugin (#225)
- **agent**: add agent tool descriptor discovery (#253)
- **sqlalchemy**: add agent persistence contribution (#222)
- **agent**: define AgentYield stream contracts
- **agent**: add typed context pack contracts (#249)
- **agent**: add Agent pod stereotype (#214) (#247)
- **agent**: define state signal evidence contracts (#221)
- **agent**: define typed model stream contracts (#245)
- **agent**: add core package contracts (#241)
- **core**: report contribution startup diagnostics (#194) (#201)
- **sqlalchemy**: move outbox registration to contribution (#192) (#199)
- **core**: filter contributions by active provider (#200)
- **core**: load active feature contributions (#198)
- **core**: resolve DI collection candidates (#176)
- **core**: parse collection dependency metadata (#175)
- **core**: add DI binding policy API (#177)
- **di**: add ambiguity diagnostics (#174)
- **di**: update feature requirements and clarify parameter name matching priority
- **adr**: add ADR-0009 for Agentic Hexagonal Architecture and document DI multi-implementation resolution

### Fix

- **harness**: fail on pyrefly warnings
- clear pyrefly warning diagnostics
- **harness**: restore monitor pr merge gates
- **oidc**: accept retained multi-audience claims (#384)
- **messaging**: align event routing and rabbitmq ack handling (#383)
- **core**: tighten startup diagnostics and qualifier resolution (#380)
- **saga**: reject invalid compensation builders (#372)
- **redis**: reacquire stampede lock while waiting (#371)
- **fastapi**: support sync route handler results (#369)
- **sqlalchemy**: declare pydantic settings dependency (#368)
- **agent**: surface code assistant model stream errors (#367)
- keep vllm tool schemas request-local (#363)
- rollback started services on startup failure (#362)
- include default opentelemetry otlp exporter (#361)
- detect clean auto-merge monitor stalls (#304)
- **harness**: guard apply_patch worktree routing (#244) (#248)
- **harness**: guard process-ticket worktree isolation (#243)
- enforce 100 percent coverage gate
- dedupe autopilot meta issue sweep (#184)
- enforce process-ticket auto-merge continuation (#189)

### Refactor

- modernize python 3.12 typing style

## v6.5.0 (2026-05-04)

### Feat

- require python 3.12
- **cache**: complete redis-backed cache operations

## v6.4.0 (2026-05-03)

### 기능 추가

- **plugins**: add Redis plugin to workspace configuration
- **autopilot**: add auto-merge functionality and enhance user query handling
- **redis**: add Redis cache backend plugin (#170)
- **cache**: add cache annotation aspects (#169)
- **cache**: add in-memory cache core (#153) (#168)
- **fastapi**: add actuator HTTP endpoints (#149)
- **typer**: add actuator CLI commands (#152)
- **actuator**: add core aggregation contracts (#156)
- add portable agent harness plugin with templates and installer
- **monitor-pr**: 외부 리뷰 봇 평가 완료 조건 추가 및 문서 수정
- **core**: add discovery manifest scan reuse (#145) (#160)
- 외부 리뷰 봇 지원 및 리뷰 가이드라인 추가
- **core**: instrument startup diagnostics pipeline (#159)
- **core**: add DI dependency diagnostics (#146) (#158)
- **spakky**: add startup diagnostics contract
- Make RabbitMQ queues durable in event consumers and transports
- Update skills and documentation structure
- add /audit-codebase skill for multi-expert parallel codebase audit
- README.md에 spakky-saga, spakky-grpc, spakky-logging, spakky-opentelemetry 패키지 추가
- **saga**: DI 통합, 구조화 로그, 최종 내보내기 (#94) (#114)
- **grpc**: 통합 테스트 + 버그 수정 + 사용자 문서 (#87) (#113)
- **saga**: retry, skip, parallel, and timeout (#93) (#112)
- add refactor-code skill for automated harness violation audit
- **grpc**: implement PostProcessors for dynamic service registration (#86) (#107)
- **saga**: implement saga execution engine with sequential execution & compensation (#92) (#106)
- **saga**: implement flow builder API (saga_flow, step, parallel) (#102)
- **saga**: add @Saga() stereotype & AbstractSaga base class (#103)
- **grpc**: add type mapping engine (#85) (#105)
- **grpc**: add error hierarchy and gRPC interceptors (#84) (#104)
- **saga**: define type system and domain models (#101)
- **grpc**: scaffold spakky-grpc package with @GrpcController, @rpc and ProtoField (#83) (#97)
- **saga**: scaffold spakky-saga package with error hierarchy (#96)
- add ADR-0007 for spakky-saga — 분산 트랜잭션 사가 오케스트레이션 코어 패키지

### 수정

- plugin extras metadata 검증
- pre-commit에서 harness rule 강제
- explicit ABC interface 강제
- **harness**: ignore informational Codecov monitor comments (#163)
- update monitoring and merging logic in process-ticket and related scripts
- python-version을 3.14에서 3.11로 변경 및 pyproject.toml에 새로운 패키지 추가
- **sqlalchemy**: add typed wrapper helpers to resolve cross-package TypeVar bad-return errors
- add missing name field to monitor-pr skill definition

### 리팩터링

- enforce harness rules across packages
- Update SKILL.md files to reference Codex standard locations
- Refactor documentation references from CLAUDE.md to AGENTS.md across multiple skills and phases
- Refactor skills to use Claude Wrapper and update documentation
- **harness**: evaluate-harness 본분 명시 + git 자율 실행 제약 제거 (#142)
- **settings**: enhance hooks for session management and tool usage
- **grpc**: migrate DTO layer to pydantic BaseModel + json_format bridge (#133)
- **grpc**: rewrite PostProcessor unit tests as behavior-based (#132)
- **domain**: IAsync*UseCase.run을 Awaitable 반환 시그니처로 정정 (#131)
- **sqlalchemy**: SchemaRegistry 메서드 TypeVar를 AggregateRootT bound로 정교화 (#130)
- enforce harness rules in domain/event/plugins
- enforce harness rules across plugins
- make aggregate id typing invariant
- enforce harness rules across core packages
- enforce harness rules across all packages

## v6.3.1 (2026-04-04)

### 수정

- **core**: cache method wrappers in ProxyFactory to avoid re-creation on each access

## v6.3.0 (2026-04-04)

### 기능 추가

- add opentelemetry to optional dependencies in pyproject.toml
- add spakky-tracing and spakky-opentelemetry to package options
- 스킬 Phase 전환 시 현재 Phase의 산출물이 존재하는지 확인하는 항목 추가
- **celery**: remove _HAS_TRACING pattern, use get_or_none() Optional DI (#75)
- SKILL.md에 --skip-approval 옵션 추가 및 관련 단계 설명 보강
- ILogContextBinder ABC 정의 및 LogContext 구현 연결 (#72)
- **core**: add get_or_none() method to IContainer and ApplicationContext (#71)
- sync-dev-docs 및 sync-user-docs 스킬 추가 및 문서 동기화 로직 구현
- add sync-docs skill for synchronizing documentation with code changes
- sync-dev-docs 및 sync-user-docs 서브 스킬 추가 및 문서 동기화 로직 개선
- add new skills for architecture decision records, impact analysis, dependency audit, investigation, and property testing
- SKILL.md에서 태스크 및 서브태스크의 맥락 전파 원칙과 작업 명세 정리 절차 추가
- .gitignore에서 claude worktrees 경로 수정 및 create_package.py에서 pyrefly 체크 명령어 수정, workspace에 opentelemetry 플러그인 추가
- SKILL.md 파일에 user-invocable 속성 추가
- add spakky-opentelemetry plugin — OTel SDK bridge (#53)
- **celery**: add trace context propagation to task dispatch and worker (#38) (#52)
- **kafka**: add trace context extraction to consumers (#37) (#51)
- 커밋 및 PR 생성 단계 자동화 및 포맷팅 선행 추가
- Update Python code rules and skills for Spakky Framework
- **rabbitmq**: add trace context extraction to consumers (#50)
- .gitignore에 .claude/worktrees 추가 - 메타 리뷰 관련 파일 무시
- 세션 자가 평가 기록 전략 개선 - 단일 rolling 파일로 fail 기록 및 3-strike 감지 로직 추가
- **fastapi**: add TracingMiddleware for W3C Trace Context propagation (#49)
- 프로젝트 상태 자동 갱신 스킬 추가 - GitHub Issue에 연결된 프로젝트의 Status 필드 갱신 기능
- 브랜치명 생성 규칙 간소화 - 간결한 설명 제거
- 프로젝트 상태 갱신 단계 추가 - 각 Phase에 상태 업데이트 명령어 포함
- 새로운 SKILL 추가 - 코드 변경 후 품질 검증 및 자가 평가 기능
- **event,outbox,tracing**: add headers to IEventTransport for trace propagation (#47)
- **tracing**: add spakky-tracing core package (#44)

### 수정

- 수정된 @Logging AOP Aspect를 @logged AOP Aspect로 변경
- SKILL.md에서 선행 이슈 관계 설정 방법을 개선하고, 이슈 본문 메타데이터 추가
- SKILL.md에서 에픽 용어를 마일스톤으로 수정하고, 작업 분해 및 이슈 생성 규칙을 명확히 함
- PR 상태 모니터링 로직 개선 및 리뷰 코멘트 감지 추가
- 서브에이전트를 활용한 세션 회고 및 평가 절차 개선
- 워크트리 생성 절차에서 source 브랜치 최신화 방법 수정 및 develop 기준으로 리셋 추가
- 수정된 .gitignore 파일에서 불필요한 항목 제거 및 주석 정리
- README.md를 원래 내용으로 복원

### 리팩터링

- **kafka**: remove _HAS_TRACING pattern, use Optional DI with get_or_none() (#77)
- **opentelemetry**: replace _HAS_LOGGING with ILogContextBinder Optional DI (#68) (#78)
- **kafka**: remove _HAS_TRACING pattern, use Optional DI with get_or_none() (#77)
- **rabbitmq**: replace _HAS_TRACING with static import and get_or_none() (#66) (#76)
- **fastapi**: replace _HAS_TRACING with get_or_none() Optional DI (#67) (#74)
- **sqlalchemy**: remove _HAS_OUTBOX pattern and make spakky-outbox a required dependency (#69) (#73)
- 스킬 이름 변경 및 폴더 구조 정리

## v6.2.0 (2026-03-17)

### 기능 추가

- **task**: Add `get_async()` to `AbstractTaskResult` and `CeleryTaskResult` (#40) (#41)

## v6.1.3 (2026-03-16)

### 수정

- index.md flowchart 업데이트 및 mkdocs.yml README 제외 수정

## v6.1.2 (2026-03-16)

### 수정

- site_url을 올바른 domain으로 수정

## v6.1.1 (2026-03-16)

### 수정

- mkdocs strict mode warning 해결

## v6.1.0 (2026-03-16)

### 기능 추가

- **workflow**: add additional package options for publishing
- **yaml**: add custom YAML tags for enhanced validation in workspace settings
- **logging**: rename Logging to Logged and introduce logged shoredhanded decorator for method logging
- add transactional decorator and update documentation for shorthand usage
- **logging**: extract spakky-logging into standalone core package
- **celery**: add spakky-celery plugin with AOP-based task dispatch (#30)
- **spakky-task**: add spakky-task core package (#29)

### 수정

- **settings**: remove unnecessary YAML validation setting from VS Code configuration
- allow Python YAML tags in check-yaml hook and VS Code
- **docs**: remove premature tracing/otel refs, fix outbox classification
- **deps**: reorder optional dependencies for clarity
- **deps**: add missing logging dependency

### 리팩터링

- **event**: remove DuplicateEventHandlerError and allow multiple handlers for the same event type
- merge outbox-sqlalchemy into sqlalchemy, promote outbox to core
- **logging**: move spakky-logging to plugins/, rename import path to spakky.plugins.logging

## v6.0.0 (2026-03-10)

### 호환성 파괴 변경

- AbstractTable no longer requires from_domain/to_domain methods.
Use AbstractMappableTable for tables that map to domain entities.
- IEventTransport.send / IAsyncEventTransport.send now take
(event_name: str, payload: bytes) instead of (event: AbstractIntegrationEvent).
- all Domain/Integration-specific event interfaces removed.

### 기능 추가

- Transactional Outbox plugin (spakky-outbox + spakky-outbox-sqlalchemy) (#24)
- 토큰 효율성 평가 섹션 추가 및 관련 문서 업데이트
- **harness**: promote harness-update to skill with knowledge
- **hooks**: auto-mark session start and use session scope
- **harness**: add scope options to harness-review.py
- **sqlalchemy**: integrate AggregateCollector in Repository save/delete operations
- **scripts**: parallelize pre-commit and pre-push hooks
- **spakky-sqlalchemy**: implement AbstractGenericRepository with composite PK support
- **spakky-data**: add IGenericRepository/IAsyncGenericRepository interfaces
- **all**: 개발 의존성에 typer-cli 추가
- **plugin.sqlalchemy**: session 정리 절차 누락 수정
- **core**: AOP를 위해 객체 멤버 탐색 시, property를 건드리지 않도록 로직 수정
- **plugin.sqalchemy**: SessionManager와 Transaction의 세션 관리 정책을 변경
- **plugin.sqlalchemy**: 비동기 모드 지원 플래그 추가
- **plugin.sqlalchemy**: SessionManager와 Transaction 의존성 추가
- **plugin.sqlalchemy**: 스키마 레지스트리 추가
- **core**: Tag 및 TagRegistry 개념 추가
- **core**: Definition 스코프 제거 (설계 일관성 문제)
- **plugin.sqlalchemy**: Table 어노테이션 기능 추가
- **plugin.sqlalchemy**: sqlalchemy 플러그인 구현 원복, 구조 재설계
- **plugin.sqlalchemy**: Table 어노테이션 적용 시, dataclass 데코레이터에 대한 유효성 검사 제거
- **sqlalchemy**: add type-safe relation resolver (Phase 2)
- **sqlalchemy**: add table-level constraint support for named unique/index
- **sqlalchemy**: integrate relationship extraction in Extractor
- Implement SQLAlchemy Metadata Extractor (Phase 1) (#18)
- dataclass 타입 프로토콜 추가, version 필드에 uuid7 적용
- **event**: Implement in-process DomainEventPublisher infrastructure (#7)
- Add TransactionalEventPublishingAspect for automatic domain event publishing (#6)
- **data**: Implement @Transactional aspect for declarative transaction management (#5)
- AggregateCollector Pod 정의
- 도메인 이벤트와 통합 이벤트 분리, ApplicationContext에 Context 정보 제어 인터페이스 추가

### 수정

- update python project paths to current directory in VSCode settings
- **harness**: git add -A 금지 규칙 적용 및 이벤트 네이밍 불일치 수정
- add explicit TEMPLATE.md read step to architecture-decision skill
- **codecov**: change require_ci_to_pass value from 'yes' to 'true'
- **spakky-sqlalchemy**: add unique test data to prevent parallel test collisions
- **scripts**: query terminal width from /dev/tty directly
- **scripts**: enable real-time output for Rich console
- **scripts**: use print instead of console.print for CI JSON output
- **ci**: use uv run for scripts in GitHub Actions workflows
- **scripts**: modularize common utilities into lib package
- **plugin.sqlalchemy**: 메타데이터 선언을 직접 사용하도록 변경
- **post_processor**: 불필요한 asyncio 임포트 제거
- **plugin.sqlalchemy**: 방어로직에 대한 테스트 커버리지 제외
- **plugin.sqlalchemy**: 정적 타입 검사 오류 수정
- 잘못된 참조 경로 수정
- **core**: 누락된 ABC 상속 추가

### 리팩터링

- **sqlalchemy**: split AbstractTable into base and mappable classes
- **harness**: compress behavioral-guidelines and tool-usage instructions for token efficiency (#22)
- **event**: unify event interfaces with EventBus/Transport abstraction
- **harness**: 크로스파일 중복 제거 및 토큰 효율 원칙 추가
- merge adr instruction into architecture-decision skill
- **agent**: mermaid 도구 추가
- **event**: update pointcut annotations for async and sync transaction handling
- **harness**: optimize token budget for all harness files
- **agent**: 정리된 도구 목록 및 문서 규칙 개선
- split agent instructions for smaller context window
- **agent**: update tools list in spakky-dev agent configuration
- **core**: replace Any with object in annotation.py
- **core,rabbitmq**: add explanatory comments to type: ignore
- **all**: 불필요한 선언 제거
- **core.domain**: 불필요한 코드 베이스 제거 및 마커 클래스 정의
- 불필요한 성능 저하 방지를 위해 deepcopy 호출 제거

### Perf

- **ci**: separate coverage job from test matrix

## v5.0.1 (2025-12-06)

### 수정

- **plugin.rabbitmq**: 잘못된 환경변수 문서 수정

## v5.0.0 (2025-12-06)

### 기능 추가

- **core**: 순환 참조 발생 시, 오류 표현 형식 개선
- **core.domain**: Entity mutation 발생 시, updated_at & version 필드를 자동으로 업데이트
- **core**: ApplicationContext.stop에 스레드 락 추가
- **plugin.security**: 플러그인 구조 템플릿 셋업
- ApplicationContext의 싱글톤 캐시 Thread lock 추가
- **all**: :rotating_light: spakky-domain 내의 이벤트, 영속성 관련 코드를 별도 코어 패키지로 분리
- 통합 네임스페이스 영역을 제공하도록 기존 패키지 구조 수정
- **core**: 인터페이스 선언을 Protocol 기반에서 ABC로 변경
- ddd와 event 패키지 분리

### 수정

- **all**: 잘못된 의존성 업데이트 수정
- **all**: Release CI 오류 수정
- **all**: import shortcut 경로 제공
- **core.domain**: 해쉬 생성 로직 수정
- ValueObject의 XOR 기반 해쉬 처리 수정
- **all**: 타입, 환경변수 관련 오류 수정
- **all**: 누락된 테스트 관련 설정 및 파일 이동 수정
- **spakky-data**: 테스트 디스커버리 및 커버리지 관련 설정 수정

### 리팩터링

- **core**: Pod 탐색 로직 최적화
- 테스트 코드 경로 수정

## v4.0.0 (2025-11-29)

### 기능 추가

- **core**: add ensure_importable function for sys.path management
- built-in aspect enable 메서드 제거
- Logger 의존성 주입 메커니즘 제거

### 수정

- **rabbitmq**: 관련 코드 원복 및 assertion 제거
- **rabbitmq**: 이벤트 핸들러의 스코프 수정
- **rabbitmq**: EventConsumer의 의존성 스코프를 Context로 변경

## v3.4.0 (2025-11-28)

### 기능 추가

- kafka 플러그인 추가
- RabbitMQ SSL 프로토콜 지원 추가
- kafka 플러그인 프로젝트 추가
- RabbitMQ 설정 환경변수 prefix를 상수로 관리
- RabbitMQ 설정을 환경변수에 바로 로드할 수 있도록 수정

### 수정

- **kafka**: 잘못된 코드 제거
- **kafka**: 누락된 커버리지 설정 복구
- **kafka**: 누락된 Test 의존성 추가

### 리팩터링

- RabbitMQ 플러그인 패키지 구조 리팩터
- **rabbitmq**: 내부 이벤트 ser/des을 pydantic의 TypeAdapter 기반 처리로 전환
- 이벤트 관련 에러 정의 지점을 core 프레임워크로 이전

## v3.3.3 (2025-11-27)

### 리팩터링

- simplify error classes and clean up type annotations

## v3.3.2 (2025-11-26)

### 수정

- **release**: create tag after uv.lock update to prevent detached tags

## v3.3.1 (2025-11-26)

### 수정

- standardize 'monorepo' spelling across codebase

## v3.3.0 (2025-11-26)

### 기능 추가

- **typer**: reset context before executing cli endpoints
- **security**: document signature refresh after claim mutation
- **rabbitmq**: clarify context reuse safeguards for consumers
- **fastapi**: guard context per request when wiring routes
- **core**: document implicit scan path resolution
- **rabbitmq**: Message 관련 데이터 유효성 검사 실패 시 raise Error 추가
- **typer**: Context 스코프 제어 로직 추가
- **rabbitmq**: Context 스코프 제어 로직 추가
- **fastapi**: Context 스코프 제어 지점을 미들웨어에서 endpoint 개시 시점으로 변경
- **fastapi**: FastAPI lifespan에 Application stop 로직 주입

### 수정

- **ci**: exclude metadata files from package change detection
- **ci**: extract only latest version section for changelog and release notes
- **typer**: remove test comment from docstring
- **security**: remove test comment from docstring
- **rabbitmq**: remove test comment from docstring
- **ci**: only bump packages with actual file changes
- **fastapi**: remove test comment from docstring
- **core**: remove test comment from __init__.py
- **ci**: use tomllib instead of toml for Python 3.11+ compatibility
- **typer**: prepare for release
- **security**: prepare for release
- **rabbitmq**: prepare for release
- **fastapi**: prepare for release
- **core**: add pyrefly search_path for scripts and prepare for release
- **typer**: remove test comment from __init__.py
- **security**: remove test comment from __init__.py
- **rabbitmq**: remove test comment from __init__.py
- **fastapi**: remove test comment from __init__.py
- **core**: remove test comment from __init__.py
- **typer**: trigger release test
- **security**: trigger release test
- **rabbitmq**: trigger release test
- **fastapi**: trigger release test
- **core**: trigger release test
- **rabbitmq**: Context 초기화 지점을 Consumer Pod에서 PostProcessor로 이동

### 리팩터링

- **ci**: improve release workflow with unified commits
- **ci**: extract release workflow shell scripts to Python modules
- **core**: add custom constructors to error classes for detailed messages
- **rabbitmq**: call super().__init__ in error classes
- **fastapi**: call super().__init__ in AbstractSpakkyFastAPIError
- **core**: remove __str__ from AbstractSpakkyFrameworkError and use message attribute in tests
