package main

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func TestSearXNGResponseCoverageContract(t *testing.T) {
	cases := []struct {
		name, body, wantError string
		wantHits              int
	}{
		{"empty", `{"results":[]}`, "", 0},
		{"explicit empty metadata", `{"results":[],"unresponsive_engines":[],"errors":[]}`, "", 0},
		{"hit", `{"results":[{"title":"Fixture","url":"https://example.invalid/item"}]}`, "", 1},
		{"missing", `{}`, "missing required results", 0},
		{"null", `{"results":null}`, "missing required results", 0},
		{"engine timeout", `{"results":[],"unresponsive_engines":[["synthetic-canary","timeout"]]}`, "incomplete upstream coverage", 0},
		{"mixed hits", `{"results":[{"title":"Fixture","url":"https://example.invalid/item"}],"unresponsive_engines":[["synthetic-canary","timeout"]]}`, "incomplete upstream coverage", 0},
		{"defensive errors", `{"results":[],"errors":["synthetic-canary"]}`, "incomplete upstream coverage", 0},
		{"malformed failure object", `{"results":[],"unresponsive_engines":{"synthetic-canary":"timeout"}}`, "invalid SearXNG engine failure metadata", 0},
		{"malformed null metadata", `{"results":[],"errors":null}`, "invalid SearXNG engine failure metadata", 0},
		{"all invalid hits", `{"results":[{"title":"Fixture","url":"file:///synthetic-canary"}]}`, "no eligible result records", 0},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				if r.URL.Path != "/search" {
					t.Errorf("unexpected path %s", r.URL.Path)
				}
				w.Header().Set("Content-Type", "application/json")
				_, _ = w.Write([]byte(tc.body))
			}))
			defer server.Close()
			endpoint := server.URL + "/search"
			t.Setenv("BCE_SEARXNG_URL", endpoint)
			isolateSyntheticSearXNGPace(t, endpoint)
			packet, err := searchSearXNGDetailed(context.Background(), "fictional", "en")
			if tc.wantError == "" {
				if err != nil || len(packet.Hits) != tc.wantHits {
					t.Fatalf("want %d hits, got %d: %v", tc.wantHits, len(packet.Hits), err)
				}
				return
			}
			if err == nil || !strings.Contains(err.Error(), tc.wantError) || strings.Contains(err.Error(), "synthetic-canary") || len(packet.Hits) != 0 {
				t.Fatalf("expected bounded failure %q, got %v / %d hits", tc.wantError, err, len(packet.Hits))
			}
		})
	}
}
