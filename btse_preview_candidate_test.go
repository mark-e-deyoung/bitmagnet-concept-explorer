package main

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func TestR20BTSEPreviewConsumer(t *testing.T) {
	ctx := context.Background()
	target := strings.Repeat("a", 40)
	manifest := BTSEPreviewManifest{Target: target, ManifestSHA256: strings.Repeat("b", 64), Source: "btse",
		Verification: "INFOHASH_VERIFIED", FilesComplete: true, Files: []BTSEPreviewFile{
			{Index: 0, Path: "generated/prefix.bin", Size: 12288},
			{Index: 1, Path: "generated/target.csv", Size: 40960},
			{Index: 2, Path: "generated/suffix.bin", Size: 81920},
		}}
	sample := []byte("day,value\n1,10\n2,20\n3,15\n")
	digest := sha256.Sum256(sample)
	sid := strings.Repeat("c", 64)
	no := false
	var posts, reads, redirects, cachedCalls atomic.Int32
	var mode atomic.Value
	mode.Store("normal")
	write := func(w http.ResponseWriter, v any) {
		w.Header().Set("Content-Type", "application/json")
		if err := json.NewEncoder(w).Encode(v); err != nil {
			t.Error(err)
		}
	}
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path == "/graphql" {
			cachedCalls.Add(1)
			var q struct {
				Query     string `json:"query"`
				Variables struct {
					Input struct {
						InfoHashes    []string `json:"infoHashes"`
						Limit, Offset int
					} `json:"input"`
				} `json:"variables"`
			}
			if err := json.NewDecoder(r.Body).Decode(&q); err != nil || q.Query != fileListQuery ||
				len(q.Variables.Input.InfoHashes) != 1 || q.Variables.Input.InfoHashes[0] != target || q.Variables.Input.Limit != 20 || q.Variables.Input.Offset != 0 {
				t.Error("unexpected native file-page request")
				http.Error(w, "bad fixture request", 400)
				return
			}
			items := []map[string]any{
				{"infoHash": target, "index": 0, "path": "generated/prefix.bin", "size": 12288, "extension": "bin", "fileType": "unknown"},
				{"infoHash": target, "index": 1, "path": "generated/old.csv", "size": 40960, "extension": "csv", "fileType": "data"},
			}
			write(w, map[string]any{"data": map[string]any{"torrent": map[string]any{"files": map[string]any{"items": items, "hasNextPage": true}}}})
			return
		}
		if r.URL.Path == "/redirected" {
			redirects.Add(1)
			http.Error(w, "redirect target must not be called", 500)
			return
		}
		if r.Header.Get("Authorization") != "Bearer fixture-token-server-only" {
			t.Error("missing server-side fixture authority")
			http.Error(w, "denied", 401)
			return
		}
		switch {
		case r.URL.Path == "/manifest" && r.Method == "GET":
			m := manifest
			if mode.Load() == "badpath" {
				m.Files = append([]BTSEPreviewFile(nil), manifest.Files...)
				m.Files[1].Path = "../bad.csv"
			}
			if mode.Load() == "wrongtarget" {
				m.Target = strings.Repeat("d", 40)
			}
			write(w, m)
		case r.URL.Path == "/samples" && r.Method == "POST":
			posts.Add(1)
			var q BTSEPreviewRequest
			if err := json.NewDecoder(r.Body).Decode(&q); err != nil {
				http.Error(w, "invalid", 400)
				return
			}
			if q.Target != target || q.ManifestSHA256 != manifest.ManifestSHA256 || q.FileIndex != 1 || q.Length != int64(len(sample)) || q.Offset != 0 || q.Epoch != 1 {
				t.Error("unexpected sample identity")
				http.Error(w, "invalid", 400)
				return
			}
			if q.MaxPieceBytes < 16384 {
				http.Error(w, "budget", 422)
				return
			}
			receipt := BTSEPreviewReceipt{SampleID: sid, Target: q.Target, ManifestSHA256: q.ManifestSHA256, FileIndex: q.FileIndex,
				Offset: q.Offset, Length: q.Length, SHA256: hex.EncodeToString(digest[:]), PieceBytes: 16384, Epoch: q.Epoch,
				Verification: "VERIFIED_RANGE", CompleteTorrent: &no, SemanticScope: "INSPECTED_RANGE_ONLY"}
			if mode.Load() == "badreceipt" {
				receipt.FileIndex = 0
			}
			if mode.Load() == "missingcomplete" {
				receipt.CompleteTorrent = nil
			}
			write(w, receipt)
		case r.URL.Path == "/samples/"+sid+"/content" && r.Method == "GET":
			reads.Add(1)
			if mode.Load() == "redirect" {
				http.Redirect(w, r, "/redirected", 302)
				return
			}
			w.Header().Set("Content-Type", "application/octet-stream")
			if mode.Load() == "tamper" {
				b := append([]byte(nil), sample...)
				b[0] ^= 1
				w.Write(b)
				return
			}
			if mode.Load() == "oversize" {
				w.Write(append(append([]byte(nil), sample...), 0))
				return
			}
			w.Write(sample)
		default:
			http.NotFound(w, r)
		}
	}))
	defer server.Close()
	c, err := newBTSEPreviewClient(server.URL, "fixture-token-server-only")
	if err != nil {
		t.Fatal(err)
	}
	defer c.client.CloseIdleConnections()
	cached, more, err := fetchTorrentFilePage(ctx, server.Client(), server.URL+"/graphql", target, 0, 20)
	if err != nil || len(cached) != 2 || more == nil || !*more {
		t.Fatalf("cached page failed: %v", err)
	}
	m, err := c.Manifest(ctx, target)
	if err != nil {
		t.Fatal(err)
	}
	rows, err := compareBTSEFiles(cached, m)
	if err != nil {
		t.Fatal(err)
	}
	if len(rows) != 3 || rows[0].State != "MATCH" || rows[1].State != "CONFLICT" || rows[2].State != "LIVE_ONLY" ||
		rows[1].Cached.Path == rows[1].Live.Path || posts.Load() != 0 || reads.Load() != 0 || cachedCalls.Load() != 1 {
		t.Fatal("cached/live reconciliation or implicit acquisition")
	}
	q := BTSEPreviewRequest{RequestID: "fixture-1", Target: target, ManifestSHA256: m.ManifestSHA256, FileIndex: 1,
		Offset: 0, Length: int64(len(sample)), MaxPieceBytes: 16384, Epoch: 1}
	bad := q
	bad.Offset = 40960
	if _, err = c.Acquire(ctx, m, bad); err == nil || posts.Load() != 0 {
		t.Fatal("out-of-range request sent")
	}
	bad = q
	bad.MaxPieceBytes = 16383
	if _, err = c.Acquire(ctx, m, bad); err == nil || posts.Load() != 1 {
		t.Fatal("server closure denial not propagated")
	}
	r, err := c.Acquire(ctx, m, q)
	if err != nil {
		t.Fatal(err)
	}
	b, err := c.ReadSample(ctx, r)
	if err != nil || string(b) != string(sample) {
		t.Fatalf("sample read: %v", err)
	}
	if posts.Load() != 2 || reads.Load() != 1 || r.PieceBytes != 16384 || r.Length != 25 {
		t.Fatal("unexpected receipt/call count")
	}
	for _, v := range []string{"badpath", "wrongtarget"} {
		mode.Store(v)
		if _, err = c.Manifest(ctx, target); err == nil {
			t.Fatalf("accepted %s", v)
		}
	}
	for _, v := range []string{"badreceipt", "missingcomplete"} {
		mode.Store(v)
		if _, err = c.Acquire(ctx, m, q); err == nil {
			t.Fatalf("accepted %s", v)
		}
	}
	for _, v := range []string{"tamper", "oversize", "redirect"} {
		mode.Store(v)
		if _, err = c.ReadSample(ctx, r); err == nil {
			t.Fatalf("accepted %s", v)
		}
	}
	if redirects.Load() != 0 {
		t.Fatal("followed redirect with credential")
	}
	if _, err = compareBTSEFiles(append(cached, cached[0]), m); err == nil {
		t.Fatal("duplicate cached index accepted")
	}
	for _, base := range []string{"http://example.com", "http://192.168.1.1", "http://127.0.0.1/x", "http://user@127.0.0.1"} {
		if _, err = newBTSEPreviewClient(base, "fixture-token-server-only"); err == nil {
			t.Fatalf("accepted endpoint %s", base)
		}
	}
	t.Log("R20_BCE_ADAPTER cached=2 capped=true live=3 match=1 conflict=1 live_only=1 implicit_acquisition=0 verified=25 closure=16384 digest_checked=true negative_controls=14 redirects=0")
}
