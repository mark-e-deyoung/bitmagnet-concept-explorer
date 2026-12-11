package main

// Public generated-only contract test: the replay key is an inert token,
// not a path, line break, locale string or unbounded user-supplied payload.
import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func TestBTSERequestIDBoundary(t *testing.T) {
	for _, id := range []string{
		"fixture-1", "request_ABC.2026", "0", "b50b7e7d-a120-42e5-badf-f76948d60001",
		"a" + strings.Repeat("x", 63),
	} {
		if !btseRequestID(id) {
			t.Errorf("rejected safe ASCII replay identifier %q", id)
		}
	}
	invalid := []string{
		"", " ", " leading", "trailing ", "-leading", ".leading", "_leading",
		"bad/id", "../escape", "bad\\id", "line\nbreak", "tab\tcontrol",
		"quote\"value", "name:segment", "foo?bar", "Thai-ตัวอย่าง", "Deutsch-ä",
		"a" + strings.Repeat("x", 64),
	}
	var outbound atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		outbound.Add(1)
		http.Error(w, "must never reach this fixture", http.StatusInternalServerError)
	}))
	defer server.Close()
	client, err := newBTSEPreviewClient(server.URL, "generated-fixture-token-not-secret")
	if err != nil {
		t.Fatal(err)
	}
	defer client.client.CloseIdleConnections()
	m := BTSEPreviewManifest{
		Target: strings.Repeat("a", 40), ManifestSHA256: strings.Repeat("b", 64),
		Source: "btse", Verification: "INFOHASH_VERIFIED", FilesComplete: true,
		Files: []BTSEPreviewFile{{Index: 0, Path: "generated/sample.nfo", Size: 128}},
	}
	q := BTSEPreviewRequest{
		Target: m.Target, ManifestSHA256: m.ManifestSHA256, FileIndex: 0,
		Offset: 0, Length: 64, MaxPieceBytes: 4096, Epoch: 1,
	}
	for _, id := range invalid {
		if btseRequestID(id) {
			t.Errorf("admitted unsafe replay identifier %q", id)
		}
		q.RequestID = id
		if _, err := client.Acquire(context.Background(), m, q); err == nil {
			t.Errorf("forwarded unsafe replay identifier %q", id)
		}
	}
	if n := outbound.Load(); n != 0 {
		t.Fatalf("invalid replay IDs caused %d provider requests", n)
	}
}
