"""Framework-owned agent execution loop (ADR-0013 §1).

The runner generalizes the manual model -> tool -> evidence -> terminate loop
that ADR-0009 left in developer ``execute()`` bodies. A developer declares an
``@Agent`` spec plus ``@agent_tool`` methods; the framework provides the loop.
The runner consumes the provider-neutral model stream (C2), dispatches tool
calls through the discovered catalog (C4), records boundary/evidence (C3 model
contracts), consumes durable signals, drives the unified HITL pause -> approval
request -> resume flow (ADR-0013 §5), and terminates with a typed final output
shaped by ``spec.output_type``.

The runner exposes two streams over the same orchestration. ``run()`` yields the
public ``AgentYield`` vocabulary that inbound adapters already consume. ``run_events()``
yields the protocol-neutral ``AgentEvent`` taxonomy (ADR-0013 §3) that AG-UI (#414)
and A2A (#415) adapters project losslessly: the runner emits message/reasoning
deltas, the tool-call ``start``/``args-delta``/``end``/``result`` lifecycle, and
run/step boundaries as distinct events carrying attribution (agent / run / parent /
conversation), rather than collapsing them into coarse ``AgentYield`` items that an
adapter would have to re-expand. The fine-grained model-stream channels (C2
``ModelStreamEventKind`` message/reasoning/tool-args deltas) project one-to-one onto
the neutral taxonomy; ``REASONING_DELTA`` is omitted when the model declares no
reasoning capability (graceful degrade, ADR-0013 §4).
"""

from asyncio import (
    FIRST_COMPLETED,
    CancelledError,
    TimeoutError,
    ensure_future,
    get_running_loop,
    shield,
    timeout_at,
    to_thread,
    wait,
)
from contextlib import asynccontextmanager, suppress
from collections.abc import (
    AsyncGenerator,
    Awaitable,
    Callable,
    Mapping,
    Sequence,
)
from copy import copy
from datetime import UTC, datetime, timedelta
from dataclasses import asdict, dataclass, field, is_dataclass, replace
from decimal import Decimal, InvalidOperation
from hashlib import sha256
from inspect import iscoroutinefunction, signature
from json import dumps
from logging import getLogger
from math import isfinite
from time import time_ns
from types import FunctionType

from pydantic import BaseModel, ValidationError

from spakky.agent.approval import (
    AgentApprovalDecisionOutcome,
    AgentApprovalPlan,
    AgentApprovalRequest,
    materialize_agent_approval_decision_state,
    parse_agent_approval_decision_signal,
    plan_agent_tool_approval,
)
from spakky.agent.cancellation import (
    begin_agent_cancellation,
    complete_agent_cancellation,
    run_agent_cancellation_cleanup,
)
from spakky.agent.compaction import validate_tool_call_groups
from spakky.agent.content import (
    model_content_size,
    restore_model_content,
    serialize_model_content,
)
from spakky.agent.cost import AgentPricingError, ModelCost, ModelPricingCatalog
from spakky.agent.context import (
    AgentContext,
    IAgentContextProvider,
    _agent_context_fingerprint,
    combine_agent_contexts,
    prepare_agent_context,
)
from spakky.agent.delegation import DelegationToolResult
from spakky.agent.dispatcher import AgentToolDispatcher
from spakky.agent.error import (
    AbstractSpakkyAgentError,
    AgentDefinitionError,
    AgentModelConfigurationError,
    AgentPersistenceConfigurationError,
    AgentSignalInboxConflictError,
    AgentSignalMailboxConfigurationError,
    AgentToolDispatchError,
)
from spakky.agent.event import (
    AgentEvent,
    AgentEventAttribution,
    ArtifactEvent,
    MessageDeltaEvent,
    ReasoningDeltaEvent,
    RunFinishedEvent,
    RunPausedEvent,
    RunStartedEvent,
    StepFinishedEvent,
    StepStartedEvent,
    ToolCallArgsDeltaEvent,
    ToolCallEndEvent,
    ToolCallResultEvent,
    ToolCallStartEvent,
)
from spakky.agent.evidence import (
    AgentEvidence,
    AgentEvidenceCandidate,
    AgentEvidenceKind,
)
from spakky.agent.execution import Agent, RecoveryStrategy, StreamingExposureMode
from spakky.agent.hooks import AgentSignalHookDescriptor
from spakky.agent.inbound import RunAgentInput
from spakky.agent.interfaces.model import (
    AbstractAgentModelError,
    AgentModelStepRestartError,
    IAgentModel,
    JsonSchemaConstraint,
    ModelCapability,
    ModelError,
    ModelMessage,
    ModelMessageRole,
    ModelRequest,
    ModelResponse,
    ModelSelection,
    ModelStreamEvent,
    ModelStreamEventKind,
    ModelToolCall,
    ModelToolChoice,
    ModelToolSpec,
    ModelUsage,
    ToolCallingSpec,
)
from spakky.agent.interfaces.repository import (
    IAgentEvidenceRepository,
    IAgentSignalRepository,
    IAgentStateRepository,
)
from spakky.agent.interfaces.task_store import ConversationTurn, ITaskStore
from spakky.agent.mailbox import AgentRunMailbox, IAgentSignalSubscriber
from spakky.agent.recovery import (
    AgentActionBoundaryCheckpoint,
    AgentActionKind,
    AgentResumeAction,
    plan_agent_resume,
)
from spakky.agent.retrieval import RetrievalContext, RetrievalTool
from spakky.agent.signal import (
    AgentSignal,
    AgentSignalKind,
    AgentSignalLane,
    AgentSteeringUpdate,
    ApprovalDecision,
)
from spakky.agent.state import (
    AgentState,
    AgentStateReason,
    AgentStateTransition,
    AgentStatus,
)
from spakky.agent.structured_output import _structured_output_contract
from spakky.agent.telemetry import (
    AgentSpanKind,
    AgentSpanRecord,
    AgentSpanStatus,
    AgentTelemetryError,
    IAgentTelemetry,
)
from spakky.agent.tooling import (
    AgentToolDescriptor,
    AgentToolCatalog,
    AgentToolRuntimeContext,
    IAgentToolProvider,
    Idempotency,
)
from spakky.agent.types import JsonObject, JsonValue
from spakky.agent.yield_ import (
    AgentYield,
    AgentYieldKind,
    Approval,
    Cancel,
    Error,
    Evidence,
    Final,
    Progress,
    Token,
    Tool,
)
from spakky.core.common.error import AbstractSpakkyFrameworkError
from spakky.core.common.mutability import Immutable, Mutable, fields

logger = getLogger(__name__)

DEFAULT_SYSTEM_INSTRUCTION = "Use the declared tools to accomplish the objective."
"""Fallback system message when an agent spec declares no instructions."""

ESTIMATED_CHARACTERS_PER_TOKEN = 4
"""Provider-neutral characters-per-token ratio for the compaction trigger estimate.

The core cannot call a provider tokenizer (it stays protocol-neutral, ADR-0013
§2), so the compaction trigger estimates token count from transcript length using
the widely-used ~4-characters-per-token approximation. The estimate only decides
*whether* the declared chain runs; the strategies themselves bound the result, so
an approximate trigger is sufficient.
"""


def _estimate_token_count(history: tuple[ModelMessage, ...]) -> int:
    """Estimate the token cost of a history from its transcript length."""
    characters = sum(model_content_size(message.content) for message in history)
    return characters // ESTIMATED_CHARACTERS_PER_TOKEN


@dataclass(frozen=True, slots=True)
class AgentRunResult:
    """Neutral terminal summary returned when a spec declares no output type."""

    state_id: str
    status: str
    tool_calls: tuple[str, ...]
    evidence_count: int


EVIDENCE_CLOCK_STEP = timedelta(microseconds=1)
"""Smallest gap kept between two evidence timestamps of one runner."""

RUNNER_CHECKPOINT_METADATA_KEY = "runner_checkpoint"
"""Durable state metadata key holding an interrupted iterative loop."""

LIMIT_MAX_STEPS_CODE = "agent_max_steps_exceeded"
LIMIT_MAX_TOOL_CALLS_CODE = "agent_max_tool_calls_exceeded"
LIMIT_MAX_TOKENS_CODE = "agent_max_tokens_exceeded"
LIMIT_USAGE_UNAVAILABLE_CODE = "agent_usage_unavailable"
LIMIT_MAX_COST_CODE = "agent_max_cost_exceeded"
LIMIT_COST_UNAVAILABLE_CODE = "agent_cost_unavailable"
LIMIT_TIMEOUT_CODE = "agent_timeout"
MODEL_EXECUTION_ERROR_CODE = "agent_model_execution_failed"
MODEL_STEP_RESTART_CODE = "agent_model_step_restarted"
"""Progress and telemetry code of a model step its adapter asked to redo."""
TOOL_EXECUTION_ERROR_CODE = "agent_tool_execution_failed"
CHECKPOINT_ERROR_CODE = "agent_checkpoint_invalid"
APPROVAL_ERROR_CODE = "agent_approval_invalid"
SYNC_TOOL_TIMEOUT_ERROR_CODE = "agent_sync_tool_timeout_unenforceable"
SIGNAL_PROJECTION_ERROR_CODE = "agent_signal_projection_unsupported"


@dataclass(frozen=True, slots=True)
class _PreparedToolCall:
    """Fully validated and authority-planned tool call in one model batch."""

    call: ModelToolCall
    descriptor: AgentToolDescriptor
    approval: AgentApprovalPlan


@dataclass(slots=True)
class _ModelStepAccumulator:
    """Collect one terminal model response before any tool dispatch."""

    content: list[str] = field(default_factory=list)
    candidates: list[ModelToolCall] = field(default_factory=list)
    structured_outputs: list[JsonValue] = field(default_factory=list)
    usage: ModelUsage | None = None
    metadata: dict[str, JsonValue] = field(default_factory=dict)
    error: ModelError | None = None
    terminal_count: int = 0

    def consume(self, event: ModelStreamEvent) -> None:
        """Accumulate terminal content, candidates, usage, routing, and errors."""
        if event.kind is ModelStreamEventKind.TOKEN_DELTA:
            self.content.append(event.token_delta or "")
        elif event.kind is ModelStreamEventKind.MESSAGE_DELTA:
            self.content.append(event.message_delta or "")
        elif (
            event.kind is ModelStreamEventKind.TOOL_CALL_CANDIDATE
            and event.tool_call is not None
        ):
            self.candidates.append(event.tool_call)
        elif event.kind is ModelStreamEventKind.ERROR and event.error is not None:
            self.error = event.error
        elif event.kind is ModelStreamEventKind.STRUCTURED_OUTPUT:
            self.structured_outputs.append(event.structured_output)
        elif event.kind is ModelStreamEventKind.DONE:
            self.terminal_count += 1
        if event.usage is not None:
            self.usage = event.usage
        self.metadata.update(event.metadata)


@dataclass(slots=True)
class _SignalInbox:
    """In-memory view of one run's unconsumed signals.

    With a live mailbox the durable ledger is read exactly once, when the run
    opens its inbox; later observations drain only mailbox deliveries, so an
    idle or busy run without new signals issues no ledger queries. Without a
    mailbox the ledger is re-read at each safe-boundary observation (no timed
    polling) and in-flight work cannot be interrupted.
    """

    state_id: str
    repository: "_OffloadedSignalRepository"
    mailbox: AgentRunMailbox | None
    pending: dict[str, AgentSignal] = field(default_factory=dict)
    consumed: set[str] = field(default_factory=set)
    # fresh records an admission the current wait loop has not yet observed, so
    # a boundary check that drained the mailbox cannot swallow a wake-up.
    fresh: bool = False

    async def replay(self) -> None:
        """Admit unconsumed ledger rows once at run start or resume."""
        for signal in await self.repository.list_pending(self.state_id):
            self._admit(signal)

    async def signals(self) -> tuple[AgentSignal, ...]:
        """Return unconsumed signals in ledger-then-arrival order."""
        if self.mailbox is None:
            return tuple(await self.repository.list_pending(self.state_id))
        for signal in self.mailbox.drain():
            self._admit(signal)
        return tuple(self.pending.values())

    async def consume(self, signal: AgentSignal) -> AgentSignal:
        """Acknowledge an applied signal in the ledger, then forget it."""
        consumed = await self.repository.mark_consumed(signal.id)
        self.pending.pop(signal.id, None)
        self.consumed.add(signal.id)
        return consumed

    async def wait_for_arrival(self) -> None:
        """Return once a signal arrived since the previous wait."""
        if self.mailbox is None:
            raise AgentSignalMailboxConfigurationError()
        if not self.fresh:
            await self.mailbox.wait()
        self.fresh = False

    def _admit(self, signal: AgentSignal) -> None:
        if signal.agent_state_id != self.state_id or signal.id in self.consumed:
            return
        if signal.id not in self.pending:
            self.pending[signal.id] = signal
            self.fresh = True


async def _offload[**ParametersT, ResultT](
    function: Callable[ParametersT, ResultT],
    *args: ParametersT.args,
    **kwargs: ParametersT.kwargs,
) -> ResultT:
    """Run one blocking persistence call on a worker thread and wait for it.

    The synchronous ports do database I/O, so calling them on the event loop
    would stall every other coroutine, including one that holds a lock the call
    waits for. A worker thread cannot be interrupted: when the awaiting task is
    cancelled, the call is still awaited to its end so it does not outlive the
    scope (session, transaction) its caller owns. Only a second cancellation
    during that wait leaves the call running behind.
    """
    call = ensure_future(to_thread(function, *args, **kwargs))
    try:
        return await shield(call)
    except CancelledError:
        await wait((call,))
        if call.exception() is not None:
            logger.warning(
                "Agent persistence call failed after its run was cancelled",
                exc_info=call.exception(),
            )
        raise


@dataclass(frozen=True, slots=True)
class _OffloadedStateRepository:
    """Awaitable view of a synchronous state repository."""

    repository: IAgentStateRepository

    async def get(self, state_id: str) -> AgentState:
        return await _offload(self.repository.get, state_id)

    async def get_or_none(self, state_id: str) -> AgentState | None:
        return await _offload(self.repository.get_or_none, state_id)

    async def save(self, state: AgentState) -> AgentState:
        return await _offload(self.repository.save, state)


@dataclass(frozen=True, slots=True)
class _OffloadedSignalRepository:
    """Awaitable view of a synchronous signal ledger."""

    repository: IAgentSignalRepository

    async def list_pending(self, state_id: str) -> Sequence[AgentSignal]:
        return await _offload(self.repository.list_pending, state_id)

    async def mark_consumed(self, signal_id: str) -> AgentSignal:
        return await _offload(self.repository.mark_consumed, signal_id)


@dataclass(frozen=True, slots=True)
class _OffloadedEvidenceRepository:
    """Awaitable view of a synchronous evidence repository."""

    repository: IAgentEvidenceRepository

    async def append(self, evidence: AgentEvidence) -> AgentEvidence:
        return await _offload(self.repository.append, evidence)

    async def list_by_state(self, state_id: str) -> Sequence[AgentEvidence]:
        return await _offload(self.repository.list_by_state, state_id)

    async def count_by_state(self, state_id: str) -> int:
        return await _offload(self.repository.count_by_state, state_id)

    async def has_step_evidence(
        self,
        state_id: str,
        kind: AgentEvidenceKind,
        model_step: int,
        digest: str,
    ) -> bool:
        return await _offload(
            self.repository.has_step_evidence, state_id, kind, model_step, digest
        )


@dataclass(frozen=True, slots=True)
class _OffloadedTaskStore:
    """Awaitable view of a synchronous conversation-history store."""

    store: ITaskStore

    async def load_history(self, conversation_id: str) -> Sequence[ConversationTurn]:
        return await _offload(self.store.load_history, conversation_id)

    async def append_turns(
        self, conversation_id: str, turns: Sequence[ConversationTurn]
    ) -> None:
        await _offload(self.store.append_turns, conversation_id, turns)


def _utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class _EvidenceClock:
    """Strictly increasing timestamps for the evidence one runner appends.

    Evidence is read back ordered by ``created_at``. Two artifacts appended
    within one clock tick would tie, so a reading that does not advance is
    moved one microsecond past the previous one.
    """

    now: Callable[[], datetime] = _utc_now
    # last is None until this runner appends or observes its first evidence.
    last: datetime | None = None
    observed_states: set[str] = field(default_factory=set)

    def next(self) -> datetime:
        """Return a timestamp later than every earlier one from this clock."""
        moment = self.now()
        if self.last is not None and moment <= self.last:
            moment = self.last + EVIDENCE_CLOCK_STEP
        self.last = moment
        return moment

    def observe(self, state_id: str, stored: Sequence[AgentEvidence]) -> None:
        """Move past the evidence a resumed run already has.

        Another runner, process or host wrote those rows from its own clock. A
        resumed run must still sort after them when this host's clock is behind.
        A stored timestamp without a timezone is read as UTC.
        """
        self.observed_states.add(state_id)
        for evidence in stored:
            moment = evidence.created_at
            if moment is None:
                continue
            if moment.tzinfo is None:
                moment = moment.replace(tzinfo=UTC)
            if self.last is None or moment > self.last:
                self.last = moment


class _SteeringRestart(Exception):
    """Internal control transfer after a model generation becomes obsolete."""


@dataclass(slots=True)
class _ExecutionContext:
    """Mutable counters, transcript, and pending batch for one runner invocation."""

    state_id: str
    steering: dict[str, AgentSteeringUpdate] = field(default_factory=dict, init=False)
    steering_notifications: list[Progress] = field(default_factory=list, init=False)
    input_revision: int = field(default=0, init=False)
    steering_rehydration: dict[str, str] = field(default_factory=dict, init=False)
    history: list[ModelMessage]
    steering_input_required: bool = False
    steering_enabled: bool = False
    assistant_text: list[str] = field(default_factory=list)
    tool_calls: list[str] = field(default_factory=list)
    step_count: int = 0
    tool_call_count: int = 0
    total_tokens: int = 0
    total_cost: Decimal | None = None
    last_step_cost: ModelCost | None = None
    pricing_fingerprint: str | None = None
    pricing_version: str | None = None
    cost_currency: str | None = None
    seen_call_ids: set[str] = field(default_factory=set)
    approved_call_fingerprints: set[str] = field(default_factory=set)
    pending_calls: list[ModelToolCall] = field(default_factory=list)
    deadline: float | None = None
    route_metadata: dict[str, JsonValue] = field(default_factory=dict)
    restored_from_checkpoint: bool = False
    terminal_error: ModelError | None = None
    event_cancel_error: JsonObject | None = None
    provider_context: AgentContext | None = None
    context_evidence_steps: set[int] = field(default_factory=set)
    final_output: object | None = None
    final_output_json: JsonValue = None
    static_context_fingerprint: str | None = None
    initial_history_length: int = 0
    input_fingerprint: str | None = None
    checkpoint_revision: int = 0
    conversation_id: str = ""
    user_turn: str = ""
    persist_session_turn: bool = True

    @property
    def counters(self) -> JsonObject:
        counters: dict[str, JsonValue] = {
            "model_steps": self.step_count,
            "tool_calls": self.tool_call_count,
            "total_tokens": self.total_tokens,
        }
        if self.total_cost is not None:
            counters.update(
                {
                    "total_cost": str(self.total_cost),
                    "cost_currency": self.cost_currency,
                    "pricing_version": self.pricing_version,
                }
            )
        if self.steering_enabled:
            counters["input_revision"] = self.input_revision
        return counters


@dataclass(frozen=True, slots=True)
class _AuthorizationResult:
    """Authority evaluation outcome for an already validated pending batch."""

    approvals: tuple[AgentYield[object], ...] = ()
    prepared: tuple[_PreparedToolCall, ...] = ()
    error: ModelError | None = None
    paused: bool = False


