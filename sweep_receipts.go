package main

// Sweep receipts describe the bounded acquisition before a result view filters
// it. QueryIndex references the corresponding source array in the returned
// plan, not an external identifier. No receipt proves provider fan-out,
// semantic presence/absence, or full-corpus coverage.
type SweepQueryReceipt struct {
	Source              string `json:"source"`
	QueryIndex          int    `json:"query_index"`
	Status              string `json:"status"`
	ResultState         string `json:"result_state,omitempty"`
	Reason              string `json:"reason,omitempty"`
	Returned            *int   `json:"returned,omitempty"`
	HasNextPage         *bool  `json:"has_next_page,omitempty"`
	RelayRequestStarted *bool  `json:"relay_request_started,omitempty"`
	ResponseRecords     *int   `json:"response_records,omitempty"`
	RejectedRecords     *int   `json:"rejected_records,omitempty"`
	UnexaminedRecords   *int   `json:"unexamined_records,omitempty"`
	UpstreamCoverage    string `json:"upstream_coverage,omitempty"`
}

type SweepFileStageReceipt struct {
	State               string `json:"state"`
	SelectedTorrents    int    `json:"selected_torrents"`
	OmittedTorrents     int    `json:"omitted_torrents"`
	AcceptedListings    int    `json:"accepted_listings"`
	EmptyListings       int    `json:"empty_listings"`
	CappedListings      int    `json:"capped_listings"`
	PartialListings     int    `json:"partial_listings"`
	UnavailableListings int    `json:"unavailable_listings"`
	CapturedFiles       int    `json:"captured_files"`
}

type SweepExecutionCoverage struct {
	Version           string                 `json:"version"`
	Queries           []SweepQueryReceipt    `json:"queries"`
	Files             *SweepFileStageReceipt `json:"files,omitempty"`
	PlannedQueries    int                    `json:"planned_queries"`
	AcceptedQueries   int                    `json:"accepted_queries"`
	FailedQueries     int                    `json:"failed_queries"`
	NotStartedQueries int                    `json:"not_started_queries"`
	NotReachedQueries int                    `json:"not_reached_queries"`
	UnknownQueries    int                    `json:"unknown_queries"`
	EmptyQueries      int                    `json:"empty_queries"`
	CappedQueries     int                    `json:"capped_queries"`
}

func sweepInt(v int) *int { return &v }

func sweepBool(v bool) *bool { return &v }

func newSweepExecutionCoverage(plan SweepPlan) SweepExecutionCoverage {
	out := SweepExecutionCoverage{
		Version: "sweep-execution-coverage-v1",
		Queries: make([]SweepQueryReceipt, 0, len(plan.Bitmagnet)+len(plan.Searxng)),
	}
	for i := range plan.Bitmagnet {
		out.Queries = append(out.Queries, SweepQueryReceipt{Source: "bitmagnet", QueryIndex: i, Status: "unknown"})
	}
	for i := range plan.Searxng {
		out.Queries = append(out.Queries, SweepQueryReceipt{Source: "searxng", QueryIndex: i, Status: "not_reached", UpstreamCoverage: externalUpstreamCoverageUnattested})
	}
	out.PlannedQueries = len(out.Queries)
	return out
}

func recordBitmagnetSweepReceipts(result *SweepResult) {
	for i, query := range result.Plan.Bitmagnet {
		receipt := &result.ExecutionCoverage.Queries[i]
		if result.Bitmagnet == nil {
			receipt.Status, receipt.Reason = "not_started", "bitmagnet_preflight_failed"
			continue
		}
		track := "concept"
		if i == 0 {
			track = "direct"
		}
		for _, row := range result.Bitmagnet.Coverage {
			if row.Term != query.Term || row.Track != track {
				continue
			}
			receipt.Status, receipt.ResultState = "accepted", "hits"
			receipt.Returned, receipt.HasNextPage = sweepInt(row.Returned), row.HasNextPage
			receipt.ResponseRecords = sweepInt(row.ResponseRecords)
			receipt.RejectedRecords = sweepInt(row.RejectedRecords)
			switch {
			case row.HasNextPage != nil && *row.HasNextPage:
				receipt.ResultState = "capped"
			case row.RejectedRecords > 0:
				receipt.ResultState = "filtered"
			case row.HasNextPage == nil:
				receipt.ResultState = "pagination_unknown"
			case row.Returned == 0:
				receipt.ResultState = "empty"
			}
			break
		}
		for _, row := range result.Bitmagnet.TermFailures {
			if row.Term != query.Term || row.Track != track {
				continue
			}
			if receipt.Status == "accepted" {
				// Conflicting acquisition evidence is not a successful receipt.
				receipt.Status, receipt.Reason = "unknown", "conflicting_term_receipts"
				receipt.Returned, receipt.HasNextPage, receipt.ResultState = nil, nil, ""
				receipt.ResponseRecords, receipt.RejectedRecords = nil, nil
				break
			}
			receipt.Status, receipt.Reason = "failed", row.Reason
			if row.Reason == "cancelled_before_admission" || row.Reason == "cancelled_before_upstream_admission" {
				receipt.Status = "not_started"
			}
			break
		}
	}
}

