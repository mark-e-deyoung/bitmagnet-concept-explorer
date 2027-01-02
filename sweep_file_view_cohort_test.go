package main

import "testing"

func TestConceptViewFileCoverageUsesVisibleCohort(t *testing.T) {
	plan := SweepPlan{
		conceptRules:   []sweepConceptRule{{id: "fixture.keep", terms: []string{"keep"}}},
		FileInspection: &SweepFileOptions{ExpectedExtensions: []string{"pdf"}},
	}
	result := SweepResult{
		Plan: plan,
		Bitmagnet: &Execution{Results: []Observation{
			{InfoHash: "a", Title: "keep inspected"},
			{InfoHash: "b", Title: "other inspected"},
			{InfoHash: "c", Title: "keep omitted"},
			{InfoHash: "d", Title: "other omitted"},
		}},
		FileInspection: &SweepFileInspection{
			State: "complete", OmittedTorrents: 2,
			FormatCoverage: &FileFormatCoverage{ObservedInSample: 1, ObservedWithLiteralFilename: 1, ObservedWithNormalizedFilename: 1, NotObservedInSample: 1},
			Torrents: []TorrentFileInspection{
				{InfoHash: "a", State: "complete", ExpectedFormat: "not_observed_in_sample", Files: []SweepFile{{Path: "sample.txt", Extension: "txt"}}},
				{InfoHash: "b", State: "complete", ExpectedFormat: "observed_in_sample", Files: []SweepFile{{Path: "sample.pdf", Extension: "pdf", LiteralQueryIndexes: []int{0}, NormalizedFilenameQueryIndexes: []int{0}}}},
			},
		},
	}
	applySweepConceptView(&result, SweepRequest{ConceptView: &SweepConceptView{Include: []string{"fixture.keep"}}})
	view := result.FileInspection
	if len(result.Bitmagnet.Results) != 2 || len(view.Torrents) != 1 || view.OmittedTorrents != 1 {
		t.Fatalf("wrong visible cohort: %+v", view)
	}
	if *view.FormatCoverage != (FileFormatCoverage{NotObservedInSample: 1}) {
		t.Fatalf("filtered-out row contaminated visible coverage: %+v", view.FormatCoverage)
	}
	if view.CaptureSummary == nil || view.CaptureSummary.InspectedTorrents != 2 || view.CaptureSummary.OmittedTorrents != 2 ||
		*view.CaptureSummary.FormatCoverage != (FileFormatCoverage{ObservedInSample: 1, ObservedWithLiteralFilename: 1, ObservedWithNormalizedFilename: 1, NotObservedInSample: 1}) {
		t.Fatalf("capture provenance lost: %+v", view.CaptureSummary)
	}
}

func TestConceptViewEmptyCohortDoesNotEraseCaptureFailure(t *testing.T) {
	result := SweepResult{
		Plan:      SweepPlan{conceptRules: []sweepConceptRule{{id: "fixture.keep", terms: []string{"keep"}}}, FileInspection: &SweepFileOptions{ExpectedExtensions: []string{"pdf"}}},
		Bitmagnet: &Execution{Results: []Observation{{InfoHash: "a", Title: "other"}}},
		FileInspection: &SweepFileInspection{State: "partial", FormatCoverage: &FileFormatCoverage{Unknown: 1},
			Torrents: []TorrentFileInspection{{InfoHash: "a", State: "unavailable", ExpectedFormat: "unknown"}}},
	}
	applySweepConceptView(&result, SweepRequest{ConceptView: &SweepConceptView{Include: []string{"fixture.keep"}}})
	view := result.FileInspection
	if len(view.Torrents) != 0 || view.OmittedTorrents != 0 || *view.FormatCoverage != (FileFormatCoverage{}) ||
		view.State != "partial" || view.CaptureSummary == nil || view.CaptureSummary.FormatCoverage.Unknown != 1 {
		t.Fatalf("empty visible cohort hid failed capture: %+v", view)
	}
}