@dataclass(frozen=True, slots=True)
class AgentRunner:
    """Framework-owned standard agent loop bound to one agent instance.

    Durable repositories are ``None`` for a stateless agent (one that declares
    no ``accepted_signals`` and no action-boundary recovery). In that mode the
    runner skips state/evidence/signal handling and runs model -> tool -> final.
    """

    agent: Agent
    # target: the @Agent instance owning the @agent_tool callables — no base type.
    target: object
    model: IAgentModel
    states: IAgentStateRepository | None = None
    signals: IAgentSignalRepository | None = None
    evidence: IAgentEvidenceRepository | None = None
    # task_store is None for a run that has no server-persisted conversation; the
    # caller then carries history inline via RunAgentInput.message_history or runs
    # single-turn (ADR-0013 §6).
    task_store: ITaskStore | None = None
    context_provider: IAgentContextProvider | None = None
    pricing: ModelPricingCatalog | None = None
    telemetry: IAgentTelemetry | None = None
    # signal_mailbox is None when no live delivery port is wired; the runner then
    # observes the ledger only at safe boundaries and cannot wait for new input.
    signal_mailbox: IAgentSignalSubscriber | None = None
    _inboxes: dict[str, _SignalInbox] = field(
        default_factory=dict, init=False, compare=False, repr=False
    )
    _evidence_clock: _EvidenceClock = field(
        default_factory=_EvidenceClock, init=False, compare=False, repr=False
    )

    @classmethod
    def for_agent_instance(cls, instance: object) -> "AgentRunner":
        """Resolve runner ports from an agent instance's injected attributes.

        ADR-0009 stores constructor-injected ports as instance attributes, so the
        runner reads ``vars(instance)`` (the typed instance ``__dict__``, not the
        banned ``getattr``) and resolves each port by runtime type. Attribute
        names are developer-chosen, so resolution is type-driven, not name-driven.
        """
        agent = Agent.get(type(instance))
        attributes = tuple(vars(instance).values())
        model = cls._resolve_required(attributes, IAgentModel)
        if model is None:
            raise AgentModelConfigurationError(
                "Agent run requires an IAgentModel port but none was injected"
            )
        states = cls._resolve_optional(attributes, IAgentStateRepository)
        signals = cls._resolve_optional(attributes, IAgentSignalRepository)
        evidence = cls._resolve_optional(attributes, IAgentEvidenceRepository)
        task_store = cls._resolve_optional(attributes, ITaskStore)
        context_provider = cls._resolve_optional(attributes, IAgentContextProvider)
        pricing = cls._resolve_optional(attributes, ModelPricingCatalog)
        telemetry = cls._resolve_optional(attributes, IAgentTelemetry)
        signal_mailbox = cls._resolve_optional(attributes, IAgentSignalSubscriber)
        if signal_mailbox is None:
            signal_mailbox = agent.signal_mailbox
        tool_providers = tuple(
            attribute
            for attribute in attributes
            if isinstance(attribute, IAgentToolProvider)
        )
        merged_catalog = AgentToolCatalog(
            descriptors=(
                *agent.tool_catalog.descriptors,
                *(
                    descriptor
                    for provider in tool_providers
                    for descriptor in _bound_tool_provider_descriptors(provider)
                ),
            )
        )
        runner_agent = copy(agent)
        runner_agent.tool_catalog = merged_catalog
        runner = cls(
            agent=runner_agent,
            target=instance,
            model=model,
            states=states,
            signals=signals,
            evidence=evidence,
            task_store=task_store,
            context_provider=context_provider,
            pricing=pricing,
            telemetry=telemetry,
            signal_mailbox=signal_mailbox,
        )
        runner._require_durable_ports()
        return runner

    def with_model(self, model: IAgentModel) -> "AgentRunner":
        """Return a runner using a run-specific model adapter."""
        return replace(self, model=model)

    def with_pricing(self, pricing: ModelPricingCatalog) -> "AgentRunner":
        """Return a runner using a snapshot of operator-owned pricing."""
        return replace(self, pricing=pricing)

    def with_telemetry(self, telemetry: IAgentTelemetry) -> "AgentRunner":
        """Return a runner emitting completed spans to one observer."""
        return replace(self, telemetry=telemetry)

    def with_signal_mailbox(self, mailbox: IAgentSignalSubscriber) -> "AgentRunner":
        """Return a runner receiving live signals through one mailbox port."""
        return replace(self, signal_mailbox=mailbox)

    async def run(
        self,
        run_input: RunAgentInput,
    ) -> AsyncGenerator[AgentYield[object], None]:
        """Run one model-mediated agent loop, yielding the public stream."""
        started_at_ns = time_ns()
        completed = False
        outcome = "incomplete"
        error_code: str | None = None
        cost_attributes: dict[str, JsonValue] = {}
        try:
            stream = (
                self._run_stateless(run_input)
                if self.states is None
                else self._run_durable(run_input)
            )
            async for item in stream:
                if item.kind is AgentYieldKind.FINAL:
                    completed = True
                    outcome = "completed"
                    if not isinstance(item.payload, Final):
                        raise AgentDefinitionError(
                            "Agent final yield contains an invalid payload"
                        )
                    cost_attributes.update(
                        _telemetry_cost_attributes(item.payload.metadata)
                    )
                elif item.kind is AgentYieldKind.APPROVAL:
                    completed = True
                    outcome = "paused"
                    if not isinstance(item.payload, Approval):
                        raise AgentDefinitionError(
                            "Agent approval yield contains an invalid payload"
                        )
                    cost_attributes.update(
                        _telemetry_cost_attributes(item.payload.metadata)
                    )
                elif item.kind is AgentYieldKind.ERROR and isinstance(
                    item.payload, Error
                ):
                    completed = True
                    outcome = "failed"
                    error_code = item.payload.code
                    cost_attributes.update(
                        _telemetry_cost_attributes(item.payload.metadata)
                    )
                elif item.kind is AgentYieldKind.CANCEL:
                    completed = True
                    outcome = "cancelled"
                    error_code = "cancelled"
                    if not isinstance(item.payload, Cancel):
                        raise AgentDefinitionError(
                            "Agent cancel yield contains an invalid payload"
                        )
                    cost_attributes.update(
                        _telemetry_cost_attributes(item.payload.metadata)
                    )
                yield item
        except Exception:
            error_code = error_code or "agent_run_exception"
            raise
        finally:
            self._record_span(
                AgentSpanKind.RUN,
                "agent.run",
                started_at_ns,
                run_input.state_id,
                {
                    "agent.conversation.id": run_input.effective_conversation_id,
                    "agent.run.outcome": outcome,
                    "agent.run.completed": completed,
                    **cost_attributes,
                },
                error_code=error_code,
            )

    async def run_events(
        self,
        run_input: RunAgentInput,
    ) -> AsyncGenerator[AgentEvent, None]:
        """Run the bounded loop while recording one privacy-safe run span."""
        started_at_ns = time_ns()
        completed = False
        outcome = "incomplete"
        error_code: str | None = None
        cost_attributes: dict[str, JsonValue] = {}
        try:
            async for event in self._run_events_unobserved(run_input):
                if isinstance(event, RunPausedEvent):
                    completed = True
                    outcome = "paused"
                    cost_attributes.update(_telemetry_cost_attributes(event.metadata))
                elif isinstance(event, RunFinishedEvent):
                    completed = True
                    cost_attributes.update(_telemetry_cost_attributes(event.metadata))
                    if event.error is None:
                        outcome = "completed"
                    else:
                        code = event.error.get("code")
                        error_code = (
                            code if isinstance(code, str) else "agent_run_failed"
                        )
                        outcome = "cancelled" if error_code == "cancelled" else "failed"
                yield event
        except Exception:
            error_code = error_code or "agent_run_exception"
            raise
        finally:
            self._record_span(
                AgentSpanKind.RUN,
                "agent.run",
                started_at_ns,
                run_input.state_id,
                {
                    "agent.conversation.id": run_input.effective_conversation_id,
                    "agent.run.outcome": outcome,
                    "agent.run.completed": completed,
                    **cost_attributes,
                },
                error_code=error_code,
            )

    async def _run_events_unobserved(
        self,
        run_input: RunAgentInput,
    ) -> AsyncGenerator[AgentEvent, None]:
        """Run the event loop while this run's live signal inbox stays open."""
        async with self._signal_inbox(run_input.state_id):
            async for event in self._run_events_session(run_input):
                yield event

    async def _run_events_session(
        self,
        run_input: RunAgentInput,
    ) -> AsyncGenerator[AgentEvent, None]:
        """Run the bounded iterative loop as protocol-neutral lifecycle events."""
        attribution = self._event_attribution(run_input)
        state = (
            await self._ensure_active_state(run_input)
            if self.states is not None
            else None
        )
        try:
            context = await self._execution_context(run_input, state)
        except AbstractSpakkyFrameworkError as error:
            terminal = _framework_error(
                CHECKPOINT_ERROR_CODE,
                "Agent checkpoint could not be restored",
                error,
            )
            await self._fail_execution(state, terminal)
            yield RunStartedEvent(attribution)
            yield RunFinishedEvent(
                attribution,
                error=_model_error_json(terminal),
            )
            return
        cursor = _MessageCursor(state_id=run_input.state_id)
        yield RunStartedEvent(attribution, metadata=context.counters)
        if (
            state is not None
            and run_input.resume
            and context.pending_calls
            and await self._pending_resume_requires_hitl(state)
        ):
            yield _run_paused_event(
                await self._states_required().get(state.id),
                attribution,
            )
            return
        while True:
            try:
                await self._apply_steering(state, context)
                if context.steering_rehydration:
                    yield _progress_event(
                        Progress(
                            message="awaiting input rehydration",
                            current_step="steering_wait",
                        ),
                        attribution,
                    )
                    while (
                        context.steering_rehydration
                        and not await self._cancel_pending(context.state_id)
                    ):
                        await self._await_signal_arrival(context)
                        await self._apply_steering(state, context)
                    # A pending cancel falls through to the cancel poll below instead
                    # of re-entering the rehydration wait it can never satisfy.
                    if not await self._cancel_pending(context.state_id):
                        continue
            except TimeoutError:
                failure = self._timeout_error(context)
                await self._fail_execution(state, failure)
                yield RunFinishedEvent(
                    attribution,
                    error=_model_error_json(failure),
                    metadata=context.counters,
                )
                return
            except AbstractSpakkyFrameworkError as error:
                failure = await self._framework_model_error(state, context, error)
                await self._fail_execution(state, failure)
                yield RunFinishedEvent(
                    attribution,
                    error=_model_error_json(failure),
                    metadata=context.counters,
                )
                return
            for notification in context.steering_notifications:
                yield _progress_event(notification, attribution)
            context.steering_notifications.clear()
            cancel = await self._poll_cancel(state)
            if cancel is not None:
                yield RunFinishedEvent(
                    attribution,
                    error=_cancel_error(cancel),
                    metadata=context.counters,
                )
                return
            withdrawn = await self._withdrawn_input_cancel(state, context)
            if withdrawn is not None:
                yield RunFinishedEvent(
                    attribution,
                    error=_cancel_error(withdrawn),
                    metadata=context.counters,
                )
                return
            if context.pending_calls:
                outcome = await self._authorize_pending_batch(state, context)
                if outcome.error is not None:
                    await self._fail_execution(state, outcome.error)
                    yield RunFinishedEvent(
                        attribution,
                        error=_model_error_json(outcome.error),
                        metadata={**context.counters, **context.route_metadata},
                    )
                    return
                if outcome.paused:
                    current = await self._states_required().get(context.state_id)
                    yield _run_paused_event(current, attribution)
                    return
                try:
                    async for item in self._dispatch_pending_batch_as_events(
                        state,
                        context,
                        attribution,
                        cursor,
                        outcome.prepared,
                    ):
                        yield item
                except TimeoutError:
                    error = self._timeout_error(context)
                    await self._fail_execution(state, error)
                    yield RunFinishedEvent(
                        attribution,
                        error=_model_error_json(error),
                        metadata=context.counters,
                    )
                    return
                if context.event_cancel_error is not None:
                    yield RunFinishedEvent(
                        attribution,
                        error=context.event_cancel_error,
                        metadata=context.counters,
                    )
                    return
                if context.terminal_error is not None:
                    await self._fail_execution(state, context.terminal_error)
                    yield RunFinishedEvent(
                        attribution,
                        error=_model_error_json(context.terminal_error),
                        metadata={**context.counters, **context.route_metadata},
                    )
                    return
                if state is not None:
                    current = await self._states_required().get(state.id)
                    if current.status is not AgentStatus.ACTIVE:
                        yield RunFinishedEvent(
                            attribution,
                            error=_state_error(current),
                            metadata=context.counters,
                        )
                        return
                continue
            limit_error = self._before_model_limit(run_input, context)
            if limit_error is not None:
                await self._fail_execution(state, limit_error)
                yield RunFinishedEvent(
                    attribution,
                    error=_model_error_json(limit_error),
                    metadata=context.counters,
                )
                return
            context.step_count += 1
            cursor.begin_step(context.step_count)
            step_name = f"model-{context.step_count}"
            yield StepStartedEvent(
                attribution,
                step_name=step_name,
                metadata=context.counters,
            )
            accumulator = _ModelStepAccumulator()
            if state is not None:
                await self._append_boundary(
                    state.id,
                    _before_model(self._model_action_id(context.step_count)),
                )
            try:
                async for event in self._model_events(
                    run_input,
                    state,
                    context,
                ):
                    cancel = await self._poll_cancel(state)
                    if cancel is not None:
                        yield StepFinishedEvent(
                            attribution,
                            step_name=step_name,
                            metadata=context.counters,
                        )
                        yield RunFinishedEvent(
                            attribution,
                            error=_cancel_error(cancel),
                            metadata=context.counters,
                        )
                        return
                    accumulator.consume(event)
                    if state is not None:
                        async for signal_event in self._consume_inbound_signal_events(
                            state,
                            attribution,
                            context,
                        ):
                            yield signal_event
                        if context.terminal_error is not None:
                            await self._fail_execution(state, context.terminal_error)
                            yield StepFinishedEvent(
                                attribution,
                                step_name=step_name,
                                metadata=context.counters,
                            )
                            yield RunFinishedEvent(
                                attribution,
                                error=_model_error_json(context.terminal_error),
                                metadata=context.counters,
                            )
                            return
                    async for item in self._project_model_event(
                        event,
                        attribution,
                        cursor,
                        run_input,
                    ):
                        yield item
                    if accumulator.error is not None:
                        break
                revised = await self._apply_steering(state, context)
                if (
                    not revised
                    and self._provisional_steering(context)
                    and accumulator.error is None
                ):
                    yield _progress_event(
                        Progress(
                            message="awaiting finalized input",
                            current_step="steering_wait",
                        ),
                        attribution,
                    )
                while (
                    not revised
                    and self._provisional_steering(context)
                    and accumulator.error is None
                ):
                    if state is not None and await self._cancel_pending(state.id):
                        raise _SteeringRestart()
                    await self._await_signal_arrival(context)
                    revised = await self._apply_steering(state, context)
                if revised:
                    raise _SteeringRestart()
            except _SteeringRestart:
                superseded_error = await self._supersede_model_step(
                    await self._states_required().get(context.state_id),
                    context,
                    accumulator,
                )
                yield StepFinishedEvent(
                    attribution, step_name=step_name, metadata=context.counters
                )
                if superseded_error is not None:
                    await self._fail_execution(state, superseded_error)
                    yield RunFinishedEvent(
                        attribution,
                        error=_model_error_json(superseded_error),
                        metadata=context.counters,
                    )
                    return
                continue
            except AgentModelStepRestartError as restart:
                restart_error = await self._restart_model_step(state, context, restart)
                yield _progress_event(_step_restart_progress(step_name), attribution)
                yield StepFinishedEvent(
                    attribution, step_name=step_name, metadata=context.counters
                )
                if restart_error is not None:
                    await self._fail_execution(state, restart_error)
                    yield RunFinishedEvent(
                        attribution,
                        error=_model_error_json(restart_error),
                        metadata=context.counters,
                    )
                    return
                continue
            except TimeoutError:
                error = self._timeout_error(context)
                await self._fail_execution(state, error)
                yield StepFinishedEvent(
                    attribution,
                    step_name=step_name,
                    metadata=context.counters,
                )
                yield RunFinishedEvent(
                    attribution,
                    error=_model_error_json(error),
                    metadata=context.counters,
                )
                return
            except AbstractSpakkyFrameworkError as framework_error:
                error = await self._framework_model_error(
                    state,
                    context,
                    framework_error,
                )
                await self._fail_execution(state, error)
                metadata = {**context.counters, **context.route_metadata}
                yield StepFinishedEvent(
                    attribution,
                    step_name=step_name,
                    metadata=metadata,
                )
                yield RunFinishedEvent(
                    attribution,
                    error=_model_error_json(error),
                    metadata=metadata,
                )
                return
            if state is not None:
                await self._append_boundary(
                    state.id,
                    _after_model(self._model_action_id(context.step_count)),
                )
            step_error = await self._finish_model_step(
                run_input,
                state,
                context,
                accumulator,
            )
            step_metadata = self._step_metadata(context, accumulator)
            yield StepFinishedEvent(
                attribution,
                step_name=step_name,
                metadata=step_metadata,
            )
            if step_error is not None:
                await self._fail_execution(state, step_error)
                yield RunFinishedEvent(
                    attribution,
                    error=_model_error_json(step_error),
                    metadata=step_metadata,
                )
                return
            if state is not None:
                current = await self._states_required().get(state.id)
                if current.status is not AgentStatus.ACTIVE:
                    if current.status is AgentStatus.INTERRUPTED:
                        yield _run_paused_event(current, attribution)
                    else:
                        yield RunFinishedEvent(
                            attribution,
                            error=_state_error(current),
                            metadata=step_metadata,
                        )
                    return
            if await self._apply_steering(state, context):
                continue
            if context.pending_calls:
                continue
            if state is not None:
                await self._complete_state(state.id, context)
            await self._persist_turns(
                context,
            )
            yield RunFinishedEvent(
                attribution,
                metadata=self._final_event_metadata(step_metadata, context),
            )
            return

    async def _project_model_event(
        self,
        event: ModelStreamEvent,
        attribution: AgentEventAttribution,
        cursor: "_MessageCursor",
        run_input: RunAgentInput,
    ) -> AsyncGenerator[AgentEvent, None]:
        """Project one model event without dispatching a candidate batch."""
        match event.kind:
            case ModelStreamEventKind.TOKEN_DELTA:
                yield MessageDeltaEvent(
                    attribution,
                    message_id=cursor.message_id,
                    delta=event.token_delta or "",
                    metadata=event.metadata,
                )
            case ModelStreamEventKind.MESSAGE_DELTA:
                yield MessageDeltaEvent(
                    attribution,
                    message_id=cursor.message_id,
                    delta=event.message_delta or "",
                    metadata=event.metadata,
                )
            case ModelStreamEventKind.REASONING_DELTA:
                if self._reasoning_event_allowed(run_input):
                    yield ReasoningDeltaEvent(
                        attribution,
                        reasoning_id=cursor.reasoning_id,
                        delta=event.reasoning_delta or "",
                        metadata=event.metadata,
                    )
            case ModelStreamEventKind.TOOL_CALL_START if event.tool_call is not None:
                yield ToolCallStartEvent(
                    attribution,
                    call_id=cursor.start_call_id(event.tool_call),
                    tool_name=event.tool_call.name,
                    parent_message_id=cursor.message_id,
                    metadata=event.metadata,
                )
            case ModelStreamEventKind.TOOL_CALL_ARGS_DELTA if (
                event.tool_call is not None
            ):
                yield ToolCallArgsDeltaEvent(
                    attribution,
                    call_id=cursor.active_call_id(event.tool_call),
                    args_delta=event.tool_call_args_delta or "",
                    metadata=event.metadata,
                )
            case ModelStreamEventKind.TOOL_CALL_END if event.tool_call is not None:
                yield ToolCallEndEvent(
                    attribution,
                    call_id=cursor.end_call_id(event.tool_call),
                    metadata=event.metadata,
                )
            case ModelStreamEventKind.TOOL_CALL_CANDIDATE if (
                event.tool_call is not None
            ):
                call_id, start_needed, end_needed = cursor.candidate_frame(
                    event.tool_call
                )
                metadata = {**event.metadata, **event.tool_call.metadata}
                if "input_revision" in event.metadata:
                    metadata["input_revision"] = event.metadata["input_revision"]
                if start_needed:
                    yield ToolCallStartEvent(
                        attribution,
                        call_id=call_id,
                        tool_name=event.tool_call.name,
                        parent_message_id=cursor.message_id,
                        metadata=metadata,
                    )
                if end_needed:
                    yield ToolCallEndEvent(
                        attribution,
                        call_id=call_id,
                        metadata=metadata,
                    )
            case _:
                return

    def _event_attribution(
        self,
        run_input: RunAgentInput,
    ) -> AgentEventAttribution:
        return AgentEventAttribution(
            agent_id=self._agent_type(),
            run_id=run_input.state_id,
            conversation_id=run_input.effective_conversation_id,
            parent_run_id=run_input.parent_run_id,
        )

    async def _complete_state(
        self,
        state_id: str,
        context: _ExecutionContext,
    ) -> None:
        current = await self._states_required().get(state_id)
        completed = await self._states_required().save(
            replace(
                current,
                status=AgentStatus.COMPLETED,
                transition=AgentStateTransition.COMPLETED,
                current_activity="run completed",
            )
        )
        await self._save_context(completed, context)

    async def _run_stateless(
        self,
        run_input: RunAgentInput,
    ) -> AsyncGenerator[AgentYield[object], None]:
        context = await self._execution_context(run_input, None)
        async for item in self._run_iterative_yields(run_input, None, context):
            yield item

    async def _run_durable(
        self,
        run_input: RunAgentInput,
    ) -> AsyncGenerator[AgentYield[object], None]:
        async with self._signal_inbox(run_input.state_id):
            async for item in self._run_durable_session(run_input):
                yield item

    async def _run_durable_session(
        self,
        run_input: RunAgentInput,
    ) -> AsyncGenerator[AgentYield[object], None]:
        states = self._states_required()
        state = await self._ensure_active_state(run_input)
        try:
            context = await self._execution_context(run_input, state)
        except AbstractSpakkyFrameworkError as error:
            yield await self._fail_on_model_error(
                state,
                _framework_error(
                    CHECKPOINT_ERROR_CODE,
                    "Agent checkpoint could not be restored",
                    error,
                ),
            )
            return
        if run_input.resume:
            if context.pending_calls:
                if await self._pending_resume_requires_hitl(state):
                    yield _progress(
                        "resume action: require_hitl",
                        "resume",
                    )
                    return
                yield _progress(
                    "resume action: pending tool batch",
                    "resume",
                )
            else:
                yield await self._emit_resume_plan(state)
                state = await states.get(run_input.state_id)
        async for item in self._run_iterative_yields(run_input, state, context):
            yield item

    async def _pending_resume_requires_hitl(self, state: AgentState) -> bool:
        plan = plan_agent_resume(
            state,
            await self._evidence_required().list_by_state(state.id),
            await self._pending_signals(state.id),
        )
        if (
            plan.action is AgentResumeAction.REQUIRE_HITL
            and plan.boundary is not None
            and plan.boundary.action_kind is AgentActionKind.TOOL_CALL
        ):
            await self._states_required().save(plan.state)
            return True
        return False

    async def _run_iterative_yields(
        self,
        run_input: RunAgentInput,
        state: AgentState | None,
        context: _ExecutionContext,
    ) -> AsyncGenerator[AgentYield[object], None]:
        """Run the shared bounded model/batch loop for the public yield surface."""
        while True:
            try:
                await self._apply_steering(state, context)
                if context.steering_rehydration:
                    yield _progress("awaiting input rehydration", "steering_wait")
                    while (
                        context.steering_rehydration
                        and not await self._cancel_pending(context.state_id)
                    ):
                        await self._await_signal_arrival(context)
                        await self._apply_steering(state, context)
                    # A pending cancel falls through to the cancel poll below instead
                    # of re-entering the rehydration wait it can never satisfy.
                    if not await self._cancel_pending(context.state_id):
                        continue
            except TimeoutError:
                yield await self._fail_on_model_error(
                    state, self._timeout_error(context)
                )
                return
            except AbstractSpakkyFrameworkError as error:
                yield await self._fail_on_model_error(
                    state, await self._framework_model_error(state, context, error)
                )
                return
            for notification in context.steering_notifications:
                yield AgentYield(kind=AgentYieldKind.PROGRESS, payload=notification)
            context.steering_notifications.clear()
            cancel = await self._poll_cancel(state)
            if cancel is not None:
                yield cancel
                return
            withdrawn = await self._withdrawn_input_cancel(state, context)
            if withdrawn is not None:
                yield withdrawn
                return
            if context.pending_calls:
                authorization = await self._authorize_pending_batch(state, context)
                for approval in authorization.approvals:
                    yield approval
                if authorization.paused:
                    return
                if authorization.error is not None:
                    yield await self._fail_on_model_error(state, authorization.error)
                    return
                try:
                    async for item in self._dispatch_pending_batch_as_yields(
                        run_input,
                        state,
                        context,
                        authorization.prepared,
                    ):
                        yield item
                except TimeoutError:
                    error = self._timeout_error(context)
                    yield await self._fail_on_model_error(state, error)
                    return
                if context.terminal_error is not None:
                    yield await self._fail_on_model_error(state, context.terminal_error)
                    return
                if state is not None:
                    current = await self._states_required().get(state.id)
                    if current.status is not AgentStatus.ACTIVE:
                        if current.status is AgentStatus.CANCELLED:
                            return
                        yield _error_yield(_state_model_error(current))
                        return
                continue
            limit_error = self._before_model_limit(run_input, context)
            if limit_error is not None:
                yield await self._fail_on_model_error(state, limit_error)
                return
            context.step_count += 1
            step_name = f"model-{context.step_count}"
            yield _progress("preparing model request", step_name)
            accumulator = _ModelStepAccumulator()
            if state is not None:
                await self._append_boundary(
                    state.id,
                    _before_model(self._model_action_id(context.step_count)),
                )
            try:
                async for event in self._model_events(run_input, state, context):
                    cancel = await self._poll_cancel(state)
                    if cancel is not None:
                        yield cancel
                        return
                    if state is not None:
                        async for signal_item in self._consume_inbound_signals(state):
                            yield signal_item
                    accumulator.consume(event)
                    if event.kind in (
                        ModelStreamEventKind.TOKEN_DELTA,
                        ModelStreamEventKind.MESSAGE_DELTA,
                    ):
                        yield _token(
                            event.token_delta or event.message_delta or "",
                            event.metadata,
                        )
                    elif (
                        event.kind is ModelStreamEventKind.REASONING_DELTA
                        and self._reasoning_event_allowed(run_input)
                    ):
                        yield _token(event.reasoning_delta or "", event.metadata)
                    if accumulator.error is not None:
                        break
                revised = await self._apply_steering(state, context)
                if (
                    not revised
                    and self._provisional_steering(context)
                    and accumulator.error is None
                ):
                    yield _progress("awaiting finalized input", "steering_wait")
                while (
                    not revised
                    and self._provisional_steering(context)
                    and accumulator.error is None
                ):
                    if state is not None and await self._cancel_pending(state.id):
                        raise _SteeringRestart()
                    await self._await_signal_arrival(context)
                    revised = await self._apply_steering(state, context)
                if revised:
                    raise _SteeringRestart()
            except _SteeringRestart:
                superseded_error = await self._supersede_model_step(
                    await self._states_required().get(context.state_id),
                    context,
                    accumulator,
                )
                if superseded_error is not None:
                    yield await self._fail_on_model_error(state, superseded_error)
                    return
                continue
            except AgentModelStepRestartError as restart:
                restart_error = await self._restart_model_step(state, context, restart)
                yield AgentYield(
                    kind=AgentYieldKind.PROGRESS,
                    payload=_step_restart_progress(step_name),
                )
                if restart_error is not None:
                    yield await self._fail_on_model_error(state, restart_error)
                    return
                continue
            except TimeoutError:
                yield await self._fail_on_model_error(
                    state, self._timeout_error(context)
                )
                return
            except AbstractSpakkyFrameworkError as framework_error:
                yield await self._fail_on_model_error(
                    state,
                    await self._framework_model_error(
                        state,
                        context,
                        framework_error,
                    ),
                )
                return
            if state is not None:
                await self._append_boundary(
                    state.id,
                    _after_model(self._model_action_id(context.step_count)),
                )
            step_error = await self._finish_model_step(
                run_input,
                state,
                context,
                accumulator,
            )
            if step_error is not None:
                yield await self._fail_on_model_error(state, step_error)
                return
            if state is not None:
                current = await self._states_required().get(state.id)
                if current.status is not AgentStatus.ACTIVE:
                    if current.status is not AgentStatus.INTERRUPTED:
                        yield _error_yield(_state_model_error(current))
                    return
            if context.pending_calls:
                continue
            if state is not None:
                await self._complete_state(state.id, context)
            await self._persist_turns(
                context,
            )
            yield self._final_yield(
                run_input.state_id,
                context.tool_calls,
                context.final_output,
                cost_metadata={
                    **_cost_metadata(context),
                    **(
                        {"input_revision": context.input_revision}
                        if context.steering_enabled
                        else {}
                    ),
                },
                evidence_count=(
                    await self._evidence_count(run_input.state_id)
                    if state is not None
                    else 0
                ),
            )
            return

    async def _execution_context(
        self,
        run_input: RunAgentInput,
        state: AgentState | None,
    ) -> _ExecutionContext:
        """Create or restore the iterative transcript and enforced counters."""
        timeout_seconds = self.agent.spec.limits.timeout_seconds
        deadline = (
            get_running_loop().time() + timeout_seconds
            if timeout_seconds is not None
            else None
        )
        static_context = combine_agent_contexts(
            prepare_agent_context(run_input.context),
            None,
        )
        static_fingerprint = _agent_context_fingerprint(static_context)
        pricing_fingerprint = None if self.pricing is None else self.pricing.fingerprint
        if state is not None and run_input.resume:
            checkpoint = state.metadata.get(RUNNER_CHECKPOINT_METADATA_KEY)
            if checkpoint is not None:
                if not isinstance(checkpoint, Mapping):
                    raise AgentDefinitionError("Agent runner checkpoint is invalid")
                await self._validate_restored_checkpoint(state.id, checkpoint)
                context = self._context_from_checkpoint(run_input.state_id, checkpoint)
                if context.static_context_fingerprint != static_fingerprint:
                    raise AgentDefinitionError(
                        "Agent resume static context does not match its checkpoint"
                    )
                if context.steering_input_required != run_input.steering_input_required:
                    raise AgentDefinitionError(
                        "Agent resume steering requirement does not match its checkpoint"
                    )
                if context.conversation_id != run_input.effective_conversation_id:
                    raise AgentDefinitionError(
                        "Agent resume conversation does not match its checkpoint"
                    )
                await self._validate_restored_input(state.id, context)
                if context.pricing_fingerprint != pricing_fingerprint:
                    raise AgentDefinitionError(
                        "Agent resume pricing does not match its checkpoint"
                    )
                await self._validate_restored_pricing(state.id, context)
                context.steering_enabled = (
                    AgentSignalKind.STEERING_INSTRUCTION
                    in self.agent.spec.accepted_signals
                )
                context.deadline = deadline
                context.restored_from_checkpoint = True
                return context
        history = list(await self._resolve_history(run_input))
        history.append(run_input.user_message())
        initial_history = tuple(history)
        return _ExecutionContext(
            state_id=run_input.state_id,
            history=history,
            steering_input_required=run_input.steering_input_required,
            steering_enabled=AgentSignalKind.STEERING_INSTRUCTION
            in self.agent.spec.accepted_signals,
            deadline=deadline,
            static_context_fingerprint=static_fingerprint,
            total_cost=Decimal(0) if self.pricing is not None else None,
            pricing_fingerprint=pricing_fingerprint,
            pricing_version=None if self.pricing is None else self.pricing.version,
            cost_currency=None if self.pricing is None else self.pricing.currency,
            initial_history_length=len(initial_history),
            input_fingerprint=_history_fingerprint(initial_history),
            conversation_id=run_input.effective_conversation_id,
            user_turn=run_input.instruction,
            persist_session_turn=not bool(run_input.message_history),
        )

    async def _model_events(
        self,
        run_input: RunAgentInput,
        state: AgentState | None,
        context: _ExecutionContext,
    ) -> AsyncGenerator[ModelStreamEvent, None]:
        """Yield one observed model step without exposing request content."""
        started_at_ns = time_ns()
        usage: ModelUsage | None = None
        routing: dict[str, JsonValue] = {}
        error_code: str | None = None
        try:
            async for event in self._model_events_unobserved(
                run_input,
                state,
                context,
            ):
                if event.usage is not None:
                    usage = event.usage
                routing.update(_routing_metadata(event.metadata))
                if event.error is not None:
                    error_code = event.error.code
                yield event
        except TimeoutError:
            error_code = LIMIT_TIMEOUT_CODE
            raise
        except AbstractAgentModelError as error:
            usage = error.model_usage
            routing.update(_routing_metadata(error.model_metadata))
            error_code = (
                MODEL_STEP_RESTART_CODE
                if isinstance(error, AgentModelStepRestartError)
                else MODEL_EXECUTION_ERROR_CODE
            )
            raise
        except AbstractSpakkyFrameworkError:
            error_code = MODEL_EXECUTION_ERROR_CODE
            raise
        except Exception:
            error_code = "agent_model_exception"
            raise
        finally:
            attributes: dict[str, JsonValue] = {
                "agent.model.step": context.step_count,
                **_telemetry_routing_attributes(routing),
            }
            if usage is not None:
                for key, value in _usage_attributes(usage).items():
                    attributes[key] = value
                model_ref = routing.get("model_ref")
                if self.pricing is not None and isinstance(model_ref, str):
                    try:
                        observed_cost = self.pricing.calculate(model_ref, usage)
                    except AgentPricingError:
                        attributes["gen_ai.usage.cost_available"] = False
                    else:
                        attributes["gen_ai.usage.cost_available"] = True
                        attributes["gen_ai.usage.cost"] = str(observed_cost.amount)
                        attributes["gen_ai.usage.cost_currency"] = (
                            observed_cost.currency
                        )
                        attributes["gen_ai.usage.pricing_version"] = (
                            observed_cost.pricing_version
                        )
            self._record_span(
                AgentSpanKind.MODEL,
                "agent.model",
                started_at_ns,
                run_input.state_id,
                attributes,
                error_code=error_code,
            )

    async def _model_events_unobserved(
        self,
        run_input: RunAgentInput,
        state: AgentState | None,
        context: _ExecutionContext,
    ) -> AsyncGenerator[ModelStreamEvent, None]:
        """Yield one model step from streaming or guarded complete execution."""
        if context.step_count == 1 and context.history:
            current_instruction = context.history[-1]
            compacted = await self._compact_history(
                tuple(context.history[:-1]),
                run_input.model_selection,
            )
            context.history = [*compacted, current_instruction]
        else:
            context.history = list(
                await self._compact_history(
                    tuple(context.history),
                    run_input.model_selection,
                )
            )
        await self._apply_steering(state, context)
        iteration_revision = context.input_revision
        steering_enabled = (
            AgentSignalKind.STEERING_INSTRUCTION in self.agent.spec.accepted_signals
        )
        agent_context = await self._context_for_step(run_input, state, context)
        request = self._model_request(
            run_input,
            tuple(context.history),
            agent_context,
        )
        if steering_enabled:
            request = replace(
                request,
                metadata={**request.metadata, "input_revision": iteration_revision},
            )
        self.model.validate_request(request)
        if (
            self.agent.spec.streaming_exposure_mode
            is StreamingExposureMode.NO_STREAM_UNTIL_FINAL_GUARDED
        ):
            response = await self._await_steerable(
                self.model.complete(request),
                state,
                context,
            )
            async for event in self._response_events(response, context):
                yield (
                    replace(
                        event,
                        metadata={
                            **event.metadata,
                            "input_revision": iteration_revision,
                        },
                    )
                    if steering_enabled
                    else event
                )
            return
        iterator = self.model.stream(request)
        try:
            while True:
                try:
                    event = await self._await_steerable(anext(iterator), state, context)
                except StopAsyncIteration:
                    return
                yield (
                    replace(
                        event,
                        metadata={
                            **event.metadata,
                            "input_revision": iteration_revision,
                        },
                    )
                    if steering_enabled
                    else event
                )
        finally:
            if isinstance(iterator, AsyncGenerator):
                await iterator.aclose()

    async def _apply_steering(
        self, state: AgentState | None, context: _ExecutionContext
    ) -> bool:
        """Consume revisioned steering before exposing a candidate or effect.

        A pending cancel suppresses consumption at every safe point, so queued
        steering stays unconsumed in the ledger when the run is cancelled.
        """
        if (
            state is None
            or AgentSignalKind.STEERING_INSTRUCTION
            not in self.agent.spec.accepted_signals
            or await self._cancel_pending(state.id)
        ):
            return False
        changed = False
        for signal in await self._pending_signals(state.id):
            if signal.kind is not AgentSignalKind.STEERING_INSTRUCTION:
                continue
            # Legacy hook-only steering retains its established contract.
            if "input_id" not in signal.payload:
                continue
            try:
                update = AgentSteeringUpdate.model_validate(signal.payload)
            except ValidationError as error:
                raise AgentDefinitionError(
                    "Agent steering update is invalid"
                ) from error
            previous = context.steering.get(update.input_id)
            if previous is not None and update.revision <= previous.revision:
                expected = context.steering_rehydration.get(update.input_id)
                rehydrating = (
                    update.revision == previous.revision
                    and expected == _json_fingerprint(update.model_dump(mode="json"))
                )
                if (
                    update.revision == previous.revision
                    and update != previous
                    and not rehydrating
                ):
                    raise AgentDefinitionError("Agent steering revision conflicts")
                if rehydrating:
                    context.steering_rehydration.pop(update.input_id)
                    context.steering[update.input_id] = update
                    context.history = [
                        replace(message, content=update.content)
                        if message.metadata.get("steering_input_id") == update.input_id
                        else message
                        for message in context.history
                    ]
                    await self._consume_signal(signal)
                    await self._save_context(state, context)
                    continue
                await self._consume_signal(signal)
                continue
            context.steering_rehydration.pop(update.input_id, None)
            await self._discard_obsolete_batch(context)
            context.assistant_text.clear()
            context.final_output = None
            context.final_output_json = None
            context.steering[update.input_id] = update
            context.input_revision += 1
            context.steering_notifications.append(
                Progress(
                    message=f"input revised: {context.input_revision}",
                    current_step="steering",
                    metadata={
                        "input_revision": context.input_revision,
                        "input_id": update.input_id,
                        "revision": update.revision,
                        "final": update.final,
                        "withdrawn": update.withdrawn,
                        "invalidate_output": True,
                    },
                )
            )
            context.history = [
                message
                for message in context.history
                if message.metadata.get("steering_input_id") != update.input_id
            ]
            if not update.withdrawn:
                context.history.append(
                    ModelMessage(
                        ModelMessageRole.USER,
                        update.content,
                        metadata={
                            "steering_input_id": update.input_id,
                            "steering_revision": update.revision,
                            "steering_final": update.final,
                            "steering_retain": update.final and update.retain,
                        },
                    )
                )
            await self._consume_signal(signal)
            changed = True
        if changed:
            await self._save_context(state, context)
        return changed

    async def _discard_obsolete_batch(self, context: _ExecutionContext) -> None:
        """Close unexecuted call correlations without inventing effect receipts."""
        if context.pending_calls:
            current = await self._states_required().get(context.state_id)
            recovery = plan_agent_resume(
                current, await self._evidence_required().list_by_state(context.state_id)
            )
            boundary = recovery.boundary
            if (
                boundary is not None
                and boundary.action_kind is AgentActionKind.APPROVAL_WAIT
            ):
                await self._append_boundary(
                    context.state_id,
                    AgentActionBoundaryCheckpoint.after_approval_wait(
                        boundary.action_id,
                        metadata={"outcome": "input_revised", "executed": False},
                    ),
                )
                await self._states_required().save(
                    replace(
                        current,
                        metadata={
                            key: value
                            for key, value in current.metadata.items()
                            if key != "approval"
                        },
                    )
                )
        for call in context.pending_calls:
            context.history.append(
                _tool_result_message(
                    call,
                    {
                        "status": "not_executed",
                        "reason": "input_revised",
                    },
                )
            )
        context.pending_calls.clear()

    async def _withdrawn_input_cancel(
        self, state: AgentState | None, context: _ExecutionContext
    ) -> AgentYield[object] | None:
        """End an input-only run when every actually observed input was withdrawn."""
        if (
            not context.steering_input_required
            or not context.steering
            or not all(item.withdrawn for item in context.steering.values())
        ):
            return None
        current = await self._states_required().get(context.state_id)
        await self._states_required().save(
            replace(
                current,
                status=AgentStatus.CANCELLED,
                transition=AgentStateTransition.CANCELLED,
                reason=AgentStateReason.INPUT_WITHDRAWN,
                current_activity="input withdrawn",
            )
        )
        await self._save_context(state, context)
        return AgentYield(
            kind=AgentYieldKind.CANCEL,
            payload=Cancel(
                reason="input_withdrawn",
                metadata={
                    **context.counters,
                    "control_outcome": "input_withdrawn",
                    "code": "agent_input_withdrawn",
                },
            ),
        )

    def _provisional_steering(self, context: _ExecutionContext) -> bool:
        return (
            (
                context.steering_input_required
                and not any(
                    item.final and not item.withdrawn
                    for item in context.steering.values()
                )
            )
            or bool(context.steering_rehydration)
            or any(
                not item.final and not item.withdrawn
                for item in context.steering.values()
            )
        )

    async def _await_steerable[_SteeringResult](
        self,
        operation: Awaitable[_SteeringResult],
        state: AgentState | None,
        context: _ExecutionContext,
    ) -> _SteeringResult:
        """Await one model operation that only the control lane may interrupt.

        The operation and the run mailbox's control lane are awaited together.
        Cancel or urgent revisioned steering cancels the in-flight task (closing
        a provider stream) and restarts the step; ordinary steering stays queued
        in the inbox until the response finishes at a safe point.
        """
        task = ensure_future(self._await_with_deadline(operation, context.deadline))
        try:
            while True:
                if await self._control_pending(state, context):
                    raise _SteeringRestart()
                mailbox = (
                    None if state is None else self._inbox_required(state.id).mailbox
                )
                if mailbox is None:
                    return await task
                control = ensure_future(mailbox.wait_control())
                try:
                    done, _ = await wait((task, control), return_when=FIRST_COMPLETED)
                finally:
                    control.cancel()
                if task in done:
                    if await self._control_pending(state, context):
                        raise _SteeringRestart()
                    return task.result()
        finally:
            if not task.done():
                task.cancel()
            if not task.done():
                with suppress(CancelledError):
                    await task
            elif not task.cancelled():
                task.exception()

    async def _control_pending(
        self, state: AgentState | None, context: _ExecutionContext
    ) -> bool:
        """Report whether a control-lane signal must interrupt in-flight work.

        Urgent steering is applied together with steering queued before it, in
        arrival order, so interrupting never reorders or drops earlier input.
        """
        if state is None:
            return False
        pending = await self._pending_signals(state.id)
        if any(signal.kind is AgentSignalKind.CANCEL for signal in pending):
            return True
        if any(
            signal.kind is AgentSignalKind.STEERING_INSTRUCTION
            and signal.lane is AgentSignalLane.CONTROL
            for signal in pending
        ):
            return await self._apply_steering(state, context)
        return False

    async def _context_for_step(
        self,
        run_input: RunAgentInput,
        state: AgentState | None,
        context: _ExecutionContext,
    ) -> AgentContext:
        dynamic: AgentContext | None = None
        if self.context_provider is not None:
            if (
                self.agent.spec.refresh_context_each_step
                or context.provider_context is None
            ):
                retrieval_started_ns = time_ns()
                try:
                    provided = await self._await_with_deadline(
                        self.context_provider.provide(run_input, context.step_count),
                        context.deadline,
                    )
                except TimeoutError:
                    self._record_retrieval_span(
                        run_input,
                        context,
                        retrieval_started_ns,
                        error_code=LIMIT_TIMEOUT_CODE,
                    )
                    raise
                except AbstractSpakkyFrameworkError:
                    self._record_retrieval_span(
                        run_input,
                        context,
                        retrieval_started_ns,
                        error_code=MODEL_EXECUTION_ERROR_CODE,
                    )
                    raise
                except Exception as error:
                    self._record_retrieval_span(
                        run_input,
                        context,
                        retrieval_started_ns,
                        error_code=MODEL_EXECUTION_ERROR_CODE,
                    )
                    raise AgentDefinitionError(
                        "Agent context provider failed"
                    ) from error
                if not isinstance(provided, AgentContext):
                    self._record_retrieval_span(
                        run_input,
                        context,
                        retrieval_started_ns,
                        error_code=MODEL_EXECUTION_ERROR_CODE,
                    )
                    raise AgentDefinitionError(
                        "Agent context provider returned an invalid value"
                    )
                self._record_retrieval_span(
                    run_input,
                    context,
                    retrieval_started_ns,
                    hit_count=len(provided.packs),
                )
                context.provider_context = provided
            dynamic = context.provider_context
        prepared_static = prepare_agent_context(run_input.context)
        prepared_dynamic = None if dynamic is None else prepare_agent_context(dynamic)
        prepared = combine_agent_contexts(prepared_static, prepared_dynamic)
        context_fingerprint = _agent_context_fingerprint(prepared)
        if (
            state is not None
            and context.step_count not in context.context_evidence_steps
            and context_fingerprint is not None
            and (
                prepared.packs
                or prepared.manifest is not None
                or prepared.digest is not None
            )
        ):
            await self._append_context_evidence(
                state.id,
                context.step_count,
                prepared,
                context_fingerprint,
            )
            context.context_evidence_steps.add(context.step_count)
        return prepared

    async def _append_context_evidence(
        self,
        state_id: str,
        model_step: int,
        context: AgentContext,
        context_fingerprint: str,
    ) -> None:
        evidence = self._evidence_required()
        manifest_ref = context.manifest.id if context.manifest is not None else None
        packs = tuple(
            {
                "id": pack.id,
                "source": pack.source,
                "role": pack.role.value,
                "sensitivity": pack.sensitivity.value,
                "freshness": pack.freshness.value,
                "relevance": pack.relevance,
                "budget": {
                    "max_tokens": pack.token_budget.max_tokens,
                    "estimated_tokens": pack.token_budget.estimated_tokens,
                    "reserved_output_tokens": pack.token_budget.reserved_output_tokens,
                },
                **(
                    {"retrieval": pack.metadata["retrieval"]}
                    if "retrieval" in pack.metadata
                    else {}
                ),
            }
            for pack in context.packs
        )
        if packs and not await evidence.has_step_evidence(
            state_id, AgentEvidenceKind.CONTEXT, model_step, context_fingerprint
        ):
            await self._append_candidate(
                state_id,
                AgentEvidenceCandidate(
                    kind=AgentEvidenceKind.CONTEXT,
                    payload={
                        "model_step": model_step,
                        "context_fingerprint": context_fingerprint,
                        "packs": packs,
                    },
                    digest=context_fingerprint,
                    manifest_ref=manifest_ref,
                    model_step=model_step,
                ),
            )
        manifest = context.manifest
        if manifest is not None and not await evidence.has_step_evidence(
            state_id,
            AgentEvidenceKind.CONTEXT_MANIFEST,
            model_step,
            context_fingerprint,
        ):
            await self._append_candidate(
                state_id,
                AgentEvidenceCandidate(
                    kind=AgentEvidenceKind.CONTEXT_MANIFEST,
                    payload={
                        "model_step": model_step,
                        "context_fingerprint": context_fingerprint,
                        "id": manifest.id,
                        "origin_ref": manifest.origin_ref,
                        "evidence_refs": tuple(manifest.evidence_refs),
                        "component_manifest_refs": manifest.metadata.get(
                            "component_manifest_refs",
                            (),
                        ),
                        "entries": tuple(
                            {
                                "pack_id": entry.pack_id,
                                "source": entry.source,
                                "role": entry.role.value,
                                "origin_ref": entry.origin_ref,
                                "evidence_ref": entry.evidence_ref,
                                "digest_ref": entry.digest_ref,
                            }
                            for entry in manifest.entries
                        ),
                    },
                    digest=context_fingerprint,
                    manifest_ref=manifest.id,
                    model_step=model_step,
                    origin_refs=tuple(
                        dict.fromkeys(
                            (
                                *(
                                    (manifest.origin_ref,)
                                    if manifest.origin_ref is not None
                                    else ()
                                ),
                                *(entry.origin_ref for entry in manifest.entries),
                            )
                        )
                    ),
                ),
            )
        digest = context.digest
        if digest is not None and not await evidence.has_step_evidence(
            state_id,
            AgentEvidenceKind.CONTEXT_DIGEST,
            model_step,
            digest.digest,
        ):
            await self._append_candidate(
                state_id,
                AgentEvidenceCandidate(
                    kind=AgentEvidenceKind.CONTEXT_DIGEST,
                    payload={
                        "model_step": model_step,
                        "context_fingerprint": context_fingerprint,
                        "id": digest.id,
                        "context_identity": digest.context_identity,
                        "source_manifest_ref": digest.source_manifest_ref,
                        "derived_from_pack_ids": tuple(digest.derived_from_pack_ids),
                        "algorithm": digest.algorithm,
                        "compression_evidence_ref": digest.compression_evidence_ref,
                        "context_digest": digest.digest,
                    },
                    digest=digest.digest,
                    manifest_ref=manifest.id if manifest is not None else None,
                    model_step=model_step,
                ),
            )

    async def _response_events(
        self,
        response: ModelResponse,
        context: _ExecutionContext,
    ) -> AsyncGenerator[ModelStreamEvent, None]:
        """Normalize complete responses into the same terminal step channels."""
        if response.content:
            yield ModelStreamEvent(
                kind=ModelStreamEventKind.MESSAGE_DELTA,
                message_delta=response.content,
                metadata=response.metadata,
            )
        normalized_calls = self._normalize_candidate_ids(
            tuple(response.tool_calls),
            context,
            reserve=False,
        )
        for call in normalized_calls:
            yield ModelStreamEvent(
                kind=ModelStreamEventKind.TOOL_CALL_START,
                tool_call=call,
                metadata=call.metadata,
            )
            yield ModelStreamEvent(
                kind=ModelStreamEventKind.TOOL_CALL_END,
                tool_call=call,
                metadata=call.metadata,
            )
            yield ModelStreamEvent(
                kind=ModelStreamEventKind.TOOL_CALL_CANDIDATE,
                tool_call=call,
                metadata=call.metadata,
            )
        if response.structured_output is not None:
            yield ModelStreamEvent(
                kind=ModelStreamEventKind.STRUCTURED_OUTPUT,
                structured_output=response.structured_output,
                metadata=response.metadata,
            )
        yield ModelStreamEvent(
            kind=ModelStreamEventKind.DONE,
            usage=response.usage,
            metadata=response.metadata,
        )

    async def _await_with_deadline[ResultT](
        self,
        awaitable: Awaitable[ResultT],
        deadline: float | None,
    ) -> ResultT:
        """Await one model/tool operation inside the run wall-clock deadline."""
        if deadline is None:
            return await awaitable
        async with timeout_at(deadline):
            return await awaitable

    async def _supersede_model_step(
        self,
        state: AgentState,
        context: _ExecutionContext,
        accumulator: _ModelStepAccumulator,
    ) -> ModelError | None:
        """Keep billable usage and close action evidence without authorizing old output."""
        context.route_metadata.update(_routing_metadata(accumulator.metadata))
        error = (
            self._record_usage(context, accumulator.usage)
            if accumulator.usage is not None
            else None
        )
        await self._append_boundary(
            state.id, _after_model(self._model_action_id(context.step_count))
        )
        await self._append_model_evidence(state.id, context, accumulator, error=error)
        await self._save_context(state, context)
        return error

    async def _restart_model_step(
        self,
        state: AgentState | None,
        context: _ExecutionContext,
        restart: AgentModelStepRestartError,
    ) -> ModelError | None:
        """Drop one model step's output while keeping what it already billed.

        Nothing the step streamed reaches the transcript or the pending tool
        batch, so its tool calls never run. A durable run still closes the
        step's action boundary and records the receipt the adapter attached.
        """
        context.route_metadata.update(_routing_metadata(restart.model_metadata))
        discarded = _ModelStepAccumulator(
            usage=restart.model_usage,
            metadata=dict(restart.model_metadata),
        )
        error = (
            self._record_usage(context, discarded.usage)
            if discarded.usage is not None
            else None
        )
        if state is not None:
            await self._append_boundary(
                state.id, _after_model(self._model_action_id(context.step_count))
            )
            await self._append_model_evidence(
                state.id, context, discarded, error=error, restarted=True
            )
            await self._save_context(state, context)
        return error

    async def _finish_model_step(
        self,
        run_input: RunAgentInput,
        state: AgentState | None,
        context: _ExecutionContext,
        accumulator: _ModelStepAccumulator,
    ) -> ModelError | None:
        """Apply usage limits, validate a whole candidate batch, and checkpoint."""
        context.route_metadata.update(_routing_metadata(accumulator.metadata))
        usage_error = self._record_usage(context, accumulator.usage)
        if usage_error is not None:
            return await self._finalize_model_step_error(
                state,
                context,
                accumulator,
                usage_error,
            )
        if accumulator.error is not None:
            return await self._finalize_model_step_error(
                state,
                context,
                accumulator,
                accumulator.error,
            )
        if accumulator.terminal_count != 1:
            return await self._finalize_model_step_error(
                state,
                context,
                accumulator,
                ModelError(
                    code="agent_model_terminal_invalid",
                    message="Agent model step requires exactly one terminal DONE event",
                ),
            )
        content = "".join(accumulator.content)
        output_type = self.agent.spec.output_type
        if output_type is not None:
            if accumulator.candidates and accumulator.structured_outputs:
                return await self._finalize_model_step_error(
                    state,
                    context,
                    accumulator,
                    _limit_error(
                        "agent_structured_output_ambiguous",
                        "Model step returned structured output with tool calls",
                        context,
                    ),
                )
            if not accumulator.candidates:
                if len(accumulator.structured_outputs) == 0:
                    return await self._finalize_model_step_error(
                        state,
                        context,
                        accumulator,
                        _limit_error(
                            "agent_structured_output_missing",
                            "Final model step did not return structured output",
                            context,
                        ),
                    )
                if len(accumulator.structured_outputs) != 1:
                    return await self._finalize_model_step_error(
                        state,
                        context,
                        accumulator,
                        _limit_error(
                            "agent_structured_output_ambiguous",
                            "Final model step returned multiple structured outputs",
                            context,
                        ),
                    )
                contract = _structured_output_contract(output_type)
                try:
                    final_output = contract.materialize(
                        accumulator.structured_outputs[0]
                    )
                    final_output_json = contract.dump(final_output)
                except AgentDefinitionError:
                    return await self._finalize_model_step_error(
                        state,
                        context,
                        accumulator,
                        _limit_error(
                            "agent_structured_output_invalid",
                            "Final structured output does not match the declared type",
                            context,
                        ),
                    )
                context.final_output = final_output
                context.final_output_json = final_output_json
        if accumulator.candidates:
            try:
                prepared = self._prepare_batch(
                    tuple(accumulator.candidates),
                    context,
                    reserve=True,
                )
            except AbstractSpakkyAgentError as error:
                return await self._finalize_model_step_error(
                    state,
                    context,
                    accumulator,
                    ModelError(
                        code="agent_tool_batch_invalid",
                        message=error.message,
                    ),
                )
            tool_limit_error = self._before_tool_batch_limit(context, len(prepared))
            if tool_limit_error is not None:
                return await self._finalize_model_step_error(
                    state,
                    context,
                    accumulator,
                    tool_limit_error,
                )
            context.seen_call_ids.update(_call_id(item.call) for item in prepared)
            context.pending_calls = [item.call for item in prepared]
            context.history.append(
                _assistant_tool_message(
                    content,
                    context.pending_calls,
                    context.route_metadata,
                )
            )
        context.assistant_text.extend(accumulator.content)
        if state is not None:
            await self._append_model_evidence(state.id, context, accumulator)
            if context.pending_calls:
                await self._save_context(state, context)
        _ = run_input
        return None

    async def _finalize_model_step_error(
        self,
        state: AgentState | None,
        context: _ExecutionContext,
        accumulator: _ModelStepAccumulator,
        error: ModelError,
    ) -> ModelError:
        """Persist any billed model step before returning its terminal error."""
        terminal = replace(
            error,
            metadata={**error.metadata, **self._step_metadata(context, accumulator)},
        )
        if state is not None:
            await self._append_model_evidence(
                state.id,
                context,
                accumulator,
                error=terminal,
            )
            await self._save_context(state, context)
        return terminal

    def _prepare_batch(
        self,
        calls: tuple[ModelToolCall, ...],
        context: _ExecutionContext,
        *,
        reserve: bool,
    ) -> tuple[_PreparedToolCall, ...]:
        """Prevalidate every descriptor, binding, correlation, and approval plan."""
        normalized = self._normalize_candidate_ids(calls, context, reserve=reserve)
        dispatcher = AgentToolDispatcher(
            target=self.target, catalog=self.agent.tool_catalog
        )
        prepared: list[_PreparedToolCall] = []
        for call in normalized:
            descriptor = dispatcher.descriptor_for(call)
            descriptor.bind_invocation(call.arguments)
            approval_context = descriptor.approval_context(call.arguments)
            approval = plan_agent_tool_approval(
                descriptor=descriptor,
                approval_id=self._approval_id(context.state_id, call),
                agent_state_id=context.state_id,
                agent_type=self._agent_type(),
                prompt=approval_context.prompt,
                action_ref=approval_context.action_ref,
                call_id=call.call_id,
                metadata={
                    **approval_context.metadata,
                    "arguments_digest": _arguments_digest(call.arguments),
                },
            )
            prepared.append(_PreparedToolCall(call, descriptor, approval))
        return tuple(prepared)

    def _normalize_candidate_ids(
        self,
        calls: tuple[ModelToolCall, ...],
        context: _ExecutionContext,
        *,
        reserve: bool,
    ) -> tuple[ModelToolCall, ...]:
        """Bind missing ids to model-step/batch indexes and reject collisions."""
        batch_ids: set[str] = set()
        normalized: list[ModelToolCall] = []
        for index, call in enumerate(calls, start=1):
            call_id = call.call_id
            if call_id is None:
                call_id = f"{context.state_id}:model-{context.step_count}:call-{index}"
            if not call_id.strip() or call_id in batch_ids:
                raise AgentToolDispatchError("Agent tool call ids must be unique")
            if reserve and call_id in context.seen_call_ids:
                raise AgentToolDispatchError("Agent tool call id was already used")
            batch_ids.add(call_id)
            normalized.append(replace(call, call_id=call_id))
        return tuple(normalized)

    async def _authorize_pending_batch(
        self,
        state: AgentState | None,
        context: _ExecutionContext,
    ) -> _AuthorizationResult:
        """Clear every authority gate before the first tool in a batch dispatches."""
        try:
            prepared = list(
                self._prepare_batch(
                    tuple(context.pending_calls), context, reserve=False
                )
            )
        except AbstractSpakkyFrameworkError as error:
            code = (
                CHECKPOINT_ERROR_CODE
                if context.restored_from_checkpoint
                else APPROVAL_ERROR_CODE
            )
            return _AuthorizationResult(
                error=_framework_error(
                    code,
                    "Agent pending tool batch is invalid",
                    error,
                    context,
                )
            )
        sync_timeout_error = self._sync_tool_timeout_error(prepared, context)
        if sync_timeout_error is not None:
            return _AuthorizationResult(error=sync_timeout_error)
        approvals: list[AgentYield[object]] = []
        for index, item in enumerate(prepared):
            if not item.approval.requires_approval:
                continue
            approval_fingerprint = self._approval_id(context.state_id, item.call)
            if approval_fingerprint in context.approved_call_fingerprints:
                continue
            if state is None:
                return _AuthorizationResult(
                    error=_approval_unavailable_error(context),
                )
            request = item.approval.request
            yield_item = item.approval.yield_item
            planned_state = item.approval.state
            if request is None or yield_item is None or planned_state is None:
                return _AuthorizationResult(
                    error=ModelError(
                        code="agent_approval_invalid",
                        message="Agent approval plan is invalid",
                        metadata=context.counters,
                    )
                )
            await self._append_boundary(
                state.id,
                _before_approval(item.call, item.descriptor),
            )
            approval_item = AgentYield[object](
                kind=yield_item.kind,
                payload=(
                    replace(
                        yield_item.payload,
                        metadata={
                            **yield_item.payload.metadata,
                            **_cost_metadata(context),
                        },
                    )
                    if isinstance(yield_item.payload, Approval)
                    else yield_item.payload
                ),
            )
            approvals.append(approval_item)
            try:
                outcome = await self._consume_approval_outcome(state.id, request)
            except AbstractSpakkyFrameworkError as error:
                return _AuthorizationResult(
                    approvals=tuple(approvals),
                    error=_framework_error(
                        APPROVAL_ERROR_CODE,
                        "Agent approval decision is invalid",
                        error,
                        context,
                    ),
                )
            if outcome is None:
                await self._save_approval_pause(state.id, planned_state, context)
                return _AuthorizationResult(
                    approvals=tuple(approvals),
                    paused=True,
                )
            if outcome.decision not in (
                ApprovalDecision.APPROVE,
                ApprovalDecision.MODIFY,
            ):
                await self._save_context(
                    await self._states_required().get(state.id), context
                )
                return _AuthorizationResult(
                    approvals=tuple(approvals),
                    paused=outcome.decision is ApprovalDecision.DEFER,
                    error=(
                        None
                        if outcome.decision is ApprovalDecision.DEFER
                        else _state_model_error(
                            await self._states_required().get(state.id)
                        )
                    ),
                )
            approved_call = item.call
            if outcome.decision is ApprovalDecision.MODIFY:
                try:
                    approved_call = replace(
                        item.call,
                        arguments=outcome.modified_payload,
                    )
                    item.descriptor.bind_invocation(approved_call.arguments)
                    updated_history = _history_with_approved_call(
                        context.history,
                        approved_call,
                    )
                except AbstractSpakkyFrameworkError as error:
                    return _AuthorizationResult(
                        approvals=tuple(approvals),
                        error=_framework_error(
                            APPROVAL_ERROR_CODE,
                            "Agent modified approval payload is invalid",
                            error,
                            context,
                        ),
                    )
                context.pending_calls[index] = approved_call
                context.history = list(updated_history)
                prepared[index] = _PreparedToolCall(
                    approved_call,
                    item.descriptor,
                    item.approval,
                )
            context.approved_call_fingerprints.add(
                self._approval_id(context.state_id, approved_call)
            )
            await self._append_boundary(
                state.id,
                _after_approval(approved_call, item.descriptor),
            )
            await self._save_context(
                await self._states_required().get(state.id), context
            )
        return _AuthorizationResult(
            approvals=tuple(approvals),
            prepared=tuple(prepared),
        )

    def _sync_tool_timeout_error(
        self,
        prepared: Sequence[_PreparedToolCall],
        context: _ExecutionContext,
    ) -> ModelError | None:
        for item in prepared:
            has_deadline = (
                context.deadline is not None
                or item.descriptor.metadata.timeout.seconds is not None
            )
            if has_deadline and not iscoroutinefunction(item.descriptor.callable):
                return _limit_error(
                    SYNC_TOOL_TIMEOUT_ERROR_CODE,
                    "Agent cannot enforce a deadline on an in-process sync tool",
                    context,
                )
        return None

    async def _dispatch_pending_batch_as_yields(
        self,
        run_input: RunAgentInput,
        state: AgentState | None,
        context: _ExecutionContext,
        prepared: Sequence[_PreparedToolCall],
    ) -> AsyncGenerator[AgentYield[object], None]:
        """Dispatch an authorized batch in order and extend continuation history."""
        for item in prepared:
            if await self._apply_steering(state, context):
                return
            cancel = await self._poll_cancel(state)
            if cancel is not None:
                yield cancel
                return
            yield _progress(
                f"dispatching tool: {item.call.name}",
                f"tool-{context.tool_call_count + 1}",
            )
            if await self._apply_steering(state, context):
                return
            if state is not None:
                await self._append_boundary(
                    state.id, _before_tool(item.descriptor, item.call)
                )
            try:
                result_object = await self._await_with_deadline(
                    self._dispatch(item.call, self._event_attribution(run_input)),
                    self._tool_deadline(context, item.descriptor),
                )
            except AbstractSpakkyFrameworkError as error:
                context.terminal_error = _framework_error(
                    TOOL_EXECUTION_ERROR_CODE,
                    "Agent tool execution failed",
                    error,
                    context,
                )
                return
            cancel = await self._poll_cancel(state)
            if cancel is not None:
                yield cancel
                return
            if state is not None:
                async for signal_item in self._consume_inbound_signals(state):
                    yield signal_item
            try:
                result, evidence = await self._commit_tool_result(
                    state,
                    context,
                    item,
                    result_object,
                )
            except AbstractSpakkyFrameworkError as error:
                context.terminal_error = _framework_error(
                    TOOL_EXECUTION_ERROR_CODE,
                    "Agent tool result is invalid",
                    error,
                    context,
                )
                return
            if evidence is not None:
                yield _evidence_yield(evidence)
            yield _tool_yield(item.descriptor, item.call, result)

    async def _dispatch_pending_batch_as_events(
        self,
        state: AgentState | None,
        context: _ExecutionContext,
        attribution: AgentEventAttribution,
        cursor: "_MessageCursor",
        prepared: Sequence[_PreparedToolCall],
    ) -> AsyncGenerator[AgentEvent, None]:
        """Dispatch an authorized batch with actual tool action step boundaries."""
        for item in prepared:
            if await self._apply_steering(state, context):
                return
            step_name = f"tool-{context.tool_call_count + 1}"
            yield StepStartedEvent(attribution, step_name, metadata=context.counters)
            cancel = await self._poll_cancel(state)
            if cancel is not None:
                context.event_cancel_error = _cancel_error(cancel)
                yield StepFinishedEvent(
                    attribution,
                    step_name,
                    metadata=context.counters,
                )
                return
            if await self._apply_steering(state, context):
                yield StepFinishedEvent(
                    attribution, step_name, metadata=context.counters
                )
                return
            if state is not None:
                await self._append_boundary(
                    state.id, _before_tool(item.descriptor, item.call)
                )
            try:
                result_object = await self._await_with_deadline(
                    self._dispatch(item.call, attribution),
                    self._tool_deadline(context, item.descriptor),
                )
            except AbstractSpakkyFrameworkError as error:
                context.terminal_error = _framework_error(
                    TOOL_EXECUTION_ERROR_CODE,
                    "Agent tool execution failed",
                    error,
                    context,
                )
                yield StepFinishedEvent(
                    attribution,
                    step_name,
                    metadata={**context.counters, **context.route_metadata},
                )
                return
            cancel = await self._poll_cancel(state)
            if cancel is not None:
                context.event_cancel_error = _cancel_error(cancel)
                yield StepFinishedEvent(
                    attribution,
                    step_name,
                    metadata=context.counters,
                )
                return
            if state is not None:
                async for signal_event in self._consume_inbound_signal_events(
                    state,
                    attribution,
                    context,
                ):
                    yield signal_event
                if context.terminal_error is not None:
                    yield StepFinishedEvent(
                        attribution,
                        step_name,
                        metadata=context.counters,
                    )
                    return
            if isinstance(result_object, DelegationToolResult):
                for child_event in result_object.events:
                    yield child_event
            try:
                result, _ = await self._commit_tool_result(
                    state,
                    context,
                    item,
                    result_object,
                )
            except AbstractSpakkyFrameworkError as error:
                context.terminal_error = _framework_error(
                    TOOL_EXECUTION_ERROR_CODE,
                    "Agent tool result is invalid",
                    error,
                    context,
                )
                yield StepFinishedEvent(
                    attribution,
                    step_name,
                    metadata={**context.counters, **context.route_metadata},
                )
                return
            metadata = {**context.counters, **context.route_metadata}
            yield ToolCallResultEvent(
                attribution,
                call_id=_call_id(item.call),
                tool_name=item.call.name,
                message_id=cursor.message_id,
                result=result,
                metadata=metadata,
            )
            yield StepFinishedEvent(attribution, step_name, metadata=metadata)

    async def _commit_tool_result(
        self,
        state: AgentState | None,
        context: _ExecutionContext,
        item: _PreparedToolCall,
        result_object: object,
    ) -> tuple[JsonValue, AgentEvidence | None]:
        """Commit one completed tool result and its continuation/checkpoint state."""
        result = _tool_result_json(result_object)
        evidence: AgentEvidence | None = None
        if state is not None:
            evidence = await self._append_tool_evidence(
                state.id, item.descriptor, result
            )
        context.tool_call_count += 1
        context.tool_calls.append(item.call.name)
        context.history.append(_tool_result_message(item.call, result))
        context.pending_calls = [
            call
            for call in context.pending_calls
            if _call_id(call) != _call_id(item.call)
        ]
        await self._save_context(state, context)
        if state is not None:
            await self._append_boundary(
                state.id, _after_tool(item.descriptor, item.call)
            )
        return result, evidence

    def _before_model_limit(
        self,
        run_input: RunAgentInput,
        context: _ExecutionContext,
    ) -> ModelError | None:
        limits = self.agent.spec.limits
        context.last_step_cost = None
        if limits.max_steps is not None and context.step_count >= limits.max_steps:
            return _limit_error(
                LIMIT_MAX_STEPS_CODE,
                "Agent model-step limit exceeded",
                context,
            )
        if limits.max_tokens is not None and context.total_tokens >= limits.max_tokens:
            return _limit_error(
                LIMIT_MAX_TOKENS_CODE,
                "Agent token limit has already been exhausted",
                context,
            )
        if (
            limits.max_cost is not None
            and context.total_cost is not None
            and context.total_cost >= limits.max_cost
        ):
            return _limit_error(
                LIMIT_MAX_COST_CODE,
                "Agent cost limit has already been exhausted",
                context,
            )
        if limits.max_cost is not None and self.pricing is None:
            return _limit_error(
                LIMIT_COST_UNAVAILABLE_CODE,
                "Agent cost limit requires an operator pricing catalog",
                context,
            )
        if (
            self.agent.spec.output_type is not None
            and type(self.model).validate_request is IAgentModel.validate_request
            and not self._model_capability(run_input).supports_structured_output
        ):
            return _limit_error(
                "agent_structured_output_unsupported",
                "Selected model does not support structured output",
                context,
            )
        return None

    def _before_tool_batch_limit(
        self,
        context: _ExecutionContext,
        batch_size: int,
    ) -> ModelError | None:
        max_tool_calls = self.agent.spec.limits.max_tool_calls
        if (
            max_tool_calls is not None
            and context.tool_call_count + batch_size > max_tool_calls
        ):
            return _limit_error(
                LIMIT_MAX_TOOL_CALLS_CODE,
                "Agent tool-call limit exceeded",
                context,
            )
        return None

    def _record_usage(
        self,
        context: _ExecutionContext,
        usage: ModelUsage | None,
    ) -> ModelError | None:
        max_tokens = self.agent.spec.limits.max_tokens
        total_tokens = usage.total_tokens if usage is not None else None
        if max_tokens is not None and total_tokens is None:
            return _limit_error(
                LIMIT_USAGE_UNAVAILABLE_CODE,
                "Agent token limit requires provider total-token usage",
                context,
            )
        if total_tokens is not None:
            context.total_tokens += total_tokens
        cost_error = self._record_cost(context, usage)
        if cost_error is not None:
            return cost_error
        if max_tokens is not None and context.total_tokens > max_tokens:
            return _limit_error(
                LIMIT_MAX_TOKENS_CODE,
                "Agent token limit exceeded",
                context,
            )
        return None

    async def _framework_model_error(
        self,
        state: AgentState | None,
        context: _ExecutionContext,
        framework_error: AbstractSpakkyFrameworkError,
    ) -> ModelError:
        """Account for a model receipt attached to a post-provider framework error."""
        if isinstance(framework_error, AbstractAgentModelError):
            context.route_metadata.update(
                _routing_metadata(framework_error.model_metadata)
            )
        error = _framework_error(
            MODEL_EXECUTION_ERROR_CODE,
            "Agent model execution failed",
            framework_error,
            context,
        )
        if (
            not isinstance(framework_error, AbstractAgentModelError)
            or framework_error.model_usage is None
        ):
            return error
        accumulator = _ModelStepAccumulator(
            usage=framework_error.model_usage,
            metadata=dict(framework_error.model_metadata),
        )
        usage_error = self._record_usage(context, accumulator.usage)
        terminal = usage_error if usage_error is not None else error
        terminal = replace(
            terminal,
            metadata={**terminal.metadata, **self._step_metadata(context, accumulator)},
        )
        if state is not None:
            await self._append_model_evidence(
                state.id,
                context,
                accumulator,
                error=terminal,
            )
            await self._save_context(state, context)
        return terminal

    def _record_cost(
        self,
        context: _ExecutionContext,
        usage: ModelUsage | None,
    ) -> ModelError | None:
        if self.pricing is None:
            return None
        model_ref = context.route_metadata.get("model_ref")
        if not isinstance(model_ref, str) or usage is None:
            return _limit_error(
                LIMIT_COST_UNAVAILABLE_CODE,
                "Agent pricing requires routed model and token usage",
                context,
            )
        try:
            cost = self.pricing.calculate(model_ref, usage)
        except AgentPricingError:
            return _limit_error(
                LIMIT_COST_UNAVAILABLE_CODE,
                "Agent model cost could not be calculated",
                context,
            )
        context.last_step_cost = cost
        if context.total_cost is None:
            context.total_cost = Decimal(0)
        context.total_cost += cost.amount
        max_cost = self.agent.spec.limits.max_cost
        if max_cost is not None and context.total_cost > max_cost:
            return _limit_error(
                LIMIT_MAX_COST_CODE,
                "Agent cost limit exceeded",
                context,
            )
        return None

    async def _validate_restored_pricing(
        self,
        state_id: str,
        context: _ExecutionContext,
    ) -> None:
        """Rebind checkpoint cost to the current catalog and model evidence."""
        pricing = self.pricing
        if pricing is None:
            return
        if (
            context.pricing_version != pricing.version
            or context.cost_currency != pricing.currency
        ):
            raise AgentDefinitionError(
                "Agent resume pricing metadata does not match its catalog"
            )
        evidenced_costs: dict[int, Decimal] = {}
        for evidence in await self._evidence_required().list_by_state(state_id):
            if evidence.kind is not AgentEvidenceKind.MODEL:
                continue
            decision = evidence.payload.get("decision")
            if not isinstance(decision, Mapping):
                raise AgentDefinitionError("Agent model cost evidence is invalid")
            step = _evidence_step(decision)
            if step in evidenced_costs or step > context.step_count:
                raise AgentDefinitionError("Agent model cost evidence is invalid")
            routing = decision.get("routing")
            usage = decision.get("usage")
            if not isinstance(routing, Mapping) or not isinstance(usage, Mapping):
                raise AgentDefinitionError("Agent model cost evidence is invalid")
            if decision.get("restarted") is True and not usage:
                # A restarted step with no receipt was never added to the cost.
                evidenced_costs[step] = Decimal(0)
                continue
            model_ref = routing.get("model_ref")
            if not isinstance(model_ref, str) or not model_ref.strip():
                raise AgentDefinitionError("Agent model cost evidence is invalid")
            try:
                evidenced_costs[step] = pricing.calculate(
                    model_ref,
                    _usage_from_evidence(usage),
                ).amount
            except AgentPricingError as error:
                raise AgentDefinitionError(
                    "Agent model cost evidence is invalid"
                ) from error
        expected_steps = set(range(1, context.step_count + 1))
        if set(evidenced_costs) != expected_steps:
            raise AgentDefinitionError("Agent model cost evidence is incomplete")
        evidenced_total = sum(evidenced_costs.values(), start=Decimal(0))
        if context.total_cost != evidenced_total:
            raise AgentDefinitionError(
                "Agent resume cost does not match model evidence"
            )

    async def _validate_restored_input(
        self,
        state_id: str,
        context: _ExecutionContext,
    ) -> None:
        """Bind persisted initial messages and media limits to MODEL evidence."""
        observed: set[tuple[int, str]] = set()
        observed_steps: set[int] = set()
        for evidence in await self._evidence_required().list_by_state(state_id):
            if evidence.kind is not AgentEvidenceKind.MODEL:
                continue
            decision = evidence.payload.get("decision")
            if not isinstance(decision, Mapping):
                raise AgentDefinitionError("Agent model input evidence is invalid")
            length = decision.get("initial_history_length")
            fingerprint = decision.get("input_fingerprint")
            step = decision.get("step")
            if (
                isinstance(length, bool)
                or not isinstance(length, int)
                or length <= 0
                or not isinstance(fingerprint, str)
                or not fingerprint.strip()
                or isinstance(step, bool)
                or not isinstance(step, int)
                or step <= 0
                or step in observed_steps
            ):
                raise AgentDefinitionError("Agent model input evidence is invalid")
            observed.add((length, fingerprint))
            observed_steps.add(step)
        if len(observed) != 1 or observed_steps != set(
            range(1, context.step_count + 1)
        ):
            raise AgentDefinitionError("Agent model input evidence is inconsistent")
        evidence_length, evidence_fingerprint = next(iter(observed))
        if (
            context.initial_history_length != evidence_length
            or context.input_fingerprint != evidence_fingerprint
        ):
            raise AgentDefinitionError(
                "Agent resume input does not match model evidence"
            )

    async def _validate_restored_checkpoint(
        self,
        state_id: str,
        checkpoint: Mapping[str, JsonValue],
    ) -> None:
        """Verify raw checkpoint JSON before media decode or URI resolution."""
        artifacts = tuple(
            evidence
            for evidence in await self._evidence_required().list_by_state(state_id)
            if evidence.kind is AgentEvidenceKind.CHECKPOINT
        )
        if not artifacts:
            raise AgentDefinitionError("Agent checkpoint evidence is missing")
        by_revision: dict[int, AgentEvidence] = {}
        for artifact in artifacts:
            revision = artifact.payload.get("revision")
            if (
                isinstance(revision, bool)
                or not isinstance(revision, int)
                or revision <= 0
                or revision in by_revision
            ):
                raise AgentDefinitionError("Agent checkpoint revision is invalid")
            by_revision[revision] = artifact
        checkpoint_revision = checkpoint.get("checkpoint_revision")
        latest_revision = max(by_revision)
        if (
            isinstance(checkpoint_revision, bool)
            or not isinstance(checkpoint_revision, int)
            or checkpoint_revision != latest_revision
        ):
            raise AgentDefinitionError(
                "Agent checkpoint revision does not match evidence"
            )
        payload = by_revision[latest_revision].payload
        fingerprint = payload.get("fingerprint")
        shape_size = payload.get("shape_size")
        history_length = payload.get("history_length")
        step = payload.get("step")
        raw_history = checkpoint.get("history")
        checkpoint_step = checkpoint.get("step_count")
        if (
            not isinstance(fingerprint, str)
            or not fingerprint.strip()
            or isinstance(shape_size, bool)
            or not isinstance(shape_size, int)
            or shape_size <= 0
            or isinstance(history_length, bool)
            or not isinstance(history_length, int)
            or history_length <= 0
            or isinstance(step, bool)
            or not isinstance(step, int)
            or step <= 0
            or not isinstance(raw_history, Sequence)
            or isinstance(raw_history, str | bytes | bytearray)
            or isinstance(checkpoint_step, bool)
            or not isinstance(checkpoint_step, int)
        ):
            raise AgentDefinitionError("Agent checkpoint evidence is invalid")
        if history_length != len(raw_history) or step != checkpoint_step:
            raise AgentDefinitionError("Agent checkpoint evidence is inconsistent")
        if _checkpoint_shape_size(checkpoint) != shape_size:
            raise AgentDefinitionError("Agent checkpoint shape does not match evidence")
        if _json_fingerprint(checkpoint) != fingerprint:
            raise AgentDefinitionError("Agent checkpoint does not match evidence")

    def _timeout_error(self, context: _ExecutionContext) -> ModelError:
        return _limit_error(
            LIMIT_TIMEOUT_CODE,
            "Agent execution timed out",
            context,
        )

    def _tool_deadline(
        self,
        context: _ExecutionContext,
        descriptor: AgentToolDescriptor,
    ) -> float | None:
        tool_timeout = descriptor.metadata.timeout.seconds
        tool_deadline = (
            get_running_loop().time() + tool_timeout
            if tool_timeout is not None
            else None
        )
        deadlines = tuple(
            deadline
            for deadline in (context.deadline, tool_deadline)
            if deadline is not None
        )
        return min(deadlines, default=None)

    def _step_metadata(
        self,
        context: _ExecutionContext,
        accumulator: _ModelStepAccumulator,
    ) -> JsonObject:
        usage: JsonObject = {}
        if accumulator.usage is not None:
            usage = {
                "input_tokens": accumulator.usage.input_tokens,
                "output_tokens": accumulator.usage.output_tokens,
                "total_tokens": accumulator.usage.total_tokens,
                "cached_input_tokens": accumulator.usage.cached_input_tokens,
                "cache_write_input_tokens": (
                    accumulator.usage.cache_write_input_tokens
                ),
                "cache_write_5m_input_tokens": (
                    accumulator.usage.cache_write_5m_input_tokens
                ),
                "cache_write_1h_input_tokens": (
                    accumulator.usage.cache_write_1h_input_tokens
                ),
            }
        metadata: dict[str, JsonValue] = {
            **context.counters,
            **context.route_metadata,
            "usage": usage,
        }
        if context.last_step_cost is not None:
            metadata["cost"] = {
                "amount": str(context.last_step_cost.amount),
                "currency": context.last_step_cost.currency,
                "pricing_version": context.last_step_cost.pricing_version,
                "model_ref": context.last_step_cost.model_ref,
            }
        return metadata

    def _record_span(
        self,
        kind: AgentSpanKind,
        name: str,
        started_at_ns: int,
        state_id: str,
        attributes: JsonObject,
        *,
        error_code: str | None = None,
    ) -> None:
        if self.telemetry is None:
            return
        safe_attributes: dict[str, JsonValue] = {
            "agent.id": self._agent_type(),
            "agent.run.id": state_id,
            "agent.span.kind": kind.value,
            **attributes,
        }
        record = AgentSpanRecord(
            name=name,
            kind=kind,
            started_at_ns=started_at_ns,
            ended_at_ns=time_ns(),
            attributes=safe_attributes,
            status=(
                AgentSpanStatus.ERROR if error_code is not None else AgentSpanStatus.OK
            ),
            error_code=error_code,
        )
        try:
            self.telemetry.record(record)
        except Exception as error:
            raise AgentTelemetryError from error

    def _record_retrieval_span(
        self,
        run_input: RunAgentInput,
        context: _ExecutionContext,
        started_at_ns: int,
        *,
        hit_count: int | None = None,
        error_code: str | None = None,
    ) -> None:
        provider = self.context_provider
        if not isinstance(provider, RetrievalContext):
            return
        attributes: dict[str, JsonValue] = {
            "agent.model.step": context.step_count,
            "retrieval.limit": provider.limit,
        }
        if hit_count is not None:
            attributes["retrieval.hits"] = hit_count
        if provider.tenant_id is not None:
            attributes["retrieval.tenant.id"] = provider.tenant_id
        if provider.namespace is not None:
            attributes["retrieval.namespace"] = provider.namespace
        self._record_span(
            AgentSpanKind.RETRIEVAL,
            "agent.retrieval",
            started_at_ns,
            run_input.state_id,
            attributes,
            error_code=error_code,
        )

    async def _poll_cancel(
        self,
        state: AgentState | None,
    ) -> AgentYield[object] | None:
        if state is None:
            return None
        for signal in await self._pending_signals(state.id):
            if signal.kind is AgentSignalKind.CANCEL:
                return await self._consume_cancel(
                    await self._states_required().get(state.id), signal
                )
        return None

    async def _save_approval_pause(
        self,
        state_id: str,
        planned_state: AgentState,
        context: _ExecutionContext,
    ) -> None:
        """Merge approval lifecycle into the current state without losing checkpoint."""
        current = await self._states_required().get(state_id)
        paused = replace(
            current,
            status=planned_state.status,
            transition=planned_state.transition,
            reason=planned_state.reason,
            current_activity=planned_state.current_activity,
            metadata={**current.metadata, **planned_state.metadata},
        )
        await self._states_required().save(paused)
        await self._save_context(paused, context)

    async def _consume_approval_outcome(
        self,
        state_id: str,
        request: AgentApprovalRequest,
    ) -> AgentApprovalDecisionOutcome | None:
        for signal in await self._pending_signals(state_id):
            if signal.kind is not AgentSignalKind.APPROVAL_DECISION:
                continue
            if _optional_signal_text(signal, "request_id") != request.id:
                continue
            outcome = parse_agent_approval_decision_signal(signal, request=request)
            await self._consume_signal(signal)
            current = await self._states_required().get(state_id)
            await self._states_required().save(
                materialize_agent_approval_decision_state(current, outcome)
            )
            await self._append_candidate(
                state_id,
                AgentEvidenceCandidate(
                    kind=AgentEvidenceKind.APPROVAL,
                    payload={
                        "signal_id": signal.id,
                        "request_id": outcome.request_id,
                        "decision": outcome.decision.value,
                        "modified_payload": outcome.modified_payload,
                    },
                    summary="approval decision consumed",
                ),
            )
            return outcome
        return None

    async def _save_context(
        self,
        state: AgentState | None,
        context: _ExecutionContext,
    ) -> None:
        if state is None:
            return
        current = await self._states_required().get(state.id)
        context.checkpoint_revision += 1
        checkpoint = _context_metadata(context)
        await self._states_required().save(
            replace(
                current,
                metadata={
                    **current.metadata,
                    RUNNER_CHECKPOINT_METADATA_KEY: checkpoint,
                },
            )
        )
        fingerprint = _json_fingerprint(checkpoint)
        await self._append_candidate(
            state.id,
            AgentEvidenceCandidate(
                kind=AgentEvidenceKind.CHECKPOINT,
                payload={
                    "revision": context.checkpoint_revision,
                    "step": context.step_count,
                    "history_length": len(_mapping_sequence(checkpoint, "history")),
                    "shape_size": _checkpoint_shape_size(checkpoint),
                    "fingerprint": fingerprint,
                },
                summary=f"checkpoint-{context.step_count} saved",
                digest=fingerprint,
            ),
        )

    def _context_from_checkpoint(
        self,
        state_id: str,
        checkpoint: Mapping[str, JsonValue],
    ) -> _ExecutionContext:
        static_fingerprint = checkpoint.get("static_context_fingerprint")
        if static_fingerprint is not None and (
            not isinstance(static_fingerprint, str) or not static_fingerprint.strip()
        ):
            raise AgentDefinitionError(
                "Agent runner checkpoint context fingerprint is invalid"
            )
        pricing_fingerprint = _optional_checkpoint_text(
            checkpoint,
            "pricing_fingerprint",
        )
        pricing_version = _optional_checkpoint_text(checkpoint, "pricing_version")
        cost_currency = _optional_checkpoint_text(checkpoint, "cost_currency")
        total_cost = _optional_checkpoint_decimal(checkpoint, "total_cost")
        if (
            (pricing_fingerprint is None) != (total_cost is None)
            or (pricing_fingerprint is None) != (pricing_version is None)
            or (pricing_fingerprint is None) != (cost_currency is None)
        ):
            raise AgentDefinitionError("Agent runner checkpoint pricing is invalid")
        history = [
            _message_from_metadata(value)
            for value in _mapping_sequence(checkpoint, "history")
        ]
        initial_history_length = _integer_metadata(
            checkpoint,
            "initial_history_length",
        )
        input_fingerprint = _optional_checkpoint_text(
            checkpoint,
            "input_fingerprint",
        )
        if initial_history_length <= 0 or input_fingerprint is None:
            raise AgentDefinitionError("Agent runner checkpoint input is invalid")
        context = _ExecutionContext(
            state_id=state_id,
            history=history,
            steering_input_required=_boolean_metadata(
                checkpoint, "steering_input_required"
            )
            if "steering_input_required" in checkpoint
            else False,
            assistant_text=list(_string_sequence(checkpoint, "assistant_text")),
            tool_calls=list(_string_sequence(checkpoint, "tool_calls")),
            step_count=_integer_metadata(checkpoint, "step_count"),
            tool_call_count=_integer_metadata(checkpoint, "tool_call_count"),
            total_tokens=_integer_metadata(checkpoint, "total_tokens"),
            seen_call_ids=set(_string_sequence(checkpoint, "seen_call_ids")),
            approved_call_fingerprints=set(
                _string_sequence(checkpoint, "approved_call_fingerprints")
            ),
            pending_calls=[
                _call_from_metadata(value)
                for value in _mapping_sequence(checkpoint, "pending_calls")
            ],
            route_metadata=dict(_mapping_metadata(checkpoint, "route_metadata")),
            static_context_fingerprint=static_fingerprint,
            total_cost=total_cost,
            pricing_fingerprint=pricing_fingerprint,
            pricing_version=pricing_version,
            cost_currency=cost_currency,
            initial_history_length=initial_history_length,
            input_fingerprint=input_fingerprint,
            checkpoint_revision=_integer_metadata(
                checkpoint,
                "checkpoint_revision",
            ),
            conversation_id=_required_checkpoint_text(
                checkpoint,
                "conversation_id",
            ),
            user_turn=_required_checkpoint_text(checkpoint, "user_turn"),
            persist_session_turn=_boolean_metadata(
                checkpoint,
                "persist_session_turn",
            ),
        )
        raw_steering = checkpoint.get("steering", [])
        if not isinstance(raw_steering, list):
            raise AgentDefinitionError("Agent checkpoint steering is invalid")
        try:
            updates = [
                AgentSteeringUpdate.model_validate(item) for item in raw_steering
            ]
        except ValidationError as error:
            raise AgentDefinitionError(
                "Agent checkpoint steering is invalid"
            ) from error
        if len({item.input_id for item in updates}) != len(updates):
            raise AgentDefinitionError("Agent checkpoint steering input repeats")
        context.steering = {item.input_id: item for item in updates}
        raw_rehydration = checkpoint.get("steering_rehydration", {})
        if not isinstance(raw_rehydration, dict) or any(
            not isinstance(key, str) or not isinstance(value, str)
            for key, value in raw_rehydration.items()
        ):
            raise AgentDefinitionError(
                "Agent checkpoint steering rehydration is invalid"
            )
        context.steering_rehydration = {
            key: value
            for key, value in raw_rehydration.items()
            if isinstance(value, str)
        }
        context.input_revision = (
            _integer_metadata(checkpoint, "input_revision")
            if "input_revision" in checkpoint
            else 0
        )
        return context

    async def _append_model_evidence(
        self,
        state_id: str,
        context: _ExecutionContext,
        accumulator: _ModelStepAccumulator,
        *,
        error: ModelError | None = None,
        restarted: bool = False,
    ) -> AgentEvidence:
        model = context.route_metadata.get("model")
        model_name = model if isinstance(model, str) and model.strip() else "unknown"
        return await self._append_candidate(
            state_id,
            AgentEvidenceCandidate.model_decision(
                model=model_name,
                decision={
                    "step": context.step_count,
                    "tool_calls": len(accumulator.candidates),
                    "usage": self._step_metadata(context, accumulator).get("usage"),
                    "routing": dict(context.route_metadata),
                    "limits": context.counters,
                    "initial_history_length": context.initial_history_length,
                    "input_fingerprint": context.input_fingerprint,
                    "error": None if error is None else _model_error_json(error),
                    **({"restarted": True} if restarted else {}),
                },
                summary=f"model-{context.step_count} completed",
            ),
        )

    async def _fail_execution(
        self,
        state: AgentState | None,
        error: ModelError,
    ) -> None:
        if state is None:
            return
        await self._fail_on_model_error(state, error)

    async def _dispatch(
        self,
        call: ModelToolCall,
        attribution: AgentEventAttribution,
    ) -> object:
        started_at_ns = time_ns()
        dispatcher = AgentToolDispatcher(
            target=self.target,
            catalog=self.agent.tool_catalog,
            runtime_context=AgentToolRuntimeContext(
                state_id=attribution.run_id,
                conversation_id=attribution.conversation_id,
                call_id=_call_id(call),
                tool_name=call.name,
            ),
        )
        descriptor = dispatcher.descriptor_for(call)
        error_code: str | None = "agent_tool_interrupted"
        try:
            result = await dispatcher.dispatch(call)
        except Exception:
            error_code = TOOL_EXECUTION_ERROR_CODE
            raise
        else:
            error_code = None
            return result
        finally:
            self._record_span(
                AgentSpanKind.TOOL,
                "agent.tool",
                started_at_ns,
                attribution.run_id,
                {
                    "agent.conversation.id": attribution.conversation_id,
                    "agent.tool.name": descriptor.schema.name,
                    "agent.tool.identity": descriptor.identity.key,
                    "agent.tool.kind": (
                        "retrieval"
                        if issubclass(descriptor.owner, RetrievalTool)
                        else "function"
                    ),
                },
                error_code=error_code,
            )

    async def _fail_on_model_error(
        self,
        state: AgentState | None,
        error: ModelError,
    ) -> AgentYield[object]:
        if state is not None:
            current = await self._states_required().get(state.id)
            timed_out = error.code == LIMIT_TIMEOUT_CODE
            await self._states_required().save(
                replace(
                    current,
                    status=AgentStatus.FAILED,
                    transition=(
                        AgentStateTransition.TIMED_OUT
                        if timed_out
                        else AgentStateTransition.FAILED
                    ),
                    reason=(
                        AgentStateReason.TIMEOUT
                        if timed_out
                        else AgentStateReason.EXECUTION_FAILED
                    ),
                    current_activity=(
                        "agent execution timed out"
                        if timed_out
                        else "agent execution failed"
                    ),
                    metadata={
                        **current.metadata,
                        "model_error_code": error.code,
                        "model_error_metadata": error.metadata,
                    },
                )
            )
        return AgentYield(
            kind=AgentYieldKind.ERROR,
            payload=Error(
                code=error.code,
                message=error.message,
                retryable=error.retryable,
                metadata=error.metadata,
            ),
        )

    async def _ensure_active_state(
        self,
        run_input: RunAgentInput,
    ) -> AgentState:
        states = self._states_required()
        existing = await states.get_or_none(run_input.state_id)
        if existing is not None:
            return await states.save(
                replace(
                    existing,
                    status=AgentStatus.ACTIVE,
                    transition=AgentStateTransition.RUNNING,
                    current_activity=run_input.instruction,
                )
            )
        return await states.save(
            AgentState(
                id=run_input.state_id,
                agent_type=self._agent_type(),
                status=AgentStatus.ACTIVE,
                transition=AgentStateTransition.RUNNING,
                current_activity=run_input.instruction,
                input_ref=run_input.instruction,
            )
        )

    async def _emit_resume_plan(self, state: AgentState) -> AgentYield[object]:
        plan = plan_agent_resume(
            state,
            await self._evidence_required().list_by_state(state.id),
            await self._pending_signals(state.id),
        )
        await self._states_required().save(plan.state)
        return AgentYield(
            kind=AgentYieldKind.PROGRESS,
            payload=Progress(
                f"resume action: {plan.action.value}",
                current_step="resume",
                metadata={
                    "requires_human_input": plan.requires_human_input,
                    "can_resume_automatically": plan.can_resume_automatically,
                },
            ),
        )

    def _model_request(
        self,
        run_input: RunAgentInput,
        history: tuple[ModelMessage, ...],
        agent_context: AgentContext,
    ) -> ModelRequest:
        tools = tuple(
            ModelToolSpec(
                name=descriptor.schema.name,
                description=descriptor.description,
                parameters=JsonSchemaConstraint(schema=descriptor.schema.input_schema),
                metadata={"tool_identity": descriptor.identity.key},
            )
            for descriptor in self.agent.tool_catalog.descriptors
        )
        tool_calling = (
            ToolCallingSpec(tools=tools, choice=ModelToolChoice.AUTO) if tools else None
        )
        structured_output = (
            _structured_output_contract(self.agent.spec.output_type).spec
            if self.agent.spec.output_type is not None
            else None
        )
        return ModelRequest(
            messages=(
                ModelMessage(
                    ModelMessageRole.SYSTEM,
                    self.agent.spec.instructions or DEFAULT_SYSTEM_INSTRUCTION,
                ),
                *history,
            ),
            context=agent_context.packs,
            context_manifest=agent_context.manifest,
            context_digest=agent_context.digest,
            structured_output=structured_output,
            tool_calling=tool_calling,
            sampling=self.agent.spec.sampling,
            model_selection=run_input.model_selection,
            metadata={"state_id": run_input.state_id, **run_input.metadata},
            extensions=run_input.extensions,
        )

    async def _resolve_history(
        self, run_input: RunAgentInput
    ) -> tuple[ModelMessage, ...]:
        """Resolve the prior-turn messages that seed this run's model request.

        The two ADR-0013 §6 multi-turn paths are mutually exclusive per run:
        client-injected ``message_history`` wins when present (the stateless
        caller owns the transcript), otherwise a wired ``TaskStore`` supplies the
        server-persisted transcript keyed by ``effective_conversation_id``. With
        neither, the run is single-turn and seeds from the instruction alone.
        """
        if run_input.message_history:
            return run_input.message_history
        if self.task_store is None:
            return ()
        return tuple(
            turn.as_model_message()
            for turn in await self._turns_required().load_history(
                run_input.effective_conversation_id
            )
        )

    async def _compact_history(
        self,
        history: tuple[ModelMessage, ...],
        model_selection: ModelSelection | None,
    ) -> tuple[ModelMessage, ...]:
        """Apply the declared compaction chain when the token estimate trips it.

        Compaction runs only when an agent declares a policy and the running token
        estimate of the resolved history crosses ``trigger_token_threshold`` — a
        short conversation is sent verbatim. The estimate and the backend
        ``ModelCapability`` are passed to each strategy so a strategy can scale its
        effect, then each strategy's output is threaded into the next (chain order
        is compaction order).
        """
        history = validate_tool_call_groups(history)
        policy = self.agent.spec.compaction
        if policy is None:
            return history
        usage = ModelUsage(total_tokens=_estimate_token_count(history))
        if (usage.total_tokens or 0) < policy.trigger_token_threshold:
            return history
        capability = self.model.capability_for(model_selection)
        for strategy in policy.strategies:
            history = await strategy.compact(history, usage, capability)
            history = validate_tool_call_groups(history)
        return history

    def _model_capability(self, run_input: RunAgentInput) -> ModelCapability:
        """Return capability for this run's selected model."""
        return self.model.capability_for(run_input.model_selection)

    def _reasoning_event_allowed(self, run_input: RunAgentInput) -> bool:
        """Trust fallback-aware adapters; gate legacy fixed adapters by capability."""
        if type(self.model).validate_request is not IAgentModel.validate_request:
            return True
        return self._model_capability(run_input).supports_reasoning

    async def _persist_turns(
        self,
        context: _ExecutionContext,
    ) -> None:
        """Append this run's user and assistant turns to the persisted session.

        Only a server-persisted session (a wired ``TaskStore``) accumulates the
        transcript. A client-injected-history run owns its own transcript (the
        stateless ADR-0013 §6 path) and is never written back, even when a store
        is also wired — the two multi-turn paths stay mutually exclusive per run.
        A run that produced no assistant text persists only the user turn, so the
        next turn still sees this instruction.
        """
        if self.task_store is None or not context.persist_session_turn:
            return
        reply = "".join(context.assistant_text)
        if (
            not reply.strip()
            and self.agent.spec.output_type is not None
            and context.final_output_json is not None
        ):
            reply = dumps(
                context.final_output_json,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
            )
        if any(
            not item.withdrawn and not item.retain for item in context.steering.values()
        ):
            return
        turns = [ConversationTurn(ModelMessageRole.USER, context.user_turn)]
        if reply.strip():
            turns.append(ConversationTurn(ModelMessageRole.ASSISTANT, reply))
        await self._turns_required().append_turns(context.conversation_id, turns)

    def _final_yield(
        self,
        state_id: str,
        tool_calls: Sequence[str],
        structured_output: object | None,
        *,
        cost_metadata: JsonObject,
        evidence_count: int,
    ) -> AgentYield[object]:
        output_type = self.agent.spec.output_type
        if output_type is None:
            result: object = AgentRunResult(
                state_id=state_id,
                status=AgentStatus.COMPLETED.value,
                tool_calls=tuple(tool_calls),
                evidence_count=evidence_count,
            )
        else:
            result = structured_output
        return AgentYield(
            kind=AgentYieldKind.FINAL,
            payload=Final(
                output=result,
                metadata={
                    **cost_metadata,
                    "output_type": output_type.__name__
                    if output_type is not None
                    else None,
                },
            ),
        )

    def _final_event_metadata(
        self,
        step_metadata: JsonObject,
        context: _ExecutionContext,
    ) -> JsonObject:
        output_type = self.agent.spec.output_type
        if output_type is None:
            return step_metadata
        return {
            **step_metadata,
            "output": context.final_output_json,
            "output_type": output_type.__name__,
        }

    async def _consume_cancel(
        self, state: AgentState, signal: AgentSignal
    ) -> AgentYield[object]:
        await self._consume_signal(signal)
        cancelling = await self._states_required().save(
            begin_agent_cancellation(state, signal)
        )
        report = await run_agent_cancellation_cleanup(
            state=cancelling,
            signal=signal,
            tasks=(),
        )
        await self._append_candidate(
            state.id,
            report.to_evidence_candidate(summary="cancel cleanup completed"),
        )
        completed = await self._states_required().save(
            complete_agent_cancellation(cancelling, report)
        )
        checkpoint = state.metadata.get(RUNNER_CHECKPOINT_METADATA_KEY)
        cost_metadata = (
            _checkpoint_cost_metadata(checkpoint)
            if isinstance(checkpoint, Mapping)
            else {}
        )
        return AgentYield(
            kind=AgentYieldKind.CANCEL,
            payload=Cancel(
                reason=(
                    _optional_signal_text(signal, "reason")
                    or (completed.reason.value if completed.reason else None)
                ),
                requested_by=_optional_signal_text(signal, "requested_by"),
                metadata={
                    "state": completed.status.value,
                    "signal_id": signal.id,
                    **cost_metadata,
                },
            ),
        )

    async def _consume_inbound_signals(
        self,
        state: AgentState,
    ) -> AsyncGenerator[AgentYield[object], None]:
        """Dispatch pending non-terminal signals at safe model/tool boundaries.

        Cancel and approval decisions own dedicated phases, so this poll handles
        the remaining inbound kinds. A declarative ``@on_signal`` hook, when one
        is declared for the kind, owns the reaction and its yielded items flow
        into the public stream. A ``USER_MESSAGE`` with no declared hook falls
        back to the built-in progress item so the default loop still observes the
        message. Other kinds with no hook stay pending for a later boundary rather
        than being silently consumed without a handler.
        """
        for signal in await self._pending_signals(state.id):
            if signal.kind in (
                AgentSignalKind.CANCEL,
                AgentSignalKind.APPROVAL_DECISION,
            ):
                continue
            if (
                signal.kind is AgentSignalKind.STEERING_INSTRUCTION
                and AgentSignalKind.STEERING_INSTRUCTION
                in self.agent.spec.accepted_signals
                and "input_id" in signal.payload
            ):
                continue
            hooks = self.agent.signal_hook_catalog.hooks_for(signal.kind)
            if hooks:
                async for item in self._dispatch_signal_hooks(state, signal, hooks):
                    yield item
                continue
            if signal.kind is AgentSignalKind.USER_MESSAGE:
                yield await self._consume_default_user_message(state, signal)

    async def _consume_inbound_signal_events(
        self,
        state: AgentState,
        attribution: AgentEventAttribution,
        context: _ExecutionContext,
    ) -> AsyncGenerator[AgentEvent, None]:
        """Project the same consumed signal yields onto the neutral event surface."""
        async for item in self._consume_inbound_signals(state):
            event = _signal_yield_event(item, attribution)
            if isinstance(event, ModelError):
                context.terminal_error = event
                return
            yield event

    async def _dispatch_signal_hooks(
        self,
        state: AgentState,
        signal: AgentSignal,
        hooks: Sequence[AgentSignalHookDescriptor],
    ) -> AsyncGenerator[AgentYield[object], None]:
        await self._consume_signal(signal)
        await self._append_candidate(
            state.id,
            AgentEvidenceCandidate(
                kind=AgentEvidenceKind.SIGNAL,
                payload={"signal_id": signal.id, "payload": signal.payload},
                summary=f"{signal.kind.value} signal hook handled",
            ),
        )
        for hook in hooks:
            async for item in hook.callable(self.target, signal):
                yield item

    async def _consume_default_user_message(
        self,
        state: AgentState,
        signal: AgentSignal,
    ) -> AgentYield[object]:
        await self._consume_signal(signal)
        await self._append_candidate(
            state.id,
            AgentEvidenceCandidate(
                kind=AgentEvidenceKind.SIGNAL,
                payload={"signal_id": signal.id, "payload": signal.payload},
                summary="user signal consumed",
            ),
        )
        return AgentYield(
            kind=AgentYieldKind.PROGRESS,
            payload=Progress(
                "user message consumed",
                current_step="signal",
                metadata={"signal_id": signal.id},
            ),
        )

    async def _append_tool_evidence(
        self,
        state_id: str,
        descriptor: AgentToolDescriptor,
        result: JsonValue,
    ) -> AgentEvidence:
        payload = result if isinstance(result, Mapping) else {"result": result}
        return await self._append_candidate(
            state_id,
            AgentEvidenceCandidate.tool_result(
                tool_identity=descriptor.identity.key,
                tool_schema_name=descriptor.schema.name,
                result=payload,
                capture=descriptor.metadata.evidence,
                summary=f"{descriptor.schema.name} completed",
            ),
        )

    async def _append_boundary(
        self,
        state_id: str,
        checkpoint: AgentActionBoundaryCheckpoint,
    ) -> AgentEvidence:
        return await self._append_candidate(
            state_id,
            checkpoint.to_evidence_candidate(summary=checkpoint.action_id),
        )

    async def _append_candidate(
        self,
        state_id: str,
        candidate: AgentEvidenceCandidate,
    ) -> AgentEvidence:
        index = await self._evidence_count(state_id) + 1
        if state_id not in self._evidence_clock.observed_states:
            # Only a run that already has evidence (a resume) reads it back.
            self._evidence_clock.observe(
                state_id,
                await self._evidence_required().list_by_state(state_id)
                if index > 1
                else (),
            )
        return await self._evidence_required().append(
            candidate.to_evidence(
                evidence_id=f"{state_id}:evidence:{index}",
                agent_state_id=state_id,
                created_at=self._evidence_clock.next(),
            )
        )

    async def _evidence_count(self, state_id: str) -> int:
        return await self._evidence_required().count_by_state(state_id)

    def _agent_type(self) -> str:
        return self.agent.spec.name or type(self.target).__name__

    def _model_action_id(self, step: int) -> str:
        return f"model:{self._agent_type()}:{step}"

    def _approval_id(self, state_id: str, call: ModelToolCall) -> str:
        return (
            f"approval:{state_id}:{_call_id(call)}:{_arguments_digest(call.arguments)}"
        )

    def _require_durable_ports(self) -> None:
        if not self._is_durable():
            return
        missing = tuple(
            name
            for name, port in (
                ("IAgentStateRepository", self.states),
                ("IAgentSignalRepository", self.signals),
                ("IAgentEvidenceRepository", self.evidence),
            )
            if port is None
        )
        if missing:
            raise AgentPersistenceConfigurationError(
                "Agent run requires durable repositories but these are missing: "
                + ", ".join(missing)
            )

    def _is_durable(self) -> bool:
        spec = self.agent.spec
        return (
            spec.recovery is RecoveryStrategy.ACTION_BOUNDARY
            or len(spec.accepted_signals) > 0
        )

    def _states_required(self) -> "_OffloadedStateRepository":
        if self.states is None:  # pragma: no cover - durable guard
            raise AgentPersistenceConfigurationError(
                "Agent run reached a durable path without a state repository"
            )
        return _OffloadedStateRepository(self.states)

    def _turns_required(self) -> "_OffloadedTaskStore":
        if self.task_store is None:  # pragma: no cover - callers check the store
            raise AgentPersistenceConfigurationError(
                "Agent run reached a session path without a task store"
            )
        return _OffloadedTaskStore(self.task_store)

    @asynccontextmanager
    async def _signal_inbox(self, state_id: str) -> AsyncGenerator[None, None]:
        """Open the live inbox of one durable run and close it with the run.

        The mailbox subscription opens before the one-time ledger replay, so a
        signal committed in between appears in both and is deduplicated by id.
        """
        if self.states is None or self.signals is None:
            yield
            return
        if state_id in self._inboxes:
            raise AgentSignalInboxConflictError()
        mailbox = (
            self.signal_mailbox.subscribe(state_id)
            if self.signal_mailbox is not None
            else None
        )
        inbox = _SignalInbox(
            state_id, _OffloadedSignalRepository(self.signals), mailbox
        )
        self._inboxes[state_id] = inbox
        try:
            if mailbox is not None:
                await inbox.replay()
            yield
        finally:
            del self._inboxes[state_id]
            if mailbox is not None:
                mailbox.close()

    def _inbox_required(self, state_id: str) -> _SignalInbox:
        inbox = self._inboxes.get(state_id)
        if inbox is None:  # pragma: no cover - durable entry points open inboxes
            raise AgentPersistenceConfigurationError(
                "Agent run reached a durable path without an open signal inbox"
            )
        return inbox

    async def _pending_signals(self, state_id: str) -> tuple[AgentSignal, ...]:
        return await self._inbox_required(state_id).signals()

    async def _consume_signal(self, signal: AgentSignal) -> AgentSignal:
        return await self._inbox_required(signal.agent_state_id).consume(signal)

    async def _await_signal_arrival(self, context: _ExecutionContext) -> None:
        """Wait for any live delivery instead of re-reading the ledger."""
        await self._await_with_deadline(
            self._inbox_required(context.state_id).wait_for_arrival(),
            context.deadline,
        )

    async def _cancel_pending(self, state_id: str) -> bool:
        return any(
            signal.kind is AgentSignalKind.CANCEL
            for signal in await self._pending_signals(state_id)
        )

    def _evidence_required(self) -> "_OffloadedEvidenceRepository":
        if self.evidence is None:  # pragma: no cover - durable guard
            raise AgentPersistenceConfigurationError(
                "Agent run reached a durable path without an evidence repository"
            )
        return _OffloadedEvidenceRepository(self.evidence)

    @staticmethod
    def _resolve_required[PortT](
        attributes: Sequence[object],
        port_type: type[PortT],
    ) -> PortT | None:
        matches = tuple(
            attribute for attribute in attributes if isinstance(attribute, port_type)
        )
        if len(matches) > 1:
            raise AgentModelConfigurationError(
                f"Agent run found multiple {port_type.__name__} ports injected"
            )
        return matches[0] if matches else None

    @staticmethod
    def _resolve_optional[PortT](
        attributes: Sequence[object],
        port_type: type[PortT],
    ) -> PortT | None:
        return AgentRunner._resolve_required(attributes, port_type)


