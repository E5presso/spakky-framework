"""Configuration for Kafka connections.

Provides configuration dataclass for Kafka connection parameters including
bootstrap servers, consumer group, and security settings.
"""

from enum import StrEnum
from ssl import SSLContext, create_default_context
from typing import Annotated, ClassVar, Self

from pydantic import PositiveFloat, StringConstraints, field_validator, model_validator
from pydantic_core import PydanticCustomError
from pydantic_settings import BaseSettings, SettingsConfigDict
from spakky.core.stereotype.configuration import Configuration
from spakky.event.retry import RetryPolicy
from spakky.event.subscription import (
    DEFAULT_SUBSCRIBER_KEY,
    InvalidSubscriberNameError,
    SubscriberName,
    SubscriberNames,
)

from spakky.plugins.kafka.common.constants import (
    REDRIVE_GROUP_SUFFIX,
    RESERVED_CONSUMER_OVERRIDE_KEYS,
    SPAKKY_KAFKA_CONFIG_ENV_PREFIX,
    KafkaConsumerOverrides,
    KafkaGroupId,
    KafkaTopic,
)


class AutoOffsetResetType(StrEnum):
    """Kafka consumer auto offset reset policies."""

    EARLIEST = "earliest"
    LATEST = "latest"
    NONE = "none"


