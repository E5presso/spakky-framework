
from stereotypes import Gateway


class IFineTable: ...


@Gateway()
class LocalFineTable(IFineTable): ...


@Gateway()
class RemoteFineTable(IFineTable): ...


@Gateway()
class FineCalculator:
    def __init__(self, table: IFineTable) -> None: ...
