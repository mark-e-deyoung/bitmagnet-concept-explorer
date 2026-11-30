package pairedgate

import (
	"reflect"
	"testing"
)

func TestPairedGate(t *testing.T) {
	cases := []Case{
		{"en-empty", "human", "en", "empty"},
		{"de-partial", "automation", "de", "partial"},
		{"th-refusal", "agent", "th", "refused"},
		{"th-failure", "human", "th", "failed"},
	}
	a := []Outcome{{"en-empty", "empty", 3}, {"de-partial", "empty", 2}, {"th-refusal", "refused", 1}, {"th-failure", "failed", 2}}
	b := []Outcome{{"en-empty", "empty", 2}, {"de-partial", "partial", 3}, {"th-refusal", "refused", 1}, {"th-failure", "failed", 2}}
	got, err := Compare(cases, a, b)
	if err != nil || got.Disposition != "candidate-for-review" || got.Gains != 1 || got.Regressions != 0 || got.CandidateCorrect != 4 {
		t.Fatalf("unexpected report: %+v %v", got, err)
	}
	replay, err := Compare(cases, a, []Outcome{b[3], b[1], b[0], b[2]})
	if err != nil || !reflect.DeepEqual(got, replay) {
		t.Fatal("unstable replay", replay, err)
	}
	b[2].Status = "complete"
	got, err = Compare(cases, a, b)
	if err != nil || got.Disposition != "reject-regression" || got.Regressions != 1 {
		t.Fatalf("unsafe regression accepted: %+v %v", got, err)
	}
}
func TestInvalidArms(t *testing.T) {
	cases := []Case{{"a", "agent", "en", "empty"}, {"b", "human", "de", "failed"}}
	valid := []Outcome{{"a", "empty", 1}, {"b", "failed", 1}}
	for _, bad := range [][]Outcome{
		valid[:1],
		{valid[0], valid[0]},
		{valid[0], {"unknown", "failed", 1}},
		{valid[0], {"b", "unknown", 1}},
		{valid[0], {"b", "failed", -1}},
	} {
		if _, err := Compare(cases, valid, bad); err == nil {
			t.Fatalf("accepted invalid arm: %+v", bad)
		}
	}
	if _, err := Compare([]Case{cases[0], cases[0]}, valid, valid); err == nil {
		t.Fatal("accepted duplicate case")
	}
}
