package main

import (
	"encoding/json"
	"math"
	"os"
	"reflect"
	"testing"
)

func load(t *testing.T) Fixture {
	t.Helper()
	b, err := os.ReadFile("fixture.json")
	if err != nil {
		t.Fatal(err)
	}
	var f Fixture
	if err := json.Unmarshal(b, &f); err != nil {
		t.Fatal(err)
	}
	return f
}

func evaluated(t *testing.T, f Fixture, mode string) Report {
	t.Helper()
	r, err := Evaluate(f, mode)
	if err != nil {
		t.Fatal(err)
	}
	return r
}

func metric(t *testing.T, name string, got *float64, want float64) {
	t.Helper()
	if got == nil || math.Abs(*got-want) > 1e-12 {
		t.Fatalf("%s: got %v, want %g", name, got, want)
	}
}

func oneConceptFixture() Fixture {
	return Fixture{
		Schema: fixtureSchema, Provenance: "synthetic-no-source-claims",
		Concepts: []Concept{{ID: "item", Labels: map[string][]string{"en": {"known label"}}}},
		Cases:    []Case{{ID: "positive", Kind: "answerable", Language: "en", Query: "known label", Expected: []string{"item"}}},
	}
}

func TestDeterminism(t *testing.T) {
	f := load(t)
	for _, mode := range []string{"literal", "alias"} {
		a, b := evaluated(t, f, mode), evaluated(t, f, mode)
		if !reflect.DeepEqual(a, b) {
			t.Fatal("nondeterministic output")
		}
		x, err := json.Marshal(a)
		if err != nil {
			t.Fatal(err)
		}
		y, err := json.Marshal(b)
		if err != nil || string(x) != string(y) {
			t.Fatal("nondeterministic JSON")
		}
	}
}

func TestSyntheticAliasLookupAndNegativeControl(t *testing.T) {
	f := load(t)
	literal, alias := evaluated(t, f, "literal"), evaluated(t, f, "alias")
	metric(t, "literal recall", literal.RecallAt3, 1.0/6)
	metric(t, "alias recall", alias.RecallAt3, 1)
	metric(t, "alias fixed-cutoff precision", alias.PrecisionAt3, 1.0/3)
	metric(t, "alias returned precision", alias.PrecisionAmongReturnedAt3, 1)
	metric(t, "negative accuracy", alias.UnanswerableAccuracyAt3, 1)
	if alias.AnswerableCases != 6 || alias.UnanswerableCases != 1 || alias.FalseEquivalences != 0 || alias.UnanswerableCorrectAbstentions != 1 {
		t.Fatalf("unexpected case accounting: %+v", alias)
	}
	for _, c := range alias.Details {
		if c.ID == "en-empty" && (len(c.Retrieved) != 0 || c.Hits != 0 || !c.Abstained) {
			t.Fatalf("negative control did not abstain: %+v", c)
		}
	}
}

func TestCorrectAbstentionDoesNotReducePositiveRecall(t *testing.T) {
	f := oneConceptFixture()
	before := evaluated(t, f, "alias")
	f.Cases = append(f.Cases, Case{ID: "negative", Kind: "unanswerable", Language: "en", Query: "unrelated", Expected: []string{}})
	after := evaluated(t, f, "alias")
	metric(t, "before recall", before.RecallAt3, 1)
	metric(t, "after recall", after.RecallAt3, 1)
	metric(t, "P@3 stays fixed cutoff", after.PrecisionAt3, 1.0/3)
	metric(t, "returned precision", after.PrecisionAmongReturnedAt3, 1)
	metric(t, "negative accuracy", after.UnanswerableAccuracyAt3, 1)
}

func TestNegativeFalsePositiveIsPenalizedWithoutPositiveReward(t *testing.T) {
	f := oneConceptFixture()
	// Deliberate contradictory query intent: label text is present but the
	// judgment says no corpus concept is relevant. The oracle must expose it.
	f.Cases = append(f.Cases, Case{ID: "negative", Kind: "unanswerable", Language: "en", Query: "known label", Expected: []string{}})
	r := evaluated(t, f, "alias")
	metric(t, "positive recall remains scoped", r.RecallAt3, 1)
	metric(t, "all-returned precision counts negative false positive", r.PrecisionAmongReturnedAt3, 0.5)
	metric(t, "negative accuracy", r.UnanswerableAccuracyAt3, 0)
	if r.UnanswerableFalsePositiveCases != 1 || r.UnanswerableFalsePositiveResults != 1 || r.TruePositiveCountAt3 != 1 || r.Details[1].Hits != 0 {
		t.Fatalf("wrong positive rewarded: %+v", r)
	}
}

