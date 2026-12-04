package main

import (
	"encoding/json"
	"strings"
	"testing"
)

const bindingFixture = `{"schema_version":"bce-graph-preview-v1","snapshot_id":"synthetic-bindings","concepts":[
{"id":"fixture.one","label":"Shared","lexicalizations":[{"language":"de","term":"Source's form","search_form":"shared"},{"language":"th","term":"shared"}]},
{"id":"fixture.two","label":"shared","lexicalizations":[{"language":"DE","term":"Other's form","search_form":"SHARED"}]}]}`

func TestSweepDedupRetainsAllBindingsAndAbstainsFromAmbiguousConcept(t *testing.T) {
	setupFixtureGraph(t, bindingFixture)
	t.Setenv("BCE_SEARXNG_SWEEP_ALLOWED", "true")
	t.Setenv("BCE_SEARXNG_URL", "http://127.0.0.1:8090/search")
	plan, err := makeSweepPlan(SweepRequest{
		Query: " Shared ", ConceptIDs: []string{"fixture.one", "fixture.two"}, Languages: []string{"de", "th"},
		IncludeSearxng: true, ExternalConsent: true, MaxBitmagnetQueries: 1, MaxSearxngQueries: 3,
	})
	if err != nil {
		t.Fatal(err)
	}
	if len(plan.Bitmagnet) != 1 || len(plan.Searxng) != 3 || len(plan.Bitmagnet[0].Bindings) != 6 ||
		plan.Bitmagnet[0].ConceptID != "" || plan.SubmittedQuery != " Shared " {
		t.Fatalf("transport dedup lost provenance: %+v", plan)
	}
	de := plan.Searxng[1]
	if de.Language != "de" || de.Term != "shared" || de.ConceptID != "" || len(de.Bindings) != 2 {
		t.Fatalf("ambiguous external term was bound to one concept: %+v", de)
	}
	if de.Bindings[0].SourceTerm != "Source's form" || de.Bindings[0].SearchTerm != "shared" ||
		de.Bindings[1].SourceTerm != "Other's form" || de.Bindings[1].SourceLanguage != "DE" ||
		de.Bindings[1].ConceptID != "fixture.two" || de.Bindings[1].SearchTerm != "SHARED" {
		t.Fatalf("original source distinction lost: %+v", de.Bindings)
	}
	if plan.Searxng[2].ConceptID != "fixture.one" || plan.Searxng[2].Language != "th" {
		t.Fatalf("single concept language binding changed: %+v", plan.Searxng[2])
	}
	if len(plan.LocaleCoverage) != 2 {
		t.Fatalf("missing requested locale coverage: %+v", plan.LocaleCoverage)
	}
	for i, row := range plan.LocaleCoverage {
		if row.MatchingBindings != 2-i || row.BitmagnetEligibleTerms != 1 || row.BitmagnetBoundQueries != 1 || row.BitmagnetState != "planned_unscoped" ||
			row.SearxngEligibleTerms != 1 || row.SearxngPlannedQueries != 1 || row.SearxngState != "planned" {
			t.Fatalf("wrong plan coverage: %+v", row)
		}
	}
	raw, err := json.Marshal(plan)
	if err != nil || !strings.Contains(string(raw), `"bindings"`) || !strings.Contains(string(raw), `"locale_coverage"`) {
		t.Fatalf("API projection omitted binding/locale evidence: %s %v", raw, err)
	}
}

