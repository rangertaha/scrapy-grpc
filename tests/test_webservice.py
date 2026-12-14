from __future__ import annotations

import logging
from typing import Any

import pytest
from scrapy import signals
from scrapy.exceptions import NotConfigured
from scrapy.settings import Settings
from scrapy.utils.test import get_crawler

from scrapy_grpc.webservice import WebService, get_port_range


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


def test_item_scraped_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    # Every item used to be logged at INFO as "scraped <item> items".
    crawler = get_crawler(settings_dict={"GRPC_ENABLED": True})
    # Kept in a variable because signal receivers are weak references.
    _ext = WebService.from_crawler(crawler)
    with caplog.at_level(logging.DEBUG, logger="scrapy_grpc"):
        crawler.signals.send_catch_log(signals.item_scraped, item={"n": 1}, spider=None)
    assert caplog.records == []
