"""Single trusted proxy identity resolution; run Uvicorn with --no-proxy-headers."""
from ipaddress import ip_address
from starlette.types import ASGIApp, Receive, Scope, Send


class TrustedProxyMiddleware:
    def __init__(self, app: ASGIApp, *, trusted_ips: list[str]) -> None:
        self.app = app
        self.trusted_ips = {ip_address(value) for value in trusted_ips}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] in {"http", "websocket"} and scope.get("client"):
            try:
                peer = ip_address(scope["client"][0])
            except ValueError:
                peer = None
            if peer in self.trusted_ips:
                values = [v for k, v in scope.get("headers", []) if k == b"x-forwarded-for"]
                if len(values) == 1:
                    try:
                        raw = values[0].decode("ascii").strip()
                        if "%" in raw:
                            raise ValueError("Scoped addresses are unsupported")
                        address = str(ip_address(raw))
                    except (ValueError, UnicodeError):
                        pass
                    else:
                        scope = dict(scope, client=(address, 0))
        await self.app(scope, receive, send)
