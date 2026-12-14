from __future__ import annotations

import json
import threading
import time
from collections.abc import Iterator

import pytest

from scrapy_grpc import __version__
from scrapy_grpc.client import main
from scrapy_grpc.service import CrawlerService

from .conftest import FakeCrawler, serve


@pytest.fixture
def target(service: CrawlerService) -> Iterator[str]:
    server, port = serve(service)
    yield f"127.0.0.1:{port}"
    service.stop()
    server.stop(None).wait()


def run(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(args)
    out, err = capsys.readouterr()
    return code, out, err


def test_stats(
    target: str, crawler: FakeCrawler, capsys: pytest.CaptureFixture[str]
) -> None:
    crawler.stats.values["item_scraped_count"] = 2
    code, out, _ = run(capsys, "-t", target, "stats")
    assert code == 0
    assert json.loads(out) == {"item_scraped_count": 2}


def test_status(target: str, capsys: pytest.CaptureFixture[str]) -> None:
    code, out, _ = run(capsys, "--target", target, "status")
    assert code == 0
    status = json.loads(out)
    assert status["spider"] == "example"
    assert status["paused"] is False
    assert status["uptime"] == 0


def test_pause_and_unpause(
    target: str, crawler: FakeCrawler, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = run(capsys, "-t", target, "pause")
    assert code == 0
    assert json.loads(out)["paused"] is True
    code, out, _ = run(capsys, "-t", target, "unpause")
    assert code == 0
    assert json.loads(out)["paused"] is False


def test_close(
    target: str, crawler: FakeCrawler, capsys: pytest.CaptureFixture[str]
) -> None:
    code, out, _ = run(capsys, "-t", target, "close", "finished")
    assert (code, out) == (0, "")
    assert crawler.engine is not None
    assert crawler.engine.close_reasons == ["finished"]


def test_items(
    target: str, service: CrawlerService, capsys: pytest.CaptureFixture[str]
) -> None:
    def feed() -> None:
        deadline = time.monotonic() + 5
        while not service._subscribers and time.monotonic() < deadline:
            time.sleep(0.01)
        service.item_scraped({"n": 1})
        service.item_scraped({"n": 2, "tags": ["a"]})
        service.stop()

    feeder = threading.Thread(target=feed, daemon=True)
    feeder.start()
    code, out, _ = run(capsys, "-t", target, "items")
    feeder.join(5)
    assert code == 0
    assert [json.loads(line) for line in out.splitlines()] == [
        {"n": 1},
        {"n": 2, "tags": ["a"]},
    ]


def test_error(
    target: str, crawler: FakeCrawler, capsys: pytest.CaptureFixture[str]
) -> None:
    crawler.engine = None
    code, out, err = run(capsys, "-t", target, "status")
    assert code == 1
    assert out == ""
    assert err == "error: no spider is open\n"


def test_version(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as info:
        main(["--version"])
    assert info.value.code == 0
    assert capsys.readouterr().out.strip() == __version__
