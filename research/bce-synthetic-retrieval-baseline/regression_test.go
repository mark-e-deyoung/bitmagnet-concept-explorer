package main

import (
	"strings"
	"testing"
)

func TestRegressionNegativeFixtureHasNoRelevantConcept(t *testing.T) {
	f := load(t)
	for _, c := range f.Cases {
		if c.ID == "en-empty" {
			if len(c.Expected) != 0 {
				t.Fatalf("negative query rewards positive relevance: %v", c.Expected)
			}
			return
		}
	}
	t.Fatal("negative control missing")
}

func TestRegressionCombiningMarksPreserved(t *testing.T) {
	if normalize("ก่า") == normalize("ก้า") {
		t.Fatal("different Thai tone marks collapsed")
	}
	if !strings.ContainsRune(normalize("u\u0308ber"), '\u0308') {
		t.Fatal("German combining diaeresis removed")
	}
	if !strings.ContainsRune(normalize("カ\u3099"), '\u3099') {
		t.Fatal("Japanese combining dakuten removed")
	}
}

func TestRegressionRepeatedQueryTokenCannotBroadenMatch(t *testing.T) {
	if score("dht dht", "dht node") != 0 {
		t.Fatal("repeated query token bypassed single-token restriction")
	}
}

func TestRegressionLabelSequenceIsNotUnorderedContainment(t *testing.T) {
	if score("node dht", "dht node") != 0 {
		t.Fatal("different token sequences treated as an exact label")
	}
}

func TestRegressionRelevantAndForbiddenCannotOverlap(t *testing.T) {
	f := load(t)
	f.Cases[0].Forbidden = append(f.Cases[0].Forbidden, f.Cases[0].Expected[0])
	if _, err := Evaluate(f, "alias"); err == nil {
		t.Fatal("contradictory relevance and forbidden oracle accepted")
	}
}
