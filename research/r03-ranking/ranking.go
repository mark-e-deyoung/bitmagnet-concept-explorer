// Package ranking is an offline synthetic evaluation oracle, not a retrieval engine.
package ranking

import (
	"errors"
	"sort"
)

// Score returns conservative and optimistic top-k relevant counts under ties.
// Nonpositive scores abstain. Every candidate must have a frozen judgment.
func Score(judgments map[string]bool, ids []string, scores []int, k int) (lower, upper, total, returned int, err error) {
	if k < 1 || k > 1000 || len(ids) != len(scores) || len(ids) > 10000 || len(judgments) == 0 || len(judgments) > 10000 {
		return 0, 0, 0, 0, errors.New("invalid evaluation bounds")
	}
	for id, relevant := range judgments {
		if id == "" {
			return 0, 0, 0, 0, errors.New("empty judgment identity")
		}
		if relevant {
			total++
		}
	}
	seen := map[string]bool{}
	order := make([]int, 0, len(ids))
	for i, id := range ids {
		if _, ok := judgments[id]; !ok || seen[id] {
			return 0, 0, 0, 0, errors.New("duplicate or unjudged candidate")
		}
		seen[id] = true
		if scores[i] > 0 {
			order = append(order, i)
		}
	}
	sort.Slice(order, func(i, j int) bool { return scores[order[i]] > scores[order[j]] })
	for start := 0; start < len(order) && start < k; {
		end := start + 1
		relevant := 0
		for end < len(order) && scores[order[end]] == scores[order[start]] {
			end++
		}
		for _, i := range order[start:end] {
			if judgments[ids[i]] {
				relevant++
			}
		}
		take := min(k-start, end-start)
		lower += max(0, take-(end-start-relevant))
		upper += min(take, relevant)
		returned += take
		start = end
	}
	return lower, upper, total, returned, nil
}
