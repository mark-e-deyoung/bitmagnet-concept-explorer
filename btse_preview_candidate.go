package main

// Experimental R20 adapter. Not wired to existing search, HTTP, CLI or production
// routes. BTSE owns acquisition and authority; BCE only requests and verifies receipts.
import (
	"bytes"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/netip"
	"net/url"
	"path"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

type BTSEPreviewFile struct {
	Index int    `json:"index"`
	Path  string `json:"path"`
	Size  int64  `json:"size"`
}
type BTSEPreviewManifest struct {
	Target         string            `json:"target"`
	ManifestSHA256 string            `json:"manifest_sha256"`
	Source         string            `json:"source"`
	Verification   string            `json:"verification"`
	FilesComplete  bool              `json:"files_complete"`
	Files          []BTSEPreviewFile `json:"files"`
}
type BTSEPreviewRequest struct {
	RequestID      string `json:"request_id"`
	Target         string `json:"target"`
	ManifestSHA256 string `json:"manifest_sha256"`
	FileIndex      int    `json:"file_index"`
	Offset         int64  `json:"offset"`
	Length         int64  `json:"length"`
	MaxPieceBytes  int64  `json:"max_piece_bytes"`
	Epoch          int64  `json:"epoch"`
}
type BTSEPreviewReceipt struct {
	SampleID        string `json:"sample_id"`
	Target          string `json:"target"`
	ManifestSHA256  string `json:"manifest_sha256"`
	FileIndex       int    `json:"file_index"`
	Offset          int64  `json:"offset"`
	Length          int64  `json:"length"`
	SHA256          string `json:"sha256"`
	PieceBytes      int64  `json:"piece_bytes"`
	Epoch           int64  `json:"epoch"`
	Verification    string `json:"verification"`
	CompleteTorrent *bool  `json:"complete_torrent"`
	SemanticScope   string `json:"semantic_scope"`
}
type btsePreviewClient struct {
	base, token string
	client      *http.Client
}

func newBTSEPreviewClient(base, token string) (*btsePreviewClient, error) {
	u, err := url.Parse(base)
	if err != nil || u.User != nil || u.RawQuery != "" || u.Fragment != "" || (u.Path != "" && u.Path != "/") ||
		(u.Scheme != "http" && u.Scheme != "https") || len(token) < 16 || strings.ContainsAny(token, "\r\n") {
		return nil, errors.New("invalid BTSE preview endpoint or credential")
	}
	ip, err := netip.ParseAddr(u.Hostname())
	if err != nil || (!ip.IsLoopback() && !ip.IsPrivate()) || (u.Scheme == "http" && !ip.IsLoopback()) {
		return nil, errors.New("BTSE endpoint must be loopback or private TLS")
	}
	return &btsePreviewClient{strings.TrimRight(base, "/"), token,
		&http.Client{Timeout: 30 * time.Second, Transport: &http.Transport{},
			CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}}, nil
}
func btseHex(s string, n int) bool {
	b, err := hex.DecodeString(s)
	return err == nil && len(b) == n && s == strings.ToLower(s)
}

// Request IDs cross browser, API, logs and BTSE replay boundaries. Keep them
// inert ASCII identifiers, not arbitrary user text or paths.
func btseRequestID(s string) bool {
	if len(s) == 0 || len(s) > 64 {
		return false
	}
	for i := 0; i < len(s); i++ {
		b := s[i]
		if (b >= 'a' && b <= 'z') || (b >= 'A' && b <= 'Z') ||
			(b >= '0' && b <= '9') || (i > 0 && (b == '-' || b == '_' || b == '.')) {
			continue
		}
		return false
	}
	return true
}

func btsePath(s string) bool {
	if s == "" || len(s) > 1024 || !utf8.ValidString(s) || strings.ContainsFunc(s, unicode.IsControl) ||
		strings.ContainsAny(s, "\\:") || path.IsAbs(s) || path.Clean(s) != s {
		return false
	}
	for _, p := range strings.Split(s, "/") {
		if p == "" || p == "." || p == ".." {
			return false
		}
	}
	return true
}
func validateBTSEManifest(m BTSEPreviewManifest, target string) error {
	if !btseHex(target, 20) || m.Target != target || !btseHex(m.ManifestSHA256, 32) ||
		m.Source != "btse" || m.Verification != "INFOHASH_VERIFIED" || !m.FilesComplete ||
		len(m.Files) == 0 || len(m.Files) > 4096 {
		return errors.New("unverified or unsupported BTSE manifest")
	}
	paths := map[string]bool{}
	for i, f := range m.Files {
		if f.Index != i || f.Size < 0 || !btsePath(f.Path) || paths[f.Path] {
			return errors.New("invalid BTSE file identity")
		}
		paths[f.Path] = true
	}
	return nil
}
func (c *btsePreviewClient) request(ctx context.Context, method, endpoint string, body any, limit int64, want string) ([]byte, error) {
	var input io.Reader
	if body != nil {
		b, err := json.Marshal(body)
		if err != nil {
			return nil, err
		}
		input = bytes.NewReader(b)
	}
	req, err := http.NewRequestWithContext(ctx, method, c.base+endpoint, input)
	if err != nil {
		return nil, err
	}
	req.Header.Set("Authorization", "Bearer "+c.token)
	if body != nil {
		req.Header.Set("Content-Type", "application/json")
	}
	res, err := c.client.Do(req)
	if err != nil {
		return nil, errors.New("BTSE transport failed")
	}
	defer res.Body.Close()
	if res.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("BTSE status %d", res.StatusCode)
	}
	if strings.SplitN(res.Header.Get("Content-Type"), ";", 2)[0] != want {
		return nil, errors.New("BTSE unexpected content type")
	}
	data, err := io.ReadAll(io.LimitReader(res.Body, limit+1))
	if err != nil || int64(len(data)) > limit {
		return nil, errors.New("BTSE response exceeds bound or incomplete")
	}
	return data, nil
}
func btseDecode(b []byte, v any) error {
	d := json.NewDecoder(bytes.NewReader(b))
	d.DisallowUnknownFields()
	if err := d.Decode(v); err != nil {
		return err
	}
	var extra any
	if d.Decode(&extra) != io.EOF {
		return errors.New("trailing BTSE response")
	}
	return nil
}
func (c *btsePreviewClient) Manifest(ctx context.Context, target string) (BTSEPreviewManifest, error) {
	var m BTSEPreviewManifest
	if !btseHex(target, 20) {
		return m, errors.New("unsupported target")
	}
	// Reference BTSE endpoint is bound to one admitted fixture target. No arbitrary URLs.
	b, err := c.request(ctx, http.MethodGet, "/manifest", nil, 2<<20, "application/json")
	if err != nil {
		return m, err
	}
	if err = btseDecode(b, &m); err != nil {
		return m, err
	}
	return m, validateBTSEManifest(m, target)
}

