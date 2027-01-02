package main

import "strings"

// Bindings describe the source records represented by one bounded transport
// query. They are local plan evidence, not provider parameters or accepted
// sense identities. SourceOrdinal is the zero-based lexicalization position
// within the pinned concept; source_kind distinguishes labels/direct inputs.
type SweepQueryBinding struct {
	SourceKind     string `json:"source_kind"`
	SourceTerm     string `json:"source_term"`
	SearchTerm     string `json:"search_term"`
	SourceLanguage string `json:"source_language"`
	ConceptID      string `json:"concept_id,omitempty"`
	Provenance     string `json:"provenance"`
	SourceOrdinal  int    `json:"source_ordinal"`
}

func newSweepBoundQuery(term, language, concept, provenance, kind, source, sourceLanguage string, ordinal int) SweepQuery {
	return SweepQuery{
		Term: term, Language: language, ConceptID: concept, Provenance: provenance,
		Bindings: []SweepQueryBinding{{
			SourceKind: kind, SourceTerm: source, SearchTerm: term, SourceLanguage: sourceLanguage,
			ConceptID: concept, Provenance: provenance, SourceOrdinal: ordinal,
		}},
	}
}

// A transport duplicate is not an assertion of semantic equivalence. Retain
// each original binding and abstain from a singular legacy concept target on
// conflict. This also keeps external suggestions from inheriting one arbitrary
// concept when the same query represents multiple concepts.
func mergeSweepBindings(dst *SweepQuery, duplicate SweepQuery) {
	dst.Bindings = append(dst.Bindings, duplicate.Bindings...)
	if dst.ConceptID != duplicate.ConceptID {
		dst.ConceptID = ""
	}
}

// This is plan coverage, not execution or provider capability evidence.
// Bitmagnet has no locale filter: its count is queries with an exact lexical
// binding, not locale-specific searches. No fallback from regional/script tags
// is inferred, and "und" cannot claim provider locale coverage.
type SweepLocaleCoverage struct {
	RequestedLanguage      string `json:"requested_language"`
	MatchingBindings       int    `json:"matching_bindings"`
	BitmagnetEligibleTerms int    `json:"bitmagnet_eligible_terms"`
	BitmagnetBoundQueries  int    `json:"bitmagnet_bound_queries"`
	BitmagnetState         string `json:"bitmagnet_state"`
	SearxngEligibleTerms   int    `json:"searxng_eligible_terms"`
	SearxngPlannedQueries  int    `json:"searxng_planned_queries"`
	SearxngState           string `json:"searxng_state"`
}

func bindingMatchesLocale(binding SweepQueryBinding, lang string) bool {
	return binding.SourceKind == "preview-lexicalization" && strings.ToLower(binding.SourceLanguage) == lang
}

func sweepLocaleCoverage(requested []string, forms, eligibleForms []SweepQuery, plan SweepPlan) []SweepLocaleCoverage {
	coverage := make([]SweepLocaleCoverage, 0, len(requested))
	for _, raw := range requested {
		lang := strings.ToLower(strings.TrimSpace(raw))
		row := SweepLocaleCoverage{RequestedLanguage: lang, BitmagnetState: "no_exact_lexicalization", SearxngState: "no_exact_lexicalization"}
		localEligible := map[string]bool{}
		eligible := map[string]bool{}
		for _, form := range forms {
			for _, b := range form.Bindings {
				if bindingMatchesLocale(b, lang) {
					row.MatchingBindings++
				}
			}
		}
		for _, form := range eligibleForms {
			for _, b := range form.Bindings {
				if !bindingMatchesLocale(b, lang) {
					continue
				}
				term := strings.TrimSpace(form.Term)
				localEligible[strings.ToLower(term)] = true
				if lang != "und" && safeExternalSweepTerm(term) {
					eligible[strings.ToLower(term)] = true
				}
			}
		}
		row.BitmagnetEligibleTerms = len(localEligible)
		row.SearxngEligibleTerms = len(eligible)
		for _, query := range plan.Bitmagnet {
			for _, b := range query.Bindings {
				if bindingMatchesLocale(b, lang) {
					row.BitmagnetBoundQueries++
					break
				}
			}
		}
		if row.MatchingBindings > 0 {
			switch {
			case row.BitmagnetEligibleTerms == 0:
				row.BitmagnetState = "no_eligible_term"
			case row.BitmagnetBoundQueries == 0:
				row.BitmagnetState = "omitted_budget"
			case row.BitmagnetBoundQueries < row.BitmagnetEligibleTerms:
				row.BitmagnetState = "partially_planned_unscoped"
			default:
				row.BitmagnetState = "planned_unscoped"
			}
		}
		for _, query := range plan.Searxng {
			if query.Language == lang && lang != "und" {
				row.SearxngPlannedQueries++
			}
		}
		switch {
		case !plan.ExternalAdmitted:
			row.SearxngState = "disabled"
		case lang == "und":
			row.SearxngState = "unscoped_language"
		case row.MatchingBindings == 0:
			row.SearxngState = "no_exact_lexicalization"
		case row.SearxngEligibleTerms == 0:
			row.SearxngState = "no_eligible_term"
		case row.SearxngPlannedQueries == 0:
			row.SearxngState = "omitted_budget"
		case row.SearxngPlannedQueries < row.SearxngEligibleTerms:
			row.SearxngState = "partially_planned"
		default:
			row.SearxngState = "planned"
		}
		coverage = append(coverage, row)
	}
	return coverage
}
