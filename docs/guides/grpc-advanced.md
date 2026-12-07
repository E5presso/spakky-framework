# gRPC 심화

> `spakky-grpc`로 UseCase의 실패를 gRPC 상태 코드에 매핑하고, 이벤트로 이어지는 긴 흐름의 결과를 RPC 계약에 담는 방법을 다룹니다.

이 문서는 [gRPC 통합](grpc.md)을 읽은 뒤 확인하는 심화 가이드입니다. 기본 문서가 code-first 서비스 정의와 서버 부트스트랩에 집중한다면, 여기서는 문서 등록처럼 RPC가 끝난 뒤에도 이벤트로 이어지는 흐름을 RPC 경계에서 어떻게 응답으로 바꿀지 다룹니다.

## gRPC Controller에서 흐름을 시작하는 UseCase 호출

gRPC Controller도 다른 Controller와 동일하게 UseCase Pod를 생성자 주입으로 받습니다. `SubmitDocumentUseCase.run()`은 문서를 `SUBMITTED`로 저장하고 `DocumentSubmitted`를 낸 뒤 문서 ID를 돌려줍니다. 용량 예약과 업로드 확정은 그 이벤트를 받은 핸들러가 RPC 밖에서 진행합니다([코리오그래피 사가](saga.md)).

RPC 메서드는 UseCase가 낸 애플리케이션 에러를 `AbstractGrpcStatusError` 서브클래스로 바꿉니다. `ErrorHandlingInterceptor`가 이 에러를 잡아 선언된 gRPC `StatusCode`로 변환합니다.

```python
from abc import ABC
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel
from spakky.core.common.error import AbstractSpakkyFrameworkError
from spakky.core.common.mutability import immutable
from spakky.domain.application.command import AbstractCommand, IAsyncCommandUseCase
from spakky.plugins.grpc.annotations.field import ProtoField
from spakky.plugins.grpc.decorators.rpc import rpc
from spakky.plugins.grpc.error import (
    AbstractGrpcStatusError,
    FailedPrecondition,
    InternalError,
    InvalidArgument,
    Unavailable,
)
from spakky.plugins.grpc.stereotypes.grpc_controller import GrpcController


class SubmitDocumentRequest(BaseModel):
    owner_id: Annotated[str, ProtoField(number=1)]
    title: Annotated[str, ProtoField(number=2)]
    size_bytes: Annotated[int, ProtoField(number=3)]


class SubmitDocumentReply(BaseModel):
    document_id: Annotated[str, ProtoField(number=1)]
    status: Annotated[str, ProtoField(number=2)]


class DocumentTitleDuplicatedError(AbstractSpakkyFrameworkError):
    """Application error raised by an expected document-domain rule."""

    message = "Owner already has a document with this title"


class UploadSessionUnavailableError(AbstractSpakkyFrameworkError):
    """Application error raised when the upload session store cannot be reached."""

    message = "Upload session store is unavailable"


@immutable
class SubmitDocumentCommand(AbstractCommand):
    owner_id: UUID
    title: str
    size_bytes: int


class SubmitDocumentUseCase(IAsyncCommandUseCase[SubmitDocumentCommand, UUID], ABC):
    """문서를 `SUBMITTED`로 저장하고 `DocumentSubmitted`를 냅니다."""


def map_submit_failure(error: AbstractSpakkyFrameworkError) -> AbstractGrpcStatusError:
    if isinstance(error, DocumentTitleDuplicatedError):
        return FailedPrecondition()
    if isinstance(error, UploadSessionUnavailableError):
        return Unavailable()
    return InternalError()


@GrpcController(package="example.document", service_name="DocumentService")
class DocumentGrpcController:
    def __init__(self, submit: SubmitDocumentUseCase) -> None:
        self._submit = submit

    @rpc()
    async def submit_document(
        self, request: SubmitDocumentRequest
    ) -> SubmitDocumentReply:
        try:
            owner_id = UUID(request.owner_id)
        except ValueError as error:
            raise InvalidArgument() from error

        try:
            document_id = await self._submit.run(
                SubmitDocumentCommand(
                    owner_id=owner_id,
                    title=request.title,
                    size_bytes=request.size_bytes,
                )
            )
        except AbstractSpakkyFrameworkError as error:
            raise map_submit_failure(error) from error

        return SubmitDocumentReply(document_id=str(document_id), status="SUBMITTED")
```

상태 매핑은 서비스 계약에 맞게 고정합니다.

| UseCase 결과 | gRPC 응답 | 의미 |
|--------------|-----------|------|
| 문서 ID 반환 | 정상 응답, `status="SUBMITTED"` | 문서가 저장됐고 `DocumentSubmitted`가 나갔습니다. 등록이 끝났다는 뜻은 아닙니다 |
| `DocumentTitleDuplicatedError` | `FailedPrecondition` | 기대된 도메인 규칙 위반 |
| `UploadSessionUnavailableError` | `Unavailable` | 일시적인 외부 의존성 장애. 클라이언트가 재시도할 수 있습니다 |
| 그 밖의 애플리케이션 에러 | `InternalError` | 분류하지 않은 실패 |

`InvalidArgument`, `NotFound`, `AlreadyExists` 같은 더 구체적인 에러를 쓰려면 UseCase가 낸 애플리케이션 에러를 Controller 경계에서 분류한 뒤 해당 `AbstractGrpcStatusError` 서브클래스를 raise합니다. 이 에러 클래스들은 `plugins/spakky-grpc/src/spakky/plugins/grpc/error.py`에 정의되어 있으며, 인터셉터는 `error.message`를 gRPC detail로 사용합니다.

## 흐름의 최종 결과

`submit_document`가 응답한 시점에는 용량 예약과 업로드 확정이 아직 끝나지 않았습니다. 저장소 구독자가 업로드 확정을 포기하면 `Fault[DocumentSubmitted]`가 문서 서비스로 돌아오고, `@on_fault(DocumentSubmitted)` 핸들러가 문서를 `REJECTED`로 바꿉니다.

클라이언트는 문서 상태를 조회하는 RPC로 결과를 확인합니다. 서비스 계약에 상태 값 `SUBMITTED`(등록 중), `REGISTERED`(등록 완료), `REJECTED`(되돌려짐)를 적어 두고, `submit_document`의 정상 응답을 등록 완료로 읽지 않게 합니다.

## 더 볼 곳

- [gRPC 통합](grpc.md): code-first 서비스 정의와 서버 부트스트랩을 다룹니다.
- [코리오그래피 사가](saga.md): `Fault`와 `@on_fault`로 되돌리는 기본 흐름을 설명합니다.
- [사가 심화](saga-advanced.md): 원인 사슬, 멱등성, Outbox와 함께 쓰는 방법을 다룹니다.
