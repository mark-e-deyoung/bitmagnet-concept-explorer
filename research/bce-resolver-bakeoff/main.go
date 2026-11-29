// Command bce-resolver-bakeoff evaluates three offline, synthetic-only
// information-hash-to-catalog candidate strategies against a frozen holdout.
// No BitTorrent, web, catalog, model or provider connections are made.
package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"regexp"
	"sort"
	"strings"
	"unicode"
)

const fixtureSchema = "bce-resolver-bakeoff-fixture-v1"
const goldSchema = "bce-resolver-bakeoff-gold-v1"
const reportSchema = "bce-resolver-bakeoff-report-v1"
const synthetic = "synthetic-no-source-claims"

type Row struct {
	ID           string   `json:"id"`
	Kind         string   `json:"kind"`
	Title        string   `json:"title"`
	Year         int      `json:"year"`
	Language     string   `json:"language"`
	FileShape    string   `json:"file_shape"`
	PrimaryID    string   `json:"primary_id,omitempty"`
	AttributeIDs []string `json:"attribute_ids,omitempty"`
	Bundle       bool     `json:"bundle,omitempty"`
}
type Catalog struct {
	Work           string   `json:"work"`
	Kind           string   `json:"kind"`
	Title          string   `json:"title"`
	Also           []string `json:"alternate_titles,omitempty"`
	Year           int      `json:"year"`
	Language       string   `json:"language"`
	FileShape      string   `json:"file_shape"`
	IDs            []string `json:"ids"`
	SourceFamily   string   `json:"source_family"`
	SourceRevision string   `json:"source_revision"`
	License        string   `json:"license"`
	ClaimDigest    string   `json:"claim_sha256"`
}
type Fixture struct {
	Schema     string    `json:"schema"`
	Provenance string    `json:"provenance"`
	Rows       []Row     `json:"rows"`
	Catalog    []Catalog `json:"catalog"`
}
type Truth struct {
	ID    string   `json:"id"`
	Works []string `json:"works"`
}
type Gold struct {
	Schema     string  `json:"schema"`
	Provenance string  `json:"provenance"`
	Truth      []Truth `json:"truth"`
}
type Candidate struct {
	Work     string `json:"work"`
	State    string `json:"state"`
	Basis    string `json:"basis"`
	Evidence string `json:"evidence"`
	Score    int    `json:"score,omitempty"`
}
type RowResult struct {
	ID         string      `json:"id"`
	Candidates []Candidate `json:"candidates"`
	State      string      `json:"state"`
}
type ArmReport struct {
	Arm                    string      `json:"arm"`
	Rows                   int         `json:"rows"`
	TruthLinks             int         `json:"truth_links"`
	TrueCandidates         int         `json:"true_candidates"`
	FalseCandidates        int         `json:"false_candidates"`
	CandidateRecall        float64     `json:"candidate_recall"`
	PrecisionAmongReturned float64     `json:"precision_among_returned"`
	Abstentions            int         `json:"abstentions"`
	HeldRows               int         `json:"held_rows"`
	ExactEvidenceSupported int         `json:"exact_evidence_supported"`
	ConflictedRows         int         `json:"conflicted_rows"`
	AutomaticPromotions    int         `json:"automatic_promotions"`
	ProviderRequests       int         `json:"provider_requests"`
	RowsDetail             []RowResult `json:"row_details"`
}
type Report struct {
	Schema          string      `json:"schema"`
	Provenance      string      `json:"provenance"`
	FixtureSHA256   string      `json:"fixture_sha256"`
	GoldSHA256      string      `json:"gold_sha256"`
	RegistryEntries int         `json:"registry_entries"`
	FrozenRows      int         `json:"frozen_rows"`
	EvaluationScope string      `json:"evaluation_scope"`
	Arms            []ArmReport `json:"arms"`
}

var typedID = regexp.MustCompile(`^(imdb:(?:title:tt|person:nm)[0-9]{7,}|tmdb:(?:movie|tv|person):[1-9][0-9]*|isbn:edition:97[89][0-9]{10}|doi:(?:work|dataset):10\.[0-9]{4,9}/[a-z0-9][a-z0-9.()/_:-]*|musicbrainz:(?:work|recording|release|release-group|artist):[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|github:release:[a-z0-9_-]+/[a-z0-9_-]+@[a-z0-9._-]+|igdb:game:[1-9][0-9]*)$`)

