// Command bce-bakeoff performs deterministic offline synthetic label comparisons.
package main

import (
	"encoding/json"
	"flag"
	"fmt"
	"os"
	"sort"
	"strings"
	"unicode"
)

const fixtureSchema = "bce-synthetic-retrieval-v2"

type Concept struct {
	ID          string              `json:"id"`
	Labels      map[string][]string `json:"labels"`
	Description string              `json:"description"`
}

type Case struct {
	ID        string   `json:"id"`
	Kind      string   `json:"kind"`
	Language  string   `json:"language"`
	Query     string   `json:"query"`
	Expected  []string `json:"expected"`
	Forbidden []string `json:"forbidden"`
}

type Fixture struct {
	Schema     string    `json:"schema"`
	Provenance string    `json:"provenance"`
	Concepts   []Concept `json:"concepts"`
	Cases      []Case    `json:"cases"`
}

type CaseResult struct {
	ID                string   `json:"id"`
	Kind              string   `json:"kind"`
	Language          string   `json:"language"`
	Query             string   `json:"query"`
	Retrieved         []string `json:"retrieved"`
	Hits              int      `json:"hits"`
	FalseEquivalences int      `json:"false_equivalences"`
	Abstained         bool     `json:"abstained"`
}

type Report struct {
	Mode                             string            `json:"mode"`
	Cases                            int               `json:"cases"`
	AnswerableCases                  int               `json:"answerable_cases"`
	UnanswerableCases                int               `json:"unanswerable_cases"`
	RecallAt3                        *float64          `json:"recall_at_3"`
	PrecisionAt3                     *float64          `json:"precision_at_3"`
	PrecisionAmongReturnedAt3        *float64          `json:"precision_among_returned_at_3"`
	RetrievedCountAt3                int               `json:"retrieved_count_at_3"`
	TruePositiveCountAt3             int               `json:"true_positive_count_at_3"`
	AnswerableAbstentions            int               `json:"answerable_abstentions"`
	UnanswerableCorrectAbstentions   int               `json:"unanswerable_correct_abstentions"`
	UnanswerableFalsePositiveCases   int               `json:"unanswerable_false_positive_cases"`
	UnanswerableFalsePositiveResults int               `json:"unanswerable_false_positive_results"`
	UnanswerableAccuracyAt3          *float64          `json:"unanswerable_accuracy_at_3"`
	FalseEquivalences                int               `json:"false_equivalences"`
	MetricDefinitions                map[string]string `json:"metric_definitions"`
	Normalization                    string            `json:"normalization"`
	Matching                         string            `json:"matching"`
	JudgmentProvenance               string            `json:"judgment_provenance"`
	Details                          []CaseResult      `json:"details"`
}

// normalize preserves combining marks. It deliberately does not implement NFC,
// NFKC, full Unicode case folding, transliteration or language-specific segmentation.
func normalize(s string) string {
	return strings.ToLower(strings.Join(strings.FieldsFunc(s, func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsNumber(r) && !unicode.IsMark(r)
	}), " "))
}

func terms(s string) []string {
	return strings.Fields(normalize(s))
}

// score requires the whole normalized token sequence to equal a stored label.
// A repeated token, reordered phrase or extra token cannot broaden the match.
func score(q, label string) int {
	nq, nl := normalize(q), normalize(label)
	if nq == "" || nq != nl {
		return 0
	}
	return 100 + len(strings.Fields(nq))
}

func retrieve(f Fixture, c Case, mode string) []string {
	type ranked struct {
		id    string
		score int
	}
	rs := []ranked{}
	for _, concept := range f.Concepts {
		best := 0
		labels := concept.Labels[c.Language]
		if mode == "literal" && len(labels) > 0 {
			labels = labels[:1]
		}
		for _, label := range labels {
			if candidate := score(c.Query, label); candidate > best {
				best = candidate
			}
		}
		if best > 0 {
			rs = append(rs, ranked{concept.ID, best})
		}
	}
	sort.Slice(rs, func(i, j int) bool {
		if rs[i].score != rs[j].score {
			return rs[i].score > rs[j].score
		}
		return rs[i].id < rs[j].id
	})
	out := []string{}
	for i, result := range rs {
		if i == 3 {
			break
		}
		out = append(out, result.id)
	}
	return out
}

func contains(values []string, s string) bool {
	for _, value := range values {
		if value == s {
			return true
		}
	}
	return false
}

