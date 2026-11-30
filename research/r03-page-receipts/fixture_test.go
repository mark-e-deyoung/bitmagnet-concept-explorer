package pagereceipts

import "testing"

func TestFixtureOracleExactSet(t *testing.T) {
	p := []Page{{Offset: 0, Limit: 1, IDs: []string{"a"}, Next: flag(true)}, {Offset: 1, Limit: 1, IDs: []string{"b"}, Next: flag(false)}}
	tests := []struct {
		name    string
		want    []string
		state   string
		missing int
		extra   int
	}{
		{"exact", []string{"b", "a"}, "fixture_set_verified", 0, 0},
		{"same count wrong identity", []string{"a", "c"}, "fixture_set_mismatch", 1, 1},
		{"missing row", []string{"a", "b", "c"}, "fixture_set_mismatch", 1, 0},
		{"extra row", []string{"a"}, "fixture_set_mismatch", 0, 1},
	}
	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			r, err := VerifyFixture(p, tc.want)
			if err != nil || r.State != tc.state || r.UnobservedExpected != tc.missing || r.Unexpected != tc.extra {
				t.Fatalf("proof: %+v %v", r, err)
			}
		})
	}
}

func TestFixtureOracleRefusals(t *testing.T) {
	p := []Page{{Offset: 0, Limit: 1, Next: flag(false)}}
	for _, invalid := range [][]string{nil, {"a", "a"}, {""}} {
		if _, err := VerifyFixture(p, invalid); err == nil {
			t.Fatal("accepted invalid oracle")
		}
	}
	r, err := VerifyFixture(p, []string{})
	if err != nil || r.State != "fixture_set_verified" {
		t.Fatalf("explicit empty: %+v %v", r, err)
	}
	p = []Page{{Offset: 0, Limit: 1, IDs: []string{"a"}, Next: flag(true)}, {Offset: 1, Limit: 1, Failed: true}}
	r, err = VerifyFixture(p, []string{"a"})
	if err != nil || r.State != "partial" {
		t.Fatalf("complete set cannot hide failed transport: %+v %v", r, err)
	}
	p = []Page{{Offset: 0, Limit: 1, IDs: []string{"a"}, Next: flag(true)}, {Offset: 1, Limit: 1, IDs: []string{"a"}, Next: flag(false)}}
	r, err = VerifyFixture(p, []string{"a"})
	if err != nil || r.State != "terminal_unproven" || r.Duplicates != 1 {
		t.Fatalf("exact set cannot hide duplicate: %+v %v", r, err)
	}
}
