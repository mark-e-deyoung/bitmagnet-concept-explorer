// Command bce-crossref qualifies synthetic evidence assertions without contacting providers.
// It deliberately never promotes a hash-to-publisher, hash-to-work or work-to-person claim.
package main

import (
	"crypto/sha256"
	"encoding/base32"
	"encoding/hex"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"net/url"
	"os"
	"regexp"
	"sort"
	"strconv"
	"strings"
	"time"
)

const inputSchema = "bce-crossref-observations-v1"
const outputSchema = "bce-crossref-candidates-v1"

type Hash struct {
	Scheme string `json:"scheme"`
	Value  string `json:"value"`
}
type Identifier struct {
	Namespace string `json:"namespace"`
	Entity    string `json:"entity"`
	Value     string `json:"value"`
	Basis     string `json:"basis"`
}
type Observation struct {
	ID               string       `json:"id"`
	ObservedAt       string       `json:"observed_at"`
	Channel          string       `json:"channel"`
	Hash             Hash         `json:"hash"`
	FeedURL          string       `json:"feed_url,omitempty"`
	EntryGUID        string       `json:"entry_guid,omitempty"`
	ListingURL       string       `json:"listing_url,omitempty"`
	ExactHashInEntry bool         `json:"exact_hash_in_entry,omitempty"`
	SourceHintURL    string       `json:"source_hint_url,omitempty"`
	Identifiers      []Identifier `json:"identifiers,omitempty"`
}
type Input struct {
	Schema       string        `json:"schema"`
	Provenance   string        `json:"provenance"`
	Observations []Observation `json:"observations"`
}
type Edge struct {
	Hash       string `json:"hash"`
	Relation   string `json:"relation"`
	Target     string `json:"target"`
	EvidenceID string `json:"evidence_id"`
	Status     string `json:"status"`
}
type Report struct {
	Schema                     string   `json:"schema"`
	Provenance                 string   `json:"provenance"`
	InputObservations          int      `json:"input_observations"`
	UniqueObservations         int      `json:"unique_observations"`
	Edges                      []Edge   `json:"edges"`
	HeldReasons                []string `json:"held_reasons"`
	AcceptedIdentityLinks      int      `json:"accepted_identity_links"`
	VerifiedOriginalPublishers int      `json:"verified_original_publishers"`
}

var idRe = regexp.MustCompile(`^(tt|nm)[0-9]{7,}$`)
var uuidRe = regexp.MustCompile(`^[a-f0-9]{8}-[a-f0-9]{4}-[1-8][a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$`)
var doiRe = regexp.MustCompile(`^10\.[0-9]{4,9}/[^[:space:]]+$`)
var digitsRe = regexp.MustCompile(`^[0-9]+$`)

