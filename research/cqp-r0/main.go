// Command cqp-r0 is a public, offline, synthetic-only reference for a shared
// Concept Query Planner contract. It neither submits queries nor grants authority.
package main

import (
	"bytes"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"io"
	"os"
	"regexp"
	"slices"
	"sort"
	"strconv"
	"strings"
	"unicode"
	"unicode/utf8"
)

const (
	intentSchema = "cqp-intent-research-v1"
	planSchema   = "cqp-plan-research-v1"
	provenance   = "synthetic-no-source-claims"
)

var digestPattern = regexp.MustCompile(`^sha256:[0-9a-f]{64}$`)
var tokenPattern = regexp.MustCompile(`^[a-z][a-z0-9._:-]{0,95}$`)
var languagePattern = regexp.MustCompile(`^[a-z]{2,8}(-[a-z0-9]{2,8})*$`)
var scriptPattern = regexp.MustCompile(`^[A-Z][a-z]{3}$`)

type LexicalForm struct {
	Term          string `json:"term"`
	Language      string `json:"language"`
	Script        string `json:"script"`
	FormType      string `json:"form_type"`
	SourceRef     string `json:"source_ref"`
	CollisionRisk string `json:"collision_risk"`
}
type Clause struct {
	ID        string        `json:"id"`
	ConceptID string        `json:"concept_id"`
	Relation  string        `json:"relation"`
	Purpose   string        `json:"purpose"`
	Forms     []LexicalForm `json:"forms"`
}
type Target struct {
	ID           string   `json:"id"`
	MaxQueries   int      `json:"max_queries"`
	Capabilities []string `json:"capabilities"`
}
type Privacy struct {
	ExternalConsent            bool `json:"external_consent"`
	PublicQueryOnly            bool `json:"public_query_only"`
	ContainsPrivateIdentifiers bool `json:"contains_private_identifiers"`
	NoHitIsAbsence             bool `json:"no_hit_is_absence"`
}
type Intent struct {
	Schema           string   `json:"schema"`
	Provenance       string   `json:"provenance"`
	IntentID         string   `json:"intent_id"`
	ProjectionDigest string   `json:"projection_sha256"`
	Clauses          []Clause `json:"clauses"`
	Targets          []Target `json:"targets"`
	Privacy          Privacy  `json:"privacy"`
}
type Query struct {
	Target        string `json:"target"`
	ConceptID     string `json:"concept_id"`
	ClauseID      string `json:"clause_id"`
	Term          string `json:"term"`
	Language      string `json:"language"`
	Script        string `json:"script"`
	SourceRef     string `json:"source_ref"`
	CandidateOnly bool   `json:"candidate_only"`
}
type Plan struct {
	Schema              string   `json:"schema"`
	InputDigest         string   `json:"input_digest"`
	PlanDigest          string   `json:"plan_digest"`
	ProjectionDigest    string   `json:"projection_sha256"`
	Status              string   `json:"status"`
	ReadOnly            bool     `json:"read_only"`
	ExecutionAuthorized bool     `json:"execution_authorized"`
	CPEPromotion        bool     `json:"cpe_promotion"`
	Requests            []Query  `json:"requests"`
	Rejections          []string `json:"rejections"`
	Warnings            []string `json:"warnings"`
}

func parseStrict(raw []byte, v *Intent) error {
	if len(raw) == 0 || len(raw) > 65536 {
		return errors.New("input bytes out of bounds")
	}
	if !utf8.Valid(raw) {
		return errors.New("invalid UTF-8 input")
	}
	if err := validateEscapedScalars(raw); err != nil {
		return err
	}
	if err := rejectDuplicateKeys(raw); err != nil {
		return err
	}
	dec := json.NewDecoder(bytes.NewReader(raw))
	dec.DisallowUnknownFields()
	if err := dec.Decode(v); err != nil {
		return fmt.Errorf("invalid intent: %w", err)
	}
	var extra any
	if err := dec.Decode(&extra); err != io.EOF {
		return errors.New("trailing intent JSON")
	}
	return nil
}

