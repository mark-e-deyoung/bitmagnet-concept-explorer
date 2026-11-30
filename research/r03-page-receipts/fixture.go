package pagereceipts

import "errors"

// FixtureProof is a comparison to an independently supplied complete ID set.
// UnobservedExpected is not an assertion of absence from a live corpus.
type FixtureProof struct {
	State                          string
	Unique, Duplicates, Expected   int
	UnobservedExpected, Unexpected int
}

// VerifyFixture strengthens Inspect's frozen-fixture condition with exact set
// agreement. A nil expected set is unknown; an explicit empty set is valid.
func VerifyFixture(pages []Page, expected []string) (FixtureProof, error) {
	if expected == nil || len(expected) > 10000 {
		return FixtureProof{}, errors.New("missing or oversized fixture oracle")
	}
	want := make(map[string]bool, len(expected))
	for _, id := range expected {
		if id == "" || want[id] {
			return FixtureProof{}, errors.New("invalid fixture oracle identity")
		}
		want[id] = true
	}
	u, d, state, err := Inspect(pages, true)
	if err != nil {
		return FixtureProof{}, err
	}
	result := FixtureProof{State: state, Unique: u, Duplicates: d, Expected: len(want)}
	seen := map[string]bool{}
	for _, page := range pages {
		for _, id := range page.IDs {
			seen[id] = true
		}
	}
	for id := range want {
		if !seen[id] {
			result.UnobservedExpected++
		}
	}
	for id := range seen {
		if !want[id] {
			result.Unexpected++
		}
	}
	if state == "fixture_complete" {
		result.State = "fixture_set_verified"
		if result.UnobservedExpected != 0 || result.Unexpected != 0 {
			result.State = "fixture_set_mismatch"
		}
	}
	return result, nil
}
