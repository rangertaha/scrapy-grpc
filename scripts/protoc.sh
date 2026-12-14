#!/bin/sh
# Regenerates the Python code for scrapy_grpc/crawler.proto.
# Run from the repo root after `uv sync`.
set -e
uv run python -m grpc_tools.protoc -I . \
    --python_out=. --grpc_python_out=. \
    --mypy_out=. --mypy_grpc_out=. \
    scrapy_grpc/crawler.proto