type BTSEManifestComparison struct {
	Index  int              `json:"index"`
	State  string           `json:"state"`
	Cached *SweepFile       `json:"cached,omitempty"`
	Live   *BTSEPreviewFile `json:"live,omitempty"`
}

// Cached empty/capped/unknown state stays on original TorrentFileInspection.
// Never merge names or infer missing rows from a cached page.
func compareBTSEFiles(cached []SweepFile, m BTSEPreviewManifest) ([]BTSEManifestComparison, error) {
	if err := validateBTSEManifest(m, m.Target); err != nil {
		return nil, err
	}
	byIndex := map[int]SweepFile{}
	for _, f := range cached {
		if f.Index < 0 {
			return nil, errors.New("invalid cached index")
		}
		if _, ok := byIndex[f.Index]; ok {
			return nil, errors.New("duplicate cached index")
		}
		byIndex[f.Index] = f
	}
	out := make([]BTSEManifestComparison, 0, len(m.Files)+len(cached))
	for _, f := range m.Files {
		live := f
		v := BTSEManifestComparison{Index: f.Index, State: "LIVE_ONLY", Live: &live}
		if old, ok := byIndex[f.Index]; ok {
			v.Cached = &old
			v.State = "MATCH"
			if old.Path != f.Path || old.Size != f.Size {
				v.State = "CONFLICT"
			}
			delete(byIndex, f.Index)
		}
		out = append(out, v)
	}
	// Preserve out-of-manifest cached entries in original order.
	for _, f := range cached {
		if old, ok := byIndex[f.Index]; ok {
			v := old
			out = append(out, BTSEManifestComparison{Index: f.Index, State: "CACHED_ONLY_CONFLICT", Cached: &v})
		}
	}
	return out, nil
}
func (c *btsePreviewClient) Acquire(ctx context.Context, m BTSEPreviewManifest, q BTSEPreviewRequest) (BTSEPreviewReceipt, error) {
	var r BTSEPreviewReceipt
	if err := validateBTSEManifest(m, m.Target); err != nil {
		return r, err
	}
	if q.Target != m.Target || q.ManifestSHA256 != m.ManifestSHA256 || q.FileIndex < 0 || q.FileIndex >= len(m.Files) ||
		q.Offset < 0 || q.Length <= 0 || q.Length > 4096 || q.MaxPieceBytes < q.Length || q.MaxPieceBytes > 8<<20 ||
		q.Epoch <= 0 || !btseRequestID(q.RequestID) ||
		q.Offset > m.Files[q.FileIndex].Size || q.Length > m.Files[q.FileIndex].Size-q.Offset {
		return r, errors.New("invalid bounded BTSE acquisition request")
	}
	b, err := c.request(ctx, http.MethodPost, "/samples", q, 32<<10, "application/json")
	if err != nil {
		return r, err
	}
	if err = btseDecode(b, &r); err != nil {
		return r, err
	}
	if !btseHex(r.SampleID, 32) || !btseHex(r.SHA256, 32) || r.Target != q.Target || r.ManifestSHA256 != q.ManifestSHA256 ||
		r.FileIndex != q.FileIndex || r.Offset != q.Offset || r.Length != q.Length || r.Epoch != q.Epoch ||
		r.PieceBytes < r.Length || r.PieceBytes > q.MaxPieceBytes || r.Verification != "VERIFIED_RANGE" ||
		r.CompleteTorrent == nil || *r.CompleteTorrent || r.SemanticScope != "INSPECTED_RANGE_ONLY" {
		return r, errors.New("BTSE receipt mismatch")
	}
	return r, nil
}
func (c *btsePreviewClient) ReadSample(ctx context.Context, r BTSEPreviewReceipt) ([]byte, error) {
	if !btseHex(r.SampleID, 32) || !btseHex(r.SHA256, 32) || r.Length <= 0 || r.Length > 4096 ||
		r.Verification != "VERIFIED_RANGE" || r.SemanticScope != "INSPECTED_RANGE_ONLY" ||
		r.CompleteTorrent == nil || *r.CompleteTorrent {
		return nil, errors.New("invalid BTSE sample receipt")
	}
	data, err := c.request(ctx, http.MethodGet, "/samples/"+r.SampleID+"/content", nil, r.Length, "application/octet-stream")
	if err != nil {
		return nil, err
	}
	h := sha256.Sum256(data)
	if int64(len(data)) != r.Length || hex.EncodeToString(h[:]) != r.SHA256 {
		return nil, errors.New("BTSE sample digest mismatch")
	}
	return data, nil
}
