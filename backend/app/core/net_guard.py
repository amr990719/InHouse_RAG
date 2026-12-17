"""SSRF guard for tenant-supplied URLs (agent endpoints, data sources).

`check_url` validates up front; `pinned_clients` gives httpx clients that re-resolve and validate at
connect time and connect to the validated IP, so DNS rebinding cannot swap in a private address.
Redirects are never followed.
"""

import asyncio
import ipaddress
import socket
from urllib.parse import urlparse

import httpx

ALLOWED_PORTS = {443, 6333, 8443}
_DEV_HOSTS = {"localhost", "127.0.0.1"}

IP = ipaddress.IPv4Address | ipaddress.IPv6Address


class UnsafeURLError(ValueError):
    """The URL is not allowed. Messages are fixed strings and never echo the URL."""


def _embedded_v4(ip: IP) -> IP:
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return ip.ipv4_mapped
        if ip.sixtofour:
            return ip.sixtofour
        if ip.teredo:
            return ip.teredo[1]
        if ip in ipaddress.ip_network("64:ff9b::/96"):  # NAT64
            return ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
    return ip


def _is_public(ip: IP) -> bool:
    ip = _embedded_v4(ip)
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback)


def _parse(url: str, environment: str) -> tuple[str, int, bool]:
    """Returns (host, port, dev_local). Raises UnsafeURLError."""
    dev = environment == "development"
    try:
        u = urlparse(url)
        host, port = u.hostname, u.port
    except ValueError:
        raise UnsafeURLError("The endpoint URL is invalid.") from None
    if not host or u.username is not None or u.password is not None or "@" in u.netloc:
        raise UnsafeURLError("The endpoint URL is invalid.")
    host = host.lower().rstrip(".")
    if u.scheme == "http" and dev and host in _DEV_HOSTS:
        return host, port or 80, True
    if u.scheme != "https":
        raise UnsafeURLError("The endpoint must use https.")
    port = port or 443
    if port not in ALLOWED_PORTS and not dev:
        raise UnsafeURLError("The endpoint port is not allowed.")
    return host, port, False


def resolve_public(host: str, port: int) -> list[str]:
    """Resolve and require every address to be public. Blocking."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise UnsafeURLError("The endpoint host cannot be resolved.") from None
    ips = list(dict.fromkeys(str(i[4][0]).split("%")[0] for i in infos))
    if not ips or not all(_is_public(ipaddress.ip_address(ip)) for ip in ips):
        raise UnsafeURLError("The endpoint address is not allowed.")
    return ips


def is_internal(url: str, domain: str) -> bool:
    """True for a host under our private tenant domain (attached by operators only)."""
    host = (urlparse(url).hostname or "").lower()
    return bool(domain) and host.endswith("." + domain.lower().lstrip("."))


def check_url(url: str, environment: str) -> None:
    """Blocking (DNS). Call from async code through `asyncio.to_thread`."""
    host, port, dev_local = _parse(url, environment)
    if not dev_local:
        resolve_public(host, port)


def _pin(request: httpx.Request, environment: str) -> None:
    host, port, dev_local = _parse(str(request.url), environment)
    if dev_local:
        return
    ip = resolve_public(host, port)[0]
    request.extensions = {**request.extensions, "sni_hostname": host}
    request.url = request.url.copy_with(host=ip)  # Host header stays the original name


class PinnedTransport(httpx.HTTPTransport):
    def __init__(self, environment: str = "production") -> None:
        super().__init__()
        self._env = environment

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        _pin(request, self._env)
        return super().handle_request(request)


class PinnedAsyncTransport(httpx.AsyncHTTPTransport):
    def __init__(self, environment: str = "production") -> None:
        super().__init__()
        self._env = environment

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        await asyncio.to_thread(_pin, request, self._env)
        return await super().handle_async_request(request)


def pinned_clients(environment: str = "production") -> tuple[httpx.Client, httpx.AsyncClient]:
    return (
        httpx.Client(transport=PinnedTransport(environment), follow_redirects=False),
        httpx.AsyncClient(transport=PinnedAsyncTransport(environment), follow_redirects=False),
    )
