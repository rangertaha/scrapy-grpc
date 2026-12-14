from __future__ import annotations

from collections.abc import Callable, Iterator
from concurrent import futures
from typing import Any

import grpc
import pytest
from scrapy.utils.reactor import install_reactor
from twisted.internet import defer

from scrapy_grpc import crawler_pb2_grpc
from scrapy_grpc.client import CrawlerClient
from scrapy_grpc.service import CrawlerService

# Install the reactor Scrapy uses before anything imports the default one.
install_reactor("twisted.internet.asyncioreactor.AsyncioSelectorReactor")


class InlineReactor:
    """Runs calls right away in the calling thread."""

    def callFromThread(
        self, callable: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> None:
        callable(*args, **kwargs)


class StalledReactor:
    """Never runs anything, like a reactor that has stopped."""

    def callFromThread(
        self, callable: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> None:
        pass


class FakeStats:
    def __init__(self) -> None:
        self.values: dict[str, Any] = {}

    def get_stats(self) -> dict[str, Any]:
        return self.values

    def inc_value(self, key: str, count: int = 1) -> None:
        self.values[key] = self.values.get(key, 0) + count


class FakeScheduler:
    def __init__(self, pending: int) -> None:
        self.pending = pending

    def __len__(self) -> int:
        return self.pending


class Namespace:
    def __init__(self, **kwargs: Any) -> None:
        self.__dict__.update(kwargs)


class FakeCall:
    def __init__(self) -> None:
        self.scheduled = 0

    def schedule(self) -> None:
        self.scheduled += 1


class FakeEngine:
    def __init__(self) -> None:
        self.spider = Namespace(name="example")
        self.running = True
        self.paused = False
        self.start_time: float | None = None
        self.downloader = Namespace(active={"a", "b"})
        self.scheduler: Any = FakeScheduler(3)
        self.scraper = Namespace(slot=Namespace(active={"c"}))
        self.idle: bool | Exception = False
        self._slot = Namespace(nextcall=FakeCall())
        self.close_reasons: list[str] = []
        self.close_result: defer.Deferred[None] = defer.succeed(None)

    def spider_is_idle(self) -> bool:
        if isinstance(self.idle, Exception):
            raise self.idle
        return self.idle

    def pause(self) -> None:
        self.paused = True

    def unpause(self) -> None:
        self.paused = False

    def close_spider_async(self, *, reason: str) -> defer.Deferred[None]:
        self.close_reasons.append(reason)
        return self.close_result


class FakeCrawler:
    def __init__(self) -> None:
        self.engine: FakeEngine | None = FakeEngine()
        self.stats = FakeStats()


@pytest.fixture
def crawler() -> FakeCrawler:
    return FakeCrawler()


@pytest.fixture
def service(crawler: FakeCrawler) -> CrawlerService:
    return CrawlerService(crawler, reactor=InlineReactor())  # type: ignore[arg-type]


def serve(service: CrawlerService) -> tuple[grpc.Server, int]:
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    crawler_pb2_grpc.add_CrawlerServicer_to_server(service, server)
    port = server.add_insecure_port("127.0.0.1:0")
    server.start()
    return server, port


@pytest.fixture
def client(service: CrawlerService) -> Iterator[CrawlerClient]:
    server, port = serve(service)
    with CrawlerClient(f"127.0.0.1:{port}", timeout=5) as client:
        yield client
    service.stop()
    server.stop(None).wait()
