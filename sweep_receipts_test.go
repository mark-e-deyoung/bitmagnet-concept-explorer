package main

import (
	"context"
	"fmt"
	"net/http"
	"net/http/httptest"
	"strings"
	"sync/atomic"
	"testing"
)

func TestSweepReceiptDistinguishesFailedEmptyAndFileStageFailure(t *testing.T) {
	hash := strings.Repeat("a", 40)
	for _, tc := range []struct {
		name, search, state, queryStatus, queryResult, fileState string
		accepted, failed, unavailable                            int
	}{
		{"failed search", "failed", "failed", "failed", "", "unavailable", 0, 1, 0},
		{"genuine empty", "empty", "complete", "accepted", "empty", "not_applicable", 1, 0, 0},
		{"file stage unavailable", "hit", "partial", "accepted", "hits", "unavailable", 1, 0, 1},
		{"bounded page", "capped", "partial", "accepted", "capped", "unavailable", 1, 0, 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
				// Read only the GraphQL operation; no external endpoint is used.
				var payload struct{ Query string }
				if err := decodeBoundedJSON(r.Body, 64<<10, &payload); err != nil {
					t.Error(err)
					http.Error(w, "bad fixture", http.StatusBadRequest)
					return
				}
				if strings.Contains(payload.Query, "torrent { files") || tc.search == "failed" {
					http.Error(w, "synthetic failure", http.StatusServiceUnavailable)
					return
				}
				if tc.search == "empty" {
					_, _ = fmt.Fprint(w, `{"data":{"torrentContent":{"search":{"hasNextPage":false,"items":[]}}}}`)
					return
				}
				fmt.Fprintf(w, `{"data":{"torrentContent":{"search":{"hasNextPage":%t,"items":[{"title":"fictional","torrent":{"infoHash":%q}}]}}}}`, tc.search == "capped", hash)
			}))
			defer server.Close()
			t.Setenv("BCE_BITMAGNET_GRAPHQL", server.URL+"/graphql")
			result, err := runSweep(context.Background(), SweepRequest{Query: "fictional", FileInspection: &SweepFileOptions{MaxTorrents: 1, MaxFilesPerTorrent: 2}})
			if err != nil {
				t.Fatal(err)
			}
			c := result.ExecutionCoverage
			if result.State != tc.state || c.PlannedQueries != 1 || c.AcceptedQueries != tc.accepted ||
				c.FailedQueries != tc.failed || len(c.Queries) != 1 || c.Queries[0].Status != tc.queryStatus ||
				c.Queries[0].ResultState != tc.queryResult || c.Files == nil || c.Files.State != tc.fileState ||
				c.Files.UnavailableListings != tc.unavailable {
				t.Fatalf("unexpected receipt: state=%s coverage=%+v files=%+v queries=%+v", result.State, c, c.Files, c.Queries)
			}
			if tc.state == "partial" && !contains(result.Failures, "file_inspection: unavailable") {
				t.Fatalf("file stage failure missing: %+v", result.Failures)
			}
		})
	}
}

