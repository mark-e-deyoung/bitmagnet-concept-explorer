package main

import (
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"net/url"
	"strings"
	"testing"
)

func cqpRequest(q string) *http.Request {
	r := httptest.NewRequest("GET", "http://127.0.0.1:3086/api/v1/cqp/bitmagnet/search?q="+q, nil)
	r.RemoteAddr = "127.0.0.1:1234"
	return r
}
func TestCQPLocalDefaultOff(t *testing.T) {
	t.Setenv("BCE_CQP_LOCAL_SEARCH_ENABLED", "")
	r := httptest.NewRecorder()
	handler().ServeHTTP(r, cqpRequest("fixture"))
	if r.Code != 503 {
		t.Fatalf("default CQP endpoint %d", r.Code)
	}
}
func TestCQPLocalSourceIsPrivate(t *testing.T) {
	t.Setenv("BCE_CQP_LOCAL_SEARCH_ENABLED", "true")
	t.Setenv("BCE_CQP_PRIVATE_UI_BASE_URL", "https://bce.local/")
	req := cqpRequest("fixture")
	req.RemoteAddr = "203.0.113.11:5555"
	res := httptest.NewRecorder()
	handler().ServeHTTP(res, req)
	if res.Code != 403 {
		t.Fatalf("external peer accepted %d", res.Code)
	}
}
func TestCQPLocalRejectsUnqualifiedUI(t *testing.T) {
	t.Setenv("BCE_CQP_LOCAL_SEARCH_ENABLED", "true")
	for _, v := range []string{"https://evil.example/?token=secret", "http://bce.local/", "https://user:secret@bce.local/", "https://bce.local/#private"} {
		t.Setenv("BCE_CQP_PRIVATE_UI_BASE_URL", v)
		rr := httptest.NewRecorder()
		handler().ServeHTTP(rr, cqpRequest("fixture"))
		if rr.Code != 503 {
			t.Fatalf("unqualified URL %s accepted %d", v, rr.Code)
		}
	}
}
func TestCQPLocalRejectsUnsafeQueries(t *testing.T) {
	t.Setenv("BCE_CQP_LOCAL_SEARCH_ENABLED", "true")
	t.Setenv("BCE_CQP_PRIVATE_UI_BASE_URL", "https://bce.local/")
	for _, suffix := range []string{"", "!%21", "foo&q=bar", "%0A", "%20%20", "x&include_web=true"} {
		rr := httptest.NewRecorder()
		handler().ServeHTTP(rr, cqpRequest(suffix))
		if rr.Code != 422 {
			t.Fatalf("invalid q %q accepted %d", suffix, rr.Code)
		}
	}
}
func TestCQPLocalReadOnlySyntheticGraphQL(t *testing.T) {
	const phrase = "Bücher und คู่มือ"
	t.Setenv("BCE_CQP_LOCAL_SEARCH_ENABLED", "true")
	t.Setenv("BCE_CQP_PRIVATE_UI_BASE_URL", "https://bce.local/")
	calls := 0
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		if r.Method != "POST" || r.URL.Path != "/graphql" {
			t.Errorf("unexpected backend request %v", r)
		}
		var query struct {
			Variables struct {
				Input struct {
					Query string `json:"queryString"`
				} `json:"input"`
			} `json:"variables"`
		}
		if err := json.NewDecoder(r.Body).Decode(&query); err != nil || query.Variables.Input.Query != phrase {
			t.Errorf("upstream did not receive the original literal phrase: %v", err)
		}
		w.Header().Set("Content-Type", "application/json")
		fmt.Fprint(w, `{"data":{"torrentContent":{"search":{"hasNextPage":false,"items":[{"title":"Synthetic Metadata","contentType":"movie","seeders":4,"leechers":1,"languages":[],"torrent":{"infoHash":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","name":"Private Synthetic Title","size":400}}]}}}}`)
	}))
	defer api.Close()
	t.Setenv("BCE_BITMAGNET_GRAPHQL", api.URL+"/graphql")
	request := cqpRequest(url.QueryEscape(phrase))
	res := httptest.NewRecorder()
	authenticated(handler(), "user", "test-password-with-24-chars").ServeHTTP(res, request)
	if res.Code != 401 {
		t.Fatalf("missing Basic Auth accepted %d", res.Code)
	}
	request.SetBasicAuth("user", "test-password-with-24-chars")
	res = httptest.NewRecorder()
	authenticated(handler(), "user", "test-password-with-24-chars").ServeHTTP(res, request)
	if res.Code != 200 {
		t.Fatalf("authorized local bridge failed %d %s", res.Code, res.Body.String())
	}
	var result struct {
		Results []cqpLocalResult `json:"results"`
		State   string           `json:"state"`
	}
	if err := json.Unmarshal(res.Body.Bytes(), &result); err != nil {
		t.Fatal(err)
	}
	if result.State != "bounded_local_candidate_only" || len(result.Results) != 1 || result.Results[0].Title != "Open local Bitmagnet results in BCE" || !strings.Contains(result.Results[0].Content, "bounded local search: 1.") || result.Results[0].URL != "https://bce.local/" {
		t.Fatalf("bad synthetic bridge %+v", result)
	}
	if strings.Contains(res.Body.String(), "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa") || strings.Contains(res.Body.String(), "Private Synthetic Title") || strings.Contains(res.Body.String(), "Synthetic Metadata") {
		t.Fatal("raw Bitmagnet identifier/name leaked into the facade")
	}
	if calls != 1 {
		t.Fatalf("unexpected backend fanout %d", calls)
	}
}
func TestCQPLocalBackendFailureNotEmpty(t *testing.T) {
	t.Setenv("BCE_CQP_LOCAL_SEARCH_ENABLED", "true")
	t.Setenv("BCE_CQP_PRIVATE_UI_BASE_URL", "https://bce.local/")
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) { w.WriteHeader(503) }))
	defer api.Close()
	t.Setenv("BCE_BITMAGNET_GRAPHQL", api.URL+"/graphql")
	res := httptest.NewRecorder()
	handler().ServeHTTP(res, cqpRequest("fixture"))
	if res.Code != 503 || strings.Contains(res.Body.String(), `"results"`) {
		t.Fatalf("failed backend treated as clean miss %d %s", res.Code, res.Body.String())
	}
}
func TestCQPLocalTrueEmptyIsEmpty(t *testing.T) {
	t.Setenv("BCE_CQP_LOCAL_SEARCH_ENABLED", "true")
	t.Setenv("BCE_CQP_PRIVATE_UI_BASE_URL", "https://bce.local/")
	api := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		fmt.Fprint(w, `{"data":{"torrentContent":{"search":{"hasNextPage":false,"items":[]}}}}`)
	}))
	defer api.Close()
	t.Setenv("BCE_BITMAGNET_GRAPHQL", api.URL+"/graphql")
	res := httptest.NewRecorder()
	handler().ServeHTTP(res, cqpRequest("fixture"))
	if res.Code != 200 || !strings.Contains(res.Body.String(), `"results":[]`) {
		t.Fatalf("true empty lost %d %s", res.Code, res.Body.String())
	}
}
