"""Client for the gRPC service, usable as a library or from the command line."""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Iterator, Sequence
from types import TracebackType
from typing import Any, Self

import grpc
from google.protobuf import json_format, struct_pb2

from scrapy_grpc import __version__, crawler_pb2, crawler_pb2_grpc

DEFAULT_TARGET = "127.0.0.1:6080"


def _from_struct(struct: struct_pb2.Struct) -> dict[str, Any]:
    # Struct stores every number as a double; give whole numbers back as int.
    def convert(value: Any) -> Any:
        if isinstance(value, float) and value.is_integer():
            return int(value)
        if isinstance(value, dict):
            return {k: convert(v) for k, v in value.items()}
        if isinstance(value, list):
            return [convert(v) for v in value]
        return value

    result: dict[str, Any] = convert(json_format.MessageToDict(struct))
    return result


def status_to_dict(status: crawler_pb2.EngineStatus) -> dict[str, Any]:
    """Return the fields of *status* as a dict, in the order of the proto."""
    return {
        field.name: getattr(status, field.name) for field in status.DESCRIPTOR.fields
    }


class CrawlerClient:
    """Talks to the ``scrapy_grpc.Crawler`` service of a running crawler.

    *timeout* is the deadline in seconds for each call, except
    :meth:`items`, which runs until the stream ends.
    """

    def __init__(
        self,
        target: str = DEFAULT_TARGET,
        timeout: float = 10.0,
        channel: grpc.Channel | None = None,
    ) -> None:
        self.channel = channel or grpc.insecure_channel(target)
        self.timeout = timeout
        self.stub = crawler_pb2_grpc.CrawlerStub(self.channel)

    def close(self) -> None:
        self.channel.close()

    def __enter__(self) -> Self:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()

    def stats(self) -> dict[str, Any]:
        """Return the crawler stats."""
        response = self.stub.GetStats(
            crawler_pb2.GetStatsRequest(), timeout=self.timeout
        )
        return _from_struct(response.values)

    def engine_status(self) -> crawler_pb2.EngineStatus:
        """Return the state of the execution engine."""
        return self.stub.GetEngineStatus(
            crawler_pb2.GetEngineStatusRequest(), timeout=self.timeout
        )

    def pause(self) -> crawler_pb2.EngineStatus:
        """Pause the engine and return its new state."""
        return self.stub.Pause(crawler_pb2.PauseRequest(), timeout=self.timeout)

    def unpause(self) -> crawler_pb2.EngineStatus:
        """Unpause the engine and return its new state."""
        return self.stub.Unpause(crawler_pb2.UnpauseRequest(), timeout=self.timeout)

    def close_spider(self, reason: str = "") -> None:
        """Start closing the spider. An empty *reason* means ``"cancelled"``."""
        self.stub.CloseSpider(
            crawler_pb2.CloseSpiderRequest(reason=reason), timeout=self.timeout
        )

    def items(self) -> Iterator[dict[str, Any]]:
        """Yield items as the crawler scrapes them."""
        for item in self.stub.StreamItems(crawler_pb2.StreamItemsRequest()):
            yield _from_struct(item.fields)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="scrapy-grpc", description="Control a running Scrapy crawler."
    )
    parser.add_argument(
        "-t",
        "--target",
        default=DEFAULT_TARGET,
        help=f"address of the crawler's gRPC server (default: {DEFAULT_TARGET})",
    )
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("stats", help="print the crawler stats")
    commands.add_parser("status", help="print the engine status")
    commands.add_parser("pause", help="pause the engine")
    commands.add_parser("unpause", help="unpause the engine")
    close = commands.add_parser("close", help="close the spider")
    close.add_argument("reason", nargs="?", default="", help="close reason")
    commands.add_parser("items", help="print items as they are scraped")
    args = parser.parse_args(argv)

    with CrawlerClient(args.target) as client:
        try:
            if args.command == "stats":
                print(json.dumps(client.stats(), indent=2, sort_keys=True))
            elif args.command == "status":
                print(json.dumps(status_to_dict(client.engine_status()), indent=2))
            elif args.command == "pause":
                print(json.dumps(status_to_dict(client.pause()), indent=2))
            elif args.command == "unpause":
                print(json.dumps(status_to_dict(client.unpause()), indent=2))
            elif args.command == "close":
                client.close_spider(args.reason)
            elif args.command == "items":
                for item in client.items():
                    print(json.dumps(item), flush=True)
        except grpc.RpcError as exc:
            print(f"error: {exc.details()}", file=sys.stderr)
            return 1
        except BrokenPipeError:
            # Stdout was closed early, as in `scrapy-grpc items | head`.
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
            return 1
        except KeyboardInterrupt:
            return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
