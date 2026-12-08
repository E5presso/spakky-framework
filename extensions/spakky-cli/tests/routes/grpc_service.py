from spakky.plugins.grpc.decorators.rpc import RpcMethodType, rpc
from spakky.plugins.grpc.stereotypes.grpc_controller import GrpcController

PACKAGE = "shop.dynamic"


@GrpcController(package="shop.v1")
class AccountService:
    @rpc()
    async def open_account(self, request: object) -> object:
        return request

    @rpc(method_type=RpcMethodType.SERVER_STREAMING)
    async def watch(self, request: object):
        yield request


@GrpcController("shop.v1", service_name="Billing")
class BillingController:
    @rpc()
    async def charge(self, request: object) -> object:
        return request


@GrpcController(PACKAGE)
class DynamicService:
    @rpc()
    async def ping(self, request: object) -> object:
        return request