func TestSweepLocaleCoverageSeparatesMissingFromBudgetAndDisabled(t *testing.T) {
	setupFixtureGraph(t, sweepFixture)
	t.Setenv("BCE_SEARXNG_SWEEP_ALLOWED", "true")
	t.Setenv("BCE_SEARXNG_URL", "http://127.0.0.1:8090/search")
	req := SweepRequest{
		Query: "Animation", ConceptIDs: []string{"media.animation"}, Languages: []string{"de", "ja", "th-TH"},
		IncludeSearxng: true, ExternalConsent: true, MaxBitmagnetQueries: 1, MaxSearxngQueries: 2,
	}
	p, err := makeSweepPlan(req)
	if err != nil {
		t.Fatal(err)
	}
	want := []SweepLocaleCoverage{
		{RequestedLanguage: "de", MatchingBindings: 1, BitmagnetEligibleTerms: 1, BitmagnetBoundQueries: 1, BitmagnetState: "planned_unscoped", SearxngEligibleTerms: 1, SearxngPlannedQueries: 1, SearxngState: "planned"},
		{RequestedLanguage: "ja", MatchingBindings: 1, BitmagnetEligibleTerms: 1, BitmagnetState: "omitted_budget", SearxngEligibleTerms: 1, SearxngState: "omitted_budget"},
		{RequestedLanguage: "th-th", BitmagnetState: "no_exact_lexicalization", SearxngState: "no_exact_lexicalization"},
	}
	if len(p.LocaleCoverage) != len(want) {
		t.Fatalf("requested locale disappeared: %+v", p.LocaleCoverage)
	}
	for i, v := range want {
		if p.LocaleCoverage[i] != v {
			t.Fatalf("locale %d: got %+v want %+v", i, p.LocaleCoverage[i], v)
		}
	}
	req.IncludeSearxng = false
	p, err = makeSweepPlan(req)
	if err != nil || len(p.Searxng) != 0 {
		t.Fatalf("disabled external plan not preserved: %+v %v", p, err)
	}
	for _, row := range p.LocaleCoverage {
		if row.SearxngState != "disabled" || row.SearxngPlannedQueries != 0 {
			t.Fatalf("disabled external lane misrepresented: %+v", row)
		}
	}
}

func TestSweepUnsafePinnedDuplicateCannotBorrowUserFTSAuthority(t *testing.T) {
	setupFixtureGraph(t, `{"schema_version":"bce-graph-preview-v1","snapshot_id":"synthetic-unsafe","concepts":[{"id":"fixture.unsafe","label":"fiction | alternate","lexicalizations":[{"language":"de","term":"fiction | alternate"}]}]}`)
	q := SweepRequest{Query: "fiction | alternate"}
	if p, err := makeSweepPlan(q); err != nil || p.Bitmagnet[0].Term != q.Query {
		t.Fatalf("user FTS changed: %+v %v", p, err)
	}
	q.ConceptIDs = []string{"fixture.unsafe"}
	q.Languages = []string{"de"}
	p, err := makeSweepPlan(q)
	if err != nil || len(p.Bitmagnet) != 1 || p.Bitmagnet[0].Term != q.Query ||
		len(p.Bitmagnet[0].Bindings) != 1 || p.Bitmagnet[0].Bindings[0].SourceKind != "user-direct" ||
		p.Bitmagnet[0].ConceptID != "" || len(p.Omitted) != 2 {
		t.Fatalf("unsafe duplicate borrowed direct syntax authority or removed the direct query: %+v %v", p, err)
	}
	if len(p.LocaleCoverage) != 1 || p.LocaleCoverage[0].MatchingBindings != 1 ||
		p.LocaleCoverage[0].BitmagnetEligibleTerms != 0 || p.LocaleCoverage[0].BitmagnetState != "no_eligible_term" {
		t.Fatalf("unsafe duplicate misreported locale coverage: %+v", p.LocaleCoverage)
	}
}

func TestSweepLocaleCoverageRetainsPartialPlan(t *testing.T) {
	setupFixtureGraph(t, `{"schema_version":"bce-graph-preview-v1","snapshot_id":"partial-binding-fixture","concepts":[{"id":"fixture.cue","label":"shared","lexicalizations":[{"language":"de","term":"shared"},{"language":"de","term":"alternate"}]}]}`)
	t.Setenv("BCE_SEARXNG_SWEEP_ALLOWED", "true")
	t.Setenv("BCE_SEARXNG_URL", "http://127.0.0.1:8090/search")
	p, err := makeSweepPlan(SweepRequest{
		Query: "shared", ConceptIDs: []string{"fixture.cue"}, Languages: []string{"de"},
		IncludeSearxng: true, ExternalConsent: true, MaxBitmagnetQueries: 1, MaxSearxngQueries: 2,
	})
	if err != nil {
		t.Fatal(err)
	}
	if len(p.LocaleCoverage) != 1 {
		t.Fatalf("missing locale receipt: %+v", p.LocaleCoverage)
	}
	row := p.LocaleCoverage[0]
	if row.MatchingBindings != 2 || row.BitmagnetEligibleTerms != 2 || row.BitmagnetBoundQueries != 1 ||
		row.BitmagnetState != "partially_planned_unscoped" || row.SearxngEligibleTerms != 2 ||
		row.SearxngPlannedQueries != 1 || row.SearxngState != "partially_planned" {
		t.Fatalf("partial coverage disguised as complete: %+v", row)
	}
}