func validate(f Fixture) error {
	if f.Schema != fixtureSchema || f.Provenance != "synthetic-no-source-claims" {
		return fmt.Errorf("fixture must declare v2 synthetic schema and provenance")
	}
	if len(f.Cases) == 0 || len(f.Concepts) == 0 {
		return fmt.Errorf("empty fixture")
	}
	ids := map[string]bool{}
	for _, concept := range f.Concepts {
		if strings.TrimSpace(concept.ID) == "" || ids[concept.ID] {
			return fmt.Errorf("missing/duplicate concept ID")
		}
		ids[concept.ID] = true
	}
	caseIDs := map[string]bool{}
	for _, c := range f.Cases {
		if strings.TrimSpace(c.ID) == "" || caseIDs[c.ID] || strings.TrimSpace(c.Language) == "" || normalize(c.Query) == "" {
			return fmt.Errorf("invalid or duplicate case")
		}
		caseIDs[c.ID] = true
		switch c.Kind {
		case "answerable":
			if len(c.Expected) == 0 {
				return fmt.Errorf("answerable case %q has no relevant concepts", c.ID)
			}
		case "unanswerable":
			if len(c.Expected) != 0 {
				return fmt.Errorf("unanswerable case %q has positive relevance", c.ID)
			}
		default:
			return fmt.Errorf("case %q requires an explicit answerability kind", c.ID)
		}
		seen := map[string]bool{}
		for _, x := range append(append([]string{}, c.Expected...), c.Forbidden...) {
			if !ids[x] {
				return fmt.Errorf("case %q unknown concept %q", c.ID, x)
			}
			if seen[x] {
				return fmt.Errorf("case %q duplicate or contradictory judgment %q", c.ID, x)
			}
			seen[x] = true
		}
	}
	return nil
}

func ratio(numerator float64, denominator int) *float64 {
	if denominator == 0 {
		return nil
	}
	value := numerator / float64(denominator)
	return &value
}

func Evaluate(f Fixture, mode string) (Report, error) {
	if mode != "literal" && mode != "alias" {
		return Report{}, fmt.Errorf("unsupported mode %q", mode)
	}
	if err := validate(f); err != nil {
		return Report{}, err
	}
	r := Report{
		Mode: mode, Cases: len(f.Cases), Details: []CaseResult{},
		Normalization:      "Unicode lowercase; preserve letters, numbers and combining marks; no NFC/NFKC or script segmentation",
		Matching:           "exact normalized token sequence against language-scoped labels",
		JudgmentProvenance: f.Provenance,
		MetricDefinitions: map[string]string{
			"recall_at_3":                   "macro mean over answerable cases; null when none",
			"precision_at_3":                "macro mean of hits/3 over answerable cases; null when none",
			"precision_among_returned_at_3": "all relevant hits / all returned results, including unanswerable-case false positives; null when no results",
			"unanswerable_accuracy_at_3":    "unanswerable cases with zero returned results / unanswerable cases; null when none",
		},
	}
	recallSum, precisionSum := 0.0, 0.0
	for _, c := range f.Cases {
		got := retrieve(f, c, mode)
		d := CaseResult{ID: c.ID, Kind: c.Kind, Language: c.Language, Query: c.Query, Retrieved: got, Abstained: len(got) == 0}
		for _, id := range got {
			if contains(c.Expected, id) {
				d.Hits++
			}
			if contains(c.Forbidden, id) {
				d.FalseEquivalences++
			}
		}
		if c.Kind == "answerable" {
			r.AnswerableCases++
			recallSum += float64(d.Hits) / float64(len(c.Expected))
			precisionSum += float64(d.Hits) / 3.0
			if d.Abstained {
				r.AnswerableAbstentions++
			}
		} else {
			r.UnanswerableCases++
			if d.Abstained {
				r.UnanswerableCorrectAbstentions++
			} else {
				r.UnanswerableFalsePositiveCases++
				r.UnanswerableFalsePositiveResults += len(got)
			}
		}
		r.RetrievedCountAt3 += len(got)
		r.TruePositiveCountAt3 += d.Hits
		r.FalseEquivalences += d.FalseEquivalences
		r.Details = append(r.Details, d)
	}
	r.RecallAt3 = ratio(recallSum, r.AnswerableCases)
	r.PrecisionAt3 = ratio(precisionSum, r.AnswerableCases)
	r.PrecisionAmongReturnedAt3 = ratio(float64(r.TruePositiveCountAt3), r.RetrievedCountAt3)
	r.UnanswerableAccuracyAt3 = ratio(float64(r.UnanswerableCorrectAbstentions), r.UnanswerableCases)
	return r, nil
}

func main() {
	path := flag.String("fixture", "fixture.json", "v2 synthetic fixture path")
	flag.Parse()
	b, err := os.ReadFile(*path)
	if err != nil {
		fatal(err)
	}
	var f Fixture
	if err = json.Unmarshal(b, &f); err != nil {
		fatal(err)
	}
	results := []Report{}
	for _, mode := range []string{"literal", "alias"} {
		r, err := Evaluate(f, mode)
		if err != nil {
			fatal(err)
		}
		results = append(results, r)
	}
	enc := json.NewEncoder(os.Stdout)
	enc.SetIndent("", "  ")
	if err := enc.Encode(results); err != nil {
		fatal(err)
	}
}

func fatal(err error) {
	fmt.Fprintln(os.Stderr, err)
	os.Exit(1)
}