func TestSweepReceiptRetainsNotReachedAfterRelayRefusal(t *testing.T) {
	setupFixtureGraph(t, sweepFixture)
	local := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = fmt.Fprint(w, `{"data":{"torrentContent":{"search":{"hasNextPage":false,"items":[]}}}}`)
	}))
	defer local.Close()
	var calls atomic.Int32
	relay := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if calls.Add(1) == 1 {
			_, _ = fmt.Fprint(w, `{"results":[]}`)
			return
		}
		w.WriteHeader(http.StatusTooManyRequests)
	}))
	defer relay.Close()
	t.Setenv("BCE_BITMAGNET_GRAPHQL", local.URL+"/graphql")
	t.Setenv("BCE_SEARXNG_URL", relay.URL+"/search")
	t.Setenv("BCE_SEARXNG_SWEEP_ALLOWED", "true")
	isolateSyntheticSearXNGPace(t, relay.URL+"/search")
	result, err := runSweep(context.Background(), SweepRequest{
		Query: "fictional", ConceptIDs: []string{"media.animation"}, Languages: []string{"de", "th"},
		IncludeSearxng: true, ExternalConsent: true, MaxBitmagnetQueries: 1, MaxSearxngQueries: 3,
	})
	if err != nil {
		t.Fatal(err)
	}
	c := result.ExecutionCoverage
	if result.State != "partial" || calls.Load() != 2 || c.PlannedQueries != 4 ||
		c.AcceptedQueries != 2 || c.EmptyQueries != 2 || c.FailedQueries != 1 || c.NotReachedQueries != 1 ||
		len(c.Queries) != 4 || c.Queries[2].RelayRequestStarted == nil || !*c.Queries[2].RelayRequestStarted ||
		c.Queries[3].Status != "not_reached" || c.Queries[3].Returned != nil {
		t.Fatalf("refusal or remaining lane lost: calls=%d coverage=%+v", calls.Load(), c)
	}
	for _, row := range c.Queries {
		if row.Source == "searxng" && row.UpstreamCoverage != "unattested" {
			t.Fatalf("missing upstream boundary on %s receipt: %+v", row.Status, row)
		}
		if row.Source == "bitmagnet" && row.UpstreamCoverage != "" {
			t.Fatalf("relay coverage incorrectly applied to native index: %+v", row)
		}
	}
}

func TestSweepRelayReceiptCountsRejectedAndUnexaminedRecords(t *testing.T) {
	relay := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = fmt.Fprint(w, `{"results":[{"title":"invalid","url":"file:///synthetic"}`)
		for i := 0; i < 22; i++ {
			fmt.Fprintf(w, `,{"title":"Fixture %d","url":"https://example.invalid/%d"}`, i, i)
		}
		_, _ = fmt.Fprint(w, "]}")
	}))
	defer relay.Close()
	t.Setenv("BCE_SEARXNG_URL", relay.URL+"/search")
	isolateSyntheticSearXNGPace(t, relay.URL+"/search")
	packet, err := searchSearXNGDetailed(context.Background(), "fictional", "en")
	if err != nil || !packet.RequestStarted || len(packet.Hits) != 20 || packet.ResponseRecords != 23 ||
		packet.RejectedRecords != 1 || packet.UnexaminedRecords != 2 {
		t.Fatalf("relay capture accounting: %+v %v", packet, err)
	}
	r := SweepResult{Plan: SweepPlan{Searxng: []SweepQuery{{Term: "fictional", Language: "en"}}}}
	r.ExecutionCoverage = newSweepExecutionCoverage(r.Plan)
	recordSearxngSweepReceipt(&r, 0, packet, nil)
	finalizeSweepExecutionCoverage(&r)
	if r.State != "complete" || r.ExecutionCoverage.CappedQueries != 1 || r.ExecutionCoverage.Queries[0].HasNextPage != nil || r.ExecutionCoverage.Queries[0].UpstreamCoverage != "unattested" {
		t.Fatalf("cap incorrectly equated with upstream coverage: %+v", r.ExecutionCoverage)
	}
}

func TestSweepRelayAdmissionRefusalDoesNotClaimRequest(t *testing.T) {
	var calls atomic.Int32
	relay := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls.Add(1)
		_, _ = fmt.Fprint(w, `{"results":[]}`)
	}))
	defer relay.Close()
	t.Setenv("BCE_SEARXNG_URL", relay.URL+"/search")
	isolateSyntheticSearXNGPace(t, relay.URL+"/search")
	searXNGBackoff(relay.URL+"/search", 429, "60")
	packet, err := searchSearXNGDetailed(context.Background(), "fictional", "en")
	if err == nil || packet.RequestStarted || calls.Load() != 0 {
		t.Fatalf("pre-admission refusal recorded as request: %+v %v", packet, err)
	}
	r := SweepResult{Plan: SweepPlan{Searxng: []SweepQuery{{Term: "fictional", Language: "en"}}}}
	r.ExecutionCoverage = newSweepExecutionCoverage(r.Plan)
	recordSearxngSweepReceipt(&r, 0, packet, err)
	finalizeSweepExecutionCoverage(&r)
	row := r.ExecutionCoverage.Queries[0]
	if r.State != "failed" || row.Status != "not_started" || row.RelayRequestStarted == nil || *row.RelayRequestStarted || row.Returned != nil {
		t.Fatalf("invalid blocked receipt: %+v", r.ExecutionCoverage)
	}
}

