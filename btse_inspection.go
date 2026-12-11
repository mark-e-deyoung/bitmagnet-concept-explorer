package main

// Experimental single-operator inspection surface. Disabled by default.
// BTSE retains acquisition authority; BCE has no peer transport.
import (
	"context"
	"embed"
	"encoding/json"
	"io"
	"net/http"
	"net/url"
	"os"
	"path"
	"strconv"
	"strings"
	"time"
)

//go:embed web/inspection.html
var inspectionPage embed.FS

const inspectionPieceCap = 65536

// The standalone variant remains available to synthetic tests, which do not
// start the process through main(). Production passes one pre-resolved secret.
func registerBTSEInspection(mux *http.ServeMux) bool {
	if os.Getenv("BCE_BTSE_INSPECTION") != "1" {
		return false
	}
	user := os.Getenv("BCE_AUTH_USER")
	password, err := resolveAuthPassword(os.Getenv("BCE_AUTH_PASSWORD"), os.Getenv("BCE_AUTH_PASSWORD_FILE"))
	if err != nil {
		return false
	}
	return registerBTSEInspectionWithCredentials(mux, user, password)
}

func registerBTSEInspectionWithCredentials(mux *http.ServeMux, user, password string) bool {
	if os.Getenv("BCE_BTSE_INSPECTION") != "1" {
		return false
	}
	target := os.Getenv("BCE_BTSE_PREVIEW_TARGET")
	epoch, err := strconv.ParseInt(os.Getenv("BCE_BTSE_PREVIEW_EPOCH"), 10, 64)
	if user == "" || validateListenAuth("127.0.0.1:3086", user, password) != nil || !btseHex(target, 20) || err != nil || epoch <= 0 {
		return false
	}
	client, err := newBTSEPreviewClient(os.Getenv("BCE_BTSE_PREVIEW_URL"), os.Getenv("BCE_BTSE_PREVIEW_TOKEN"))
	if err != nil {
		return false
	}
	// Bound simultaneous requests across all inspection operations. No queued auto-retry.
	slots := make(chan struct{}, 1)
	fail := func(w http.ResponseWriter, status int, reason string) {
		writeJSON(w, status, map[string]string{"error": reason})
	}
	wrap := func(f http.HandlerFunc) http.Handler {
		return authenticated(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Cache-Control", "no-store")
			w.Header().Set("X-Content-Type-Options", "nosniff")
			w.Header().Set("Referrer-Policy", "no-referrer")
			f(w, r)
		}), user, password)
	}
	withSlot := func(f http.HandlerFunc) http.HandlerFunc {
		return func(w http.ResponseWriter, r *http.Request) {
			select {
			case slots <- struct{}{}:
				defer func() { <-slots }()
			default:
				fail(w, 503, "INSPECTION_BUSY")
				return
			}
			f(w, r)
		}
	}
	mux.Handle("GET /inspect", wrap(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Content-Security-Policy", "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
		w.Header().Set("Content-Type", "text/html; charset=utf-8")
		b, err := inspectionPage.ReadFile("web/inspection.html")
		if err != nil {
			http.Error(w, "unavailable", 500)
			return
		}
		_, _ = w.Write(b)
	}))
	mux.Handle("GET /api/v1/inspection/capabilities", wrap(func(w http.ResponseWriter, r *http.Request) {
		writeJSON(w, 200, map[string]any{"enabled": true, "experimental": true, "target": target, "epoch": epoch,
			"max_sample_bytes": 4096, "max_piece_bytes": inspectionPieceCap, "authority": "single_operator_fixture",
			"implicit_acquisition": false, "audiences": []string{"human", "automation", "agent"}})
	}))
	mux.Handle("GET /api/v1/inspection/manifest", wrap(withSlot(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Query().Get("target") != target {
			fail(w, 403, "TARGET_NOT_ADMITTED")
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 45*time.Second)
		defer cancel()
		cached := []SweepFile{}
		var more *bool
		cacheState := "UNKNOWN"
		if ep, e := endpoint(); e == nil {
			h := &http.Client{Timeout: 8 * time.Second, Transport: &http.Transport{}, CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
			defer h.CloseIdleConnections()
			if rows, hasMore, e := fetchTorrentFilePage(ctx, h, ep, target, 0, 20); e == nil {
				cached, more = rows, hasMore
				cacheState = "OBSERVED_PAGE"
				if *more {
					cacheState = "CAPPED"
				} else if len(cached) == 0 {
					cacheState = "NO_CACHED_ROWS"
				}
			}
		}
		out := map[string]any{"target": target, "cached": cached, "has_more": more, "cache_state": cacheState,
			"payload_requested": false, "live_state": "UNKNOWN"}
		m, e := client.Manifest(ctx, target)
		if e != nil {
			writeJSON(w, 200, out)
			return
		}
		out["descriptor_candidates"] = descriptorCandidates(m)
		out["descriptor_authority"] = "FILENAME_HINTS_ONLY_NO_ACQUISITION"
		comparison, e := compareBTSEFiles(cached, m)
		if e != nil {
			out["cache_state"] = "CONFLICT"
			out["live_state"] = "VERIFIED"
			out["manifest"] = m
			writeJSON(w, 200, out)
			return
		}
		out["live_state"], out["manifest"], out["comparison"] = "VERIFIED", m, comparison
		writeJSON(w, 200, out)
	})))
	mux.Handle("POST /api/v1/inspection/sample", wrap(withSlot(func(w http.ResponseWriter, r *http.Request) {
		if !inspectionIntent(r) {
			fail(w, 403, "EXPLICIT_INTENT_REQUIRED")
			return
		}
		r.Body = http.MaxBytesReader(w, r.Body, 8192)
		defer r.Body.Close()
		d := json.NewDecoder(r.Body)
		d.DisallowUnknownFields()
		var q BTSEPreviewRequest
		if d.Decode(&q) != nil || d.Decode(new(any)) != io.EOF {
			fail(w, 400, "INVALID_REQUEST")
			return
		}
		if q.Target != target || q.Epoch != epoch {
			fail(w, 403, "TARGET_OR_EPOCH_NOT_ADMITTED")
			return
		}
		if q.Length <= 0 || q.Length > 4096 || q.MaxPieceBytes < q.Length || q.MaxPieceBytes > inspectionPieceCap ||
			!btseRequestID(q.RequestID) || !btseHex(q.ManifestSHA256, 32) {
			fail(w, 422, "INVALID_BUDGET_OR_IDENTITY")
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 55*time.Second)
		defer cancel()
		m, e := client.Manifest(ctx, target)
		if e != nil || m.ManifestSHA256 != q.ManifestSHA256 {
			fail(w, 409, "MANIFEST_NOT_VERIFIED_OR_CHANGED")
			return
		}
		// Request ID is retained in unknown receipts; do not automatically replay.
		receipt, e := client.Acquire(ctx, m, q)
		if e != nil {
			writeJSON(w, 502, map[string]any{"error": "ACQUISITION_UNRESOLVED", "request_id": q.RequestID})
			return
		}
		data, e := client.ReadSample(ctx, receipt)
		if e != nil {
			writeJSON(w, 502, map[string]any{"error": "SAMPLE_READ_UNRESOLVED", "request_id": q.RequestID, "receipt": receipt})
			return
		}
		out := map[string]any{"request_id": q.RequestID, "receipt": receipt, "content_base64": data}
		if q.FileIndex >= 0 && q.FileIndex < len(m.Files) && strings.EqualFold(path.Ext(m.Files[q.FileIndex].Path), ".nfo") && q.Offset == 0 {
			out["descriptor_enrichment"] = decodeNFO(data, q.Length == m.Files[q.FileIndex].Size)
		}
		writeJSON(w, 200, out)
	})))
	return true
}

// No CORS; custom intent header excludes browser simple cross-origin requests.
// An Origin supplied by a browser must match this origin's host and HTTP(S) scheme.
// Reject cross-site/same-site fetch metadata. Do not trust forwarded host.
func inspectionIntent(r *http.Request) bool {
	if r.Header.Get("X-BCE-Intent") != "preview-v1" || r.Header.Get("Content-Type") != "application/json" {
		return false
	}
	if site := r.Header.Get("Sec-Fetch-Site"); site != "" && site != "same-origin" && site != "none" {
		return false
	}
	if origin := r.Header.Get("Origin"); origin != "" {
		u, err := url.Parse(origin)
		if err != nil || u.Host != r.Host || (u.Scheme != "https" && u.Scheme != "http") || u.User != nil || u.Path != "" || u.RawQuery != "" || u.Fragment != "" {
			return false
		}
	}
	return true
}