func normalizeHash(h Hash) (string, error) {
	raw := strings.TrimSpace(h.Value)
	switch h.Scheme {
	case "btih-v1":
		var bytes []byte
		var err error
		switch len(raw) {
		case 40:
			bytes, err = hex.DecodeString(raw)
		case 32:
			bytes, err = base32.StdEncoding.WithPadding(base32.NoPadding).DecodeString(strings.ToUpper(raw))
		default:
			return "", errors.New("v1 infohash must be 40 hex or 32 base32 characters")
		}
		if err != nil || len(bytes) != 20 {
			return "", errors.New("invalid v1 infohash")
		}
		return "btih-v1:" + hex.EncodeToString(bytes), nil
	case "btmh-v2":
		raw = strings.ToLower(raw)
		if len(raw) != 68 || !strings.HasPrefix(raw, "1220") {
			return "", errors.New("v2 requires full 1220-prefixed SHA-256 multihash (not truncated DHT token)")
		}
		b, err := hex.DecodeString(raw)
		if err != nil || len(b) != 34 {
			return "", errors.New("invalid v2 multihash")
		}
		return "btmh-v2:" + raw, nil
	default:
		return "", fmt.Errorf("unsupported infohash scheme %q", h.Scheme)
	}
}
func isbn13(s string) (string, error) {
	s = strings.ToUpper(strings.ReplaceAll(strings.ReplaceAll(strings.TrimSpace(s), "-", ""), " ", ""))
	if len(s) == 10 {
		if !digitsRe.MatchString(s[:9]) {
			return "", errors.New("bad ISBN-10")
		}
		sum := 0
		for i := 0; i < 9; i++ {
			sum += (10 - i) * int(s[i]-'0')
		}
		check := 10
		if s[9] >= '0' && s[9] <= '9' {
			check = int(s[9] - '0')
		} else if s[9] != 'X' {
			return "", errors.New("bad ISBN-10 check digit")
		}
		if (sum+check)%11 != 0 {
			return "", errors.New("ISBN-10 checksum mismatch")
		}
		s = "978" + s[:9]
	}
	if len(s) != 12 || !digitsRe.MatchString(s) {
		return "", errors.New("ISBN must have valid ISBN-10 or ISBN-13 digits")
	}
	sum := 0
	for i := 0; i < 12; i++ {
		w := 1
		if i%2 == 1 {
			w = 3
		}
		sum += w * int(s[i]-'0')
	}
	check := (10 - sum%10) % 10

	return s[:12] + string(byte('0'+check)), nil
}
func normalizeIdentifier(i Identifier) (string, error) {
	v := strings.TrimSpace(i.Value)
	switch i.Namespace {
	case "imdb":
		v = strings.ToLower(v)
		if !idRe.MatchString(v) {
			return "", errors.New("invalid IMDb ID")
		}
		if (strings.HasPrefix(v, "tt") && i.Entity != "title") || (strings.HasPrefix(v, "nm") && i.Entity != "person") {
			return "", errors.New("IMDb entity type mismatch")
		}
	case "tmdb":
		if i.Entity != "movie" && i.Entity != "tv" && i.Entity != "person" {
			return "", errors.New("TMDb requires movie/tv/person namespace")
		}
		if !digitsRe.MatchString(v) {
			return "", errors.New("invalid TMDb integer")
		}
		n, err := strconv.ParseUint(v, 10, 64)
		if err != nil || n == 0 {
			return "", errors.New("invalid TMDb integer")
		}
		v = strconv.FormatUint(n, 10)
	case "isbn":
		if i.Entity != "edition" {
			return "", errors.New("ISBN identifies an edition, not an abstract work")
		}
		// Convert valid ISBN-10, otherwise validate ISBN-13 rather than silently repairing it.
		compact := strings.ToUpper(strings.ReplaceAll(strings.ReplaceAll(v, "-", ""), " ", ""))
		if len(compact) == 13 {
			if !digitsRe.MatchString(compact) {
				return "", errors.New("invalid ISBN-13")
			}
			sum := 0
			for k := 0; k < 12; k++ {
				w := 1
				if k%2 == 1 {
					w = 3
				}
				sum += w * int(compact[k]-'0')
			}
			if (10-sum%10)%10 != int(compact[12]-'0') {
				return "", errors.New("ISBN-13 checksum mismatch")
			}
			v = compact
		} else {
			var err error
			v, err = isbn13(compact)
			if err != nil {
				return "", err
			}
		}
	case "doi":
		if i.Entity != "work" && i.Entity != "dataset" {
			return "", errors.New("DOI entity must be typed work/dataset")
		}
		v = strings.ToLower(v)
		v = strings.TrimPrefix(strings.TrimPrefix(strings.TrimPrefix(v, "https://doi.org/"), "http://dx.doi.org/"), "doi:")
		if !doiRe.MatchString(v) {
			return "", errors.New("invalid DOI")
		}
	case "musicbrainz":
		switch i.Entity {
		case "artist", "recording", "release", "release-group", "work":
		default:
			return "", errors.New("invalid MusicBrainz entity")
		}
		v = strings.ToLower(v)
		if !uuidRe.MatchString(v) {
			return "", errors.New("invalid MusicBrainz UUID")
		}
	default:
		return "", fmt.Errorf("unsupported namespace %q", i.Namespace)
	}
	if i.Basis != "typed_attribute" && i.Basis != "free_text" {
		return "", errors.New("identifier basis must be typed_attribute or free_text")
	}
	return i.Namespace + ":" + i.Entity + ":" + v, nil
}
func locator(v string) (string, error) {
	u, e := url.Parse(v)
	if e != nil {
		return "", e
	}
	if (u.Scheme != "https" && u.Scheme != "http") || u.Hostname() == "" {
		return "", errors.New("source locator must be HTTP(S) with hostname")
	}
	// Hash only the stable public endpoint. Query parameters, credentials and fragments
	// may contain API keys and private user queries, so never retain them in the report.
	u.User = nil
	u.RawQuery = ""
	u.ForceQuery = false
	u.Fragment = ""
	u.RawFragment = ""
	u.Host = strings.ToLower(u.Host)
	digest := sha256.Sum256([]byte(u.String()))
	return "url-sha256:" + hex.EncodeToString(digest[:]), nil
}
func Evaluate(in Input) (Report, error) {
	if in.Schema != inputSchema || in.Provenance != "synthetic-no-source-claims" {
		return Report{}, errors.New("only explicitly synthetic test inputs are permitted")
	}
	if len(in.Observations) == 0 || len(in.Observations) > 512 {
		return Report{}, errors.New("observation count out of bounds")
	}
	out := Report{Schema: outputSchema, Provenance: in.Provenance, InputObservations: len(in.Observations), Edges: []Edge{}, HeldReasons: []string{}}
	seen := map[string]string{}
	byHash := map[string]map[string]bool{}
	edges := map[string]Edge{}
	holds := map[string]bool{}
	for _, o := range in.Observations {
		if o.ID == "" || len(o.ID) > 160 {
			return Report{}, errors.New("invalid observation ID")
		}
		t, e := time.Parse(time.RFC3339, o.ObservedAt)
		if e != nil || t.IsZero() {
			return Report{}, fmt.Errorf("invalid observation timestamp for %s", o.ID)
		}
		encoded, _ := json.Marshal(o)
		fingerprint := fmt.Sprintf("%x", sha256.Sum256(encoded))
		if old, ok := seen[o.ID]; ok {
			if old != fingerprint {
				return Report{}, fmt.Errorf("divergent observation ID %s", o.ID)
			}
			continue
		}
		seen[o.ID] = fingerprint
		h, e := normalizeHash(o.Hash)
		if e != nil {
			return Report{}, fmt.Errorf("%s: %w", o.ID, e)
		}
		emit := func(rel, target, status string) {
			ed := Edge{Hash: h, Relation: rel, Target: target, EvidenceID: o.ID, Status: status}
			edKey := h + "|" + rel + "|" + target + "|" + o.ID
			edges[edKey] = ed
		}
		switch o.Channel {
		case "dht":
			if o.ListingURL != "" || o.FeedURL != "" || o.SourceHintURL != "" || o.ExactHashInEntry || len(o.Identifiers) != 0 {
				return Report{}, errors.New("DHT observation cannot assert a website listing")
			}
			emit("discovered_via", "dht", "observed")
		case "tracker":
			if o.ListingURL != "" || o.FeedURL != "" || o.ExactHashInEntry || len(o.Identifiers) != 0 {
				return Report{}, errors.New("tracker peer endpoint is not a listing page")
			}
			emit("discovered_via", "tracker", "observed")
		case "rss", "torznab":
			if o.FeedURL == "" || o.EntryGUID == "" || !o.ExactHashInEntry {
				return Report{}, errors.New("feed item must explicitly identify the exact hash and GUID")
			}
			digest, e := locator(o.FeedURL)
			if e != nil {
				return Report{}, e
			}
			emit("observed_in_"+o.Channel, digest+":guid-sha256:"+fmt.Sprintf("%x", sha256.Sum256([]byte(o.EntryGUID))), "observed")
			if o.ListingURL != "" {
				urlID, e := locator(o.ListingURL)
				if e != nil {
					return Report{}, e
				}
				emit("listed_at", urlID, "observed")
			}
		case "site":
			if o.ListingURL == "" || !o.ExactHashInEntry {
				return Report{}, errors.New("site listing requires literal matching hash")
			}
			target, e := locator(o.ListingURL)
			if e != nil {
				return Report{}, e
			}
			emit("listed_at", target, "observed")
		case "magnet_hint":
			if o.SourceHintURL == "" || len(o.Identifiers) != 0 {
				return Report{}, errors.New("magnet source hint required")
			}
			target, e := locator(o.SourceHintURL)
			if e != nil {
				return Report{}, e
			}
			emit("claimed_source_hint", target, "unverified")
		default:
			return Report{}, fmt.Errorf("unsupported channel %q", o.Channel)
		}
		for _, id := range o.Identifiers {
			key, e := normalizeIdentifier(id)
			if e != nil {
				return Report{}, fmt.Errorf("%s: %w", o.ID, e)
			}
			status := "candidate"
			if id.Basis == "free_text" {
				status = "held"
				holds[o.ID+":text-only-id"] = true
			}
			emit("candidate_catalog_identifier", key, status)
			if !strings.Contains(key, ":person:") && !strings.Contains(key, ":artist:") {
				if byHash[h] == nil {
					byHash[h] = map[string]bool{}
				}
				byHash[h][id.Namespace+":"+id.Entity+":"+key] = true
			}
		}
	}
	for _, e := range edges {
		out.Edges = append(out.Edges, e)
	}
	for h, keys := range byHash {
		byDomain := map[string]int{}
		for k := range keys {
			parts := strings.SplitN(k, ":", 3)
			byDomain[parts[0]+":"+parts[1]]++
		}
		for d, n := range byDomain {
			if n > 1 {
				holds[h+":conflicting-catalog-candidates:"+d] = true
				for j := range out.Edges {
					ed := &out.Edges[j]
					if ed.Hash == h && ed.Relation == "candidate_catalog_identifier" && strings.HasPrefix(ed.Target, d+":") {
						ed.Status = "held"
					}
				}
			}
		}
	}
	for k := range holds {
		out.HeldReasons = append(out.HeldReasons, k)
	}
	sort.Strings(out.HeldReasons)
	sort.Slice(out.Edges, func(i, j int) bool {
		a, b := out.Edges[i], out.Edges[j]
		if a.Hash != b.Hash {
			return a.Hash < b.Hash
		}
		if a.Relation != b.Relation {
			return a.Relation < b.Relation
		}
		if a.Target != b.Target {
			return a.Target < b.Target
		}
		return a.EvidenceID < b.EvidenceID
	})
	out.UniqueObservations = len(seen)
	// Deliberately no accepted hash-to-catalog or publisher relationship without independent reviews.
	return out, nil
}
func main() {
	input := flag.String("input", "fixture.json", "synthetic input file")
	flag.Parse()
	b, err := os.ReadFile(*input)
	if err != nil {
		fatal(err)
	}
	if len(b) > 2<<20 {
		fatal(errors.New("input too large"))
	}
	var in Input
	if err = json.Unmarshal(b, &in); err != nil {
		fatal(err)
	}
	out, err := Evaluate(in)
	if err != nil {
		fatal(err)
	}
	j := json.NewEncoder(os.Stdout)
	j.SetIndent("", "  ")
	if err = j.Encode(out); err != nil {
		fatal(err)
	}
}
func fatal(e error) { fmt.Fprintln(os.Stderr, e); os.Exit(1) }
