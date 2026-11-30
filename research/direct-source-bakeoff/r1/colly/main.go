package main

import (
	"log"
	"os"
	"strings"
	"time"

	"github.com/gocolly/colly/v2"
)

func main() {
	c := colly.NewCollector(colly.AllowedDomains("127.0.0.1"))
	c.IgnoreRobotsTxt = false
	c.SetRequestTimeout(5 * time.Second)
	if err := c.Limit(&colly.LimitRule{DomainGlob: "*", Parallelism: 1, Delay: 50 * time.Millisecond}); err != nil {
		log.Fatal(err)
	}
	c.OnHTML("a[href]", func(e *colly.HTMLElement) {
		_ = e.Request.Visit(e.Attr("href"))
	})
	c.OnError(func(r *colly.Response, err error) {
		if r != nil && r.StatusCode == 503 && r.Request.Ctx.Get("retry") == "" {
			r.Request.Ctx.Put("retry", "1")
			_ = r.Request.Retry()
		}
	})
	if err := c.Visit(strings.TrimRight(os.Args[1], "/") + "/"); err != nil {
		log.Fatal(err)
	}
	c.Wait()
}
