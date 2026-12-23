"""Module: scrapy_spider. Add implementation here."""

import scrapy


class SEOSpider(scrapy.Spider):

    name = "seo_spider"

    custom_settings = {
        "ROBOTSTXT_OBEY": True,
        "DOWNLOAD_TIMEOUT": 20,
        "LOG_LEVEL": "WARNING"
    }

    def __init__(self, start_url=None, max_pages=10, *args, **kwargs):

        super().__init__(*args, **kwargs)

        self.start_urls = [start_url] if start_url else []
        self.max_pages = int(max_pages)
        self.pages_crawled = 0
        self.allowed_domains = []

        if start_url:
            from urllib.parse import urlparse
            self.allowed_domains = [
                urlparse(start_url).hostname
            ]

    def parse(self, response):

        if self.pages_crawled >= self.max_pages:
            return

        self.pages_crawled += 1

        yield {
            "url": response.url,
            "status_code": response.status,
            "html": response.text
        }

        for link in response.css("a::attr(href)").getall():

            if self.pages_crawled >= self.max_pages:
                break

            yield response.follow(
                link,
                callback=self.parse
            )
