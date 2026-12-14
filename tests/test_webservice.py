from __future__ import annotations

import logging
import queue
import socket
from collections.abc import Iterator
from typing import Any

import pytest
from scrapy import signals
from scrapy.exceptions import NotConfigured
from scrapy.settings import Settings
from scrapy.utils.test import get_crawler

from scrapy_grpc.client import CrawlerClient
from scrapy_grpc.webservice import WebService, format_address, get_port_range

from .conftest import InlineReactor


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def make_extension(**settings: Any) -> WebService:
    crawler = get_crawler(settings_dict={"GRPC_ENABLED": True, **settings})
    ext = WebService.from_crawler(crawler)
    ext.service.reactor = InlineReactor()
    return ext


@pytest.fixture
def extensions() -> Iterator[list[WebService]]:
    started: list[WebService] = []
    yield started
    for ext in started:
        ext.stop_listening()


def test_disabled_by_default() -> None:
    with pytest.raises(NotConfigured):
        WebService(get_crawler())


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (6080, (6080, 6080)),
        ("6080", (6080, 6080)),
        ([6080, 6090], (6080, 6090)),
        ((6080, 6090), (6080, 6090)),
        ("6080,6090", (6080, 6090)),
        (None, (0, 0)),
        (0, (0, 0)),
        ("0", (0, 0)),
    ],
)
def test_port_range(value: Any, expected: tuple[int, int]) -> None:
    assert get_port_range(Settings({"GRPC_PORT": value})) == expected


def test_port_range_default() -> None:
    assert get_port_range(Settings()) == (6080, 6080)


@pytest.mark.parametrize(
    "value", ["abc", [1, 2, 3], [6090, 6080], 70000, -1, [0, 10], 1.5, [], {}]
)
def test_invalid_port_range(value: Any) -> None:
    with pytest.raises(ValueError, match="Invalid GRPC_PORT"):
        get_port_range(Settings({"GRPC_PORT": value}))


@pytest.mark.parametrize(
    ("host", "expected"),
    [
        ("127.0.0.1", "127.0.0.1:6080"),
        ("localhost", "localhost:6080"),
        ("::1", "[::1]:6080"),
        ("[::1]", "[::1]:6080"),
    ],
)
def test_format_address(host: str, expected: str) -> None:
    assert format_address(host, 6080) == expected


def test_serves_crawler_between_engine_signals(extensions: list[WebService]) -> None:
    ext = make_extension(GRPC_PORT=0)
    extensions.append(ext)
    ext.crawler.signals.send_catch_log(signals.engine_started)
    assert ext.server is not None
    assert ext.port
    ext.crawler.stats.set_value("item_scraped_count", 7)

    with CrawlerClient(f"127.0.0.1:{ext.port}", timeout=5) as client:
        assert client.stats()["item_scraped_count"] == 7

    ext.crawler.signals.send_catch_log(signals.engine_stopped)
    assert ext.server is None


def test_second_crawler_takes_next_port(extensions: list[WebService]) -> None:
    # gRPC sets SO_REUSEPORT by default, which would let both bind one port.
    first = free_port()
    for _ in range(2):
        ext = make_extension(GRPC_PORT=[first, first + 10])
        extensions.append(ext)
        ext.start_listening()
    assert extensions[0].port == first
    assert extensions[1].port is not None
    assert extensions[1].port > first


def test_no_free_port(
    extensions: list[WebService], caplog: pytest.LogCaptureFixture
) -> None:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        ext = make_extension(GRPC_PORT=port)
        extensions.append(ext)
        with caplog.at_level(logging.ERROR):
            ext.start_listening()
    assert ext.server is None
    assert ext.port is None
    assert f"ports {port}-{port}" in caplog.text


def test_item_scraped_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    ext = make_extension()
    items: queue.Queue[Any] = queue.Queue()
    ext.service._subscribers.add(items)
    with caplog.at_level(logging.DEBUG, logger="scrapy_grpc"):
        ext.crawler.signals.send_catch_log(
            signals.item_scraped, item={"n": 1}, spider=None
        )
    assert caplog.records == []
    assert dict(items.get_nowait().fields) == {"n": 1}


def test_stop_without_start() -> None:
    make_extension().stop_listening()
