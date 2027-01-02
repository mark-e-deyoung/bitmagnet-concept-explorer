package main

import (
	"bytes"
	"context"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"path"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

const (
	maxInspectedTorrents = 8
	maxInspectedFiles    = 60
	filePageSize         = 20
	fileInspectionLimit  = 5 * time.Second
)

const fileListQuery = `query TorrentFiles($input: TorrentFilesQueryInput!) {
	torrent { files(input: $input) { hasNextPage items { infoHash index path extension fileType size } } }
}`

type SweepFileOptions struct {
	ExpectedExtensions []string `json:"expected_extensions,omitempty"`
	MaxTorrents        int      `json:"max_torrents,omitempty"`
	MaxFilesPerTorrent int      `json:"max_files_per_torrent,omitempty"`
}

type SweepFile struct {
	NormalizedFilenameQueryIndexes []int    `json:"normalized_filename_query_indexes,omitempty"`
	LiteralQueryIndexes            []int    `json:"literal_query_indexes,omitempty"`
	MatchedConceptIDs              []string `json:"matched_concept_ids,omitempty"`
	Index                          int      `json:"index"`
	Path                           string   `json:"path"`
	Extension                      string   `json:"extension,omitempty"`
	FileType                       string   `json:"file_type,omitempty"`
	Size                           int64    `json:"size"`
	DescriptorKind                 string   `json:"descriptor_kind,omitempty"`
	MatchedQueryIndexes            []int    `json:"matched_query_indexes,omitempty"`
	MatchedTextIndexes             []int    `json:"matched_text_indexes,omitempty"`
}

type TorrentFileInspection struct {
	CaptureStartedAt   time.Time   `json:"capture_started_at"`
	CaptureCompletedAt time.Time   `json:"capture_completed_at"`
	ListingOutcome     string      `json:"listing_outcome"`
	ExpectedFormat     string      `json:"expected_format,omitempty"`
	InfoHash           string      `json:"info_hash"`
	Availability       string      `json:"availability"`
	Seeders            *int        `json:"seeders"`
	State              string      `json:"state"`
	HasMore            *bool       `json:"has_more"`
	Files              []SweepFile `json:"files"`
}

type FileFormatCoverage struct {
	ObservedWithNormalizedFilename int `json:"observed_with_normalized_filename"`
	ObservedWithLiteralFilename    int `json:"observed_with_literal_filename"`
	ObservedInSample               int `json:"observed_in_sample"`
	NotObservedInSample            int `json:"not_observed_in_sample"`
	Unknown                        int `json:"unknown"`
}

// SweepFileCaptureSummary preserves the original sampled cohort when a
// concept view subsequently projects a subset. No second acquisition occurs.
type SweepFileCaptureSummary struct {
	FormatCoverage    *FileFormatCoverage `json:"format_coverage,omitempty"`
	State             string              `json:"state"`
	InspectedTorrents int                 `json:"inspected_torrents"`
	OmittedTorrents   int                 `json:"omitted_torrents"`
}

type SweepFileInspection struct {
	CaptureSummary  *SweepFileCaptureSummary `json:"capture_summary,omitempty"`
	FormatCoverage  *FileFormatCoverage      `json:"format_coverage,omitempty"`
	State           string                   `json:"state"`
	OmittedTorrents int                      `json:"omitted_torrents"`
	Torrents        []TorrentFileInspection  `json:"torrents"`
}

func fileOptions(options *SweepFileOptions) (*SweepFileOptions, error) {
	if options == nil {
		return nil, nil
	}
	resolved := *options
	if len(options.ExpectedExtensions) > 16 {
		return nil, errors.New("file inspection allows up to 16 expected extensions")
	}
	resolved.ExpectedExtensions = nil
	for _, value := range options.ExpectedExtensions {
		extension := strings.TrimPrefix(strings.ToLower(strings.TrimSpace(value)), ".")
		if extension == "" || len(extension) > 16 || strings.ContainsFunc(extension, func(r rune) bool {
			return !(r >= 'a' && r <= 'z' || r >= '0' && r <= '9')
		}) {
			return nil, errors.New("invalid expected file extension")
		}
		if !contains(resolved.ExpectedExtensions, extension) {
			resolved.ExpectedExtensions = append(resolved.ExpectedExtensions, extension)
		}
	}
	if resolved.MaxTorrents < 0 || resolved.MaxTorrents > maxInspectedTorrents ||
		resolved.MaxFilesPerTorrent < 0 || resolved.MaxFilesPerTorrent > maxInspectedFiles {
		return nil, errors.New("file inspection allows up to 8 torrents and 60 files per torrent")
	}
	if resolved.MaxTorrents == 0 {
		resolved.MaxTorrents = 4
	}
	if resolved.MaxFilesPerTorrent == 0 {
		resolved.MaxFilesPerTorrent = 40
	}
	return &resolved, nil
}

func descriptorKind(filePath, extension string) string {
	switch extension {
	case "nfo", "diz", "desc":
		return "release_notes"
	case "sfv", "md5", "sha1", "sha256", "sha512":
		return "checksum"
	case "cue", "m3u", "m3u8":
		return "track_listing"
	case "srt", "ass", "ssa", "vtt":
		return "subtitle_sidecar"
	case "srr", "srs":
		return "release_manifest"
	}
	base := strings.ToLower(path.Base(strings.ReplaceAll(filePath, "\\", "/")))
	name := strings.TrimSuffix(base, path.Ext(base))
	if extension == "" || extension == "txt" || extension == "md" || extension == "json" || extension == "xml" {
		switch name {
		case "readme", "release", "description", "metadata", "info", "details":
			return "documentation"
		}
	}
	return ""
}

func normalizeFileText(text string) string {
	return strings.Join(strings.FieldsFunc(strings.ToLower(text), func(r rune) bool {
		return !unicode.IsLetter(r) && !unicode.IsMark(r) && !unicode.IsNumber(r)
	}), " ")
}

func matchFileTerms(text string, terms []string) []int {
	var matches []int
	for i, term := range terms {
		if term == "" {
			continue
		}
		hasCJK := strings.ContainsFunc(term, func(r rune) bool {
			return unicode.Is(unicode.Han, r) || unicode.Is(unicode.Hiragana, r) || unicode.Is(unicode.Katakana, r)
		})
		if (hasCJK && strings.Contains(text, term)) || strings.Contains(" "+text+" ", " "+term+" ") {
			matches = append(matches, i)
		}
	}
	return matches
}

func fetchTorrentFilePage(ctx context.Context, client *http.Client, target, infoHash string, offset, limit int) ([]SweepFile, *bool, error) {
	payload, err := json.Marshal(map[string]any{"query": fileListQuery, "variables": map[string]any{
		"input": map[string]any{"infoHashes": []string{infoHash}, "limit": limit, "offset": offset,
			"hasNextPage": true, "totalCount": false, "orderBy": []map[string]any{{"field": "index", "descending": false}}},
	}})
	if err != nil {
		return nil, nil, err
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, target, bytes.NewReader(payload))
	if err != nil {
		return nil, nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	select {
	case globalBitmagnetSlots <- struct{}{}:
		defer func() { <-globalBitmagnetSlots }()
	case <-ctx.Done():
		return nil, nil, ctx.Err()
	}
	response, err := client.Do(req)
	if err != nil {
		return nil, nil, err
	}
	defer response.Body.Close()
	if response.StatusCode != http.StatusOK {
		return nil, nil, errors.New("Bitmagnet file query returned an HTTP error")
	}
	var decoded struct {
		Data struct {
			Torrent struct {
				Files struct {
					Items []struct {
						InfoHash  string `json:"infoHash"`
						Index     *int   `json:"index"`
						Path      string `json:"path"`
						Extension string `json:"extension"`
						FileType  string `json:"fileType"`
						Size      *int64 `json:"size"`
					} `json:"items"`
					HasNextPage *bool `json:"hasNextPage"`
				} `json:"files"`
			} `json:"torrent"`
		} `json:"data"`
		Errors []json.RawMessage `json:"errors"`
	}
	if err := decodeBoundedJSON(response.Body, 128<<10, &decoded); err != nil {
		return nil, nil, err
	}
	data := decoded.Data.Torrent.Files
	if len(decoded.Errors) > 0 || data.Items == nil || data.HasNextPage == nil || len(data.Items) > limit ||
		(len(data.Items) == 0 && *data.HasNextPage) {
		return nil, nil, errors.New("invalid Bitmagnet file page")
	}
	files := make([]SweepFile, 0, len(data.Items))
	for _, row := range data.Items {
		if !strings.EqualFold(row.InfoHash, infoHash) || row.Index == nil || *row.Index < 0 || row.Size == nil || *row.Size < 0 ||
			row.Path == "" || len(row.Path) > 1024 || !utf8.ValidString(row.Path) || strings.ContainsFunc(row.Path, unicode.IsControl) ||
			len(row.Extension) > 32 || len(row.FileType) > 32 {
			return nil, nil, errors.New("invalid Bitmagnet file observation")
		}
		extension := strings.TrimPrefix(strings.ToLower(row.Extension), ".")
		if extension == "" {
			extension = strings.TrimPrefix(strings.ToLower(path.Ext(strings.ReplaceAll(row.Path, "\\", "/"))), ".")
		}
		files = append(files, SweepFile{Index: *row.Index, Path: row.Path, Extension: extension, FileType: row.FileType,
			Size: *row.Size, DescriptorKind: descriptorKind(row.Path, extension)})
	}
	return files, data.HasNextPage, nil
}

func inspectSweepFiles(ctx context.Context, plan SweepPlan, rows []Observation) *SweepFileInspection {
	options := plan.FileInspection
	count := min(options.MaxTorrents, len(rows))
	out := &SweepFileInspection{State: "complete", OmittedTorrents: len(rows) - count,
		Torrents: make([]TorrentFileInspection, 0, count)}
	if len(options.ExpectedExtensions) > 0 {
		out.FormatCoverage = &FileFormatCoverage{}
	}
	if count == 0 {
		return out
	}
	ctx, cancel := context.WithTimeout(ctx, fileInspectionLimit)
	defer cancel()
	target, endpointErr := endpoint()
	client := &http.Client{Transport: &http.Transport{}, CheckRedirect: func(*http.Request, []*http.Request) error {
		return http.ErrUseLastResponse
	}}
	defer client.CloseIdleConnections()
	queryTerms := make([]string, 0, len(plan.Bitmagnet))
	for _, query := range plan.Bitmagnet {
		queryTerms = append(queryTerms, normalizeFileText(query.Term))
	}
	textTerms := make([]string, 0, len(plan.MetadataTerms))
	for _, term := range plan.MetadataTerms {
		textTerms = append(textTerms, normalizeFileText(term.Term))
	}
	for _, row := range rows[:count] {
		torrent := TorrentFileInspection{InfoHash: row.InfoHash, Availability: observedAvailability(row.Seeders),
			Seeders: row.Seeders, CaptureStartedAt: time.Now().UTC().Truncate(time.Microsecond), State: "complete", Files: []SweepFile{}}
		hash, err := hex.DecodeString(row.InfoHash)
		if endpointErr != nil || err != nil || len(hash) != 20 || ctx.Err() != nil {
			torrent.State = "unavailable"
		} else {
			lastIndex := -1
			for len(torrent.Files) < options.MaxFilesPerTorrent {
				limit := min(filePageSize, options.MaxFilesPerTorrent-len(torrent.Files))
				page, more, err := fetchTorrentFilePage(ctx, client, target, row.InfoHash, len(torrent.Files), limit)
				if err != nil {
					torrent.State = "unavailable"
					if len(torrent.Files) > 0 {
						torrent.State = "partial"
					}
					torrent.HasMore = nil
					break
				}
				for i := range page {
					if page[i].Index <= lastIndex {
						torrent.State = "partial"
						torrent.HasMore = nil
						break
					}
					lastIndex = page[i].Index
					text := normalizeFileText(page[i].Path)
					page[i].MatchedQueryIndexes = matchFileTerms(text, queryTerms)
					literalName := strings.ToLower(path.Base(strings.ReplaceAll(page[i].Path, "\\", "/")))
					page[i].NormalizedFilenameQueryIndexes = matchFileTerms(normalizeFileText(literalName), queryTerms)
					for index, query := range plan.Bitmagnet {
						if strings.Contains(literalName, strings.ToLower(query.Term)) {
							page[i].LiteralQueryIndexes = append(page[i].LiteralQueryIndexes, index)
						}
					}
					page[i].MatchedTextIndexes = matchFileTerms(text, textTerms)
				}
				if torrent.State != "complete" {
					break
				}
				torrent.Files = append(torrent.Files, page...)
				torrent.HasMore = more
				if !*more {
					break
				}
			}
		}
		torrent.ListingOutcome = torrent.State
		if torrent.State == "complete" {
			switch {
			case len(torrent.Files) == 0:
				torrent.ListingOutcome = "empty"
			case torrent.HasMore != nil && *torrent.HasMore:
				torrent.ListingOutcome = "capped"
			default:
				torrent.ListingOutcome = "populated"
			}
		}
		if len(options.ExpectedExtensions) > 0 {
			torrent.ExpectedFormat = "unknown"
			if len(torrent.Files) > 0 {
				torrent.ExpectedFormat = "not_observed_in_sample"
			}
			for _, file := range torrent.Files {
				if contains(options.ExpectedExtensions, file.Extension) {
					torrent.ExpectedFormat = "observed_in_sample"
					break
				}
			}
		}
		if torrent.State != "complete" {
			out.State = "partial"
		}
		torrent.CaptureCompletedAt = time.Now().UTC().Truncate(time.Microsecond)
		out.Torrents = append(out.Torrents, torrent)
	}
	if out.FormatCoverage != nil {
		out.FormatCoverage = summarizeFileFormatCoverage(out.Torrents, options.ExpectedExtensions)
	}
	return out
}

// Compute a single cohort's counters from its retained observations.
func summarizeFileFormatCoverage(torrents []TorrentFileInspection, expectedExtensions []string) *FileFormatCoverage {
	coverage := &FileFormatCoverage{}
	for _, torrent := range torrents {
		switch torrent.ExpectedFormat {
		case "observed_in_sample":
			coverage.ObservedInSample++
			literal, normalized := false, false
			for _, file := range torrent.Files {
				if !contains(expectedExtensions, file.Extension) {
					continue
				}
				literal = literal || len(file.LiteralQueryIndexes) > 0
				normalized = normalized || len(file.NormalizedFilenameQueryIndexes) > 0
			}
			if literal {
				coverage.ObservedWithLiteralFilename++
			}
			if normalized {
				coverage.ObservedWithNormalizedFilename++
			}
		case "not_observed_in_sample":
			coverage.NotObservedInSample++
		default:
			coverage.Unknown++
		}
	}
	return coverage
}