@dataclass(slots=True)
class _MessageCursor:
    """Synthesize stable message/reasoning ids for one run's event stream.

    The C2 model stream carries no message or reasoning ids — those channels are
    plain text deltas. The neutral taxonomy (and AG-UI ``messageId``/``reasoningId``)
    needs a stable id so an adapter groups deltas and attaches a tool result to the
    right message. Each iterative model step receives its own assistant and reasoning
    ids, while missing tool-call ids are correlated by step and candidate order.
    """

    state_id: str
    step: int = 1
    missing_call_index: int = 0
    active_missing_ids: dict[str, list[str]] = field(default_factory=dict)
    completed_missing_ids: dict[str, list[str]] = field(default_factory=dict)
    started_call_ids: set[str] = field(default_factory=set)
    ended_call_ids: set[str] = field(default_factory=set)

    def begin_step(self, step: int) -> None:
        self.step = step
        self.missing_call_index = 0
        self.active_missing_ids.clear()
        self.completed_missing_ids.clear()
        self.started_call_ids.clear()
        self.ended_call_ids.clear()

    def start_call_id(self, call: ModelToolCall) -> str:
        if call.call_id is not None:
            call_id = call.call_id
            self.started_call_ids.add(call_id)
            return call_id
        self.missing_call_index += 1
        call_id = f"{self.state_id}:model-{self.step}:call-{self.missing_call_index}"
        self.active_missing_ids.setdefault(call.name, []).append(call_id)
        self.started_call_ids.add(call_id)
        return call_id

    def active_call_id(self, call: ModelToolCall) -> str:
        if call.call_id is not None:
            return call.call_id
        active = self.active_missing_ids.get(call.name, [])
        return active[-1] if active else self.start_call_id(call)

    def end_call_id(self, call: ModelToolCall) -> str:
        call_id = self.active_call_id(call)
        self.ended_call_ids.add(call_id)
        if call.call_id is None:
            self.active_missing_ids[call.name].pop()
            self.completed_missing_ids.setdefault(call.name, []).append(call_id)
        return call_id

    def candidate_frame(self, call: ModelToolCall) -> tuple[str, bool, bool]:
        """Return candidate correlation and synthesize only missing frame sides."""
        generated = False
        if call.call_id is not None:
            call_id = call.call_id
        else:
            completed = self.completed_missing_ids.get(call.name, [])
            active = self.active_missing_ids.get(call.name, [])
            if completed:
                call_id = completed.pop(0)
            elif active:
                call_id = active[-1]
            else:
                call_id = self.start_call_id(call)
                generated = True
        start_needed = generated or call_id not in self.started_call_ids
        end_needed = call_id not in self.ended_call_ids
        self.started_call_ids.add(call_id)
        self.ended_call_ids.add(call_id)
        if call.call_id is None:
            active = self.active_missing_ids.get(call.name, [])
            if active and active[-1] == call_id:
                active.pop()
        return call_id, start_needed, end_needed

    @property
    def message_id(self) -> str:
        return f"{self.state_id}:model-{self.step}:message"

    @property
    def reasoning_id(self) -> str:
        return f"{self.state_id}:model-{self.step}:reasoning"


