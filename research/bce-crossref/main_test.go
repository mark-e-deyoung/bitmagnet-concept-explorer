package main

import (
	"encoding/base32"
	"encoding/hex"
	"encoding/json"
	"os"
	"reflect"
	"strings"
	"testing"
)

func fixture(t *testing.T) Input {
	t.Helper()
	data, e := os.ReadFile("fixture.json")
	if e != nil {
		t.Fatal(e)
	}
	var in Input
	if e = json.Unmarshal(data, &in); e != nil {
		t.Fatal(e)
	}
	return in
}
func TestBaselineAndDeterministicReplay(t *testing.T) {
	in := fixture(t)
	a, e := Evaluate(in)
	if e != nil {
		t.Fatal(e)
	}
	b, e := Evaluate(in)
	if e != nil {
		t.Fatal(e)
	}
	if !reflect.DeepEqual(a, b) {
		t.Fatal("replay changed bytes")
	}
	if a.AcceptedIdentityLinks != 0 || a.VerifiedOriginalPublishers != 0 {
		t.Fatal("unreviewed identity/source promoted")
	}
	if a.InputObservations != 5 || a.UniqueObservations != 5 {
		t.Fatalf("counts %+v", a)
	}
	foundRSS, foundHint, foundDHT := false, false, false
	for _, v := range a.Edges {
		if v.Relation == "observed_in_rss" {
			foundRSS = true
		}
		if v.Relation == "claimed_source_hint" && v.Status == "unverified" {
			foundHint = true
		}
		if v.Relation == "discovered_via" && v.Target == "dht" {
			foundDHT = true
		}
		if strings.Contains(v.Target, "token=") || strings.Contains(v.Target, "key=") {
			t.Fatal("secret-like query leaked")
		}
	}
	if !foundRSS || !foundHint || !foundDHT {
		t.Fatal("missing provenance distinctions")
	}
}
func TestBTIHCaseAndBase32Canonical(t *testing.T) {
	data, e := hex.DecodeString(strings.Repeat("12", 20))
	if e != nil {
		t.Fatal(e)
	}
	s := base32.StdEncoding.WithPadding(base32.NoPadding).EncodeToString(data)
	hexed, e := normalizeHash(Hash{Scheme: "btih-v1", Value: strings.ToUpper(hex.EncodeToString(data))})
	if e != nil {
		t.Fatal(e)
	}
	based, e := normalizeHash(Hash{Scheme: "btih-v1", Value: strings.ToLower(s)})
	if e != nil || based != hexed {
		t.Fatalf("base32 mismatch %s %s %v", hexed, based, e)
	}
}
func TestV2HashDistinctAndRejectTruncated(t *testing.T) {
	v2, e := normalizeHash(Hash{Scheme: "btmh-v2", Value: "1220" + strings.Repeat("a", 64)})
	if e != nil {
		t.Fatal(e)
	}
	v1, e := normalizeHash(Hash{Scheme: "btih-v1", Value: strings.Repeat("a", 40)})
	if e != nil {
		t.Fatal(e)
	}
	if v1 == v2 {
		t.Fatal("v1/v2 erroneously merged")
	}
	if _, e = normalizeHash(Hash{Scheme: "btmh-v2", Value: strings.Repeat("a", 40)}); e == nil {
		t.Fatal("accepted truncated v2")
	}
}
func TestTypedDomainNamesNeverCollapse(t *testing.T) {
	a, e := normalizeIdentifier(Identifier{Namespace: "tmdb", Entity: "movie", Value: "00042", Basis: "typed_attribute"})
	if e != nil {
		t.Fatal(e)
	}
	b, e := normalizeIdentifier(Identifier{Namespace: "tmdb", Entity: "tv", Value: "42", Basis: "typed_attribute"})
	if e != nil || a == b {
		t.Fatalf("typed ID collision %s %s %v", a, b, e)
	}
	if _, e = normalizeIdentifier(Identifier{Namespace: "imdb", Entity: "person", Value: "tt1234567", Basis: "typed_attribute"}); e == nil {
		t.Fatal("accepted IMDb name/title mismatch")
	}
}
func TestISBNEditionAndChecksum(t *testing.T) {
	i := Identifier{Namespace: "isbn", Entity: "edition", Value: "0-306-40615-2", Basis: "typed_attribute"}
	a, e := normalizeIdentifier(i)
	if e != nil {
		t.Fatal(e)
	}
	i.Value = "9780306406157"
	b, e := normalizeIdentifier(i)
	if e != nil || a != b {
		t.Fatalf("ISBN10/13 drift %s %s %v", a, b, e)
	}
	i.Entity = "work"
	if _, e = normalizeIdentifier(i); e == nil {
		t.Fatal("ISBN incorrectly allowed work")
	}
	i.Entity = "edition"
	i.Value = "9780306406158"
	if _, e = normalizeIdentifier(i); e == nil {
		t.Fatal("bad checksum accepted")
	}
}
func TestDOIAndMusicBrainzNamespaced(t *testing.T) {
	doi, e := normalizeIdentifier(Identifier{Namespace: "doi", Entity: "work", Value: "https://doi.org/10.1234/Example.Thing", Basis: "typed_attribute"})
	if e != nil || doi != "doi:work:10.1234/example.thing" {
		t.Fatalf("DOI normalization %q %v", doi, e)
	}
	mb, e := normalizeIdentifier(Identifier{Namespace: "musicbrainz", Entity: "recording", Value: "b1a9c0e9-d987-4042-ae91-78d6a3267d69", Basis: "typed_attribute"})
	if e != nil || !strings.HasPrefix(mb, "musicbrainz:recording:") {
		t.Fatalf("MBID %q %v", mb, e)
	}
}
func TestRejectDHTAsWebListing(t *testing.T) {
	in := fixture(t)
	in.Observations[0].ListingURL = "https://example.org/not-a-source"
	if _, e := Evaluate(in); e == nil {
		t.Fatal("false original source from DHT")
	}
}
func TestSiteRequiresExactHash(t *testing.T) {
	in := fixture(t)
	in.Observations[4].ExactHashInEntry = false
	if _, e := Evaluate(in); e == nil {
		t.Fatal("site mere-title claimed as exact hash")
	}
}
func TestIdempotentAndDivergentID(t *testing.T) {
	in := fixture(t)
	in.Observations = append(in.Observations, in.Observations[0])
	o, e := Evaluate(in)
	if e != nil {
		t.Fatal(e)
	}
	if o.InputObservations != 6 || o.UniqueObservations != 5 {
		t.Fatalf("replay dup counts %+v", o)
	}
	in.Observations[len(in.Observations)-1].ObservedAt = "2026-11-29T05:01:00Z"
	if _, e := Evaluate(in); e == nil {
		t.Fatal("same ID with different bytes accepted")
	}
}
func TestConflictingWorkIDsHeld(t *testing.T) {
	in := fixture(t)
	o := in.Observations[4]
	o.Identifiers = append(o.Identifiers, Identifier{Namespace: "imdb", Entity: "title", Value: "tt7654321", Basis: "typed_attribute"})
	in.Observations[4] = o
	r, e := Evaluate(in)
	if e != nil {
		t.Fatal(e)
	}
	count := 0
	for _, x := range r.Edges {
		if x.Relation == "candidate_catalog_identifier" && strings.HasPrefix(x.Target, "imdb:title:") {
			count++
			if x.Status != "held" {
				t.Fatalf("unreviewed conflict not held: %+v", x)
			}
		}
	}
	if count != 2 || len(r.HeldReasons) == 0 {
		t.Fatalf("missing conflict finding: %+v", r)
	}
}
func TestDHTOnlyHasNoWebsiteOrIdentity(t *testing.T) {
	in := fixture(t)
	in.Observations = in.Observations[:1]
	r, e := Evaluate(in)
	if e != nil {
		t.Fatal(e)
	}
	if len(r.Edges) != 1 || r.Edges[0].Relation != "discovered_via" {
		t.Fatalf("false origin %+v", r.Edges)
	}
}
func TestPersonIsNotAProducerCredit(t *testing.T) {
	in := fixture(t)
	in.Observations[4].Identifiers = append(in.Observations[4].Identifiers, Identifier{Namespace: "imdb", Entity: "person", Value: "nm1234567", Basis: "typed_attribute"})
	r, e := Evaluate(in)
	if e != nil {
		t.Fatal(e)
	}
	found := false
	for _, v := range r.Edges {
		if v.Target == "imdb:person:nm1234567" {
			found = true
			if v.Relation != "candidate_catalog_identifier" || v.Status != "candidate" {
				t.Fatalf("person promoted: %+v", v)
			}
		}
	}
	if !found || r.AcceptedIdentityLinks != 0 {
		t.Fatal("person was not retained as unverified candidate")
	}
}
func TestRejectRealCorpusProvenance(t *testing.T) {
	in := fixture(t)
	in.Provenance = "actual-local-corpus"
	if _, e := Evaluate(in); e == nil {
		t.Fatal("accepted private corpus in public tool")
	}
}

