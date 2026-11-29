package main

import "testing"

// Exact lexical matching must never treat two strings with zero normalized
// letters/digits as an asserted title relationship.
func TestEmptyNormalizedTitlesCannotMatch(t *testing.T) {
	c := Catalog{Kind: "movie", Title: "!!!"}
	r := Row{Kind: "movie", Title: "???"}
	if got := titleScore(r, c); got != 0 {
		t.Fatalf("non-identifying titles yielded score %d", got)
	}
	c = Catalog{Kind: "movie", Title: "Actual Title", Also: []string{"!!!"}}
	if got := titleScore(r, c); got != 0 {
		t.Fatalf("non-identifying alias yielded score %d", got)
	}
}

// Repeated truth links must not silently inflate recall denominators.
func TestDuplicateGoldWorkForRowRefused(t *testing.T) {
	f, g, _, _ := loadFixtures(t)
	index := -1
	for i, item := range g.Truth {
		if len(item.Works) > 0 {
			index = i
			break
		}
	}
	if index < 0 {
		t.Fatal("fixture has no answerable row")
	}
	g.Truth[index].Works = append(g.Truth[index].Works, g.Truth[index].Works[0])
	if err := validateGold(f, g); err == nil {
		t.Fatal("duplicate gold work link was accepted")
	}
}

// Duplicate catalog IDs within one entry do not represent independent sources.
// The registry must reject these instead of inventing a collision.
func TestDuplicateCatalogIDWithinWorkRefused(t *testing.T) {
	f, _, _, _ := loadFixtures(t)
	if len(f.Catalog) == 0 || len(f.Catalog[0].IDs) == 0 {
		t.Fatal("missing registry ID fixture")
	}
	f.Catalog[0].IDs = append(f.Catalog[0].IDs, f.Catalog[0].IDs[0])
	f.Catalog[0].ClaimDigest = claimHash(f.Catalog[0])
	if err := validate(f); err == nil {
		t.Fatal("duplicate catalog identifier was accepted")
	}
}