func recordSearxngSweepReceipt(result *SweepResult, index int, packet SearXNGResearchEnvelope, err error) {
	receipt := &result.ExecutionCoverage.Queries[len(result.Plan.Bitmagnet)+index]
	receipt.RelayRequestStarted = sweepBool(packet.RequestStarted)
	if err != nil {
		receipt.Status, receipt.Reason = "failed", "relay_response_not_accepted"
		if !packet.RequestStarted {
			receipt.Status, receipt.Reason = "not_started", "relay_request_not_started"
		}
		return
	}
	receipt.Status, receipt.ResultState = "accepted", "hits"
	receipt.Returned = sweepInt(len(packet.Hits))
	receipt.ResponseRecords = sweepInt(packet.ResponseRecords)
	receipt.RejectedRecords = sweepInt(packet.RejectedRecords)
	receipt.UnexaminedRecords = sweepInt(packet.UnexaminedRecords)
	switch {
	case packet.UnexaminedRecords > 0:
		receipt.ResultState = "capped"
	case packet.RejectedRecords > 0:
		receipt.ResultState = "filtered"
	case len(packet.Hits) == 0:
		receipt.ResultState = "empty"
	}
	// UpstreamCoverage remains unattested even for accepted hits or zero relay rows.
}

func finalizeSweepExecutionCoverage(result *SweepResult) {
	coverage := &result.ExecutionCoverage
	for _, row := range coverage.Queries {
		switch row.Status {
		case "accepted":
			coverage.AcceptedQueries++
			if row.ResultState == "empty" {
				coverage.EmptyQueries++
			}
			if row.ResultState == "capped" {
				coverage.CappedQueries++
			}
		case "failed":
			coverage.FailedQueries++
		case "not_started":
			coverage.NotStartedQueries++
		case "not_reached":
			coverage.NotReachedQueries++
		default:
			coverage.UnknownQueries++
		}
	}
	fileFailure := false
	if inspection := result.FileInspection; inspection != nil {
		file := &SweepFileStageReceipt{
			State: inspection.State, SelectedTorrents: len(inspection.Torrents),
			OmittedTorrents: inspection.OmittedTorrents,
		}
		for _, torrent := range inspection.Torrents {
			file.CapturedFiles += len(torrent.Files)
			switch torrent.State {
			case "complete":
				file.AcceptedListings++
				if torrent.ListingOutcome == "empty" {
					file.EmptyListings++
				}
				if torrent.ListingOutcome == "capped" {
					file.CappedListings++
				}
			case "partial":
				file.PartialListings++
			default:
				file.UnavailableListings++
			}
		}
		if result.Bitmagnet == nil || result.Bitmagnet.State == "failed" ||
			(file.SelectedTorrents > 0 && file.UnavailableListings == file.SelectedTorrents) {
			file.State = "unavailable"
		} else if file.SelectedTorrents == 0 && result.Bitmagnet.State == "complete" {
			file.State = "not_applicable"
		}
		fileFailure = file.State == "partial" || file.State == "unavailable"
		if fileFailure {
			result.Failures = append(result.Failures, "file_inspection: "+file.State)
		}
		coverage.Files = file
	}
	switch {
	case coverage.AcceptedQueries == 0:
		result.State = "failed"
	case coverage.AcceptedQueries != coverage.PlannedQueries || fileFailure || len(result.Failures) != 0:
		result.State = "partial"
	default:
		result.State = "complete"
	}
}