async def runner_backed_execute(
    self: object,
    run_input: RunAgentInput,
) -> AsyncGenerator[AgentYield[object], None]:
    """Framework-provided ``execute()`` bound onto a declaration-only @Agent.

    ``@Agent`` binds this as the agent's ``execute()`` when the developer
    declares only a spec plus ``@agent_tool`` methods (ADR-0013 §1). It builds a
    runner from the agent instance's injected ports and replays its stream.
    """
    runner = AgentRunner.for_agent_instance(self)
    async for item in runner.run(run_input):
        yield item


def _step_restart_progress(step_name: str) -> Progress:
    """Tell consumers to drop what the restarted step already streamed."""
    return Progress(
        message="model step restarted",
        current_step=step_name,
        metadata={"code": MODEL_STEP_RESTART_CODE, "invalidate_output": True},
    )


def _progress(message: str, step: str) -> AgentYield[object]:
    return AgentYield(
        kind=AgentYieldKind.PROGRESS,
        payload=Progress(message, current_step=step),
    )


def _token(
    text: str,
    metadata: JsonObject | None = None,
) -> AgentYield[object]:
    return AgentYield(
        kind=AgentYieldKind.TOKEN,
        payload=Token(text, metadata={} if metadata is None else metadata),
    )


def _tool_yield(
    descriptor: AgentToolDescriptor,
    call: ModelToolCall,
    result: JsonValue,
) -> AgentYield[object]:
    return AgentYield(
        kind=AgentYieldKind.TOOL,
        payload=Tool(
            name=call.name,
            call_id=call.call_id,
            arguments=call.arguments,
            result=result,
            metadata={"tool_identity": descriptor.identity.key},
        ),
    )


