package main

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"reflect"
	"strings"
	"sync"
	"testing"
)

func TestSweepFilesConceptViewAndAvailabilityThroughHTTP(t *testing.T) {
	setupFixtureGraph(t, `{"schema_version":"bce-graph-preview-v1","snapshot_id":"file-view-fixture",
		"concepts":[{"id":"fixture.portrait","label":"portrait"},{"id":"fixture.demo","label":"demo"}]}`)
	high, lower, zero, unknown := strings.Repeat("1", 40), strings.Repeat("2", 40), strings.Repeat("3", 40), strings.Repeat("4", 40)
	var mu sync.Mutex
	var requests []string
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Query     string `json:"query"`
			Variables struct {
				Input map[string]json.RawMessage `json:"input"`
			} `json:"variables"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil {
			t.Error(err)
			http.Error(w, "bad request", http.StatusBadRequest)
			return
		}
		in := req.Variables.Input
		if !strings.Contains(req.Query, "torrent { files") {
			var query string
			_ = json.Unmarshal(in["queryString"], &query)
			if query != `(collection) "alice o neil"` {
				t.Errorf("incorrect metadata text constraint: %s", query)
			}
			if !bytes.Contains(in["facets"], []byte(`"genre":{"filter":["Documentary"]}`)) ||
				!bytes.Contains(in["orderBy"], []byte(`"field":"seeders"`)) {
				t.Errorf("genre and seeder sort did not reach Bitmagnet: %s / %s", in["facets"], in["orderBy"])
			}
			fmt.Fprintf(w, `{"data":{"torrentContent":{"search":{"hasNextPage":false,"items":[
				{"title":"portrait dormant","seeders":0,"torrent":{"infoHash":%q}},
				{"title":"portrait unknown","torrent":{"infoHash":%q}},
				{"title":"Other work","seeders":4,"torrent":{"infoHash":%q}},
				{"title":"portrait candidate","seeders":9,"torrent":{"infoHash":%q}}]}}}}`, zero, unknown, lower, high)
			return
		}
		var hashes []string
		var offset, limit int
		_ = json.Unmarshal(in["infoHashes"], &hashes)
		_ = json.Unmarshal(in["offset"], &offset)
		_ = json.Unmarshal(in["limit"], &limit)
		if len(hashes) != 1 {
			t.Errorf("incorrect hash scope: %v", hashes)
			http.Error(w, "bad fixture request", http.StatusBadRequest)
			return
		}
		hash := hashes[0]
		mu.Lock()
		requests = append(requests, fmt.Sprintf("%s:%d:%d", hash[:1], offset, limit))
		mu.Unlock()
		items := []map[string]any{}
		more := hash == lower && offset == 0
		switch {
		case hash == high:
			items = append(items, map[string]any{"infoHash": hash, "index": 0, "path": "demo/release.nfo", "extension": "nfo", "size": 40})
		case more:
			for i := 0; i < 20; i++ {
				items = append(items, map[string]any{"infoHash": hash, "index": i, "path": fmt.Sprintf("album/%d.bin", i), "size": 100})
			}
		case hash == lower && offset == 20:
			items = append(items, map[string]any{"infoHash": hash, "index": 20, "path": "portrait/Alice O'Neil/FEATURE.NFO", "size": 42})
		default:
			t.Errorf("unexpected file inspection for %s at %d", hash, offset)
		}
		writeJSON(w, 200, map[string]any{"data": map[string]any{"torrent": map[string]any{"files": map[string]any{
			"items": items, "hasNextPage": more,
		}}}})
	}))
	defer upstream.Close()
	t.Setenv("BCE_BITMAGNET_GRAPHQL", upstream.URL+"/graphql")
	raw := `{"query":"collection","metadata_terms":[{"kind":"actor","term":"Alice O'Neil"}],
		"filters":{"min_seeders":1,"genres":["Documentary"]},"group_by":"concept",
		"file_inspection":{"max_torrents":2,"max_files_per_torrent":21,"expected_extensions":[".NFO"]},
		"concept_view":{"include":["fixture.portrait"],"exclude":["fixture.demo"]}}`
	response := httptest.NewRecorder()
	handler().ServeHTTP(response, httptest.NewRequest(http.MethodPost, "/api/v1/sweeps/execute", strings.NewReader(raw)))
	if response.Code != http.StatusOK {
		t.Fatalf("sweep failed: %d %s", response.Code, response.Body.String())
	}
	var result SweepResult
	if err := json.Unmarshal(response.Body.Bytes(), &result); err != nil {
		t.Fatal(err)
	}
	if result.State != "complete" || result.Plan.Sort != "seeders_desc" || result.Bitmagnet == nil ||
		!reflect.DeepEqual(result.Bitmagnet.Groups, []ResultGroup{{Key: "fixture.portrait", Count: 1}}) ||
		len(result.Bitmagnet.Results) != 1 || result.Bitmagnet.Results[0].InfoHash != lower ||
		result.FileInspection == nil || len(result.FileInspection.Torrents) != 1 {
		t.Fatalf("unexpected selections: %s", response.Body.String())
	}
	torrent := result.FileInspection.Torrents[0]
	if torrent.InfoHash != lower || torrent.Availability != "observed_seeders" || len(torrent.Files) != 21 ||
		torrent.HasMore == nil || *torrent.HasMore || torrent.ListingOutcome != "populated" ||
		torrent.ExpectedFormat != "observed_in_sample" {
		t.Fatalf("unexpected inspected files: %+v", torrent)
	}
	file := torrent.Files[20]
	if file.DescriptorKind != "release_notes" || file.Extension != "nfo" || !reflect.DeepEqual(file.MatchedTextIndexes, []int{0}) ||
		!reflect.DeepEqual(file.MatchedConceptIDs, []string{"fixture.portrait"}) {
		t.Fatalf("descriptor or its match evidence not reported: %+v", file)
	}
	mu.Lock()
	defer mu.Unlock()
	if !reflect.DeepEqual(requests, []string{"1:0:20", "2:0:20", "2:20:1"}) {
		t.Fatalf("wrong availability order, file pagination, or observation filtering: %v", requests)
	}
}

func TestSweepConceptGroupingKeepsUnmatchedEvidenceUnknown(t *testing.T) {
	rules := []sweepConceptRule{
		{id: "fixture.portrait", terms: []string{"portrait"}},
		{id: "fixture.demo", terms: []string{"demo"}},
	}
	view := &SweepConceptView{Exclude: []string{"fixture.demo"}}
	result := SweepResult{
		Plan: SweepPlan{conceptRules: rules},
		External: []SweepExternalObservation{{Hits: []ExternalObservation{
			{Title: "A portrait"}, {Title: "A portrait demo"}, {Title: "An unlabeled item"},
		}}},
	}
	applySweepConceptView(&result, SweepRequest{GroupBy: "concept", ConceptView: view})
	if hits := result.External[0].Hits; len(hits) != 2 || !reflect.DeepEqual(hits[0].MatchedConceptIDs, []string{"fixture.portrait"}) ||
		len(hits[1].MatchedConceptIDs) != 0 ||
		!reflect.DeepEqual(result.ExternalConceptGroups, []ResultGroup{{Key: "fixture.portrait", Count: 1}, {Key: "unknown", Count: 1}}) {
		t.Fatalf("observed exclusion or unknown grouping failed: %+v", result)
	}
}

func TestFileInspectionRetainsEmptyAndMismatchedPackages(t *testing.T) {
	empty, mismatch, match := strings.Repeat("a", 40), strings.Repeat("b", 40), strings.Repeat("c", 40)
	upstream := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Variables struct {
				Input struct {
					InfoHashes []string `json:"infoHashes"`
				} `json:"input"`
			} `json:"variables"`
		}
		if err := json.NewDecoder(r.Body).Decode(&req); err != nil || len(req.Variables.Input.InfoHashes) != 1 {
			http.Error(w, "bad fixture request", http.StatusBadRequest)
			return
		}
		hash := req.Variables.Input.InfoHashes[0]
		items := []map[string]any{}
		if hash == mismatch {
			items = append(items, map[string]any{"infoHash": hash, "index": 0, "path": "Fictional-Title.xci", "size": 1})
		}
		if hash == match {
			items = append(items, map[string]any{"infoHash": hash, "index": 0, "path": "Fictional Title.mkv", "size": 1})
		}
		writeJSON(w, 200, map[string]any{"data": map[string]any{"torrent": map[string]any{"files": map[string]any{
			"items": items, "hasNextPage": false,
		}}}})
	}))
	defer upstream.Close()
	t.Setenv("BCE_BITMAGNET_GRAPHQL", upstream.URL+"/graphql")
	plan := SweepPlan{
		Bitmagnet:      []SweepQuery{{Term: "Fictional Title"}},
		FileInspection: &SweepFileOptions{MaxTorrents: 3, MaxFilesPerTorrent: 8, ExpectedExtensions: []string{"mkv"}},
	}
	result := inspectSweepFiles(context.Background(), plan, []Observation{{InfoHash: empty}, {InfoHash: mismatch}, {InfoHash: match}, {InfoHash: strings.Repeat("d", 40)}})
	for _, torrent := range result.Torrents {
		if torrent.CaptureStartedAt.IsZero() || torrent.CaptureCompletedAt.Before(torrent.CaptureStartedAt) {
			t.Fatalf("missing or inverted file capture window: %+v", torrent)
		}
	}
	if len(result.Torrents) != 3 || result.OmittedTorrents != 1 {
		t.Fatalf("inspection exceeded or misreported budget: %+v", result)
	}
	if result.FormatCoverage == nil || *result.FormatCoverage != (FileFormatCoverage{
		ObservedInSample: 1, ObservedWithLiteralFilename: 1, ObservedWithNormalizedFilename: 1, NotObservedInSample: 1, Unknown: 1,
	}) {
		t.Fatalf("format coverage lost an observation state: %+v", result.FormatCoverage)
	}
	first, second, third := result.Torrents[0], result.Torrents[1], result.Torrents[2]
	if first.ListingOutcome != "empty" || first.ExpectedFormat != "unknown" ||
		second.ExpectedFormat != "not_observed_in_sample" || third.ExpectedFormat != "observed_in_sample" ||
		len(second.Files) != 1 || len(second.Files[0].MatchedQueryIndexes) != 1 || len(second.Files[0].LiteralQueryIndexes) != 0 ||
		len(second.Files[0].NormalizedFilenameQueryIndexes) != 1 ||
		len(third.Files) != 1 || len(third.Files[0].LiteralQueryIndexes) != 1 {
		t.Fatalf("inspection conflated outcomes or normalized and literal matches: %+v", result.Torrents)
	}
}