func TestDHTCannotSupplyCatalogAssertion(t *testing.T) {
	in := fixture(t)
	in.Observations[0].Identifiers = []Identifier{{Namespace: "imdb", Entity: "title", Value: "tt1234567", Basis: "typed_attribute"}}
	if _, e := Evaluate(in); e == nil {
		t.Fatal("DHT claim created title ID")
	}
}
func TestNoSourceLeakToOutput(t *testing.T) {
	in := fixture(t)
	r, e := Evaluate(in)
	if e != nil {
		t.Fatal(e)
	}
	bytes, _ := json.Marshal(r)
	for _, secret := range []string{"key=synthetic", "token=synthetic", "/entry/1", "https://"} {
		if strings.Contains(string(bytes), secret) {
			t.Fatalf("leaked raw source locator %q", secret)
		}
	}
}

func TestPrivateQueryTokensNotHashedIntoPublicLocator(t *testing.T) {
	a, e := locator("https://index.example.org/api?apikey=secret-one")
	if e != nil {
		t.Fatal(e)
	}
	b, e := locator("https://index.example.org/api?apikey=secret-two")
	if e != nil {
		t.Fatal(e)
	}
	if a != b {
		t.Fatal("public locator digest depends on secret credential")
	}
	c, e := locator("https://index.example.org/elsewhere?apikey=secret-two")
	if e != nil || c == a {
		t.Fatal("distinct safe paths collapsed")
	}
}
