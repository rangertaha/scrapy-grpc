"""Spider used by the end-to-end tests: scrapes an item every 0.1s until closed."""

from collections.abc import Iterator
from typing import Any

import scrapy


class LoopSpider(scrapy.Spider):
    name = "loop"
    custom_settings = {
        "EXTENSIONS": {"scrapy_grpc.webservice.WebService": 500},
        "GRPC_ENABLED": True,
        "GRPC_PORT": 0,
        "DOWNLOAD_DELAY": 0.1,
        "LOG_LEVEL": "INFO",
        "TELNETCONSOLE_ENABLED": False,
    }

    async def start(self) -> Any:
        yield scrapy.Request("data:,0", dont_filter=True)

    def parse(self, response: Any) -> Iterator[Any]:
        n = int(response.text)
        yield {"n": n, "url": response.url}
        yield scrapy.Request(f"data:,{n + 1}", dont_filter=True)
