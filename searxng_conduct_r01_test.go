package main

import (
	"context"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

// These tests exercise BCE -> its configured local SearXNG endpoint only.
// They neither contact search providers nor attest upstream TLS/UA identity.
func TestSearXNGLocalClientIdentityAndLocaleContractR01(t *testing.T) {
	var requests atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		if r.URL.Path != "/search" || r.Method != http.MethodGet {
			t.Errorf("unexpected method/path: %s %s", r.Method, r.URL.Path)
		}
		q := r.URL.Query()
		if q.Get("q") != "animation ภาษาไทย" || q.Get("language") != "th" || q.Get("format") != "json" || q.Get("pageno") != "1" {
			t.Errorf("unexpected local query parameters: %#v", q)
		}
		if got := r.UserAgent(); got != "Go-http-client/1.1" {
			t.Errorf("unexpected local client UA %q (baseline should be recorded honestly, not fabricated browser identity)", got)
		}
		for _, header := range []string{"Cookie", "Authorization", "Referer", "X-Forwarded-For", "X-Policy-Context", "X-Local-Request-Ref"} {
			if got := r.Header.Get(header); got != "" {
				t.Errorf("unexpected identifying header %s", header)
			}
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = w.Write([]byte(`{"results":[]}`))
	}))
	defer server.Close()
	t.Setenv("BCE_SEARXNG_URL", server.URL+"/search")
	result, err := searchSearXNGDetailed(context.Background(), "animation ภาษาไทย", "th")
	if err != nil || len(result.Hits) != 0 {
		t.Fatalf("unexpected synthetic response: %#v, %v", result, err)
	}
	if got := requests.Load(); got != 1 {
		t.Fatalf("local requests=%d, want 1", got)
	}
}

func TestSearXNGLocalCooldownDoesNotRepeatAfterRefusalR01(t *testing.T) {
	var requests atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		w.Header().Set("Retry-After", "3600")
		w.WriteHeader(http.StatusTooManyRequests)
	}))
	defer server.Close()
	endpoint := server.URL + "/search"
	t.Setenv("BCE_SEARXNG_URL", endpoint)
	if _, err := searchSearXNGDetailed(context.Background(), "fictional", "en"); err == nil || !strings.Contains(err.Error(), "429") {
		t.Fatalf("expected first 429 refusal, got %v", err)
	}
	if _, err := searchSearXNGDetailed(context.Background(), "fictional", "en"); err == nil || !strings.Contains(err.Error(), "cooling down") {
		t.Fatalf("expected local cooldown without re-transport, got %v", err)
	}
	if got := requests.Load(); got != 1 {
		t.Fatalf("refusal resulted in %d transports, want exactly 1", got)
	}
}

func TestSearXNGLocalRedirectIsNotFollowedR01(t *testing.T) {
	var redirected atomic.Int32
	var requests atomic.Int32
	server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		requests.Add(1)
		if r.URL.Path == "/redirected" {
			redirected.Add(1)
			_, _ = w.Write([]byte(`{"results":[]}`))
			return
		}
		http.Redirect(w, r, "/redirected", http.StatusFound)
	}))
	defer server.Close()
	t.Setenv("BCE_SEARXNG_URL", server.URL+"/search")
	if _, err := searchSearXNGDetailed(context.Background(), "fictional", "en"); err == nil || !strings.Contains(err.Error(), "302") {
		t.Fatalf("expected explicit 302 (no redirect following), got %v", err)
	}
	if got := redirected.Load(); got != 0 {
		t.Fatalf("redirect target reached %d times; must remain zero", got)
	}
	if got := requests.Load(); got != 1 {
		t.Fatalf("unexpected transport count: %d", got)
	}
}
