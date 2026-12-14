from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from scrapy import signals
from scrapy.exceptions import NotConfigured

if TYPE_CHECKING:
    from scrapy.settings import BaseSettings


logger = logging.getLogger(__name__)

DEFAULT_PORT = 6080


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


class WebService:
    def __init__(self, crawler):
        if not crawler.settings.getbool("GRPC_ENABLED"):
            raise NotConfigured
        self.crawler = crawler

        self.port_range = get_port_range(crawler.settings)
        self.host = crawler.settings.get("GRPC_HOST", "127.0.0.1")

        crawler.signals.connect(self.start_listening, signals.engine_started)
        crawler.signals.connect(self.stop_listening, signals.engine_stopped)

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    def start_listening(self):
        logger.debug("Stat listening")

    def stop_listening(self):
        logger.debug("Stop listening")