func TestBitmagnetSweepReceiptPreservesRejectedRowsAndPagination(t *testing.T) {
	for _, tc := range []struct {
		name, search, resultState           string
		returned, response, rejected, empty int
		knownPagination                     bool
	}{
		{"empty page", `"hasNextPage":false,"items":[]`, "empty", 0, 0, 0, 1, true},
		{"missing pagination", `"items":[]`, "pagination_unknown", 0, 0, 0, 0, false},
		{"all rows rejected", `"hasNextPage":false,"items":[{},{"torrent":{"infoHash":" "}}]`, "filtered", 0, 2, 2, 0, true},
		{"mixed rows", `"hasNextPage":false,"items":[{},{"torrent":{"infoHash":"example"}}]`, "filtered", 1, 2, 1, 0, true},
		{"capped and rejected", `"hasNextPage":true,"items":[{}]`, "capped", 0, 1, 1, 0, true},
	} {
		t.Run(tc.name, func(t *testing.T) {
			server := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
				fmt.Fprintf(w, `{"data":{"torrentContent":{"search":{%s}}}}`, tc.search)
			}))
			defer server.Close()
			t.Setenv("BCE_BITMAGNET_GRAPHQL", server.URL+"/graphql")
			result, err := runSweep(context.Background(), SweepRequest{Query: "fictional"})
			if err != nil {
				t.Fatal(err)
			}
			coverage := result.ExecutionCoverage
			if len(coverage.Queries) != 1 {
				t.Fatalf("unexpected coverage: %+v", coverage)
			}
			got := coverage.Queries[0]
			if got.Status != "accepted" || got.ResultState != tc.resultState ||
				got.Returned == nil || *got.Returned != tc.returned ||
				got.ResponseRecords == nil || *got.ResponseRecords != tc.response ||
				got.RejectedRecords == nil || *got.RejectedRecords != tc.rejected ||
				(got.HasNextPage != nil) != tc.knownPagination || coverage.EmptyQueries != tc.empty {
				t.Fatalf("unexpected receipt: %+v", got)
			}
		})
	}
}

func TestAcceptedRelayRowsNeverAttestUpstreamCoverage(t *testing.T) {
	for _, tc := range []struct {
		name, body, resultState string
		want                    int
	}{
		{"empty relay", `{"results":[],"unresponsive_engines":[]}`, "empty", 0},
		{"one relay observation", `{"results":[{"title":"Fixture","url":"https://example.invalid/fixture","engines":["cqp alpha"]}],"unresponsive_engines":[]}`, "hits", 1},
	} {
		t.Run(tc.name, func(t *testing.T) {
			relay := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
				_, _ = fmt.Fprint(w, tc.body)
			}))
			defer relay.Close()
			t.Setenv("BCE_SEARXNG_URL", relay.URL+"/search")
			isolateSyntheticSearXNGPace(t, relay.URL+"/search")
			packet, err := searchSearXNGDetailed(context.Background(), "fictional", "en")
			if err != nil {
				t.Fatal(err)
			}
			r := SweepResult{Plan: SweepPlan{Searxng: []SweepQuery{{Term: "fictional", Language: "en"}}}}
			r.ExecutionCoverage = newSweepExecutionCoverage(r.Plan)
			recordSearxngSweepReceipt(&r, 0, packet, nil)
			finalizeSweepExecutionCoverage(&r)
			row := r.ExecutionCoverage.Queries[0]
			if row.Status != "accepted" || row.ResultState != tc.resultState || row.Returned == nil || *row.Returned != tc.want || row.UpstreamCoverage != "unattested" || row.HasNextPage != nil {
				t.Fatalf("relay capture incorrectly attests coverage: %+v", row)
			}
		})
	}
}