// Go's JSON decoder replaces unpaired escaped UTF-16 surrogates with U+FFFD.
// Reject those lossy spellings before tokenization; retain valid pairs and
// literal escaped backslashes. The ordinary decoder still validates JSON grammar.
func validateEscapedScalars(raw []byte) error {
	inString := false
	for i := 0; i < len(raw); i++ {
		switch raw[i] {
		case '"':
			inString = !inString
		case '\\':
			if !inString {
				continue
			}
			i++
			if i >= len(raw) {
				return errors.New("truncated JSON escape")
			}
			if raw[i] != 'u' {
				continue
			}
			if i+4 >= len(raw) {
				return errors.New("truncated Unicode escape")
			}
			n, err := strconv.ParseUint(string(raw[i+1:i+5]), 16, 16)
			if err != nil {
				return errors.New("invalid Unicode escape")
			}
			i += 4
			if n >= 0xDC00 && n <= 0xDFFF {
				return errors.New("unpaired low surrogate")
			}
			if n < 0xD800 || n > 0xDBFF {
				continue
			}
			if i+6 >= len(raw) || raw[i+1] != '\\' || raw[i+2] != 'u' {
				return errors.New("unpaired high surrogate")
			}
			low, err := strconv.ParseUint(string(raw[i+3:i+7]), 16, 16)
			if err != nil || low < 0xDC00 || low > 0xDFFF {
				return errors.New("invalid low surrogate")
			}
			i += 6
		}
	}
	return nil
}

