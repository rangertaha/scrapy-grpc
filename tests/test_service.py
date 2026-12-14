from __future__ import annotations

import asyncio
import dataclasses
import datetime
import logging
import queue
import threading
import time
from typing import Any

import grpc
import pytest
from google.protobuf import json_format
from twisted.internet import defer

from scrapy_grpc import crawler_pb2
from scrapy_grpc.client import CrawlerClient
from scrapy_grpc.service import _CLOSED, CrawlerService, LoopReactor, to_struct

from .conftest import FakeCrawler, Namespace, StalledReactor, serve


@dataclasses.dataclass
class Product:
    name: str
    price: float


class Opaque:
    def __str__(self) -> str:
        return "opaque"


def test_to_struct_converts_items_and_unknown_types() -> None:
    struct = to_struct(
        {
            "when": datetime.datetime(2026, 1, 2, 3, 4, 5),
            "product": Product("pen", 1.5),
            "obj": Opaque(),
        }
    )
    assert struct["when"] == "2026-01-02T03:04:05"
    assert json_format.MessageToDict(struct)["product"] == {
        "name": "pen",
        "price": 1.5,
    }
    assert struct["obj"] == "opaque"


def test_stats(client: CrawlerClient, crawler: FakeCrawler) -> None:
    crawler.stats.values.update(
        {
            "item_scraped_count": 3,
            "elapsed_time_seconds": 1.25,
            "start_time": datetime.datetime(2026, 1, 1, tzinfo=datetime.UTC),
        }
    )
    assert client.stats() == {
        "item_scraped_count": 3,
        "elapsed_time_seconds": 1.25,
        "start_time": "2026-01-01T00:00:00+00:00",
    }


def test_engine_status(client: CrawlerClient, crawler: FakeCrawler) -> None:
    assert crawler.engine is not None
    crawler.engine.start_time = time.time() - 60
    status = client.engine_status()
    assert status.spider == "example"
    assert status.running
    assert not status.paused
    assert not status.idle
    assert 59 < status.uptime < 120
    assert status.downloading == 2
    assert status.scheduled == 3
    assert status.scraping == 1


def test_engine_status_while_opening(
    client: CrawlerClient, crawler: FakeCrawler
) -> None:
    engine = crawler.engine
    assert engine is not None
    engine.idle = RuntimeError("Engine slot not assigned")
    engine.scheduler = None
    engine.scraper = Namespace(slot=None)
    status = client.engine_status()
    assert not status.idle
    assert status.uptime == 0
    assert status.scheduled == 0
    assert status.scraping == 0


def test_pause_and_unpause(client: CrawlerClient, crawler: FakeCrawler) -> None:
    assert client.pause().paused
    assert crawler.engine is not None and crawler.engine.paused
    assert not client.unpause().paused
    assert not crawler.engine.paused
    # Requests resume right away instead of on the next engine heartbeat.
    assert crawler.engine._slot.nextcall.scheduled == 1


def test_unpause_without_engine_slot(
    client: CrawlerClient, crawler: FakeCrawler
) -> None:
    assert crawler.engine is not None
    del crawler.engine._slot
    assert not client.unpause().paused


@pytest.mark.parametrize(("reason", "expected"), [("", "cancelled"), ("x", "x")])
def test_close_spider(
    client: CrawlerClient, crawler: FakeCrawler, reason: str, expected: str
) -> None:
    client.close_spider(reason)
    assert crawler.engine is not None
    assert crawler.engine.close_reasons == [expected]


def test_close_spider_error_is_logged(
    client: CrawlerClient, crawler: FakeCrawler, caplog: pytest.LogCaptureFixture
) -> None:
    assert crawler.engine is not None
    crawler.engine.close_result = defer.fail(RuntimeError("boom"))
    with caplog.at_level(logging.ERROR, logger="scrapy_grpc"):
        client.close_spider()
    assert "Error closing spider" in caplog.text


@pytest.mark.parametrize(
    "call",
    [
        CrawlerClient.engine_status,
        CrawlerClient.pause,
        CrawlerClient.unpause,
        CrawlerClient.close_spider,
    ],
)
def test_no_open_spider(client: CrawlerClient, crawler: FakeCrawler, call: Any) -> None:
    crawler.engine = None
    with pytest.raises(grpc.RpcError) as info:
        call(client)
    assert info.value.code() == grpc.StatusCode.FAILED_PRECONDITION
    assert info.value.details() == "no spider is open"


def test_stalled_reactor(crawler: FakeCrawler) -> None:
    service = CrawlerService(
        crawler,  # type: ignore[arg-type]
        reactor=StalledReactor(),
        timeout=0.1,
    )
    server, port = serve(service)
    try:
        with (
            CrawlerClient(f"127.0.0.1:{port}") as client,
            pytest.raises(grpc.RpcError) as info,
        ):
            client.stats()
        assert info.value.code() == grpc.StatusCode.UNAVAILABLE
    finally:
        server.stop(None).wait()


def test_loop_reactor() -> None:
    async def run() -> str:
        loop = asyncio.get_running_loop()
        done: asyncio.Future[str] = loop.create_future()
        thread = threading.Thread(
            target=LoopReactor(loop).callFromThread, args=(done.set_result, "ok")
        )
        thread.start()
        result = await asyncio.wait_for(done, 5)
        thread.join()
        return result

    # Not asyncio.run(), which would replace the loop of the installed reactor.
    loop = asyncio.new_event_loop()
    try:
        assert loop.run_until_complete(run()) == "ok"
    finally:
        loop.close()


def wait_for_subscribers(service: CrawlerService, count: int) -> None:
    deadline = time.monotonic() + 5
    while len(service._subscribers) != count:
        assert time.monotonic() < deadline, "subscribers did not change"
        time.sleep(0.01)


def test_stream_items(client: CrawlerClient, service: CrawlerService) -> None:
    received: list[dict[str, Any]] = []
    stream = client.items()

    def consume() -> None:
        received.extend(stream)

    thread = threading.Thread(target=consume)
    thread.start()
    wait_for_subscribers(service, 1)
    service.item_scraped({"n": 1})
    service.item_scraped(Product("pen", 2.5))
    service.stop()
    thread.join(5)
    assert not thread.is_alive()
    assert received == [{"n": 1}, {"name": "pen", "price": 2.5}]
    wait_for_subscribers(service, 0)


def test_stream_ends_when_client_cancels(
    client: CrawlerClient, service: CrawlerService
) -> None:
    call = client.stub.StreamItems(crawler_pb2.StreamItemsRequest())
    wait_for_subscribers(service, 1)
    call.cancel()
    wait_for_subscribers(service, 0)


def test_stream_after_stop_returns_nothing(
    client: CrawlerClient, service: CrawlerService
) -> None:
    service.stop()
    assert list(client.items()) == []


def test_item_scraped_without_subscribers(service: CrawlerService) -> None:
    service.item_scraped({"n": 1})


def test_slow_subscriber_drops_items(crawler: FakeCrawler) -> None:
    service = CrawlerService(
        crawler,  # type: ignore[arg-type]
        reactor=StalledReactor(),
        item_buffer=2,
    )
    items: queue.Queue[Any] = queue.Queue(maxsize=2)
    service._subscribers.add(items)
    for n in range(3):
        service.item_scraped({"n": n})
    assert crawler.stats.values["grpc/items_dropped"] == 1

    # stop() makes room for the end marker in a full queue.
    service.stop()
    assert dict(items.get_nowait().fields) == {"n": 1}
    assert items.get_nowait() is _CLOSED