def _evidence_yield(evidence: AgentEvidence) -> AgentYield[object]:
    return AgentYield(kind=AgentYieldKind.EVIDENCE, payload=Evidence(evidence=evidence))


def _signal_yield_event(
    item: AgentYield[object],
    attribution: AgentEventAttribution,
) -> ArtifactEvent | ModelError:
    payload = item.payload
    if not isinstance(payload, Progress):
        return ModelError(
            code=SIGNAL_PROJECTION_ERROR_CODE,
            message="Agent signal hook yielded an unsupported event shape",
            metadata={"yield_kind": item.kind.value},
        )
    return _progress_event(payload, attribution)


def _progress_event(
    payload: Progress, attribution: AgentEventAttribution
) -> ArtifactEvent:
    identity = sha256(
        f"{payload.current_step or ''}:{payload.message}".encode()
    ).hexdigest()
    return ArtifactEvent(
        attribution=attribution,
        artifact_id=f"{attribution.run_id}:signal-progress:{identity}",
        name="signal_progress",
        content={
            "kind": AgentYieldKind.PROGRESS.value,
            "message": payload.message,
            "current_step": payload.current_step,
            "metadata": payload.metadata,
        },
        metadata=payload.metadata,
    )


def _bound_tool_provider_descriptors(
    provider: IAgentToolProvider,
) -> tuple[AgentToolDescriptor, ...]:
    bound: list[AgentToolDescriptor] = []
    for descriptor in provider.tool_catalog.descriptors:
        if not isinstance(provider, descriptor.owner):
            raise AgentDefinitionError(
                "Injected tool descriptor owner does not match its provider"
            )
        callable_ = descriptor.callable
        if not isinstance(callable_, FunctionType):
            raise AgentDefinitionError(
                "Injected tool callable must be an unbound function"
            )
        parameters = tuple(signature(callable_).parameters.values())
        if parameters and parameters[0].name == "self":
            callable_ = callable_.__get__(provider, type(provider))
        elif parameters and parameters[0].name == "cls":
            callable_ = callable_.__get__(type(provider), type(provider))
        bound.append(replace(descriptor, callable=callable_))
    return tuple(bound)


