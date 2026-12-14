"""Scrapy extension that serves the running crawler over gRPC."""

from __future__ import annotations

import asyncio
import logging
from concurrent import futures
from typing import TYPE_CHECKING, Any, Self

import grpc
from scrapy import signals
from scrapy.exceptions import NotConfigured
from scrapy.utils.reactor import is_reactor_installed

from scrapy_grpc import crawler_pb2_grpc
from scrapy_grpc.service import CrawlerService, LoopReactor

if TYPE_CHECKING:
    from scrapy.crawler import Crawler
    from scrapy.settings import BaseSettings

logger = logging.getLogger(__name__)

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 6080
DEFAULT_MAX_WORKERS = 10

# Seconds that calls still running get to finish when the engine stops.
STOP_GRACE = 1.0


def get_port_range(settings: BaseSettings) -> tuple[int, int]:
    """Read ``GRPC_PORT`` as a ``(first, last)`` range of ports to try.

    It can be a port, a ``[first, last]`` range (a list or a ``"first,last"``
    string), or ``0``/``None`` for a port picked by the OS.
    """
    # Not settings.get(), which would turn an explicit None into the default.
    if settings.getpriority("GRPC_PORT") is None:
        value = DEFAULT_PORT
    else:
        value = settings["GRPC_PORT"]
    if value is None:
        return (0, 0)
    try:
        if isinstance(value, int):
            ports = [value]
        else:
            ports = [int(p) for p in settings.getlist("GRPC_PORT")]
    except (TypeError, ValueError):
        raise ValueError(f"Invalid GRPC_PORT: {value!r}") from None
    if len(ports) == 1:
        ports *= 2
    if (
        len(ports) != 2
        or not all(0 <= p <= 65535 for p in ports)
        or ports[0] > ports[1]
        or (0 in ports and ports != [0, 0])
    ):
        raise ValueError(f"Invalid GRPC_PORT: {value!r}")
    return (ports[0], ports[1])


def format_address(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    return f"{host}:{port}"


class WebService:
    """Starts a gRPC server for the crawler when the engine starts and stops
    it when the engine stops. Enabled with the ``GRPC_ENABLED`` setting.
    """

    def __init__(self, crawler: Crawler) -> None:
        settings = crawler.settings
        if not settings.getbool("GRPC_ENABLED"):
            raise NotConfigured
        self.crawler = crawler
        self.host: str = settings.get("GRPC_HOST") or DEFAULT_HOST
        self.port_range = get_port_range(settings)
        self.max_workers = settings.getint("GRPC_MAX_WORKERS", DEFAULT_MAX_WORKERS)
        self.service = CrawlerService(crawler)
        self.server: grpc.Server | None = None
        self.port: int | None = None

        crawler.signals.connect(self.start_listening, signal=signals.engine_started)
        crawler.signals.connect(self.stop_listening, signal=signals.engine_stopped)
        crawler.signals.connect(self.item_scraped, signal=signals.item_scraped)

    @classmethod
    def from_crawler(cls, crawler: Crawler) -> Self:
        return cls(crawler)

    def _bind(self, server: grpc.Server) -> int | None:
        first, last = self.port_range
        for port in range(first, last + 1):
            try:
                bound = server.add_insecure_port(format_address(self.host, port))
            except RuntimeError:
                continue
            if bound:
                return bound
        return None

    def start_listening(self) -> None:
        if self.service.reactor is None and not is_reactor_installed():
            self.service.reactor = LoopReactor(asyncio.get_running_loop())
        server = grpc.server(
            futures.ThreadPoolExecutor(
                max_workers=self.max_workers, thread_name_prefix="scrapy-grpc"
            ),
            # gRPC sets SO_REUSEPORT by default, which lets a second crawler
            # bind the same port instead of moving on to the next one.
            options=[("grpc.so_reuseport", 0)],
        )
        crawler_pb2_grpc.add_CrawlerServicer_to_server(self.service, server)
        port = self._bind(server)
        if port is None:
            first, last = self.port_range
            logger.error(
                "gRPC server could not listen on %s, ports %d-%d",
                self.host,
                first,
                last,
            )
            return
        server.start()
        self.server = server
        self.port = port
        logger.info("gRPC server listening on %s", format_address(self.host, port))

    def stop_listening(self) -> None:
        self.service.stop()
        if self.server is not None:
            self.server.stop(STOP_GRACE)
            self.server = None
            logger.debug("gRPC server stopped")

    def item_scraped(self, item: Any) -> None:
        self.service.item_scraped(item)
