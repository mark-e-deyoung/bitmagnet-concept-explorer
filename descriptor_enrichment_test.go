package main

import (
	"strings"
	"testing"
)

func TestDescriptorCandidates(t *testing.T) {
	m := BTSEPreviewManifest{Files: []BTSEPreviewFile{
		{Index: 0, Path: "generated/feature.mkv", Size: 100000000},
		{Index: 1, Path: "generated/RELEASE.NFO", Size: 340},
		{Index: 2, Path: "generated/Sample/clip.mp4", Size: 9000000},
		{Index: 3, Path: "generated/notasample.mp4", Size: 400},
		{Index: 4, Path: "generated/README.md", Size: 8000},
		{Index: 5, Path: "generated/Proof/disc.jpg", Size: 4000},
		{Index: 6, Path: "generated/file.sfv", Size: 80},
		{Index: 7, Path: "generated/movie.nfo.exe", Size: 80},
		{Index: 8, Path: "generated/sample.exe", Size: 10},
		{Index: 9, Path: "generated/empty.nfo", Size: 0},
		{Index: 10, Path: "generated/other-sample.wav", Size: 800000},
	}}
	c := descriptorCandidates(m)
	if len(c) != 6 || c[0].Index != 1 || c[0].Mode != "FULL_DESCRIPTOR" || c[0].Length != 340 {
		t.Fatalf("unexpected ranking %+v", c)
	}
	for _, x := range c {
		if x.Reason != "FILENAME_HINT_ONLY" {
			t.Fatal("hint promoted")
		}
		switch x.Index {
		case 4:
			if x.Mode != "PREFIX_ONLY" || x.Length != 4096 {
				t.Fatal("large descriptor")
			}
		case 2, 5, 10:
			if x.Mode != "FORMAT_AWARE_REQUIRED" || x.Length != 0 {
				t.Fatal("media must not be blindly acquired")
			}
		}
	}
	t.Log("R23_RANK candidates=6 NFO_first=true false_sample_names_excluded=true media_deferred=true bounded_prefix=true")
}

func TestNFOObservations(t *testing.T) {
	if len([]rune(cp437High)) != 128 {
		t.Fatal("invalid CP437 table")
	}
	cases := []struct {
		name, format, encoding, coverage, title string
		data                                    []byte
		full                                    bool
	}{
		{"plain", "RELEASE_TEXT", "UTF8", "FULL_DESCRIPTOR", "Generated", []byte("Title: Generated\nAudio: English"), true},
		{"cp437", "RELEASE_TEXT", "CP437_HEURISTIC", "FULL_DESCRIPTOR", "Generated", []byte{0xc9, 0xcd, 0xbb, 10, 'T', 'i', 't', 'l', 'e', ':', ' ', 'G', 'e', 'n', 'e', 'r', 'a', 't', 'e', 'd'}, true},
		{"xml", "KODI_LIKE_XML", "UTF8", "FULL_DESCRIPTOR", "Generated & test", []byte("<movie><title>Generated &amp; test</title><year>2026</year></movie>"), true},
		{"partial", "XML_UNPARSED", "UTF8", "PREFIX_ONLY", "", []byte("<movie><title>Generated"), false},
		{"doctype", "XML_UNPARSED", "UTF8", "FULL_DESCRIPTOR", "", []byte("<!DOCTYPE movie SYSTEM \"https://example.invalid/x\"><movie><title>Generated</title></movie>"), true},
		{"url", "URL_ONLY_INERT", "UTF8", "FULL_DESCRIPTOR", "", []byte("https://example.invalid/fixture"), true},
		{"conflict", "RELEASE_TEXT", "UTF8", "FULL_DESCRIPTOR", "", []byte("Title: A\nTitle: B\n"), true},
		{"truncated", "RELEASE_TEXT", "UTF8", "PREFIX_ONLY", "", []byte("Title: Truncated"), false},
		{"binary", "BINARY_OR_UNSUPPORTED_ENCODING", "UTF8", "FULL_DESCRIPTOR", "", []byte{0, 0xff}, true},
		{"oversize", "REJECTED_LIMIT", "UTF8", "FULL_DESCRIPTOR", "", []byte(strings.Repeat("x", 4097)), true},
	}
	for _, c := range cases {
		t.Run(c.name, func(t *testing.T) {
			o := decodeNFO(c.data, c.full)
			if o.Format != c.format || o.Encoding != c.encoding || o.Coverage != c.coverage || o.Claims["title"] != c.title || o.Trust != "SOURCE_CLAIMS_NOT_VERIFIED" {
				t.Fatalf("unexpected observation %+v", o)
			}
			if c.name == "cp437" && !strings.HasPrefix(o.Text, "╔═╗") {
				t.Fatal("box drawing not recovered")
			}
		})
	}
	o := decodeNFO([]byte("Title: <img src=x onerror=alert(1)>\x1b[31m"), true)
	if strings.ContainsRune(o.Text, 27) {
		t.Fatal("escape character retained")
	}
	t.Log("R23_NFO cases=10 controls_inert=true URL_not_followed=true claims_not_facts=true")
}
