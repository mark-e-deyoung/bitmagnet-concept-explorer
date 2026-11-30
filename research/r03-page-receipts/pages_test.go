package pagereceipts

import "testing"

func flag(v bool) *bool { return &v }

func TestTerminalDoesNotProveCompleteness(t *testing.T) {
	p := []Page{{Offset: 0, Limit: 1, IDs: []string{"a"}, Next: flag(true)}, {Offset: 1, Limit: 1, IDs: []string{"b"}, Next: flag(false)}}
	for _, frozen := range []bool{false, true} {
		u, d, s, err := Inspect(p, frozen)
		want := "terminal_unproven"
		if frozen {
			want = "fixture_complete"
		}
		if err != nil || u != 2 || d != 0 || s != want {
			t.Fatalf("got %d %d %s %v", u, d, s, err)
		}
	}
	p[1].IDs = []string{"a"}
	u, d, s, err := Inspect(p, true)
	if err != nil || u != 1 || d != 1 || s != "terminal_unproven" {
		t.Fatal("duplicate must prevent completeness")
	}
}

func TestPageFailureAndBounds(t *testing.T) {
	first := Page{Offset: 0, Limit: 1, IDs: []string{"a"}, Next: flag(true)}
	_, _, s, err := Inspect([]Page{first, {Offset: 1, Limit: 1, Failed: true}}, true)
	if err != nil || s != "partial" {
		t.Fatal("partial failure lost")
	}
	_, _, s, err = Inspect([]Page{{Offset: 0, Limit: 1, Failed: true}}, true)
	if err != nil || s != "failed" {
		t.Fatal("initial failure lost")
	}
	_, _, s, err = Inspect([]Page{{Offset: 0, Limit: 1, Next: flag(false)}}, true)
	if err != nil || s != "fixture_complete" {
		t.Fatal("true empty lost")
	}
	_, _, s, err = Inspect([]Page{{Offset: 0, Limit: 1}}, true)
	if err != nil || s != "partial" {
		t.Fatal("unknown boundary lost")
	}
	if _, _, _, err := Inspect([]Page{first, {Offset: 3, Limit: 1, Next: flag(false)}}, true); err == nil {
		t.Fatal("accepted offset gap")
	}
	if _, _, _, err := Inspect([]Page{{Offset: 0, Limit: 1, Next: flag(false)}, {Offset: 1, Limit: 1, Next: flag(false)}}, true); err == nil {
		t.Fatal("accepted page after terminal")
	}
	_, _, s, err = Inspect([]Page{{Offset: 0, Limit: 2, IDs: []string{"a"}, Next: flag(true)}, {Offset: 2, Limit: 2, Next: flag(false)}}, true)
	if err != nil || s != "partial" {
		t.Fatal("short nonterminal page must be partial")
	}
}
