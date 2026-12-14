# scrapy-grpc

[![CI](https://github.com/rangertaha/scrapy-grpc/actions/workflows/ci.yml/badge.svg)](https://github.com/rangertaha/scrapy-grpc/actions/workflows/ci.yml)
[![Coverage](https://img.shields.io/endpoint?url=https%3A%2F%2Frangertaha.github.io%2Fscrapy-grpc%2Fcoverage.json)](https://github.com/rangertaha/scrapy-grpc/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/scrapy-grpc.svg)](https://pypi.org/project/scrapy-grpc/)
[![Python](https://img.shields.io/pypi/pyversions/scrapy-grpc.svg)](https://pypi.org/project/scrapy-grpc/)
[![Docs](https://img.shields.io/badge/docs-github.io-blue.svg)](https://rangertaha.github.io/scrapy-grpc/)
[![License](https://img.shields.io/github/license/rangertaha/scrapy-grpc.svg)](https://github.com/rangertaha/scrapy-grpc/blob/master/LICENSE.txt)

scrapy-grpc is a [Scrapy](https://scrapy.org/) extension to control a running
crawler over [gRPC](https://grpc.io/). It starts a gRPC server inside the crawl
process when the engine starts and stops it when the engine stops.

* Read the crawler stats and the engine status
* Pause, unpause and close the spider
* Stream items as they are scraped
* Python client and a `scrapy-grpc` command
* Service defined in [`crawler.proto`](https://github.com/rangertaha/scrapy-grpc/blob/master/scrapy_grpc/crawler.proto), so clients
  can be generated for any language

Docs: https://rangertaha.github.io/scrapy-grpc/

## Requirements

* Python 3.12+
* [Scrapy](https://scrapy.org/) 2.20+

## Installation

```bash
pip install scrapy-grpc
```

## Configuration

Add the extension to the `EXTENSIONS` dict in your project's `settings.py`
and turn it on with `GRPC_ENABLED`:

```python
EXTENSIONS = {
    "scrapy_grpc.webservice.WebService": 500,
}
GRPC_ENABLED = True
```

The server listens on `127.0.0.1:6080` by default and logs the address when
it starts:

```
[scrapy_grpc.webservice] INFO: gRPC server listening on 127.0.0.1:6080
```

## Usage

Use the `scrapy-grpc` command while the crawl runs:

```bash
scrapy-grpc status
scrapy-grpc stats
scrapy-grpc pause
scrapy-grpc unpause
scrapy-grpc items
scrapy-grpc close
```

`status` prints the engine status as JSON:

```json
{
  "spider": "quotes",
  "running": true,
  "paused": false,
  "idle": false,
  "uptime": 11.36,
  "downloading": 1,
  "scheduled": 0,
  "scraping": 0
}
```

Use `-t host:port` to talk to a crawler on another address. The same calls
are available from Python:

```python
from scrapy_grpc.client import CrawlerClient

with CrawlerClient("127.0.0.1:6080") as client:
    print(client.stats()["item_scraped_count"])
    client.pause()
    client.unpause()
    for item in client.items():
        print(item)
```

## Settings

* `GRPC_ENABLED` (default `False`): turns the server on.
* `GRPC_HOST` (default `"127.0.0.1"`): the interface to listen on.
* `GRPC_PORT` (default `6080`): the port, or a `[first, last]` range to try
  in order. `0` lets the OS pick a free port (`None` too, in `settings.py`).
* `GRPC_MAX_WORKERS` (default `10`): threads that serve calls. Each open
  `items` stream holds one.

The server has no TLS or authentication, and anyone who can reach it can stop
the crawl. Keep `GRPC_HOST` on localhost or a private network.

## TODO

* TLS and token authentication
* Scheduling new requests over gRPC
