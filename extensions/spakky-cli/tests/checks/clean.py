from abc import ABC

from spakky.core.pod.annotations.pod import Pod


class IClock(ABC): ...


@Pod()
class SystemClock(IClock): ...


@Pod()
class Scheduler:
    def __init__(self, clock: IClock) -> None:
        self.clock = clock