func normalizeID(s string) (string, error) {
	v := strings.TrimSpace(strings.ToLower(s))
	if !typedID.MatchString(v) {
		return "", fmt.Errorf("invalid or unscoped identifier %q", s)
	}
	if strings.HasPrefix(v, "isbn:edition:") {
		s := strings.TrimPrefix(v, "isbn:edition:")
		sum := 0
		for i := 0; i < 12; i++ {
			w := 1
			if i%2 == 1 {
				w = 3
			}
			sum += w * int(s[i]-'0')
		}
		if (10-sum%10)%10 != int(s[12]-'0') {
			return "", errors.New("ISBN checksum mismatch")
		}
	}
	return v, nil
}
func normalizeText(s string) string {
	return strings.Join(strings.FieldsFunc(strings.ToLower(s), func(r rune) bool { return !unicode.IsLetter(r) && !unicode.IsNumber(r) && !unicode.IsMark(r) }), " ")
}
func claimBytes(c Catalog) []byte {
	// The retained digest binds the synthetic registry evidence to the declared IDs,
	// work identity, type, title, year and provider scope. It is NOT a live source receipt.
	ids := append([]string(nil), c.IDs...)
	sort.Strings(ids)
	return []byte(strings.Join([]string{c.Work, c.Kind, c.Title, strings.Join(c.Also, ","), fmt.Sprint(c.Year), c.Language, c.FileShape, c.SourceFamily, c.SourceRevision, strings.Join(ids, ",")}, "\n"))
}
func claimHash(c Catalog) string {
	h := sha256.Sum256(claimBytes(c))
	return "sha256:" + hex.EncodeToString(h[:])
}
func validate(f Fixture) error {
	if f.Schema != fixtureSchema || f.Provenance != synthetic {
		return errors.New("fixture must declare synthetic-only scope")
	}
	if len(f.Rows) == 0 || len(f.Rows) > 64 || len(f.Catalog) == 0 || len(f.Catalog) > 64 {
		return errors.New("fixture bounds violated")
	}
	known := map[string]bool{}
	for _, c := range f.Catalog {
		if c.Work == "" || known[c.Work] || len(c.IDs) == 0 || c.Title == "" || c.Kind == "" {
			return errors.New("duplicate or incomplete registry work")
		}
		known[c.Work] = true
		if c.SourceFamily == "" || c.SourceRevision == "" || c.License != "synthetic" || c.ClaimDigest != claimHash(c) {
			return fmt.Errorf("unverified registry snapshot for %s", c.Work)
		}
		seenRegistryIDs := map[string]bool{}
		for _, id := range c.IDs {
			key, err := normalizeID(id)
			if err != nil {
				return err
			}
			if seenRegistryIDs[key] {
				return fmt.Errorf("duplicate catalog identifier within %s", c.Work)
			}
			seenRegistryIDs[key] = true
		}
	}
	observed := map[string]bool{}
	for _, r := range f.Rows {
		if r.ID == "" || observed[r.ID] || r.Kind == "" || r.Title == "" {
			return errors.New("duplicate or invalid row")
		}
		observed[r.ID] = true
		for _, id := range append(append([]string{}, r.AttributeIDs...), r.PrimaryID) {
			if id != "" {
				if _, err := normalizeID(id); err != nil {
					return fmt.Errorf("row %s: %w", r.ID, err)
				}
			}
		}
	}
	return nil
}
func validateGold(f Fixture, g Gold) error {
	if g.Schema != goldSchema || g.Provenance != synthetic || len(g.Truth) != len(f.Rows) {
		return errors.New("gold not in matching synthetic scope")
	}
	available := map[string]bool{}
	rows := map[string]bool{}
	for _, c := range f.Catalog {
		available[c.Work] = true
	}
	for _, r := range f.Rows {
		rows[r.ID] = true
	}
	seen := map[string]bool{}
	for _, t := range g.Truth {
		if !rows[t.ID] || seen[t.ID] {
			return errors.New("unknown or duplicate gold row")
		}
		seen[t.ID] = true
		seenWorks := map[string]bool{}
		for _, w := range t.Works {
			if !available[w] {
				return errors.New("gold work absent from fixture registry")
			}
			if seenWorks[w] {
				return errors.New("duplicate gold work link")
			}
			seenWorks[w] = true
		}
	}
	return nil
}
func candidatesFromNative(r Row, f Fixture) RowResult {
	out := RowResult{ID: r.ID, Candidates: []Candidate{}, State: "abstained"}
	if r.PrimaryID == "" {
		return out
	}
	id, _ := normalizeID(r.PrimaryID)
	// Native exact identifiers are not automatically promoted. Registry lookup is
	// deliberately NOT used in this arm: a typed ID is just an asserted key.
	out.Candidates = append(out.Candidates, Candidate{Work: id, State: "candidate", Basis: "bitmagnet_primary_identifier", Evidence: "native:typed-field"})
	out.State = "candidate"
	return out
}
func registryIndex(f Fixture) map[string][]Catalog {
	m := map[string][]Catalog{}
	for _, c := range f.Catalog {
		for _, id := range c.IDs {
			key, _ := normalizeID(id)
			m[key] = append(m[key], c)
		}
	}
	return m
}
func registryCandidates(r Row, f Fixture) RowResult {
	out := RowResult{ID: r.ID, Candidates: []Candidate{}, State: "abstained"}
	ix := registryIndex(f)
	allIDs := append([]string{}, r.AttributeIDs...)
	if r.PrimaryID != "" {
		allIDs = append(allIDs, r.PrimaryID)
	}
	found := map[string]Catalog{}
	duplicateID := false
	for _, v := range allIDs {
		key, _ := normalizeID(v)
		hits := ix[key]
		if len(hits) > 1 {
			duplicateID = true
		}
		for _, c := range hits {
			found[c.Work] = c
		}
	}
	if len(found) == 0 {
		return out
	}
	works := make([]string, 0, len(found))
	for w := range found {
		works = append(works, w)
	}
	sort.Strings(works)
	conflict := duplicateID || (len(works) > 1 && !r.Bundle)
	// A valid external ID can still be attached to the *wrong* torrent.
	// Explicit kind/year disagreement must never become a "supported" match.
	disagreement := false
	for _, w := range works {
		c := found[w]
		if r.Kind != c.Kind || (r.Year != 0 && c.Year != 0 && r.Year != c.Year) {
			disagreement = true
		}
	}
	for _, w := range works {
		c := found[w]
		st := "evidence_supported_candidate"
		if conflict || r.Bundle || disagreement {
			st = "held"
		}
		out.Candidates = append(out.Candidates, Candidate{Work: w, State: st, Basis: "source_stamped_exact_crosswalk", Evidence: c.SourceFamily + "@" + c.SourceRevision})
	}
	if conflict {
		out.State = "conflict_hold"
	} else if disagreement {
		out.State = "metadata_disagreement_hold"
	} else if r.Bundle {
		out.State = "bundle_hold"
	} else {
		out.State = "exact_source_candidate"
	}
	return out
}
func titleScore(r Row, c Catalog) int {
	if r.Kind != c.Kind {
		return 0
	}
	s := 0
	n := normalizeText(r.Title)
	if n == "" {
		return 0
	}
	canonical := normalizeText(c.Title)
	if canonical != "" && n == canonical {
		s = 8
	} else {
		for _, a := range c.Also {
			alias := normalizeText(a)
			if alias != "" && n == alias {
				s = 7
				break
			}
		}
	}
	if s == 0 {
		return 0
	}
	if r.Year != 0 && c.Year != 0 {
		if r.Year != c.Year {
			return 0
		}
		s += 3
	}
	if r.Language != "" && r.Language == c.Language {
		s++
	}
	if r.FileShape != "" && r.FileShape == c.FileShape {
		s += 2
	}
	return s
}
func combinedCandidates(r Row, f Fixture) RowResult {
	out := registryCandidates(r, f)
	if out.State == "exact_source_candidate" || out.State == "bundle_hold" {
		return out
	}
	if out.State == "conflict_hold" || out.State == "metadata_disagreement_hold" {
		return out
	}
	scores := map[string]int{}
	works := map[string]Catalog{}
	for _, c := range f.Catalog {
		if s := titleScore(r, c); s > 0 {
			scores[c.Work] = s
			works[c.Work] = c
		}
	}
	type pair struct {
		work  string
		score int
	}
	ordered := []pair{}
	for w, s := range scores {
		ordered = append(ordered, pair{w, s})
	}
	sort.Slice(ordered, func(i, j int) bool {
		if ordered[i].score != ordered[j].score {
			return ordered[i].score > ordered[j].score
		}
		return ordered[i].work < ordered[j].work
	})
	if len(ordered) > 3 {
		ordered = ordered[:3]
	}
	for _, v := range ordered {
		c := works[v.work]
		out.Candidates = append(out.Candidates, Candidate{Work: v.work, State: "held", Basis: "title_year_language_fileshape", Evidence: c.SourceFamily + "@" + c.SourceRevision, Score: v.score})
	}
	if len(out.Candidates) > 0 {
		out.State = "heuristic_hold"
	}
	return out
}
func resolve(f Fixture, mode string) ([]RowResult, error) {
	if err := validate(f); err != nil {
		return nil, err
	}
	if mode != "native" && mode != "crosswalk" && mode != "hybrid" {
		return nil, errors.New("unsupported resolver arm")
	}
	out := make([]RowResult, 0, len(f.Rows))
	for _, r := range f.Rows {
		switch mode {
		case "native":
			out = append(out, candidatesFromNative(r, f))
		case "crosswalk":
			out = append(out, registryCandidates(r, f))
		case "hybrid":
			out = append(out, combinedCandidates(r, f))
		}
	}
	return out, nil
}
func evaluateArm(f Fixture, g Gold, mode string) (ArmReport, error) {
	rows, err := resolve(f, mode)
	if err != nil {
		return ArmReport{}, err
	}
	truth := map[string]map[string]bool{}
	for _, t := range g.Truth {
		truth[t.ID] = map[string]bool{}
		for _, w := range t.Works {
			truth[t.ID][w] = true
		}
	}
	ix := registryIndex(f)
	out := ArmReport{Arm: mode, Rows: len(rows), RowsDetail: rows}
	for _, row := range rows {
		t := truth[row.ID]
		out.TruthLinks += len(t)
		if len(row.Candidates) == 0 {
			out.Abstentions++
		}
		if strings.Contains(row.State, "hold") {
			out.HeldRows++
		}
		if row.State == "conflict_hold" {
			out.ConflictedRows++
		}
		found := map[string]bool{}
		for _, c := range row.Candidates {
			if c.State == "evidence_supported_candidate" {
				out.ExactEvidenceSupported++
			}
			if mode == "native" {
				// Native ID is assessed against frozen truth *only after the
				// resolver has returned*, never to guide resolution.
				hits := ix[c.Work]
				for _, hit := range hits {
					if t[hit.Work] {
						found[hit.Work] = true
					}
				}
				if len(hits) == 0 {
					out.FalseCandidates++
				} else {
					any := false
					for _, hit := range hits {
						if t[hit.Work] {
							any = true
						}
					}
					if !any {
						out.FalseCandidates++
					}
				}
			} else if t[c.Work] {
				found[c.Work] = true
			} else {
				out.FalseCandidates++
			}
		}
		out.TrueCandidates += len(found)
	}
	if out.TruthLinks > 0 {
		out.CandidateRecall = float64(out.TrueCandidates) / float64(out.TruthLinks)
	}
	total := out.TrueCandidates + out.FalseCandidates
	if total > 0 {
		out.PrecisionAmongReturned = float64(out.TrueCandidates) / float64(total)
	}
	return out, nil
}
func bakeoff(f Fixture, g Gold, fx, gl []byte) (Report, error) {
	if err := validate(f); err != nil {
		return Report{}, err
	}
	if err := validateGold(f, g); err != nil {
		return Report{}, err
	}
	fh := sha256.Sum256(fx)
	gh := sha256.Sum256(gl)
	report := Report{Schema: reportSchema, Provenance: synthetic, FixtureSHA256: "sha256:" + hex.EncodeToString(fh[:]), GoldSHA256: "sha256:" + hex.EncodeToString(gh[:]), RegistryEntries: len(f.Catalog), FrozenRows: len(f.Rows), EvaluationScope: "synthetic diagnostics only, no real provider claims or canonical CPE mutation", Arms: []ArmReport{}}
	for _, m := range []string{"native", "crosswalk", "hybrid"} {
		r, err := evaluateArm(f, g, m)
		if err != nil {
			return Report{}, err
		}
		report.Arms = append(report.Arms, r)
	}
	return report, nil
}
func readFixture(path string, dst any) ([]byte, error) {
	b, e := os.ReadFile(path)
	if e != nil {
		return nil, e
	}
	if len(b) > 1<<20 {
		return nil, errors.New("fixture too large")
	}
	dec := json.NewDecoder(strings.NewReader(string(b)))
	dec.DisallowUnknownFields()
	if err := dec.Decode(dst); err != nil {
		return nil, err
	}
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		return nil, errors.New("trailing JSON content")
	}
	return b, nil
}
func main() {
	source := flag.String("fixture", "fixture.json", "synthetic observations and mock registry")
	gold := flag.String("gold", "gold.json", "frozen synthetic gold, scoring only")
	flag.Parse()
	var f Fixture
	fx, e := readFixture(*source, &f)
	if e != nil {
		fatal(e)
	}
	var g Gold
	gl, e := readFixture(*gold, &g)
	if e != nil {
		fatal(e)
	}
	out, e := bakeoff(f, g, fx, gl)
	if e != nil {
		fatal(e)
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	if e := enc.Encode(out); e != nil {
		fatal(e)
	}
}
func fatal(err error) { fmt.Fprintln(os.Stderr, err); os.Exit(1) }
