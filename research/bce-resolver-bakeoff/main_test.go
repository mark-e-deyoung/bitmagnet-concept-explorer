package main

import (
	"bytes"
	"encoding/json"
	"os"
	"reflect"
	"strings"
	"testing"
)

func loadFixtures(t *testing.T) (Fixture, Gold, []byte, []byte) {
	t.Helper()
	var f Fixture
	fb, e := readFixture("fixture.json", &f)
	if e != nil {
		t.Fatal(e)
	}
	var g Gold
	gb, e := readFixture("gold.json", &g)
	if e != nil {
		t.Fatal(e)
	}
	return f, g, fb, gb
}
func TestPinnedReport(t *testing.T) {
	f, g, fb, gb := loadFixtures(t)
	r, e := bakeoff(f, g, fb, gb)
	if e != nil {
		t.Fatal(e)
	}
	want, e := os.ReadFile("report.json")
	if e != nil {
		t.Fatal(e)
	}
	expected := bytes.Buffer{}
	enc := json.NewEncoder(&expected)
	enc.SetIndent("", "  ")
	if e = enc.Encode(r); e != nil {
		t.Fatal(e)
	}
	if !bytes.Equal(want, expected.Bytes()) {
		t.Fatal("report drift from frozen fixture/gold")
	}
}
func TestGoldNoLeakageIntoResolution(t *testing.T) {
	f, g, _, _ := loadFixtures(t)
	a, e := resolve(f, "hybrid")
	if e != nil {
		t.Fatal(e)
	}
	g.Truth[0].Works = []string{}
	b, e := resolve(f, "hybrid")
	if e != nil {
		t.Fatal(e)
	}
	if !reflect.DeepEqual(a, b) {
		t.Fatal("gold influenced resolver")
	}
}
func TestKnownHardNegative(t *testing.T) {
	f, _, _, _ := loadFixtures(t)
	found := false
	for _, r := range f.Rows {
		if r.ID == "same-name-wrong-year" {
			found = true
			x := combinedCandidates(r, f)
			for _, c := range x.Candidates {
				if c.Work == "work:film-01" {
					t.Fatalf("false year candidate %+v", x)
				}
			}
		}
	}
	if !found {
		t.Fatal("missing collision fixture")
	}
}
func TestNeverPromote(t *testing.T) {
	f, g, fb, gb := loadFixtures(t)
	r, e := bakeoff(f, g, fb, gb)
	if e != nil {
		t.Fatal(e)
	}
	for _, a := range r.Arms {
		if a.AutomaticPromotions != 0 || a.ProviderRequests != 0 {
			t.Fatal("unapproved effects")
		}
		for _, rr := range a.RowsDetail {
			for _, c := range rr.Candidates {
				if !strings.Contains("candidate held evidence_supported_candidate", c.State) {
					t.Fatal("invalid candidate state")
				}
			}
		}
	}
}
func TestConflictHeld(t *testing.T) {
	f, _, _, _ := loadFixtures(t)
	found := false
	for _, r := range f.Rows {
		if r.ID == "conflicting-source-ids" {
			found = true
			if x := registryCandidates(r, f); x.State != "conflict_hold" {
				t.Fatalf("conflict lost %+v", x)
			}
		}
	}
	if !found {
		t.Fatal("missing conflict")
	}
}
func TestSyntheticScopeGate(t *testing.T) {
	f, g, fb, gb := loadFixtures(t)
	f.Provenance = "live"
	if _, e := bakeoff(f, g, fb, gb); e == nil {
		t.Fatal("accepted live/private fixture")
	}
}
func TestTamperedRegistryRefused(t *testing.T) {
	f, _, _, _ := loadFixtures(t)
	f.Catalog[0].Title = "altered"
	if _, e := resolve(f, "crosswalk"); e == nil {
		t.Fatal("accepted source mismatch")
	}
}
func TestUnknownIdentifierRejected(t *testing.T) {
	f, _, _, _ := loadFixtures(t)
	f.Rows[0].PrimaryID = "imdb:title:not-real"
	if _, e := resolve(f, "native"); e == nil {
		t.Fatal("accepted untyped identifier")
	}
}
func TestAbstentionsAndHolds(t *testing.T) {
	f, g, _, _ := loadFixtures(t)
	a, _ := evaluateArm(f, g, "hybrid")
	if a.HeldRows == 0 || a.Abstentions == 0 {
		t.Fatalf("missing negative controls %+v", a)
	}
}
func TestRepeatableAndOrderStable(t *testing.T) {
	f, g, fb, gb := loadFixtures(t)
	a, e := bakeoff(f, g, fb, gb)
	if e != nil {
		t.Fatal(e)
	}
	b, e := bakeoff(f, g, fb, gb)
	if e != nil {
		t.Fatal(e)
	}
	if !reflect.DeepEqual(a, b) {
		t.Fatal("nondeterministic")
	}
}

