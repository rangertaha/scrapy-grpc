# gRPC service

The service is defined in `scrapy_grpc/crawler.proto`, which is installed
with the package. Use it to generate a client for another language with
that language's gRPC tools.

Every call is run in the reactor thread (or the asyncio event loop), since
Scrapy's engine and stats aren't thread-safe. If it doesn't answer within 5
seconds the call fails with `UNAVAILABLE`. Calls that need an open spider
fail with `FAILED_PRECONDITION` before the spider opens and after it closes.

```{literalinclude} ../scrapy_grpc/crawler.proto
:language: protobuf
```
