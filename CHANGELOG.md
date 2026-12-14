# Changelog

## [Unreleased]

## [1.1.0] - 2026-12-13

Python 3.10 and 3.11 are no longer supported. The package needs Python 3.12+,
Scrapy 2.20+, grpcio 1.86+ and protobuf 7.37+.

### Added

- gRPC server, started when the engine starts and stopped when it stops.
  Earlier releases only logged a message and never listened on a port.
- `scrapy_grpc.Crawler` service in `scrapy_grpc/crawler.proto` with
  `GetStats`, `GetEngineStatus`, `Pause`, `Unpause`, `CloseSpider` and
  `StreamItems`. Calls run in the reactor thread.
- `CrawlerClient` in `scrapy_grpc.client` and a `scrapy-grpc` command.
- `GRPC_PORT` accepts a `[first, last]` range of ports to try, and `0` or
  `None` for a port picked by the OS, as the docs already said.
- `GRPC_MAX_WORKERS` setting.
- Works with Scrapy's asyncio-only mode (`TWISTED_REACTOR_ENABLED = False`).
- Type hints (`py.typed`).
- Docs site, CI, and Dependabot and CodeQL config.

### Fixed

- Every scraped item was logged at INFO as "scraped <item> items".
- A second crawler on the same host could bind the same port, because gRPC
  turns on `SO_REUSEPORT` by default. It now moves on to the next port in the
  range.
- The README showed an HTTP endpoint that never existed.

## [1.0.1] - 2026-12-13

### Changed

- Packaging moved to `pyproject.toml`.
- Releases are published to PyPI from GitHub Actions on a version tag.
