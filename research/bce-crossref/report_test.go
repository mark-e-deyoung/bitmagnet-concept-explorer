package main

import (
	"encoding/json"
	"os"
	"reflect"
	"testing"
)

func TestPinnedReportMatchesFixture(t *testing.T) {
	in := fixture(t)
	got, err := Evaluate(in)
	if err != nil {
		t.Fatal(err)
	}
	wantBytes, err := os.ReadFile("report.json")
	if err != nil {
		t.Fatal(err)
	}
	var want Report
	if err = json.Unmarshal(wantBytes, &want); err != nil {
		t.Fatal(err)
	}
	if !reflect.DeepEqual(got, want) {
		t.Fatal("retained report differs from current fixture evaluation")
	}
}
