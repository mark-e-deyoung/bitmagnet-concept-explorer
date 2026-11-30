package main

import (
	"encoding/json"
	"fmt"
	"log"
	"os"
	"path/filepath"
	"time"

	"github.com/blevesearch/bleve/v2"
)

type Document struct {
	ID   string `json:"id"`
	Body string `json:"body"`
}

func main() {
	dir, err := os.MkdirTemp("", "bleve-r4")
	if err != nil {
		log.Fatal(err)
	}
	defer os.RemoveAll(dir)
	path := filepath.Join(dir, "index")
	start := time.Now()
	idx, err := bleve.New(path, bleve.NewIndexMapping())
	if err != nil {
		log.Fatal(err)
	}
	defer func() { _ = idx.Close() }()
	startup := time.Since(start).Milliseconds()
	var docs []Document
	input, err := os.Open(os.Args[1])
	if err != nil {
		log.Fatal(err)
	}
	if err = json.NewDecoder(input).Decode(&docs); err != nil {
		log.Fatal(err)
	}
	_ = input.Close()
	start = time.Now()
	batch := idx.NewBatch()
	for _, d := range docs {
		if err = batch.Index(d.ID, d); err != nil {
			log.Fatal(err)
		}
	}
	if err = idx.Batch(batch); err != nil {
		log.Fatal(err)
	}
	fmt.Printf("startup_ms=%d index_ms=%d documents=%d\n", startup, time.Since(start).Milliseconds(), len(docs))
	search := func(term string) []string {
		q := bleve.NewMatchPhraseQuery(term)
		q.SetField("body")
		req := bleve.NewSearchRequestOptions(q, 1000, 0, false)
		res, err := idx.Search(req)
		if err != nil {
			log.Fatal(err)
		}
		ids := make([]string, 0, len(res.Hits))
		for _, hit := range res.Hits {
			ids = append(ids, hit.ID)
		}
		return ids
	}
	for _, term := range []string{"public domain", "gemeinfrei", "สาธารณสมบัติ", "著作権", "公共领域", "impossible sentinel"} {
		start = time.Now()
		var ids []string
		for i := 0; i < 15; i++ {
			ids = search(term)
		}
		row := map[string]any{"term": term, "ids": ids, "mean_us": time.Since(start).Microseconds() / 15}
		out, _ := json.Marshal(row)
		fmt.Println(string(out))
	}
	if err = idx.Delete("en-000"); err != nil {
		log.Fatal(err)
	}
	if err = idx.Index("en-001", Document{"en-001", "replacement sentinel"}); err != nil {
		log.Fatal(err)
	}
	if err = idx.Close(); err != nil {
		log.Fatal(err)
	}
	idx, err = bleve.Open(path)
	if err != nil {
		log.Fatal(err)
	}
	count, err := idx.DocCount()
	if err != nil || count != uint64(len(docs)-1) || len(search("replacement sentinel")) != 1 {
		log.Fatal("restart/update/delete invariant", count, err)
	}
	var bytes int64
	err = filepath.Walk(path, func(_ string, info os.FileInfo, err error) error {
		if err == nil && !info.IsDir() {
			bytes += info.Size()
		}
		return err
	})
	if err != nil {
		log.Fatal(err)
	}
	fmt.Printf("restart_update_delete=PASS index_bytes=%d\n", bytes)
}