@Configuration()
class KafkaConnectionConfig(BaseSettings):
    """Kafka connection configuration loaded from environment variables."""

    model_config: ClassVar[SettingsConfigDict] = SettingsConfigDict(
        env_prefix=SPAKKY_KAFKA_CONFIG_ENV_PREFIX,
        env_file_encoding="utf-8",
        env_nested_delimiter="__",
    )

    group_id: str
    """Kafka consumer group identifier."""

    client_id: str
    """Kafka client identifier."""

    bootstrap_servers: str
    """Kafka bootstrap servers."""

    security_protocol: str | None = None
    """Security protocol for Kafka connection."""

    sasl_mechanism: str | None = None
    """SASL mechanism for Kafka authentication."""

    sasl_username: str | None = None
    """SASL username for Kafka authentication."""

    sasl_password: str | None = None
    """SASL password for Kafka authentication."""

    ssl_ca_location: str | None = None
    """PEM trust bundle; omitted uses the platform's default trust roots."""

    ssl_certificate_location: str | None = None
    """PEM client certificate for TLS authentication."""

    ssl_key_location: str | None = None
    """Unencrypted PEM client key mounted from the workload's secret."""

    @model_validator(mode="after")
    def validate_tls_files(self) -> Self:
        """Reject partial client credentials and TLS files on a plaintext route."""
        if bool(self.ssl_certificate_location) != bool(self.ssl_key_location):
            raise PydanticCustomError(
                "tls_client_pair",
                "TLS client certificate and key must be configured together",
            )
        if (
            self.ssl_ca_location or self.ssl_certificate_location
        ) and self.security_protocol not in {"SSL", "SASL_SSL"}:
            raise PydanticCustomError(
                "tls_protocol", "TLS files require SSL or SASL_SSL security protocol"
            )
        return self

    @model_validator(mode="after")
    def validate_topic_suffixes(self) -> Self:
        """Reject suffixes that would map retries and dead letters onto one topic."""
        if self.retry_topic_suffix == self.dead_letter_topic_suffix:
            raise PydanticCustomError(
                "topic_suffix_collision",
                "Retry and dead-letter topic suffixes must differ",
            )
        return self

    @model_validator(mode="after")
    def validate_consumer_overrides(self) -> Self:
        """Reject overrides of the consumer properties the framework owns."""
        for overrides in (
            self.consumer_overrides,
            *self.subscriber_consumer_overrides.values(),
        ):
            for key in overrides.keys() & RESERVED_CONSUMER_OVERRIDE_KEYS:
                raise PydanticCustomError(
                    "reserved_consumer_override",
                    "Consumer property {key} is managed by the framework "
                    "and cannot be overridden",
                    {"key": key},
                )
        return self

    number_of_partitions: int = 1
    """Default number of partitions for created topics."""

    replication_factor: int = 1
    """Default replication factor for created topics."""

    auto_offset_reset: AutoOffsetResetType = AutoOffsetResetType.EARLIEST
    """Consumer auto offset reset policy (earliest, latest, none)."""

    poll_timeout: float = 1.0
    """Consumer poll timeout in seconds."""

    consumer_overrides: KafkaConsumerOverrides = {}
    """librdkafka properties added to the consumer of every subscriber.

    For example `{"max.poll.interval.ms": 900000}`. They are also applied to
    redrive consumers. `group.id`, `enable.auto.commit` and `auto.offset.reset`
    are owned by the framework and rejected.
    """

    subscriber_consumer_overrides: dict[SubscriberName, KafkaConsumerOverrides] = {}
    """librdkafka properties added to the consumer of one named subscriber only.

    Applied on top of `consumer_overrides`, under the same reserved keys.
    """

    dead_letter_topic_suffix: Annotated[str, StringConstraints(min_length=1)] = ".dlt"
    """Suffix appended to the original topic name to build its dead-letter topic.

    An empty suffix would make the dead-letter topic the original topic itself,
    republishing every failure back into the stream it came from, so it is rejected.
    """

    retry_topic_suffix: Annotated[str, StringConstraints(min_length=1)] = ".retry"
    """Suffix appended to build the topic that holds messages waiting for a retry.

    Only used by subscribers whose retry mode is `delayed`. It must differ from
    `dead_letter_topic_suffix`, otherwise a waiting retry and a dead letter
    would share one topic.
    """

    retry: RetryPolicy = RetryPolicy()
    """Retry limits, spacing and mode every subscriber starts from.

    Each subscriber applies it independently. `max_attempts` counts the first
    delivery, so the default of 1 dead-letters a failed message without
    retrying. A retry runs only the handlers that have not succeeded yet.
    Payloads that cannot be deserialized and failures derived from
    `AbstractNonRetryableEventError` are dead-lettered without retrying. See
    `subscriber_retry_policy` for how one subscriber's policy is resolved.
    """

    subscriber_retry: dict[SubscriberName, RetryPolicy] = {}
    """Retry each named subscriber gets from deployment settings.

    The key is the subscriber name; the unnamed subscriber's key is "". Only the
    fields an entry sets explicitly apply. Give it as JSON, e.g.
    `SPAKKY_KAFKA__SUBSCRIBER_RETRY='{"billing": {"max_attempts": 5}}'`.
    """

    @field_validator("subscriber_retry")
    @classmethod
    def validate_subscriber_retry_keys(
        cls, value: dict[SubscriberName, RetryPolicy]
    ) -> dict[SubscriberName, RetryPolicy]:
        """Reject keys that no subscriber can be named."""
        for subscriber in value:
            if subscriber == DEFAULT_SUBSCRIBER_KEY:
                continue
            try:
                SubscriberNames.validate(subscriber)
            except InvalidSubscriberNameError as error:
                raise PydanticCustomError(
                    "subscriber_retry_key",
                    "subscriber_retry key {subscriber} is not a valid subscriber name",
                    {"subscriber": subscriber},
                ) from error
        return value

    dead_letter_delivery_timeout: PositiveFloat = 10.0
    """Seconds to wait for a dead-letter record to reach the broker.

    Bounds how long the consumer blocks on one failed message; without it a broker
    outage would stall the poll loop until the client's own message timeout.
    It also bounds how long a stopping subscriber flushes and closes its producer.
    """

    redrive_timeout: PositiveFloat = 10.0
    """Seconds a redrive waits for the broker without receiving a dead letter.

    A redrive normally ends when it reaches the end offsets it observed at its
    start; this bounds the call when the broker stops answering before that.
    """

    producer_close_timeout: PositiveFloat = 10.0
    """Seconds the event transport's producer waits for the broker when stopping.

    The synchronous transport bounds its final flush by it. The asynchronous
    transport bounds the flush and the close of its producer together by it.
    Without it a broker outage would block shutdown: an
    idempotent `aiokafka` producer retries a sent batch until the broker answers.
    Records still unacknowledged when it runs out are dropped with an error log.
    Subscriber workers bound their own producer by `dead_letter_delivery_timeout`.
    """

    topic_creation_timeout: PositiveFloat = 10.0
    """Seconds the event transport waits for the broker to confirm a topic.

    The first send to a topic looks it up and creates it when it is missing.
    The lookup and the creation share this one limit; a topic the broker
    confirmed is not looked up again. Once the application starts stopping, no
    new lookup starts and a running one is given up. Without it the admin client
    waits forever
    for a broker that does not answer. When it runs out, send() fails with a
    `KafkaException` whose code is `_TIMED_OUT`.
    """

    producer_delivery_timeout: PositiveFloat = 10.0
    """Seconds the event transport waits for the broker while it publishes.

    It bounds the flush at the end of a publisher's batch, and how long the
    asynchronous producer may wait to take one record in send(). Once the
    application starts stopping, a flush stops waiting before it runs out. When
    it runs out, the call fails as a transport-wide error and the publisher learns
    that its records were not confirmed. Without it the asynchronous idempotent
    producer waits until the broker answers, and the synchronous producer until
    `message.timeout.ms` (300 seconds by default) expires its records.
    """

    def __init__(self) -> None:
        super().__init__()

    def subscriber_group_id(self, subscriber: SubscriberName | None) -> KafkaGroupId:
        """Return the consumer group one subscriber reads through.

        Args:
            subscriber: Subscriber name; None is the unnamed subscriber, which
                keeps `group_id` itself.
        """
        if subscriber is None:
            return self.group_id
        return f"{self.group_id}.{subscriber}"

    def redrive_group_id(self, subscriber: SubscriberName | None) -> KafkaGroupId:
        """Return the group that tracks how far a subscriber's redrive has read."""
        return f"{self.subscriber_group_id(subscriber)}{REDRIVE_GROUP_SUFFIX}"

    def dead_letter_topic(
        self, topic: KafkaTopic, subscriber: SubscriberName | None
    ) -> KafkaTopic:
        """Return the dead-letter topic of one subscriber for an event topic."""
        if subscriber is None:
            return f"{topic}{self.dead_letter_topic_suffix}"
        return f"{topic}.{subscriber}{self.dead_letter_topic_suffix}"

    def retry_topic(
        self, topic: KafkaTopic, subscriber: SubscriberName | None
    ) -> KafkaTopic:
        """Return the topic holding one subscriber's delayed retries for an event topic."""
        if subscriber is None:
            return f"{topic}{self.retry_topic_suffix}"
        return f"{topic}.{subscriber}{self.retry_topic_suffix}"

    def subscriber_retry_policy(
        self, subscriber: SubscriberName | None, declared: RetryPolicy | None
    ) -> RetryPolicy:
        """Return the retry one subscriber uses for every event it reads.

        Each layer overrides only the fields it sets explicitly:

        1. `retry`, the consumer-wide policy;
        2. `declared`, the retry its `@EventHandler` classes declared;
        3. `subscriber_retry` of the subscriber, from deployment settings.

        Args:
            subscriber: Subscriber name; None is the unnamed subscriber.
            declared: Retry declared in code; None when no class declared one.
        """
        return self.retry.overlay(declared).overlay(
            self.subscriber_retry.get(SubscriberNames.key(subscriber))
        )

    def subscriber_consumer_configuration(
        self, subscriber: SubscriberName | None
    ) -> dict[str, str | int | float | bool]:
        """Consumer settings of one subscriber under its own group.

        The shared settings come first, then `consumer_overrides`, then the
        subscriber's own overrides; `group.id` is set last.
        """
        return {
            **self._overridden_consumer_configuration(subscriber),
            "group.id": self.subscriber_group_id(subscriber),
        }

    def redrive_consumer_configuration(
        self, subscriber: SubscriberName | None
    ) -> dict[str, str | int | float | bool]:
        """Consumer settings of one subscriber's redrive, under the redrive group."""
        return {
            **self._overridden_consumer_configuration(subscriber),
            "group.id": self.redrive_group_id(subscriber),
        }

    def _overridden_consumer_configuration(
        self, subscriber: SubscriberName | None
    ) -> dict[str, str | int | float | bool]:
        """Shared consumer settings with the deployment overrides of one subscriber.

        Args:
            subscriber: Subscriber name; None is the unnamed subscriber, which
                only receives `consumer_overrides`.
        """
        config = {**self.consumer_configuration_dict, **self.consumer_overrides}
        if subscriber is not None:
            config.update(self.subscriber_consumer_overrides.get(subscriber, {}))
        return config

    @property
    def connection_configuration_dict(self) -> dict[str, str | int | float | bool]:
        """librdkafka settings that only describe how to reach the cluster.

        Shared by the admin client, the producer, and the consumer. Delivery
        semantics live in `producer_configuration_dict` and
        `consumer_configuration_dict` instead, because the safe producer default
        and the safe consumer default are opposites of each other.
        """
        config: dict[str, str | int | float | bool] = {
            "client.id": self.client_id,
            "bootstrap.servers": self.bootstrap_servers,
        }
        if self.security_protocol:
            config["security.protocol"] = self.security_protocol
        if self.sasl_mechanism:
            config["sasl.mechanism"] = self.sasl_mechanism
        if self.sasl_username:
            config["sasl.username"] = self.sasl_username
        if self.sasl_password:
            config["sasl.password"] = self.sasl_password
        if self.ssl_ca_location:
            config["ssl.ca.location"] = self.ssl_ca_location
        if self.ssl_certificate_location:
            config["ssl.certificate.location"] = self.ssl_certificate_location
        if self.ssl_key_location:
            config["ssl.key.location"] = self.ssl_key_location
        return config

    @property
    def producer_configuration_dict(self) -> dict[str, str | int | float | bool]:
        """Producer settings that keep retries from duplicating or reordering.

        `enable.idempotence` makes the broker deduplicate retried batches and
        pins `max.in.flight.requests.per.connection` low enough that a retry
        cannot overtake an earlier batch on the same partition. `acks=all` waits
        for every in-sync replica so an acknowledged event survives the loss of
        the partition leader.
        """
        return {
            **self.connection_configuration_dict,
            "enable.idempotence": True,
            "acks": "all",
        }

    @property
    def consumer_configuration_dict(self) -> dict[str, str | int | float | bool]:
        """Consumer settings that tie the offset to the handler outcome.

        `enable.auto.commit=false` is what makes delivery at-least-once: the
        offset advances only when the subscriber's worker commits it after the
        handlers finish, so a handler failure leaves the message to be
        redelivered instead of silently dropping it.
        """
        return {
            **self.connection_configuration_dict,
            "group.id": self.group_id,
            "auto.offset.reset": self.auto_offset_reset.value,
            "enable.auto.commit": False,
        }

    @property
    def async_producer_configuration_dict(self) -> dict[str, str | bool | SSLContext]:
        """The same producer guarantees expressed as `aiokafka` keyword names.

        `aiokafka` takes constructor keywords instead of a librdkafka property
        dictionary, so the key spelling differs while the delivery guarantee is
        identical to `producer_configuration_dict`.
        """
        config: dict[str, str | bool | SSLContext] = {
            "bootstrap_servers": self.bootstrap_servers,
            "client_id": self.client_id,
            "enable_idempotence": True,
            "acks": "all",
        }
        if self.security_protocol:
            config["security_protocol"] = self.security_protocol
        if self.sasl_mechanism:
            config["sasl_mechanism"] = self.sasl_mechanism
        if self.sasl_username:
            config["sasl_plain_username"] = self.sasl_username
        if self.sasl_password:
            config["sasl_plain_password"] = self.sasl_password
        if self.security_protocol in {"SSL", "SASL_SSL"}:
            context = create_default_context(cafile=self.ssl_ca_location)
            if self.ssl_certificate_location:
                context.load_cert_chain(
                    certfile=self.ssl_certificate_location,
                    keyfile=self.ssl_key_location,
                )
            config["ssl_context"] = context
        return config
