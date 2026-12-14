# API

## Extension

```{eval-rst}
.. autoclass:: scrapy_grpc.webservice.WebService
   :members: from_crawler

.. autofunction:: scrapy_grpc.webservice.get_port_range
```

## Client

```{eval-rst}
.. autoclass:: scrapy_grpc.client.CrawlerClient
   :members:
```

## Service

```{eval-rst}
.. autoclass:: scrapy_grpc.service.CrawlerService
   :members: call, item_scraped, stop

.. autofunction:: scrapy_grpc.service.to_struct
```
