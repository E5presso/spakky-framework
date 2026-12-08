"""Request-body inference for `Mutable` and `Immutable` handler parameters.

FastAPI infers a request body only for types it knows as complex (pydantic
models, standard dataclasses, mappings, sequences) and reads every other
parameter from the query string. `Mutable` and `Immutable` classes are neither,
so a handler parameter of such a type is marked with `Body()` here, exactly as
`Annotated[Model, Body()]` written by hand would be.
"""

from inspect import Parameter, Signature, unwrap
from logging import getLogger
from types import SimpleNamespace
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
        """Resolve string annotations the way FastAPI does, by the handler's globals.

        Each parameter is resolved on its own, so a name that cannot be
        resolved (one imported only under `TYPE_CHECKING`) leaves the other
        parameters of the same handler resolved.
        """
        if not any(isinstance(parameter.annotation, str) for parameter in parameters):
            return {}
        target = unwrap(handler)
        namespace: dict[str, object] = getattr(
            target, "__globals__", {}
        )  # introspection reads the module names of the handler, as FastAPI does
        written: dict[str, object] = getattr(
            target, "__annotations__", {}
        )  # introspection reads the annotations as the handler wrote them
        type_parameters: tuple[object, ...] = getattr(
            target, "__type_params__", ()
        )  # introspection keeps PEP 695 parameters of the handler resolvable
        resolved: dict[str, object] = {}
        for parameter in parameters:
            annotation = parameter.annotation
            if not isinstance(annotation, str) or written.get(parameter.name) != (
                annotation
            ):
                continue
            # get_type_hints()는 대상의 어노테이션을 한꺼번에 풀므로 하나씩 담아 넘긴다.
            single = SimpleNamespace(
                __annotations__={parameter.name: annotation},
                __type_params__=type_parameters,
            )
            try:
                hints = get_type_hints(single, globalns=namespace, include_extras=True)
            except NameError as error:
                # A name only FastAPI can resolve, or cannot either: leave the
                # annotation as written so FastAPI reports or resolves it itself.
                logger.debug(
                    f"Cannot resolve annotation of {handler.__qualname__}"
                    f"({parameter.name}): {error!r}"
                )
                continue
            resolved[parameter.name] = hints[parameter.name]
        return resolved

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