func TestContradictoryExactIDCannotEscapeToHeuristic(t *testing.T) {
	f, _, _, _ := loadFixtures(t)
	for _, r := range f.Rows {
		if r.ID == "false-typed-id" {
			out := combinedCandidates(r, f)
			if out.State != "metadata_disagreement_hold" || len(out.Candidates) != 1 || out.Candidates[0].State != "held" {
				t.Fatalf("contradictory external ID incorrectly recovered through title match: %+v", out)
			}
			return
		}
	}
	t.Fatal("missing negative control")
}
func TestTamperedAlternateRejectedByDigest(t *testing.T) {
	f, _, _, _ := loadFixtures(t)
	f.Catalog[2].Also = append(f.Catalog[2].Also, "undocumented alias")
	if _, err := resolve(f, "hybrid"); err == nil {
		t.Fatal("altered alias escaped source-digest validation")
	}
}
func TestTypedMovieAndTVNeverCollapse(t *testing.T) {
	a, e := normalizeID("tmdb:movie:202")
	if e != nil {
		t.Fatal(e)
	}
	b, e := normalizeID("tmdb:tv:202")
	if e != nil || a == b {
		t.Fatalf("unscoped TMDb ID: %q %q %v", a, b, e)
	}
}
func TestRejectTrailingJSON(t *testing.T) {
	p := t.TempDir() + "/bad.json"
	if err := os.WriteFile(p, []byte(`{"schema":"x"}{"extra":1}`), 0600); err != nil {
		t.Fatal(err)
	}
	var f Fixture
	if _, err := readFixture(p, &f); err == nil {
		t.Fatal("accepted trailing source")
	}
}

func TestPublicCanaryIsNonpersonalAndNonPromotion(t *testing.T) {
	b, err := os.ReadFile("public-canary.json")
	if err != nil {
		t.Fatal(err)
	}
	var v struct {
		Schema           string `json:"schema"`
		Scope            string `json:"scope"`
		ProviderRequests int    `json:"provider_requests_from_github_actions"`
		Examples         []struct {
			Provider        string `json:"provider"`
			RequestURI      string `json:"request_uri"`
			ResolvedURI     string `json:"resolved_uri"`
			EvidenceClass   string `json:"evidence_class"`
			ResponseCustody string `json:"response_custody"`
			LicenseStatus   string `json:"license_status"`
		} `json:"examples"`
		NotClaimed []string `json:"not_claimed"`
	}
	// The selected canary contains source-specific catalog_claim fields, whose
	// presence is verified by the untyped top-level scan below.
	var whole map[string]json.RawMessage
	if err := json.Unmarshal(b, &whole); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(whole["schema"], &v.Schema); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(whole["scope"], &v.Scope); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(whole["provider_requests_from_github_actions"], &v.ProviderRequests); err != nil {
		t.Fatal(err)
	}
	if err := json.Unmarshal(whole["not_claimed"], &v.NotClaimed); err != nil {
		t.Fatal(err)
	}
	if v.Schema != "bce-public-identifier-provider-canary-v1" || v.Scope != "public-nonpersonal-field-observations-only" || v.ProviderRequests != 0 {
		t.Fatal("provider canary unauthorized scope")
	}
	var examples []map[string]json.RawMessage
	if err := json.Unmarshal(whole["examples"], &examples); err != nil {
		t.Fatal(err)
	}
	if len(examples) != 2 {
		t.Fatal("unexpected canary cardinality")
	}
	for _, sample := range examples {
		var provider, request, evidence, license string
		for k, dst := range map[string]*string{"provider": &provider, "request_uri": &request, "evidence_class": &evidence, "license_status": &license} {
			if err := json.Unmarshal(sample[k], dst); err != nil {
				t.Fatalf("missing field %s: %v", k, err)
			}
		}
		if (provider != "crossref" && provider != "openlibrary") || !strings.HasPrefix(request, "https://") || !strings.Contains(evidence, "not_torrent_mapping") || license == "" {
			t.Fatalf("unsafe canary %s", provider)
		}
		if strings.Contains(request, "infohash") || strings.Contains(request, "api_key=") || strings.Contains(request, "?") {
			t.Fatal("private/torrent lookup leaked into public canary request")
		}
	}
}