def _run_paused_event(
    state: AgentState,
    attribution: AgentEventAttribution,
) -> RunPausedEvent:
    approval = state.metadata.get("approval")
    approval_id: str | None = None
    tool_call_id: str | None = None
    allowed_decisions: tuple[str, ...] = ()
    event_metadata = dict(state.metadata)
    if isinstance(approval, Mapping):
        event_metadata = dict(approval)
        approval_id = _optional_mapping_text(approval, "id")
        tool_call_id = _optional_mapping_text(approval, "call_id")
        nested = approval.get("metadata")
        if tool_call_id is None and isinstance(nested, Mapping):
            tool_call_id = _optional_mapping_text(nested, "call_id")
        allowed_decisions = _string_tuple(approval.get("allowed_decisions"))
    checkpoint = state.metadata.get(RUNNER_CHECKPOINT_METADATA_KEY)
    if isinstance(checkpoint, Mapping):
        event_metadata.update(_checkpoint_cost_metadata(checkpoint))
    return RunPausedEvent(
        attribution=attribution,
        reason=state.reason or AgentStateReason.USER_INTERRUPTED,
        prompt=state.current_activity or "Run paused.",
        state_id=state.id,
        approval_id=approval_id,
        tool_call_id=tool_call_id,
        allowed_decisions=allowed_decisions,
        metadata=event_metadata,
    )


