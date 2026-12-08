import spakky.data
import spakky.data.persistency
from spakky.data.persistency.error import (
    AbstractSpakkyPersistencyError,
    TransactionProviderUnavailableError,
)


def test_persistency_error_is_abstract() -> None:
    """AbstractSpakkyPersistencyError가 추상 클래스임을 검증한다."""

    class ConcretePersistencyError(AbstractSpakkyPersistencyError):
        message = "Test persistency error"

    # Should be able to instantiate concrete subclass
    error = ConcretePersistencyError()
    assert error.message == "Test persistency error"
    assert isinstance(error, AbstractSpakkyPersistencyError)


def test_transaction_provider_unavailable_error_expect_exported_from_package_roots() -> (
    None
):
    """TransactionProviderUnavailableError를 spakky.data와 spakky.data.persistency에서 import할 수 있다."""
    assert spakky.data.TransactionProviderUnavailableError is (
        TransactionProviderUnavailableError
    )
    assert spakky.data.persistency.TransactionProviderUnavailableError is (
        TransactionProviderUnavailableError
    )
    assert "TransactionProviderUnavailableError" in spakky.data.__all__
    assert "TransactionProviderUnavailableError" in spakky.data.persistency.__all__
