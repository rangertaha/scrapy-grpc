"""gRPC servicer for the Scrapy crawler."""

from __future__ import annotations

import asyncio
import contextlib
import functools
import json
import logging
import queue
import threading
import time
from collections.abc import Callable, Iterator
from concurrent import futures
from typing import TYPE_CHECKING, Any, Protocol, TypeVar

import grpc
from google.protobuf import struct_pb2
from scrapy.utils.defer import deferred_from_coro
from scrapy.utils.serialize import ScrapyJSONEncoder

from scrapy_grpc import crawler_pb2, crawler_pb2_grpc

if TYPE_CHECKING:
    from scrapy.crawler import Crawler

logger = logging.getLogger(__name__)

T = TypeVar("T")

DEFAULT_CLOSE_REASON = "cancelled"

_CLOSED = object()


class Reactor(Protocol):
    def callFromThread(
        self, callable: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> None: ...


class LoopReactor:
    """Hands calls to an asyncio event loop, for Scrapy running without
    Twisted (``TWISTED_REACTOR_ENABLED = False``)."""

    def __init__(self, loop: asyncio.AbstractEventLoop) -> None:
        self.loop = loop

    def callFromThread(
        self, callable: Callable[..., Any], *args: Any, **kwargs: Any
    ) -> None:
        self.loop.call_soon_threadsafe(functools.partial(callable, *args, **kwargs))


class NotRunningError(Exception):
    """The crawler has no open spider."""


class _Encoder(ScrapyJSONEncoder):
    # Stats and items can hold anything; fall back to str() rather than fail.
    def default(self, o: Any) -> Any:
        try:
            return super().default(o)
        except TypeError:
            return str(o)


def to_struct(value: Any) -> struct_pb2.Struct:
    """Convert a dict or a Scrapy item to a protobuf ``Struct``."""
    data = json.loads(json.dumps(value, cls=_Encoder))
    struct = struct_pb2.Struct()
    struct.update(data)
    return struct


class CrawlerService(crawler_pb2_grpc.CrawlerServicer):
    """Implements the ``scrapy_grpc.Crawler`` service for one crawler.

    gRPC calls run in worker threads, but the crawler, engine and stats are
    only safe to touch from the reactor thread, so every call is handed to
    the reactor and waited for up to *timeout* seconds.
    """

    def __init__(
        self,
        crawler: Crawler,
        reactor: Reactor | None = None,
        timeout: float = 5.0,
        item_buffer: int = 1000,
    ) -> None:
        self.crawler = crawler
        self.reactor = reactor
        self.timeout = timeout
        self.item_buffer = item_buffer
        self._subscribers: set[queue.Queue[Any]] = set()
        self._lock = threading.Lock()
        self._stopped = False

    def call(self, context: grpc.ServicerContext, func: Callable[[], T]) -> T:
        """Run *func* in the reactor thread and return its result."""
        future: futures.Future[T] = futures.Future()

        def run() -> None:
            if not future.set_running_or_notify_cancel():
                return
            try:
                future.set_result(func())
            except BaseException as exc:
                future.set_exception(exc)

        reactor = self.reactor
        if reactor is None:
            # Imported late so that creating the extension doesn't install a
            # reactor before Scrapy installs the one it is configured with.
            from twisted.internet import reactor as default_reactor

            reactor = default_reactor
        reactor.callFromThread(run)
        try:
            return future.result(timeout=self.timeout)
        except futures.TimeoutError:
            future.cancel()
            context.abort(grpc.StatusCode.UNAVAILABLE, "crawler is not responding")
        except NotRunningError as exc:
            context.abort(grpc.StatusCode.FAILED_PRECONDITION, str(exc))

    def _engine(self) -> Any:
        engine = self.crawler.engine
        if engine is None or engine.spider is None:
            raise NotRunningError("no spider is open")
        return engine

    def _engine_status(self) -> crawler_pb2.EngineStatus:
        engine = self._engine()
        try:
            idle = bool(engine.spider_is_idle())
        except RuntimeError:
            # Raised while the spider is opening or closing.
            idle = False
        scheduler = engine.scheduler
        scheduled = len(scheduler) if hasattr(scheduler, "__len__") else 0
        slot = engine.scraper.slot
        return crawler_pb2.EngineStatus(
            spider=engine.spider.name,
            running=engine.running,
            paused=engine.paused,
            idle=idle,
            uptime=time.time() - engine.start_time if engine.start_time else 0.0,
            downloading=len(engine.downloader.active),
            scheduled=scheduled,
            scraping=len(slot.active) if slot is not None else 0,
        )

    def GetStats(
        self, request: crawler_pb2.GetStatsRequest, context: grpc.ServicerContext
    ) -> crawler_pb2.Stats:
        values = self.call(context, lambda: to_struct(self.crawler.stats.get_stats()))
        return crawler_pb2.Stats(values=values)

    def GetEngineStatus(
        self,
        request: crawler_pb2.GetEngineStatusRequest,
        context: grpc.ServicerContext,
    ) -> crawler_pb2.EngineStatus:
        return self.call(context, self._engine_status)

    def Pause(
        self, request: crawler_pb2.PauseRequest, context: grpc.ServicerContext
    ) -> crawler_pb2.EngineStatus:
        def pause() -> crawler_pb2.EngineStatus:
            self._engine().pause()
            logger.info("Engine paused over gRPC")
            return self._engine_status()

        return self.call(context, pause)

    def Unpause(
        self, request: crawler_pb2.UnpauseRequest, context: grpc.ServicerContext
    ) -> crawler_pb2.EngineStatus:
        def unpause() -> crawler_pb2.EngineStatus:
            engine = self._engine()
            engine.unpause()
            # unpause() only clears the flag, so the crawl would sit idle until
            # the engine's next heartbeat (5s). Schedule the next pass now.
            slot = getattr(engine, "_slot", None)
            if slot is not None:
                slot.nextcall.schedule()
            logger.info("Engine unpaused over gRPC")
            return self._engine_status()

        return self.call(context, unpause)

    def CloseSpider(
        self, request: crawler_pb2.CloseSpiderRequest, context: grpc.ServicerContext
    ) -> crawler_pb2.CloseSpiderResponse:
        reason = request.reason or DEFAULT_CLOSE_REASON

        def close() -> None:
            engine = self._engine()
            logger.info("Closing spider over gRPC (reason: %s)", reason)
            # Not waited for: closing stops the engine, which stops this server.
            d = deferred_from_coro(engine.close_spider_async(reason=reason))
            d.addErrback(
                lambda f: logger.error(
                    "Error closing spider",
                    exc_info=f.value,
                )
            )

        self.call(context, close)
        return crawler_pb2.CloseSpiderResponse()

    def StreamItems(
        self, request: crawler_pb2.StreamItemsRequest, context: grpc.ServicerContext
    ) -> Iterator[crawler_pb2.Item]:
        items: queue.Queue[Any] = queue.Queue(maxsize=self.item_buffer)
        with self._lock:
            if self._stopped:
                return
            self._subscribers.add(items)
        try:
            while True:
                try:
                    item = items.get(timeout=0.5)
                except queue.Empty:
                    if not context.is_active():
                        return
                    continue
                if item is _CLOSED:
                    return
                yield item
        finally:
            with self._lock:
                self._subscribers.discard(items)

    def item_scraped(self, item: Any) -> None:
        """Send *item* to every open ``StreamItems`` call.

        Called from the reactor thread, so it never blocks: a client that
        falls more than ``item_buffer`` items behind misses items, counted in
        the ``grpc/items_dropped`` stat.
        """
        with self._lock:
            subscribers = list(self._subscribers)
        if not subscribers:
            return
        message = crawler_pb2.Item(fields=to_struct(item))
        for items in subscribers:
            try:
                items.put_nowait(message)
            except queue.Full:
                self.crawler.stats.inc_value("grpc/items_dropped")

    def stop(self) -> None:
        """End every open ``StreamItems`` call once its queued items are sent."""
        with self._lock:
            self._stopped = True
            subscribers = list(self._subscribers)
        for items in subscribers:
            try:
                items.put_nowait(_CLOSED)
            except queue.Full:
                with contextlib.suppress(queue.Empty):
                    items.get_nowait()
                items.put_nowait(_CLOSED)
