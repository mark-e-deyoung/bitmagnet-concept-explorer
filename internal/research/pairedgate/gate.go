// Package pairedgate evaluates frozen synthetic tasks, not semantic authority.
package pairedgate

import (
	"errors"
	"fmt"
	"sort"
)

// Case is fixed before either arm executes. Expected is the oracle status.
type Case struct {
	ID, Audience, Locale, Expected string
}
type Outcome struct {
	ID, Status string
	Steps      int
}
type Report struct {
	Cases, BaselineCorrect, CandidateCorrect, Gains, Regressions int
	BaselineSteps, CandidateSteps                                int
	Disposition                                                  string
	RegressedIDs                                                 []string
}

func validStatus(s string) bool {
	switch s {
	case "complete", "empty", "partial", "failed", "refused":
		return true
	}
	return false
}

// Compare refuses incomplete or incomparable arms. A faster wrong answer cannot win.
// This diagnostic does not establish relevance, accessibility, or human preference.
func Compare(cases []Case, baseline, candidate []Outcome) (Report, error) {
	var result Report
	if len(cases) == 0 || len(cases) > 1000 {
		return result, errors.New("invalid case count")
	}
	index := make(map[string]Case, len(cases))
	for _, c := range cases {
		if c.ID == "" || index[c.ID].ID != "" || !validStatus(c.Expected) {
			return Report{}, errors.New("invalid or duplicate case")
		}
		switch c.Audience {
		case "human", "automation", "agent":
		default:
			return Report{}, errors.New("invalid audience")
		}
		if c.Locale == "" {
			return Report{}, errors.New("missing locale")
		}
		index[c.ID] = c
	}
	load := func(rows []Outcome) (map[string]Outcome, error) {
		if len(rows) != len(index) {
			return nil, errors.New("incomplete arm")
		}
		m := make(map[string]Outcome, len(rows))
		for _, o := range rows {
			if index[o.ID].ID == "" || m[o.ID].ID != "" || !validStatus(o.Status) || o.Steps < 0 || o.Steps > 100000 {
				return nil, fmt.Errorf("invalid outcome for %q", o.ID)
			}
			m[o.ID] = o
		}
		return m, nil
	}
	a, err := load(baseline)
	if err != nil {
		return Report{}, err
	}
	b, err := load(candidate)
	if err != nil {
		return Report{}, err
	}
	result.Cases = len(cases)
	result.RegressedIDs = []string{}
	for _, c := range cases {
		ac, bc := a[c.ID].Status == c.Expected, b[c.ID].Status == c.Expected
		if ac {
			result.BaselineCorrect++
		}
		if bc {
			result.CandidateCorrect++
		}
		if !ac && bc {
			result.Gains++
		}
		if ac && !bc {
			result.Regressions++
			result.RegressedIDs = append(result.RegressedIDs, c.ID)
		}
		result.BaselineSteps += a[c.ID].Steps
		result.CandidateSteps += b[c.ID].Steps
	}
	sort.Strings(result.RegressedIDs)
	switch {
	case result.Regressions > 0:
		result.Disposition = "reject-regression"
	case result.Gains > 0:
		result.Disposition = "candidate-for-review"
	default:
		result.Disposition = "no-correctness-gain"
	}
	return result, nil
}
