package main

import (
	"bytes"
	"encoding/json"
	"os"
	"reflect"
	"strings"
	"testing"
)

func loaded(t *testing.T) Intent {
	t.Helper()
	b, err := os.ReadFile("fixture.json")
	if err != nil {
		t.Fatal(err)
	}
	var v Intent
	if err = parseStrict(b, &v); err != nil {
		t.Fatal(err)
	}
	return v
}
func TestFixtureCompilesExactlyAndNoAuthority(t *testing.T) {
	p, err := Compile(loaded(t))
	if err != nil {
		t.Fatal(err)
	}
	if p.Status != "preview_not_authorized" || p.ExecutionAuthorized || p.CPEPromotion || !p.ReadOnly || len(p.Requests) != 6 {
		t.Fatalf("bad contract %+v", p)
	}
	for _, r := range p.Requests {
		if !r.CandidateOnly || r.ConceptID != "fixture.protocol.dht" {
			t.Fatalf("not source-bound %+v", r)
		}
	}
}
func TestCanonicalOrderIdempotent(t *testing.T) {
	f := loaded(t)
	a, _ := Compile(f)
	for _, c := range f.Clauses {
		for i, j := 0, len(c.Forms)-1; i < j; i, j = i+1, j-1 {
			c.Forms[i], c.Forms[j] = c.Forms[j], c.Forms[i]
		}
	}
	for i, j := 0, len(f.Targets)-1; i < j; i, j = i+1, j-1 {
		f.Targets[i], f.Targets[j] = f.Targets[j], f.Targets[i]
	}
	b, _ := Compile(f)
	if !reflect.DeepEqual(a, b) {
		t.Fatal("reordering changed pinned plan")
	}
}
func TestUnsupportedMustAndExcludeRefuseAll(t *testing.T) {
	for _, relation := range []string{"must", "exclude"} {
		f := loaded(t)
		f.Clauses[0].Relation = relation
		p, e := Compile(f)
		if e != nil {
			t.Fatal(e)
		}
		if len(p.Requests) != 0 || len(p.Rejections) == 0 || p.ExecutionAuthorized {
			t.Fatalf("semantic loss %s: %+v", relation, p)
		}
	}
}
func TestExternalConsentFailClosed(t *testing.T) {
	for _, name := range []string{"consent", "private", "id"} {
		f := loaded(t)
		switch name {
		case "consent":
			f.Privacy.ExternalConsent = false
		case "private":
			f.Privacy.PublicQueryOnly = false
		case "id":
			f.Privacy.ContainsPrivateIdentifiers = true
		}
		p, e := Compile(f)
		if e != nil {
			t.Fatal(e)
		}
		if len(p.Requests) != 0 || p.Status != "blocked_requires_review" {
			t.Fatalf("external scope leaked: %+v", p)
		}
	}
}
func TestBudgetCannotSilentlyTruncate(t *testing.T) {
	f := loaded(t)
	f.Targets[1].MaxQueries = 2
	p, e := Compile(f)
	if e != nil {
		t.Fatal(e)
	}
	if len(p.Requests) != 0 || !strings.Contains(strings.Join(p.Rejections, " "), "budget_exceeded:searxng") {
		t.Fatalf("budget silently downgraded %+v", p)
	}
}
func TestUnicodeAndLeadingZeroPreserved(t *testing.T) {
	f := loaded(t)
	f.Clauses[0].Forms[0].Term = "ＭＩＤＶ-００７"
	f.Clauses[0].Forms[1].Term = "MIDV-007"
	p, e := Compile(f)
	if e != nil {
		t.Fatal(e)
	}
	seen := map[string]bool{}
	for _, q := range p.Requests {
		seen[q.Term] = true
	}
	if !seen["ＭＩＤＶ-００７"] || !seen["MIDV-007"] {
		t.Fatal("fullwidth/leading-zero forms silently merged")
	}
}
func TestSameLiteralDifferentConceptNotMerged(t *testing.T) {
	f := loaded(t)
	first := f.Clauses[0]
	second := first
	second.ID = "other-clause"
	second.ConceptID = "fixture.protocol.peer"
	second.Forms = append([]LexicalForm(nil), first.Forms[0])
	f.Clauses = append(f.Clauses, second)
	f.Targets[0].MaxQueries = 5
	f.Targets[1].MaxQueries = 3
	p, e := Compile(f)
	if e != nil {
		t.Fatal(e)
	}
	if len(p.Requests) != 0 {
		t.Fatal("overbudget cross-concept requests were emitted")
	}
	f.Targets = f.Targets[:1]
	p, e = Compile(f)
	if e != nil {
		t.Fatal(e)
	}
	if len(p.Requests) != 4 {
		t.Fatalf("same literal concept ancestry collapsed: %+v", p)
	}
}
func TestHighCollisionMustBeReviewed(t *testing.T) {
	f := loaded(t)
	f.Clauses[0].Forms[0].CollisionRisk = "high"
	p, e := Compile(f)
	if e != nil {
		t.Fatal(e)
	}
	if len(p.Requests) != 0 || !strings.Contains(strings.Join(p.Rejections, " "), "high_collision_review") {
		t.Fatalf("high collision was not held: %+v", p)
	}
}
func TestMissingCapsRefused(t *testing.T) {
	f := loaded(t)
	f.Targets[0].Capabilities = []string{"keyword_search"}
	p, e := Compile(f)
	if e != nil {
		t.Fatal(e)
	}
	if len(p.Requests) != 0 || len(p.Rejections) == 0 {
		t.Fatal("unqualified target executed")
	}
}
func TestSchemaRejectsDuplicatesAndUnknown(t *testing.T) {
	raw := []byte(`{"schema":"x","schema":"x"}`)
	var v Intent
	if e := parseStrict(raw, &v); e == nil {
		t.Fatal("duplicate key accepted")
	}
	raw = []byte(`{"schema":"x","unrecognized":1}`)
	if e := parseStrict(raw, &v); e == nil {
		t.Fatal("unknown key accepted")
	}
	raw = []byte(`{"schema":"x"}{"schema":"x"}`)
	if e := parseStrict(raw, &v); e == nil {
		t.Fatal("trailing JSON accepted")
	}
}
func TestPinnedDigestChangedBySource(t *testing.T) {
	f := loaded(t)
	a, _ := Compile(f)
	f.Clauses[0].Forms[0].SourceRef = "sha256:eeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeeee"
	b, _ := Compile(f)
	if a.PlanDigest == b.PlanDigest || a.InputDigest == b.InputDigest {
		t.Fatal("source digest not bound")
	}
}
func TestNonSemanticEmptyLiteralRejected(t *testing.T) {
	f := loaded(t)
	f.Clauses[0].Forms[0].Term = "!!??"
	if _, e := Compile(f); e == nil {
		t.Fatal("punctuation-only search admitted")
	}
}
func TestNoHitNotAbsence(t *testing.T) {
	f := loaded(t)
	f.Privacy.NoHitIsAbsence = true
	if _, e := Compile(f); e == nil {
		t.Fatal("miss becomes semantic absence")
	}
}
func TestDuplicateFormAndTargetRejected(t *testing.T) {
	f := loaded(t)
	f.Clauses[0].Forms = append(f.Clauses[0].Forms, f.Clauses[0].Forms[0])
	if _, e := Compile(f); e == nil {
		t.Fatal("duplicate form")
	}
	f = loaded(t)
	f.Targets = append(f.Targets, f.Targets[0])
	if _, e := Compile(f); e == nil {
		t.Fatal("duplicate target")
	}
}
func TestNoScriptDerivationOrUnsafeControls(t *testing.T) {
	f := loaded(t)
	f.Clauses[0].Forms[0].Script = "Thai"
	f.Clauses[0].Forms[0].Term = "text\nsecret"
	if _, e := Compile(f); e == nil {
		t.Fatal("unsafe term")
	}
}
func TestFixtureJSONCodecNoTrailing(t *testing.T) {
	f := loaded(t)
	b, _ := json.Marshal(f)
	var v Intent
	if e := parseStrict(append(bytes.TrimSpace(b), []byte("  true")...), &v); e == nil {
		t.Fatal("trailing literal accepted")
	}
}
func TestPinnedReport(t *testing.T) {
	f := loaded(t)
	p, err := Compile(f)
	if err != nil {
		t.Fatal(err)
	}
	var buf bytes.Buffer
	enc := json.NewEncoder(&buf)
	enc.SetIndent("", "  ")
	if err := enc.Encode(p); err != nil {
		t.Fatal(err)
	}
	want, err := os.ReadFile("report.json")
	if err != nil {
		t.Fatal(err)
	}
	if !bytes.Equal(buf.Bytes(), want) {
		t.Fatal("pinned CQP plan drifted")
	}
}
