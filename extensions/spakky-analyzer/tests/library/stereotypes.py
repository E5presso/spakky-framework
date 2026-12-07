
from spakky.core.pod.annotations.pod import Pod
from spakky.core.stereotype.usecase import UseCase


class Gateway(Pod): ...


class PaymentGateway(Gateway): ...


class Workflow(UseCase): ...