def _checkpoint_cost_metadata(checkpoint: Mapping[str, JsonValue]) -> JsonObject:
    metadata: dict[str, JsonValue] = {}
    for key in ("total_cost", "cost_currency", "pricing_version"):
        value = checkpoint.get(key)
        if isinstance(value, str):
            metadata[key] = value
    return metadata


def _cancel_error(item: AgentYield[object]) -> JsonObject:
    payload = item.payload
    if isinstance(payload, Cancel):
        metadata: dict[str, JsonValue] = dict(payload.metadata)
        if payload.requested_by is not None:
            metadata["requested_by"] = payload.requested_by
        return {
            "code": "cancelled",
            "message": payload.reason or "run cancelled",
            "metadata": metadata,
        }
    return {"code": "cancelled", "message": "run cancelled"}


def _state_error(state: AgentState) -> JsonObject:
    reason = state.reason.value if state.reason is not None else state.status.value
    return {
        "code": reason,
        "message": state.current_activity or reason,
        "metadata": {"state": state.status.value},
    }


def _state_model_error(state: AgentState) -> ModelError:
    reason = state.reason.value if state.reason is not None else state.status.value
    return ModelError(
        code=reason,
        message=state.current_activity or reason,
        metadata={"state": state.status.value},
    )


def _model_error_json(error: ModelError) -> JsonObject:
    return {
        "code": error.code,
        "message": error.message,
        "retryable": error.retryable,
        "metadata": error.metadata,
    }


def _error_yield(error: ModelError) -> AgentYield[object]:
    return AgentYield(
        kind=AgentYieldKind.ERROR,
        payload=Error(
            code=error.code,
            message=error.message,
            retryable=error.retryable,
            metadata=error.metadata,
        ),
    )


