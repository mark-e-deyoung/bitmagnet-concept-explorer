package main

import (
	"errors"
	"sort"
)

type SweepConceptView struct {
	Include []string `json:"include,omitempty"`
	Exclude []string `json:"exclude,omitempty"`
}

type sweepConceptRule struct {
	id    string
	terms []string
}

func sweepConceptIDs(req SweepRequest) ([]string, error) {
	if req.ConceptView == nil && req.GroupBy != "concept" {
		return nil, nil
	}
	var ids []string
	include := map[string]bool{}
	if req.ConceptView != nil {
		for _, id := range req.ConceptView.Include {
			if include[id] {
				return nil, errors.New("duplicate included concept")
			}
			include[id] = true
			ids = append(ids, id)
		}
		exclude := map[string]bool{}
		for _, id := range req.ConceptView.Exclude {
			if include[id] || exclude[id] {
				return nil, errors.New("concept inclusion and exclusion must be disjoint and unique")
			}
			exclude[id] = true
			ids = append(ids, id)
		}
	}
	if req.GroupBy == "concept" {
		for _, id := range req.ConceptIDs {
			if !contains(ids, id) {
				ids = append(ids, id)
			}
		}
		if len(ids) == 0 {
			return nil, errors.New("select concepts to group by concept")
		}
	}
	if len(ids) > 8 {
		return nil, errors.New("select up to eight concepts for the result view")
	}
	return ids, nil
}

func addSweepConceptRules(plan *SweepPlan, ids []string, catalog ConceptCatalog) error {
	for _, id := range ids {
		found := false
		for _, node := range catalog.Concepts {
			if node.ID != id {
				continue
			}
			found = true
			terms := []string{normalizeFileText(node.Label)}
			for _, lex := range node.Lexicalizations {
				terms = append(terms, normalizeFileText(lex.Term))
			}
			plan.conceptRules = append(plan.conceptRules, sweepConceptRule{id: id, terms: terms})
			break
		}
		if !found {
			return errors.New("result-view concept not found in pinned preview")
		}
	}
	return nil
}

func matchedSweepConcepts(text string, rules []sweepConceptRule) []string {
	text = normalizeFileText(text)
	var ids []string
	for _, rule := range rules {
		if len(matchFileTerms(text, rule.terms)) > 0 {
			ids = append(ids, rule.id)
		}
	}
	return ids
}

func keepSweepConcepts(matches []string, view *SweepConceptView) bool {
	if view == nil {
		return true
	}
	for _, id := range view.Exclude {
		if contains(matches, id) {
			return false
		}
	}
	return includesOne(matches, view.Include)
}

func conceptGroups(matches [][]string) []ResultGroup {
	counts := map[string]int{}
	for _, ids := range matches {
		if len(ids) == 0 {
			counts["unknown"]++
		}
		for _, id := range ids {
			counts[id]++
		}
	}
	groups := make([]ResultGroup, 0, len(counts))
	for id, count := range counts {
		groups = append(groups, ResultGroup{Key: id, Count: count})
	}
	sort.Slice(groups, func(i, j int) bool {
		if groups[i].Count != groups[j].Count {
			return groups[i].Count > groups[j].Count
		}
		return groups[i].Key < groups[j].Key
	})
	return groups
}

func applySweepConceptView(result *SweepResult, request SweepRequest) {
	rules := result.Plan.conceptRules
	if len(rules) == 0 {
		return
	}
	fileMatches := map[string][]string{}
	if result.FileInspection != nil {
		for i := range result.FileInspection.Torrents {
			torrent := &result.FileInspection.Torrents[i]
			for j := range torrent.Files {
				file := &torrent.Files[j]
				file.MatchedConceptIDs = matchedSweepConcepts(file.Path, rules)
				for _, id := range file.MatchedConceptIDs {
					if !contains(fileMatches[torrent.InfoHash], id) {
						fileMatches[torrent.InfoHash] = append(fileMatches[torrent.InfoHash], id)
					}
				}
			}
		}
	}
	if result.Bitmagnet != nil {
		var matches [][]string
		kept := result.Bitmagnet.Results[:0]
		keptHashes := map[string]bool{}
		for _, row := range result.Bitmagnet.Results {
			row.MatchedConceptIDs = matchedSweepConcepts(row.Title, rules)
			for _, id := range fileMatches[row.InfoHash] {
				if !contains(row.MatchedConceptIDs, id) {
					row.MatchedConceptIDs = append(row.MatchedConceptIDs, id)
				}
			}
			if keepSweepConcepts(row.MatchedConceptIDs, request.ConceptView) {
				kept = append(kept, row)
				keptHashes[row.InfoHash] = true
				matches = append(matches, row.MatchedConceptIDs)
			}
		}
		result.Bitmagnet.Results = kept
		result.Bitmagnet.AfterFilters = len(kept)
		if request.GroupBy == "concept" {
			result.Bitmagnet.Groups = conceptGroups(matches)
		} else if request.GroupBy != "" {
			_, result.Bitmagnet.Groups = viewResults(kept, Request{Filters: request.Filters, GroupBy: request.GroupBy})
		}
		if result.FileInspection != nil && request.ConceptView != nil {
			inspection := result.FileInspection
			// Preserve the original acquisition summary before projecting the view.
			if inspection.CaptureSummary == nil {
				inspection.CaptureSummary = &SweepFileCaptureSummary{
					FormatCoverage: inspection.FormatCoverage, State: inspection.State,
					InspectedTorrents: len(inspection.Torrents), OmittedTorrents: inspection.OmittedTorrents,
				}
			}
			files := inspection.Torrents[:0]
			for _, torrent := range result.FileInspection.Torrents {
				if keptHashes[torrent.InfoHash] {
					files = append(files, torrent)
				}
			}
			inspection.Torrents = files
			inspection.OmittedTorrents = max(0, len(kept)-len(files))
			// State still describes the actual capture; view filtering must not
			// hide acquisition failures or imply omitted rows were inspected.
			if inspection.FormatCoverage != nil && result.Plan.FileInspection != nil {
				inspection.FormatCoverage = summarizeFileFormatCoverage(files, result.Plan.FileInspection.ExpectedExtensions)
			}
		}
	}
	var matches [][]string
	for i := range result.External {
		batch := &result.External[i]
		kept := batch.Hits[:0]
		for _, hit := range batch.Hits {
			hit.MatchedConceptIDs = matchedSweepConcepts(hit.Title, rules)
			if keepSweepConcepts(hit.MatchedConceptIDs, request.ConceptView) {
				kept = append(kept, hit)
				matches = append(matches, hit.MatchedConceptIDs)
			}
		}
		batch.Hits = kept
	}
	if request.GroupBy == "concept" {
		result.ExternalConceptGroups = conceptGroups(matches)
	}
}
