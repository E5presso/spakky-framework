"""Request-body inference for `Mutable` and `Immutable` handler parameters.

FastAPI infers a request body only for types it knows as complex (pydantic
models, standard dataclasses, mappings, sequences) and reads every other
parameter from the query string. `Mutable` and `Immutable` classes are neither,
so a handler parameter of such a type is marked with `Body()` here, exactly as
`Annotated[Model, Body()]` written by hand would be.
"""

from inspect import Parameter, Signature, unwrap
from logging import getLogger
from typing import Annotated, Any, get_args, get_origin, get_type_hints

from pydantic.fields import FieldInfo
from spakky.core.common.mutability import Immutable, Mutable
from spakky.core.common.types import Func, is_optional, remove_none

from fastapi import Body, params

logger = getLogger(__name__)


class ModelBodyParameters:
    """Marks `Mutable`/`Immutable` handler parameters as request bodies."""

    @staticmethod
    def mark(endpoint_signature: Signature, handler: Func) -> Signature:
        """Return the signature with model parameters annotated as bodies.

        A parameter is marked when its annotation is a `Mutable` or
        `Immutable` subclass (optionally `| None`) and neither the annotation
        nor the default carries an explicit FastAPI marker such as `Body()`,
        `Query()` or `Depends()`.

        Args:
            endpoint_signature: Signature FastAPI will read from the endpoint.
            handler: Controller method the signature was taken from; its
                globals resolve annotations written as strings.

        Returns:
            The signature with `Annotated[..., Body()]` on model parameters.
        """
        parameters = list(endpoint_signature.parameters.values())
        resolved = ModelBodyParameters._resolved_annotations(parameters, handler)
        marked = [
            ModelBodyParameters._marked(parameter, resolved) for parameter in parameters
        ]
        return endpoint_signature.replace(parameters=marked)

    @staticmethod
    def _resolved_annotations(
        parameters: list[Parameter], handler: Func
    ) -> dict[str, object]:
        """Resolve string annotations the way FastAPI does, by the handler's globals."""
        if not any(isinstance(parameter.annotation, str) for parameter in parameters):
            return {}
        try:
            return get_type_hints(unwrap(handler), include_extras=True)
        except NameError as error:
            # A name only FastAPI can resolve, or cannot either: leave the
            # annotations as written so FastAPI reports or resolves them itself.
            logger.debug(
                f"Cannot resolve annotations of {handler.__qualname__}: {error!r}"
            )
            return {}

    @staticmethod
    def _marked(parameter: Parameter, resolved: dict[str, object]) -> Parameter:
        # Any: inspect가 돌려주는 런타임 어노테이션 값이며 Annotated[]에 다시 넣는다.
        annotation: Any = parameter.annotation
        if isinstance(annotation, str):
            if parameter.name not in resolved:
                return parameter
            annotation = resolved[parameter.name]
        if isinstance(parameter.default, (FieldInfo, params.Depends)):
            return parameter
        declared: object = annotation
        if get_origin(annotation) is Annotated:
            declared, *metadata = get_args(annotation)
            if any(isinstance(item, (FieldInfo, params.Depends)) for item in metadata):
                return parameter
        model = remove_none(declared) if is_optional(declared) else declared
        if not (isinstance(model, type) and issubclass(model, (Mutable, Immutable))):
            return parameter
        return parameter.replace(annotation=Annotated[annotation, Body()])
