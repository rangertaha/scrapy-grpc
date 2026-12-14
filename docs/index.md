# scrapy-grpc

scrapy-grpc is a [Scrapy](https://scrapy.org/) extension to control a running
crawler over [gRPC](https://grpc.io/). It starts a gRPC server inside the crawl
process when the engine starts and stops it when the engine stops. Through it
you can read the stats and the engine status, pause, unpause and close the
spider, and stream items as they are scraped.

## Installation

```bash
pip install scrapy-grpc
```

It needs Python 3.12 or newer and Scrapy 2.20 or newer.

## Quick start

Add the extension to `EXTENSIONS` in your project's `settings.py` and turn it
on:

```python
EXTENSIONS = {
    "scrapy_grpc.webservice.WebService": 500,
}
GRPC_ENABLED = True
```

Run the crawl, then check on it from another terminal:

```bash
scrapy-grpc status
```

```{toctree}
:maxdepth: 2
:hidden:

usage
service
api
changelog
```
