from spakky.domain.models.event import AbstractIntegrationEvent


class DocumentRegistered(AbstractIntegrationEvent):
    document_id: str


class DocumentIndexed(AbstractIntegrationEvent):
    document_id: str


class UsageRecorded(AbstractIntegrationEvent):
    document_id: str


class InvoiceIssued(AbstractIntegrationEvent):
    document_id: str
