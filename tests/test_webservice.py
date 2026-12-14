from __future__ import annotations

import logging

import pytest
from scrapy import signals
from scrapy.exceptions import NotConfigured
from scrapy.utils.test import get_crawler

from scrapy_grpc.webservice import WebService


def test_disabled_by_default() -> None:
    with pytest.raises(NotConfigured):
        WebService(get_crawler())


def test_item_scraped_is_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    # Every item used to be logged at INFO as "scraped <item> items".
    crawler = get_crawler(settings_dict={"GRPC_ENABLED": True})
    # Kept in a variable because signal receivers are weak references.
    _ext = WebService.from_crawler(crawler)
    with caplog.at_level(logging.DEBUG, logger="scrapy_grpc"):
        crawler.signals.send_catch_log(signals.item_scraped, item={"n": 1}, spider=None)
    assert caplog.records == []
