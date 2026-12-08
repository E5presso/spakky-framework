from spakky.plugins.typer.stereotypes.cli_controller import (
    CliController,
    cli_controller,
    command,
)


@CliController("orders")
class OrderCliController:
    @command("list")
    def list_orders(self) -> None: ...

    @command()
    def cancel_all(self) -> None: ...


@CliController()
class UserAccountCommands:
    @command(name="show")
    def show(self) -> None: ...


@cli_controller
class Maintenance:
    @command()
    def vacuum(self) -> None: ...
