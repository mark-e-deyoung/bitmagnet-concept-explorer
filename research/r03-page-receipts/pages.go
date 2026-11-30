// Package pagereceipts reduces bounded synthetic page evidence without asserting live snapshot isolation.
package pagereceipts

import "errors"

type Page struct {
	Offset int
	Limit  int
	IDs    []string
	Next   *bool
	Failed bool
}

// Inspect validates one ordered traversal starting at offset zero. Frozen is an
// independently supplied fixture condition, never inferred from a terminal page.
func Inspect(pages []Page, frozen bool) (unique, duplicates int, state string, err error) {
	if len(pages) == 0 || len(pages) > 1000 {
		return 0, 0, "", errors.New("invalid page count")
	}
	offset := 0
	seen := map[string]bool{}
	uncertain := false
	for i, p := range pages {
		if p.Offset != offset || p.Limit < 1 || p.Limit > 1000 || len(p.IDs) > p.Limit {
			return 0, 0, "", errors.New("invalid page sequence or bounds")
		}
		if p.Failed {
			if len(p.IDs) != 0 || p.Next != nil || i != len(pages)-1 {
				return 0, 0, "", errors.New("invalid failed page")
			}
			if unique == 0 {
				return unique, duplicates, "failed", nil
			}
			return unique, duplicates, "partial", nil
		}
		for _, id := range p.IDs {
			if id == "" {
				return 0, 0, "", errors.New("empty identity")
			}
			if seen[id] {
				duplicates++
			} else {
				seen[id] = true
				unique++
			}
		}
		if p.Next == nil || (p.Next != nil && !*p.Next) {
			if i != len(pages)-1 {
				return 0, 0, "", errors.New("pages after terminal or unknown boundary")
			}
			if p.Next == nil || uncertain {
				return unique, duplicates, "partial", nil
			}
			if frozen && duplicates == 0 {
				return unique, duplicates, "fixture_complete", nil
			}
			return unique, duplicates, "terminal_unproven", nil
		}
		if len(p.IDs) != p.Limit {
			uncertain = true
		}
		offset += p.Limit
	}
	return unique, duplicates, "partial", nil
}
