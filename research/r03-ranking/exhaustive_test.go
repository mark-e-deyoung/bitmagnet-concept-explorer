package ranking

import "testing"

// Exhaustive independent oracle enumerates all valid orderings, not the
// implementation's tie-group arithmetic. Integer scores are synthetic.
func TestExhaustiveTieOracle(t *testing.T) {
	ids := []string{"a", "b", "c", "d"}
	var perms [][]int
	var visit func([]int, [4]bool)
	visit = func(prefix []int, used [4]bool) {
		if len(prefix) == len(ids) {
			perms = append(perms, append([]int(nil), prefix...))
			return
		}
		for i := range ids {
			if !used[i] {
				next := used
				next[i] = true
				visit(append(prefix, i), next)
			}
		}
	}
	visit(nil, [4]bool{})
	cases := 0
	for mask := 0; mask < 16; mask++ {
		judgments := map[string]bool{}
		total := 0
		for i, id := range ids {
			judgments[id] = mask&(1<<i) != 0
			if judgments[id] {
				total++
			}
		}
		for encoded := 0; encoded < 81; encoded++ {
			n := encoded
			scores := make([]int, len(ids))
			for i := range scores {
				scores[i] = n % 3
				n /= 3
			}
			for k := 1; k <= 4; k++ {
				low, high, returned, valid := 5, -1, -1, 0
				for _, perm := range perms {
					ordered := true
					for i := 1; i < len(perm); i++ {
						if scores[perm[i-1]] < scores[perm[i]] {
							ordered = false
						}
					}
					if !ordered {
						continue
					}
					count, taken := 0, 0
					for _, i := range perm {
						if scores[i] <= 0 || taken == k {
							break
						}
						taken++
						if judgments[ids[i]] {
							count++
						}
					}
					if returned != -1 && returned != taken {
						t.Fatal("reference ordering changed returned count")
					}
					returned = taken
					if count < low {
						low = count
					}
					if count > high {
						high = count
					}
					valid++
				}
				a, b, c, d, err := Score(judgments, ids, scores, k)
				if valid == 0 || err != nil || a != low || b != high || c != total || d != returned {
					t.Fatalf("mask=%d scores=%v k=%d got %d/%d/%d/%d %v expected %d/%d/%d/%d", mask, scores, k, a, b, c, d, err, low, high, total, returned)
				}
				cases++
			}
		}
	}
	if cases != 5184 {
		t.Fatalf("unexpected oracle count: %d", cases)
	}
	t.Logf("independent exhaustive oracle: %d comparisons", cases)
}