// Walk raw JSON tokens so duplicate keys fail closed at every nesting level.
func rejectDuplicateKeys(raw []byte) error {
	dec := json.NewDecoder(bytes.NewReader(raw))
	var walk func() error
	walk = func() error {
		tok, err := dec.Token()
		if err != nil {
			return err
		}
		d, ok := tok.(json.Delim)
		if !ok {
			return nil
		}
		switch d {
		case '{':
			seen := map[string]bool{}
			for dec.More() {
				k, e := dec.Token()
				if e != nil {
					return e
				}
				key, ok := k.(string)
				if !ok {
					return errors.New("nonstring object key")
				}
				// The v1 schema has exclusively lower ASCII snake-case field names.
				// Go JSON field matching otherwise accepts case-folded aliases.
				for _, r := range key {
					if !(r >= 'a' && r <= 'z' || r >= '0' && r <= '9' || r == '_') {
						return errors.New("noncanonical JSON object key")
					}
				}
				if seen[key] {
					return errors.New("duplicate JSON object key")
				}
				seen[key] = true
				if e := walk(); e != nil {
					return e
				}
			}
			end, e := dec.Token()
			if e != nil {
				return e
			}
			if end != json.Delim('}') {
				return errors.New("invalid JSON object end")
			}
		case '[':
			for dec.More() {
				if e := walk(); e != nil {
					return e
				}
			}
			end, e := dec.Token()
			if e != nil {
				return e
			}
			if end != json.Delim(']') {
				return errors.New("invalid JSON array end")
			}
		default:
			return errors.New("unexpected closing delimiter")
		}
		return nil
	}
	if err := walk(); err != nil {
		return err
	}
	if _, err := dec.Token(); err != io.EOF {
		return errors.New("trailing JSON tokens")
	}
	return nil
}
func meaningful(s string) bool {
	for _, r := range s {
		if unicode.IsLetter(r) || unicode.IsNumber(r) {
			return true
		}
	}
	return false
}
func cleanForm(f LexicalForm) (LexicalForm, error) {
	f.Term = strings.TrimSpace(f.Term)
	if !utf8.ValidString(f.Term) || len([]rune(f.Term)) > 160 || !meaningful(f.Term) {
		return f, errors.New("empty, invalid or nonidentifying lexical form")
	}
	for _, r := range f.Term {
		if unicode.IsControl(r) {
			return f, errors.New("control character in term")
		}
	}
	f.Language = strings.ToLower(f.Language)
	if !languagePattern.MatchString(f.Language) || !scriptPattern.MatchString(f.Script) || !digestPattern.MatchString(f.SourceRef) {
		return f, errors.New("invalid lexical language, script or provenance")
	}
	switch f.FormType {
	case "preferred_term", "alias", "transliteration", "phrase":
	default:
		return f, errors.New("unsupported lexicalization type")
	}
	switch f.CollisionRisk {
	case "low", "moderate", "high":
	default:
		return f, errors.New("invalid collision risk")
	}
	return f, nil
}
func normalizeIntent(input Intent) (Intent, error) {
	// A value copy of a struct is not a copy of its slice backing arrays.
	// Keep normalization private to this invocation, even on rejection.
	input.Clauses = slices.Clone(input.Clauses)
	for i := range input.Clauses {
		input.Clauses[i].Forms = slices.Clone(input.Clauses[i].Forms)
	}
	input.Targets = slices.Clone(input.Targets)
	for i := range input.Targets {
		input.Targets[i].Capabilities = slices.Clone(input.Targets[i].Capabilities)
	}
	if input.Schema != intentSchema || input.Provenance != provenance || !tokenPattern.MatchString(input.IntentID) || !digestPattern.MatchString(input.ProjectionDigest) {
		return Intent{}, errors.New("invalid synthetic intent authority or projection identity")
	}
	if len(input.Clauses) == 0 || len(input.Clauses) > 8 || len(input.Targets) == 0 || len(input.Targets) > 2 {
		return Intent{}, errors.New("intent shape out of bounds")
	}
	if input.Privacy.NoHitIsAbsence {
		return Intent{}, errors.New("a search miss cannot be semantic absence")
	}
	seenClause := map[string]bool{}
	for i := range input.Clauses {
		c := &input.Clauses[i]
		if !tokenPattern.MatchString(c.ID) || !tokenPattern.MatchString(c.ConceptID) || seenClause[c.ID] {
			return Intent{}, errors.New("invalid or repeated clause identity")
		}
		seenClause[c.ID] = true
		if c.Purpose != "candidate_retrieval" {
			return Intent{}, errors.New("unsupported clause purpose")
		}
		if c.Relation != "should" && c.Relation != "must" && c.Relation != "exclude" {
			return Intent{}, errors.New("unknown semantic relation")
		}
		if len(c.Forms) == 0 || len(c.Forms) > 16 {
			return Intent{}, errors.New("lexical fanout out of bounds")
		}
		seenForm := map[string]bool{}
		for j := range c.Forms {
			f, err := cleanForm(c.Forms[j])
			if err != nil {
				return Intent{}, err
			}
			c.Forms[j] = f
			key := f.Term + "\x00" + f.Language + "\x00" + f.Script + "\x00" + f.FormType
			if seenForm[key] {
				return Intent{}, errors.New("repeated lexical form in clause")
			}
			seenForm[key] = true
		}
		sort.Slice(c.Forms, func(i, j int) bool {
			a, b := c.Forms[i], c.Forms[j]
			return strings.Join([]string{a.Language, a.Script, a.Term, a.FormType, a.SourceRef}, "\x00") < strings.Join([]string{b.Language, b.Script, b.Term, b.FormType, b.SourceRef}, "\x00")
		})
	}
	sort.Slice(input.Clauses, func(i, j int) bool { return input.Clauses[i].ID < input.Clauses[j].ID })
	seenTarget := map[string]bool{}
	for i := range input.Targets {
		t := &input.Targets[i]
		if seenTarget[t.ID] {
			return Intent{}, errors.New("duplicate target")
		}
		seenTarget[t.ID] = true
		maxAllowed := 0
		switch t.ID {
		case "bitmagnet":
			maxAllowed = 12
		case "searxng":
			maxAllowed = 3
		default:
			return Intent{}, errors.New("unknown target")
		}
		if t.MaxQueries < 1 || t.MaxQueries > maxAllowed {
			return Intent{}, errors.New("target budget outside existing bounds")
		}
		caps := map[string]bool{}
		for _, cap := range t.Capabilities {
			if cap != "keyword_search" && cap != "unicode_query" && cap != "json_results" && cap != "language_selection" {
				return Intent{}, errors.New("unknown target capability")
			}
			if caps[cap] {
				return Intent{}, errors.New("repeated target capability")
			}
			caps[cap] = true
		}
		sort.Strings(t.Capabilities)
	}
	sort.Slice(input.Targets, func(i, j int) bool { return input.Targets[i].ID < input.Targets[j].ID })
	return input, nil
}
func Compile(in Intent) (Plan, error) {
	norm, err := normalizeIntent(in)
	if err != nil {
		return Plan{}, err
	}
	blob, _ := json.Marshal(norm)
	sum := sha256.Sum256(blob)
	out := Plan{Schema: planSchema, InputDigest: "sha256:" + hex.EncodeToString(sum[:]), ProjectionDigest: norm.ProjectionDigest, Status: "preview_not_authorized", ReadOnly: true, Requests: []Query{}, Rejections: []string{}, Warnings: []string{"Typed lexical forms are provisional retrieval candidates, not verified concept equivalence", "Input digest pins declarations only; no authenticated CPE or operator authority", "No-result, provider failure and truncated pages do not prove semantic absence"}}
	for _, c := range norm.Clauses {
		if c.Relation != "should" {
			out.Rejections = append(out.Rejections, "unsupported_relation:"+c.ID+":"+c.Relation)
		}
	}
	if len(out.Rejections) > 0 {
		out.Status = "blocked_unsupported_semantics"
	}
	for _, target := range norm.Targets {
		caps := map[string]bool{}
		for _, c := range target.Capabilities {
			caps[c] = true
		}
		if !caps["keyword_search"] || !caps["unicode_query"] || !caps["json_results"] {
			out.Rejections = append(out.Rejections, "capability_missing:"+target.ID)
			out.Status = "blocked_capability"
			continue
		}
		if target.ID == "searxng" && (!norm.Privacy.ExternalConsent || !norm.Privacy.PublicQueryOnly || norm.Privacy.ContainsPrivateIdentifiers) {
			out.Rejections = append(out.Rejections, "external_admission_missing:searxng")
			out.Status = "blocked_external"
			continue
		}
		if !caps["language_selection"] && target.ID == "searxng" {
			out.Rejections = append(out.Rejections, "language_selection_unqualified:searxng")
			out.Status = "blocked_capability"
			continue
		}
		for _, c := range norm.Clauses {
			for _, f := range c.Forms {
				if f.CollisionRisk == "high" {
					out.Rejections = append(out.Rejections, "high_collision_review:"+c.ID+":"+f.Language)
					out.Status = "review_required"
					continue
				}
				out.Requests = append(out.Requests, Query{Target: target.ID, ConceptID: c.ConceptID, ClauseID: c.ID, Term: f.Term, Language: f.Language, Script: f.Script, SourceRef: f.SourceRef, CandidateOnly: true})
			}
		}
		count := 0
		for _, q := range out.Requests {
			if q.Target == target.ID {
				count++
			}
		}
		if count > target.MaxQueries {
			out.Rejections = append(out.Rejections, fmt.Sprintf("budget_exceeded:%s:%d>%d", target.ID, count, target.MaxQueries))
			out.Status = "blocked_budget"
		}
	}
	sort.Slice(out.Requests, func(i, j int) bool {
		a, b := out.Requests[i], out.Requests[j]
		return strings.Join([]string{a.Target, a.ClauseID, a.Language, a.Script, a.Term, a.ConceptID}, "\x00") < strings.Join([]string{b.Target, b.ClauseID, b.Language, b.Script, b.Term, b.ConceptID}, "\x00")
	})
	sort.Strings(out.Rejections)
	// Fail closed, don't output a partially executable-looking plan under any rejection.
	if len(out.Rejections) > 0 {
		out.Requests = []Query{}
		out.Status = "blocked_requires_review"
	}
	canonical := out
	canonical.PlanDigest = ""
	p, _ := json.Marshal(canonical)
	hash := sha256.Sum256(p)
	out.PlanDigest = "sha256:" + hex.EncodeToString(hash[:])
	return out, nil
}
func run() error {
	file := flag.String("input", "fixture.json", "public synthetic intent fixture")
	flag.Parse()
	raw, err := os.ReadFile(*file)
	if err != nil {
		return err
	}
	var in Intent
	if err = parseStrict(raw, &in); err != nil {
		return err
	}
	out, err := Compile(in)
	if err != nil {
		return err
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	return enc.Encode(out)
}
func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, err)
		os.Exit(2)
	}
}
