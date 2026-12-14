"""Runs a real crawl in a subprocess and controls it with the client."""

from __future__ import annotations

import re
import subprocess
import sys
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from scrapy_grpc.client import CrawlerClient

SPIDER = Path(__file__).with_name("spider.py")


@pytest.fixture(params=["twisted", "asyncio"])
def crawl(
    request: pytest.FixtureRequest,
) -> Iterator[tuple[subprocess.Popen[str], int, list[str]]]:
    args = [sys.executable, "-m", "scrapy", "runspider", str(SPIDER)]
    if request.param == "asyncio":
        args += ["-s", "TWISTED_REACTOR_ENABLED=False"]
    process = subprocess.Popen(
        args,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stderr is not None
    port = None
    for line in process.stderr:
        if match := re.search(r"gRPC server listening on 127\.0\.0\.1:(\d+)", line):
            port = int(match.group(1))
            break
    if port is None:
        process.kill()
        pytest.fail("crawl exited before the gRPC server started")
    # Keep reading so the crawl never blocks on a full pipe.
    log: list[str] = []
    reader = threading.Thread(target=lambda: log.extend(process.stderr or []))
    reader.start()
    try:
        yield process, port, log
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(30)
        reader.join(5)


def test_control_crawl(crawl: tuple[subprocess.Popen[str], int, list[str]]) -> None:
    process, port, log = crawl
    with CrawlerClient(f"127.0.0.1:{port}", timeout=10) as client:
        status = client.engine_status()
        assert status.spider == "loop"
        assert status.running

        assert client.pause().paused
        assert not client.unpause().paused

        items: Iterator[dict[str, Any]] = client.items()
        first = next(items)
        second = next(items)
        assert second["n"] == first["n"] + 1
        assert second["url"] == f"data:,{second['n']}"

        assert client.stats()["item_scraped_count"] >= 2

        client.close_spider("closed_by_test")
        # The stream ends when the engine stops.
        for _ in items:
            pass

    assert process.wait(30) == 0
    assert any("Spider closed (closed_by_test)" in line for line in log)
