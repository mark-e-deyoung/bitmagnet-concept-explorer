package main

import (
    "strings"
    "testing"
)

// These are orthographic and identifier counterexamples, not accepted
// translations or evidence of CPE semantic equivalence. The R0 planner is
// synthetic-only and never grants execution authority.
func TestR1MultilingualGermanAndGreekFormPreservation(t *testing.T) {
    f := loaded(t)
    entries := []struct{ term, lang, script string }{
        {"Maße", "de", "Latn"},
        {"Masse", "de", "Latn"},
        {"γράφος", "el", "Grek"},
    }
    for i, x := range entries {
        f.Clauses[0].Forms[i].Term = x.term
        f.Clauses[0].Forms[i].Language = x.lang
        f.Clauses[0].Forms[i].Script = x.script
    }
    p, err := Compile(f)
    if err != nil { t.Fatal(err) }
    if p.ExecutionAuthorized || p.CPEPromotion || len(p.Requests) != 6 {
        t.Fatalf("unexpected authority or request count: %+v", p)
    }
    forms := map[string]bool{}
    for _, q := range p.Requests {
        forms[q.Term+"|"+q.Language+"|"+q.Script] = true
    }
    for _, x := range entries {
        if !forms[x.term+"|"+x.lang+"|"+x.script] {
            t.Fatalf("lexical form or origin silently lost: %+v", x)
        }
    }
    if strings.EqualFold(entries[0].term, entries[1].term) && entries[0].term == entries[1].term {
        t.Fatal("source forms unexpectedly identical")
    }
}

func TestR1SameSurfaceDifferentScriptRemainsDistinct(t *testing.T) {
    f := loaded(t)
    entries := []struct{ term, lang, script string }{
        {"动画", "zh", "Hans"},
        {"动画", "zh", "Hant"},
        {"動畫", "zh", "Hant"},
    }
    for i, x := range entries {
        f.Clauses[0].Forms[i].Term = x.term
        f.Clauses[0].Forms[i].Language = x.lang
        f.Clauses[0].Forms[i].Script = x.script
    }
    p, err := Compile(f)
    if err != nil { t.Fatal(err) }
    if len(p.Requests) != 6 || len(p.Rejections) != 0 { t.Fatalf("unexpected result: %+v", p) }
    counts := map[string]int{}
    for _, q := range p.Requests {
        counts[q.Term+"|"+q.Language+"|"+q.Script]++
        if !q.CandidateOnly || q.Target == "" { t.Fatalf("unqualified output: %+v", q) }
    }
    for _, x := range entries {
        if got := counts[x.term+"|"+x.lang+"|"+x.script]; got != 2 {
            t.Fatalf("source lexical form %+v had count %d, want two target projections", x, got)
        }
    }
}

func TestR1ThaiArabicVocalizationAndSourcePinning(t *testing.T) {
    f := loaded(t)
    entries := []struct{ term, lang, script string }{
        {"พี่", "th", "Thai"},
        {"عَلَم", "ar", "Arab"},
        {"علم", "ar", "Arab"},
    }
    for i, x := range entries {
        f.Clauses[0].Forms[i].Term = x.term
        f.Clauses[0].Forms[i].Language = x.lang
        f.Clauses[0].Forms[i].Script = x.script
    }
    p, err := Compile(f)
    if err != nil { t.Fatal(err) }
    if len(p.Requests) != 6 { t.Fatalf("unexpected count: %d", len(p.Requests)) }
    byTerm := map[string]int{}
    for _, q := range p.Requests {
        if q.SourceRef == "" || q.ConceptID != f.Clauses[0].ConceptID {
            t.Fatalf("lost source and concept binding: %+v", q)
        }
        byTerm[q.Term]++
    }
    for _, x := range entries {
        if byTerm[x.term] != 2 { t.Fatalf("term lost or folded: %q", x.term) }
    }
}

func TestR1NFCMayShareLookupKeyButMustNotDiscardOriginalSource(t *testing.T) {
    f := loaded(t)
    f.Clauses[0].Forms[0].Term = "café"
    f.Clauses[0].Forms[1].Term = "cafe\u0301"
    f.Clauses[0].Forms[2].Term = "Unrelated"
    p, err := Compile(f)
    if err != nil { t.Fatal(err) }
    if len(p.Requests) != 6 { t.Fatalf("unexpected request count: %+v", p) }
    different := map[string]bool{}
    for _, q := range p.Requests { different[q.Term] = true }
    if !different["café"] || !different["cafe\u0301"] {
        t.Fatal("source NFC spellings were silently folded before plan materialization")
    }
}

func TestR1ExternalPrivacyDenialDoesNotLeaveExecutableLocalPlan(t *testing.T) {
    f := loaded(t)
    f.Privacy.ExternalConsent = false
    p, err := Compile(f)
    if err != nil { t.Fatal(err) }
    if p.ExecutionAuthorized || p.CPEPromotion || len(p.Requests) != 0 ||
       p.Status != "blocked_requires_review" {
        t.Fatalf("one target privacy denial cannot yield a partial executable-looking plan: %+v", p)
    }
}
