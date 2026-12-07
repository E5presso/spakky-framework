"""The plugin entry point registers the Pods spakky-event picks up."""

from unittest.mock import Mock, call

from spakky.core.application.application import SpakkyApplication

from spakky.saga.causation import CausationContextCarrier
from spakky.saga.known_events import KnownEventPostProcessor, KnownEvents
from spakky.saga.listener import AsyncFaultDeliveryListener, FaultDeliveryListener
from spakky.saga.main import initialize


def test_initialize_expect_fault_pods_registered() -> None:
    """플러그인을 켜면 원인 전달자, Fault 리스너 둘, 이벤트 목록이 등록된다."""
    app = Mock(spec=SpakkyApplication)

    initialize(app)

    assert app.add.call_args_list == [
        call(KnownEvents),
        call(KnownEventPostProcessor),
        call(CausationContextCarrier),
        call(FaultDeliveryListener),
        call(AsyncFaultDeliveryListener),
    ]