func TestUndefinedMetricsAreNull(t *testing.T) {
	f := oneConceptFixture()
	f.Cases = []Case{{ID: "negative", Kind: "unanswerable", Language: "en", Query: "unknown", Expected: []string{}}}
	r := evaluated(t, f, "alias")
	if r.RecallAt3 != nil || r.PrecisionAt3 != nil || r.PrecisionAmongReturnedAt3 != nil {
		t.Fatalf("undefined retrieval metrics must be null: %+v", r)
	}
	metric(t, "negative accuracy", r.UnanswerableAccuracyAt3, 1)
	if _, err := json.Marshal(r); err != nil {
		t.Fatalf("undefined metrics produced invalid JSON: %v", err)
	}
	f = oneConceptFixture()
	f.Cases[0].Query = "unknown"
	r = evaluated(t, f, "alias")
	metric(t, "answerable miss recall", r.RecallAt3, 0)
	metric(t, "answerable miss P@3", r.PrecisionAt3, 0)
	if r.PrecisionAmongReturnedAt3 != nil || r.UnanswerableAccuracyAt3 != nil || r.AnswerableAbstentions != 1 {
		t.Fatalf("wrong empty-result accounting: %+v", r)
	}
}

func TestCutoffAndMultipleRelevantConcepts(t *testing.T) {
	f := oneConceptFixture()
	f.Concepts = nil
	for _, id := range []string{"d", "c", "b", "a"} {
		f.Concepts = append(f.Concepts, Concept{ID: id, Labels: map[string][]string{"en": {"known label"}}})
	}
	f.Cases[0].Expected = []string{"a", "c", "d"}
	f.Cases[0].Forbidden = []string{"b"}
	r := evaluated(t, f, "alias")
	if !reflect.DeepEqual(r.Details[0].Retrieved, []string{"a", "b", "c"}) {
		t.Fatalf("unstable cutoff/tie ordering: %v", r.Details[0].Retrieved)
	}
	metric(t, "recall", r.RecallAt3, 2.0/3)
	metric(t, "P@3", r.PrecisionAt3, 2.0/3)
	metric(t, "returned precision", r.PrecisionAmongReturnedAt3, 2.0/3)
	if r.RetrievedCountAt3 != 3 || r.FalseEquivalences != 1 {
		t.Fatal("cutoff or forbidden count wrong")
	}
}

func TestPeerNodeNotEquivalent(t *testing.T) {
	got := retrieve(load(t), Case{Language: "en", Query: "dht node"}, "alias")
	if !reflect.DeepEqual(got, []string{"node"}) {
		t.Fatalf("unexpected exact-label matches: %v", got)
	}
}

func TestLanguageScopeHasNoImplicitFallback(t *testing.T) {
	f := oneConceptFixture()
	f.Cases[0].Language = "th"
	if got := evaluated(t, f, "alias").Details[0].Retrieved; len(got) != 0 {
		t.Fatalf("silently searched English labels: %v", got)
	}
}

func TestNormalizationContractIsExplicitlyNarrow(t *testing.T) {
	if normalize("  DHT--NODE ") != "dht node" {
		t.Fatal("lowercase/separator normalization broken")
	}
	for _, pair := range [][2]string{{"über", "u\u0308ber"}, {"ガ", "カ\u3099"}} {
		if normalize(pair[0]) == normalize(pair[1]) || score(pair[0], pair[1]) != 0 {
			t.Fatal("baseline unexpectedly claims canonical equivalence")
		}
	}
	if score("ก่า", "ก้า") != 0 || score("dht node", "dht node") == 0 || score("dht", "dht node") != 0 || score("dht node extra", "dht node") != 0 {
		t.Fatal("exact normalized-label matching failed")
	}
}

func TestRejectInvalidJudgmentContracts(t *testing.T) {
	mutations := map[string]func(*Fixture){
		"old schema":              func(f *Fixture) { f.Schema = "bce-synthetic-retrieval-v1" },
		"unqualified provenance":  func(f *Fixture) { f.Provenance = "unverified" },
		"missing kind":            func(f *Fixture) { f.Cases[0].Kind = "" },
		"unknown kind":            func(f *Fixture) { f.Cases[0].Kind = "unknown" },
		"empty positive judgment": func(f *Fixture) { f.Cases[0].Expected = nil },
		"negative with relevance": func(f *Fixture) { f.Cases[0].Kind = "unanswerable" },
		"duplicate expected":      func(f *Fixture) { f.Cases[0].Expected = []string{"item", "item"} },
		"contradictory oracle":    func(f *Fixture) { f.Cases[0].Forbidden = []string{"item"} },
		"unknown expected":        func(f *Fixture) { f.Cases[0].Expected = []string{"absent"} },
		"duplicate case":          func(f *Fixture) { f.Cases = append(f.Cases, f.Cases[0]) },
		"duplicate concept":       func(f *Fixture) { f.Concepts = append(f.Concepts, f.Concepts[0]) },
	}
	for name, mutate := range mutations {
		t.Run(name, func(t *testing.T) {
			f := oneConceptFixture()
			mutate(&f)
			if _, err := Evaluate(f, "alias"); err == nil {
				t.Fatal("invalid fixture accepted")
			}
		})
	}
	if _, err := Evaluate(oneConceptFixture(), "unsupported"); err == nil {
		t.Fatal("invalid mode accepted")
	}
}
