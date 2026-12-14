# Usage

## Settings

`GRPC_ENABLED`
: Default `False`. Turns the server on. The extension also has to be in
  `EXTENSIONS`.

`GRPC_HOST`
: Default `"127.0.0.1"`. The interface to listen on. IPv6 addresses such as
  `"::1"` work too.

`GRPC_PORT`
: Default `6080`. The port to listen on, or a `[first, last]` range (a list,
  or a `"first,last"` string with `-s`) tried in order. `0` lets the OS pick
  a free port, and so does `None` in `settings.py`. If no port in the range is free, the error is
  logged and the crawl runs without the server.

`GRPC_MAX_WORKERS`
: Default `10`. Threads that serve calls. Each open item stream holds one
  until it ends.

The server logs its address when it starts, which is handy with `GRPC_PORT =
0`:

```
[scrapy_grpc.webservice] INFO: gRPC server listening on 127.0.0.1:41733
```

```{warning}
The server has no TLS or authentication, and anyone who can reach it can
stop the crawl. Keep `GRPC_HOST` on localhost or a private network.
```

Settings can also be passed on the command line:

```bash
scrapy crawl quotes -s GRPC_ENABLED=1 -s GRPC_PORT=6080,6090
```

Scrapy's asyncio-only mode (`TWISTED_REACTOR_ENABLED = False`) is supported
too: calls are then run in the asyncio event loop instead of the reactor.

## Command line

Installing the package adds a `scrapy-grpc` command. It talks to
`127.0.0.1:6080` unless you pass `-t host:port`.

`scrapy-grpc status`
: Prints the engine status as JSON.

`scrapy-grpc stats`
: Prints the crawler stats as JSON.

`scrapy-grpc pause`, `scrapy-grpc unpause`
: Pauses or unpauses the engine and prints the new status.

`scrapy-grpc items`
: Prints each scraped item as one line of JSON until the crawl ends or you
  press Ctrl-C.

`scrapy-grpc close [reason]`
: Starts closing the spider. The reason ends up in the `finish_reason` stat
  and defaults to `cancelled`.

For example, to save the next items to a file while the crawl runs:

```bash
scrapy-grpc -t 127.0.0.1:6081 items > items.jsonl
```

## Python client

{class}`~scrapy_grpc.client.CrawlerClient` wraps the generated stub:

```python
from scrapy_grpc.client import CrawlerClient

with CrawlerClient("127.0.0.1:6080", timeout=10) as client:
    status = client.engine_status()
    print(status.spider, status.paused)

    stats = client.stats()
    print(stats["item_scraped_count"])

    for item in client.items():
        if item["price"] > 100:
            client.close_spider("found_it")
            break
```

Stats and items travel as `google.protobuf.Struct`, which stores every number
as a double. The client turns whole numbers back into `int`. Dates and other
values that aren't JSON types are sent as strings, using Scrapy's JSON
encoder.

## Item streams

Each call to `StreamItems` gets the items scraped after it starts. Items are
queued for each client, up to 1000. A client that falls further behind
misses items, and the `grpc/items_dropped` stat counts them. The stream ends
when the engine stops.
