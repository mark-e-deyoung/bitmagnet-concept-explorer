import sys, scrapy
from scrapy.crawler import CrawlerProcess
class Spider(scrapy.Spider):
    name="fixture"
    allowed_domains=["127.0.0.1"]
    start_urls=[sys.argv[1]]
    def parse(self,response):
        for link in response.css("a::attr(href)").getall():
            yield response.follow(link,self.parse)
p=CrawlerProcess(settings={"ROBOTSTXT_OBEY":True,"CONCURRENT_REQUESTS":1,"DOWNLOAD_DELAY":0.05,"RANDOMIZE_DOWNLOAD_DELAY":False,"RETRY_TIMES":1,"CLOSESPIDER_TIMEOUT":15,"LOG_LEVEL":"WARNING","TELNETCONSOLE_ENABLED":False})
p.crawl(Spider);p.start()
