package ranking

import "testing"

func TestTieAndAbstention(t *testing.T) {
	j := map[string]bool{"alpha": true, "beta": false, "gamma": true}
	for _, ids := range [][]string{{"alpha", "beta", "gamma"}, {"beta", "alpha", "gamma"}} {
		lo, hi, total, returned, err := Score(j, ids, []int{9, 9, 0}, 1)
		if err != nil || lo != 0 || hi != 1 || total != 2 || returned != 1 {
			t.Fatalf("tie bounds: %d %d %d %d %v", lo, hi, total, returned, err)
		}
		lo, hi, total, returned, err = Score(j, ids, []int{9, 9, 0}, 3)
		if err != nil || lo != 1 || hi != 1 || total != 2 || returned != 2 {
			t.Fatalf("zero-score padding: %d %d %d %d %v", lo, hi, total, returned, err)
		}
	}
}

func TestRankingControls(t *testing.T) {
	j := map[string]bool{"a": true, "b": false}
	lo, hi, total, returned, err := Score(j, []string{"a", "b"}, []int{2, 1}, 1)
	if err != nil || lo != 1 || hi != 1 || total != 1 || returned != 1 {
		t.Fatal("perfect control")
	}
	lo, hi, total, returned, err = Score(j, []string{"a", "b"}, []int{0, 1}, 2)
	if err != nil || lo != 0 || hi != 0 || total != 1 || returned != 1 {
		t.Fatal("hard-negative control")
	}
	lo, hi, total, returned, err = Score(map[string]bool{"b": false}, []string{"b"}, []int{0}, 1)
	if err != nil || lo != 0 || hi != 0 || total != 0 || returned != 0 {
		t.Fatal("unanswerable abstention")
	}
	for _, ids := range [][]string{{"a", "a"}, {"a", "unknown"}} {
		if _, _, _, _, err := Score(j, ids, []int{0, 0}, 1); err == nil {
			t.Fatal("accepted invalid identity")
		}
	}
	if _, _, _, _, err := Score(j, []string{"a"}, []int{1}, 0); err == nil {
		t.Fatal("accepted invalid cutoff")
	}
}
