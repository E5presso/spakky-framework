"""Mediator 플러그인이 필수 의존 플러그인만으로 시작하는지 검증한다."""

from spakky.core.application.application import SpakkyApplication
from spakky.core.application.application_context import ApplicationContext
from spakky.core.application.plugin import Plugin
from spakky.data.aspects.transactional import TransactionalAspect
from spakky.data.persistency.transaction import (
    AbstractAsyncTransaction,
    AbstractTransaction,
)


def test_mediator_plugin_with_required_plugins_only_expect_start() -> None:
    """transaction provider 없이 Mediator와 그 필수 의존 플러그인만 올린 앱이 시작한다."""
    app = SpakkyApplication(ApplicationContext()).load_plugins(
        include={
            Plugin(name="spakky-auth"),
            Plugin(name="spakky-data"),
            Plugin(name="spakky-domain"),
            Plugin(name="spakky-event"),
            Plugin(name="spakky-mediator"),
            Plugin(name="spakky-tracing"),
        }
    )
    app.start()
    try:
        assert app.container.contains(TransactionalAspect)
        assert not app.container.contains(AbstractTransaction)
        assert not app.container.contains(AbstractAsyncTransaction)
    finally:
        app.stop()