def _framework_error(
    code: str,
    message: str,
    error: AbstractSpakkyFrameworkError,
    context: _ExecutionContext | None = None,
) -> ModelError:
    metadata: JsonObject = {
        "framework_error": type(error).__name__,
    }
    if context is not None:
        metadata = {
            **context.counters,
            **context.route_metadata,
            **metadata,
        }
    return ModelError(code=code, message=message, metadata=metadata)


def _limit_error(
    code: str,
    message: str,
    context: _ExecutionContext,
) -> ModelError:
    return ModelError(
        code=code,
        message=message,
        metadata={**context.counters, **context.route_metadata},
    )


def _approval_unavailable_error(context: _ExecutionContext) -> ModelError:
    return ModelError(
        code="agent_approval_unavailable",
        message="Agent approval requires durable signal repositories",
        metadata=context.counters,
    )


def _routing_metadata(metadata: Mapping[str, JsonValue]) -> dict[str, JsonValue]:
    return {
        key: value
        for key in (
            "model_ref",
            "profile",
            "provider",
            "model",
            "attempted_model_ref",
            "attempted_profile",
            "attempted_provider",
            "attempt_ordinal",
            "attempts",
            "fallback_used",
            "fallback_from",
            "retry_count",
            "retry_after_seconds",
            "failure_class",
            "circuit_state",
            "cache_state",
            "cache_mode",
            "cache_selections",
            "cache_saved_input_tokens",
            "cache_saved_output_tokens",
            "cache_saved_total_tokens",
        )
        if (value := metadata.get(key)) is not None
    }


def _telemetry_routing_attributes(
    routing: Mapping[str, JsonValue],
) -> dict[str, JsonValue]:
    """Keep resilience summaries scalar while nested attempt evidence stays durable."""
    keys = (
        "model_ref",
        "profile",
        "provider",
        "model",
        "attempted_model_ref",
        "attempted_profile",
        "attempted_provider",
        "attempt_ordinal",
        "fallback_used",
        "fallback_from",
        "retry_count",
        "retry_after_seconds",
        "failure_class",
        "circuit_state",
        "cache_state",
        "cache_mode",
        "cache_saved_input_tokens",
        "cache_saved_output_tokens",
        "cache_saved_total_tokens",
    )
    return {
        key: value
        for key in keys
        if isinstance((value := routing.get(key)), str | bool | int | float)
    }


def _usage_attributes(usage: ModelUsage) -> dict[str, JsonValue]:
    values = {
        "gen_ai.usage.input_tokens": usage.input_tokens,
        "gen_ai.usage.output_tokens": usage.output_tokens,
        "gen_ai.usage.total_tokens": usage.total_tokens,
        "gen_ai.usage.cached_input_tokens": usage.cached_input_tokens,
        "gen_ai.usage.cache_write_input_tokens": usage.cache_write_input_tokens,
        "gen_ai.usage.cache_write_5m_input_tokens": (usage.cache_write_5m_input_tokens),
        "gen_ai.usage.cache_write_1h_input_tokens": (usage.cache_write_1h_input_tokens),
    }
    return {key: value for key, value in values.items() if value is not None}


def _assistant_tool_message(
    content: str,
    calls: Sequence[ModelToolCall],
    routing: JsonObject,
) -> ModelMessage:
    tool_calls: list[JsonValue] = []
    for call in calls:
        tool_calls.append(
            {
                **dict(call.metadata),
                "id": _call_id(call),
                "name": call.name,
                "arguments": call.arguments,
            }
        )
    return ModelMessage(
        ModelMessageRole.ASSISTANT,
        content,
        metadata={**routing, "tool_calls": tool_calls},
    )


def _history_with_approved_call(
    history: Sequence[ModelMessage],
    call: ModelToolCall,
) -> tuple[ModelMessage, ...]:
    """Replace one assistant call envelope with its final approved invocation."""
    call_id = _call_id(call)
    updated = list(history)
    for message_index, message in enumerate(history):
        raw_calls = message.metadata.get("tool_calls")
        if message.role is not ModelMessageRole.ASSISTANT or not isinstance(
            raw_calls, Sequence
        ):
            continue
        calls = list(raw_calls)
        for call_index, raw_call in enumerate(raw_calls):
            if not isinstance(raw_call, Mapping) or raw_call.get("id") != call_id:
                continue
            calls[call_index] = {
                **dict(raw_call),
                **dict(call.metadata),
                "id": call_id,
                "name": call.name,
                "arguments": call.arguments,
            }
            updated[message_index] = replace(
                message,
                metadata={**message.metadata, "tool_calls": calls},
            )
            return tuple(updated)
    raise AgentDefinitionError(
        "Agent assistant history is missing the approved tool call"
    )


def _tool_result_message(call: ModelToolCall, result: JsonValue) -> ModelMessage:
    content = (
        result
        if isinstance(result, str)
        else dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    )
    return ModelMessage(
        ModelMessageRole.TOOL,
        content,
        metadata={"call_id": _call_id(call), "tool_name": call.name},
    )


def _arguments_digest(arguments: JsonObject) -> str:
    try:
        encoded = dumps(
            arguments,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode()
    except (TypeError, ValueError) as error:
        raise AgentDefinitionError(
            "Agent tool arguments are not deterministic JSON"
        ) from error
    return sha256(encoded).hexdigest()


def _context_metadata(context: _ExecutionContext) -> JsonObject:
    return {
        "history": [
            _message_metadata(
                replace(message, content="")
                if "steering_input_id" in message.metadata
                and message.metadata.get("steering_retain") is not True
                else message
            )
            for message in context.history
        ],
        "assistant_text": list(context.assistant_text),
        "tool_calls": list(context.tool_calls),
        "step_count": context.step_count,
        "tool_call_count": context.tool_call_count,
        "total_tokens": context.total_tokens,
        "total_cost": None if context.total_cost is None else str(context.total_cost),
        "pricing_fingerprint": context.pricing_fingerprint,
        "pricing_version": context.pricing_version,
        "cost_currency": context.cost_currency,
        "seen_call_ids": sorted(context.seen_call_ids),
        "approved_call_fingerprints": sorted(context.approved_call_fingerprints),
        "steering": [
            {
                **item.model_dump(mode="json"),
                "content": item.content if item.final and item.retain else "",
            }
            for item in context.steering.values()
        ],
        "steering_rehydration": {
            item.input_id: context.steering_rehydration.get(
                item.input_id, _json_fingerprint(item.model_dump(mode="json"))
            )
            for item in context.steering.values()
            if not item.withdrawn and not (item.final and item.retain)
        },
        "input_revision": context.input_revision,
        "pending_calls": [_call_metadata(call) for call in context.pending_calls],
        "route_metadata": context.route_metadata,
        "static_context_fingerprint": context.static_context_fingerprint,
        "initial_history_length": context.initial_history_length,
        "input_fingerprint": context.input_fingerprint,
        "checkpoint_revision": context.checkpoint_revision,
        "conversation_id": context.conversation_id,
        "user_turn": context.user_turn,
        "persist_session_turn": context.persist_session_turn,
        "steering_input_required": context.steering_input_required,
    }


def _cost_metadata(context: _ExecutionContext) -> JsonObject:
    if context.total_cost is None:
        return {}
    return {
        "total_cost": str(context.total_cost),
        "cost_currency": context.cost_currency,
        "pricing_version": context.pricing_version,
    }


def _telemetry_cost_attributes(metadata: Mapping[str, JsonValue]) -> JsonObject:
    attributes: dict[str, JsonValue] = {}
    total_cost = metadata.get("total_cost")
    currency = metadata.get("cost_currency")
    pricing_version = metadata.get("pricing_version")
    if isinstance(total_cost, str):
        attributes["gen_ai.usage.total_cost"] = total_cost
    if isinstance(currency, str):
        attributes["gen_ai.usage.cost_currency"] = currency
    if isinstance(pricing_version, str):
        attributes["gen_ai.usage.pricing_version"] = pricing_version
    return attributes


def _message_metadata(message: ModelMessage) -> JsonObject:
    return {
        "role": message.role.value,
        "content": serialize_model_content(message.content),
        "metadata": message.metadata,
    }


def _history_fingerprint(history: Sequence[ModelMessage]) -> str:
    """Hash the immutable initial transcript, media body, limits, and metadata."""
    try:
        payload = tuple(
            {
                "role": message.role.value,
                "content": _fingerprint_json_value(
                    serialize_model_content(message.content)
                ),
                "metadata": _fingerprint_json_value(message.metadata),
            }
            for message in history
        )
    except RecursionError as error:
        raise AgentDefinitionError("Agent model input is not finite JSON") from error
    return _json_fingerprint(payload)


def _json_fingerprint(value: object) -> str:
    """Hash one finite JSON value in deterministic canonical form."""
    try:
        encoded = dumps(
            _fingerprint_json_value(value),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode()
    except (RecursionError, TypeError, ValueError) as error:
        raise AgentDefinitionError("Agent JSON fingerprint input is invalid") from error
    return sha256(encoded).hexdigest()


def _checkpoint_shape_size(value: object) -> int:
    """Measure JSON shape without decoding media or copying large scalar bodies."""
    try:
        return _json_shape_size(value)
    except RecursionError as error:
        raise AgentDefinitionError(
            "Agent checkpoint JSON cannot be recursive"
        ) from error


def _json_shape_size(value: object) -> int:
    if value is None or isinstance(value, bool | int):
        return 1
    if isinstance(value, str):
        return len(value) + 1
    if isinstance(value, float):
        if not isfinite(value):
            raise AgentDefinitionError("Agent checkpoint JSON must be finite")
        return 1
    if isinstance(value, Mapping):
        size = 1
        for key, item in value.items():
            if not isinstance(key, str):
                raise AgentDefinitionError("Agent checkpoint JSON key is invalid")
            size += len(key) + _json_shape_size(item)
        return size
    if isinstance(value, Sequence) and not isinstance(
        value,
        str | bytes | bytearray,
    ):
        return 1 + sum(_json_shape_size(item) for item in value)
    raise AgentDefinitionError("Agent checkpoint value is not JSON serializable")


def _fingerprint_json_value(value: object) -> JsonValue:
    if value is None or isinstance(value, str | bool | int):
        return value
    if isinstance(value, float):
        if not isfinite(value):
            raise AgentDefinitionError("Agent model input is not finite JSON")
        return value
    if isinstance(value, Mapping):
        result: dict[str, JsonValue] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise AgentDefinitionError("Agent model input JSON key is invalid")
            result[key] = _fingerprint_json_value(item)
        return result
    if isinstance(value, Sequence) and not isinstance(
        value,
        str | bytes | bytearray,
    ):
        return tuple(_fingerprint_json_value(item) for item in value)
    raise AgentDefinitionError("Agent model input is not JSON serializable")


def _message_from_metadata(value: Mapping[str, JsonValue]) -> ModelMessage:
    role = value.get("role")
    content = value.get("content")
    metadata = value.get("metadata", {})
    if not isinstance(role, str):
        raise AgentDefinitionError("Agent runner checkpoint message is invalid")
    if not isinstance(metadata, Mapping):
        raise AgentDefinitionError("Agent runner checkpoint metadata is invalid")
    try:
        message_role = ModelMessageRole(role)
    except ValueError as error:
        raise AgentDefinitionError("Agent runner checkpoint role is invalid") from error
    return ModelMessage(
        message_role,
        restore_model_content(content),
        metadata=dict(metadata),
    )


def _call_metadata(call: ModelToolCall) -> JsonObject:
    return {
        "name": call.name,
        "arguments": call.arguments,
        "call_id": call.call_id,
        "metadata": call.metadata,
    }


def _call_from_metadata(value: Mapping[str, JsonValue]) -> ModelToolCall:
    name = value.get("name")
    arguments = value.get("arguments")
    call_id = value.get("call_id")
    metadata = value.get("metadata", {})
    if not isinstance(name, str) or not isinstance(arguments, Mapping):
        raise AgentDefinitionError("Agent runner checkpoint tool call is invalid")
    if call_id is not None and not isinstance(call_id, str):
        raise AgentDefinitionError("Agent runner checkpoint call id is invalid")
    if not isinstance(metadata, Mapping):
        raise AgentDefinitionError("Agent runner checkpoint call metadata is invalid")
    return ModelToolCall(
        name=name,
        arguments=dict(arguments),
        call_id=call_id,
        metadata=dict(metadata),
    )


def _mapping_sequence(
    mapping: Mapping[str, JsonValue],
    key: str,
) -> tuple[Mapping[str, JsonValue], ...]:
    value = mapping.get(key, ())
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise AgentDefinitionError("Agent runner checkpoint sequence is invalid")
    result: list[Mapping[str, JsonValue]] = []
    for item in value:
        if not isinstance(item, Mapping):
            raise AgentDefinitionError("Agent runner checkpoint item is invalid")
        result.append(item)
    return tuple(result)


def _string_sequence(
    mapping: Mapping[str, JsonValue],
    key: str,
) -> tuple[str, ...]:
    value = mapping.get(key, ())
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        raise AgentDefinitionError("Agent runner checkpoint strings are invalid")
    if any(not isinstance(item, str) for item in value):
        raise AgentDefinitionError("Agent runner checkpoint string is invalid")
    return tuple(item for item in value if isinstance(item, str))


def _mapping_metadata(
    mapping: Mapping[str, JsonValue],
    key: str,
) -> Mapping[str, JsonValue]:
    value = mapping.get(key, {})
    if not isinstance(value, Mapping):
        raise AgentDefinitionError("Agent runner checkpoint mapping is invalid")
    return value


def _integer_metadata(mapping: Mapping[str, JsonValue], key: str) -> int:
    value = mapping.get(key, 0)
    if not isinstance(value, int) or isinstance(value, bool) or value < 0:
        raise AgentDefinitionError("Agent runner checkpoint counter is invalid")
    return value


def _optional_checkpoint_text(
    mapping: Mapping[str, JsonValue],
    key: str,
) -> str | None:
    value = mapping.get(key)
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise AgentDefinitionError("Agent runner checkpoint text is invalid")
    return value


def _required_checkpoint_text(
    mapping: Mapping[str, JsonValue],
    key: str,
) -> str:
    value = _optional_checkpoint_text(mapping, key)
    if value is None:
        raise AgentDefinitionError("Agent runner checkpoint text is required")
    return value


def _boolean_metadata(mapping: Mapping[str, JsonValue], key: str) -> bool:
    value = mapping.get(key)
    if not isinstance(value, bool):
        raise AgentDefinitionError("Agent runner checkpoint boolean is invalid")
    return value


def _optional_checkpoint_decimal(
    mapping: Mapping[str, JsonValue],
    key: str,
) -> Decimal | None:
    value = mapping.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise AgentDefinitionError("Agent runner checkpoint decimal is invalid")
    try:
        parsed = Decimal(value)
    except InvalidOperation as error:
        raise AgentDefinitionError(
            "Agent runner checkpoint decimal is invalid"
        ) from error
    if not parsed.is_finite() or parsed < 0:
        raise AgentDefinitionError("Agent runner checkpoint decimal is invalid")
    return parsed


def _evidence_step(decision: Mapping[str, JsonValue]) -> int:
    value = decision.get("step")
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise AgentDefinitionError("Agent model cost evidence step is invalid")
    return value


def _usage_from_evidence(usage: Mapping[str, JsonValue]) -> ModelUsage:
    return ModelUsage(
        input_tokens=_optional_evidence_token(usage, "input_tokens"),
        output_tokens=_optional_evidence_token(usage, "output_tokens"),
        total_tokens=_optional_evidence_token(usage, "total_tokens"),
        cached_input_tokens=_optional_evidence_token(
            usage,
            "cached_input_tokens",
        ),
        cache_write_input_tokens=_optional_evidence_token(
            usage,
            "cache_write_input_tokens",
        ),
        cache_write_5m_input_tokens=_optional_evidence_token(
            usage,
            "cache_write_5m_input_tokens",
        ),
        cache_write_1h_input_tokens=_optional_evidence_token(
            usage,
            "cache_write_1h_input_tokens",
        ),
    )


def _optional_evidence_token(
    usage: Mapping[str, JsonValue],
    key: str,
) -> int | None:
    value = usage.get(key)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise AgentDefinitionError("Agent model cost evidence usage is invalid")
    return value


def _before_model(action_id: str) -> AgentActionBoundaryCheckpoint:
    return AgentActionBoundaryCheckpoint.before_model_call(
        action_id,
        idempotency=Idempotency.IDEMPOTENT,
    )


def _after_model(action_id: str) -> AgentActionBoundaryCheckpoint:
    return AgentActionBoundaryCheckpoint.after_model_call(
        action_id,
        idempotency=Idempotency.IDEMPOTENT,
    )


def _before_tool(
    descriptor: AgentToolDescriptor,
    call: ModelToolCall,
) -> AgentActionBoundaryCheckpoint:
    return AgentActionBoundaryCheckpoint.before_tool_call(
        f"tool:{_call_id(call)}",
        idempotency=descriptor.metadata.idempotency,
        metadata={"call_id": call.call_id or ""},
    )


def _after_tool(
    descriptor: AgentToolDescriptor,
    call: ModelToolCall,
) -> AgentActionBoundaryCheckpoint:
    return AgentActionBoundaryCheckpoint.after_tool_call(
        f"tool:{_call_id(call)}",
        idempotency=descriptor.metadata.idempotency,
        metadata={"call_id": call.call_id or ""},
    )


def _before_approval(
    call: ModelToolCall,
    descriptor: AgentToolDescriptor,
) -> AgentActionBoundaryCheckpoint:
    return AgentActionBoundaryCheckpoint.before_approval_wait(
        f"approval:{_call_id(call)}",
        metadata={"call_id": call.call_id or "", "tool": descriptor.schema.name},
    )


def _after_approval(
    call: ModelToolCall,
    descriptor: AgentToolDescriptor,
) -> AgentActionBoundaryCheckpoint:
    return AgentActionBoundaryCheckpoint.after_approval_wait(
        f"approval:{_call_id(call)}",
        metadata={"call_id": call.call_id or "", "tool": descriptor.schema.name},
    )


def _tool_result_json(result: object) -> JsonValue:
    """Serialize an arbitrary tool result into a JSON-compatible value.

    Tool callables return heterogeneous domain objects. The runner normalizes
    them neutrally rather than knowing any concrete tool's return type, unlike a
    hand-written loop that matches its own result dataclasses.
    """
    if result is None or isinstance(result, (bool, int, float, str)):
        return result
    if isinstance(result, DelegationToolResult):
        return {
            "summary": result.summary,
            "output": _tool_result_json(result.output),
            "metadata": _tool_result_json(result.metadata),
        }
    if isinstance(result, BaseModel):
        return result.model_dump(mode="json")
    if isinstance(result, (Mutable, Immutable)):
        return {
            item.name: _tool_result_json(
                getattr(result, item.name)  # 필드를 이름으로 읽는다
            )
            for item in fields(result)
            if item.init
        }
    if is_dataclass(result) and not isinstance(result, type):
        return _tool_result_json(asdict(result))
    if isinstance(result, Mapping):
        return {str(key): _tool_result_json(item) for key, item in result.items()}
    if isinstance(result, Sequence) and not isinstance(result, (str, bytes)):
        return [_tool_result_json(item) for item in result]
    raise AgentToolDispatchError("Agent tool returned a non-serializable result")


def _optional_signal_text(signal: AgentSignal, name: str) -> str | None:
    value = signal.payload.get(name)
    if isinstance(value, str) and value.strip():
        return value
    return None


def _optional_mapping_text(mapping: Mapping[str, JsonValue], name: str) -> str | None:
    value = mapping.get(name)
    if isinstance(value, str) and value.strip():
        return value
    return None


def _string_tuple(value: JsonValue) -> tuple[str, ...]:
    if not isinstance(value, Sequence) or isinstance(value, (str, bytes)):
        return ()
    return tuple(item for item in value if isinstance(item, str))


def _call_id(call: ModelToolCall) -> str:
    """Resolve the stable tool-call id correlating a call's lifecycle events.

    ``ModelToolCall.call_id`` is the adapter-provided id that ties the
    ``start``/``args``/``end``/``result`` events of one call together. A model
    that omits it (``None``) gets a name-derived fallback so the lifecycle still
    shares one non-blank id, which the neutral attribution requires.
    """
    return call.call_id or f"call:{call.name}"
