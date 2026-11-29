package main

import (
	"context"
	"errors"
	"net"
	"net/http"
	"net/url"
	"os"
	"strings"
	"time"
	"unicode"
	"unicode/utf8"
)

// This is an explicitly opt-in *local SearXNG* read-only adapter. It has no
// CPE plan/semantic authority, no Bitmagnet write path and no external engine.
// Production server authentication remains the existing outer Basic Auth.
type cqpLocalResult struct {
	URL     string `json:"url"`
	Title   string `json:"title"`
	Content string `json:"content"`
}

func cqpUIBase() (string, error) {
	raw := strings.TrimSpace(os.Getenv("BCE_CQP_PRIVATE_UI_BASE_URL"))
	u, e := url.Parse(raw)
	if e != nil || u.Host == "" || u.User != nil || u.RawQuery != "" || u.Fragment != "" || u.RawPath != "" || (u.Path != "" && u.Path != "/") || u.Opaque != "" {
		return "", errors.New("invalid private UI base URL")
	}
	ip := net.ParseIP(u.Hostname())
	localAddress := u.Hostname() == "localhost" || (ip != nil && ip.IsLoopback())
	privateAddress := localAddress || (ip != nil && ip.IsPrivate()) || strings.HasSuffix(u.Hostname(), ".local") || strings.HasSuffix(u.Hostname(), ".internal") || strings.HasSuffix(u.Hostname(), ".fritz.box")
	if !privateAddress || (u.Scheme != "https" && !(u.Scheme == "http" && localAddress)) {
		return "", errors.New("result URL must be private HTTPS or loopback HTTP")
	}
	u.RawQuery = ""
	u.Fragment = ""
	u.Path = "/"
	return u.String(), nil
}
func cqpLocalClientIP(r *http.Request) bool {
	host, _, e := net.SplitHostPort(r.RemoteAddr)
	if e != nil {
		return false
	}
	ip := net.ParseIP(host)
	return ip != nil && (ip.IsPrivate() || ip.IsLoopback())
}
func cqpLocalTerm(v string) bool {
	v = strings.TrimSpace(v)
	if !utf8.ValidString(v) || len([]rune(v)) == 0 || len([]rune(v)) > 160 {
		return false
	}
	found := false
	for _, r := range v {
		if unicode.IsControl(r) {
			return false
		}
		if unicode.IsLetter(r) || unicode.IsNumber(r) {
			found = true
		}
	}
	return found
}
func cqpLocalTitle(v string) string {
	v = strings.TrimSpace(v)
	if !utf8.ValidString(v) {
		return ""
	}
	clean := make([]rune, 0, 160)
	for _, r := range v {
		if unicode.IsControl(r) {
			continue
		}
		clean = append(clean, r)
		if len(clean) >= 160 {
			break
		}
	}
	return strings.TrimSpace(string(clean))
}
func registerCQPLocalSearch(mux *http.ServeMux) {
	mux.HandleFunc("GET /api/v1/cqp/bitmagnet/search", func(w http.ResponseWriter, r *http.Request) {
		// Never silently enable this cross-service disclosure on a running host.
		if os.Getenv("BCE_CQP_LOCAL_SEARCH_ENABLED") != "true" {
			writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "local CQP engine not enabled"})
			return
		}
		if !cqpLocalClientIP(r) {
			writeJSON(w, http.StatusForbidden, map[string]string{"error": "local CQP engine requires private peer"})
			return
		}
		base, e := cqpUIBase()
		if e != nil {
			writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "private CQP UI base not qualified"})
			return
		}
		query := r.URL.Query()
		terms, ok := query["q"]
		if !ok || len(terms) != 1 || len(query) != 1 || !cqpLocalTerm(terms[0]) {
			writeJSON(w, http.StatusUnprocessableEntity, map[string]string{"error": "invalid or nonliteral local query"})
			return
		}
		ctx, cancel := context.WithTimeout(r.Context(), 10*time.Second)
		defer cancel()
		// Deliberately no IncludeWeb, expansions, CPE publication or user policy.
		observation, e := execute(ctx, Request{Query: terms[0], IncludeWeb: false})
		if e != nil || observation.State != "complete" || len(observation.Failures) > 0 {
			writeJSON(w, http.StatusServiceUnavailable, map[string]string{"error": "local Bitmagnet query unavailable or incomplete"})
			return
		}
		rows := make([]cqpLocalResult, 0, 20)
		for _, item := range observation.Results {
			title := cqpLocalTitle(item.Title)
			if title == "" {
				continue
			}
			if len(rows) == 20 {
				break
			}
			// No raw infohash, private file paths, credentials or exact catalog claim.
			// No per-item deep link is claimed; the link opens the private BCE workbench.
			rows = append(rows, cqpLocalResult{URL: base, Title: title, Content: "Read-only local Bitmagnet index candidate; inspect separately in BCE. Not a verified work identity."})
		}
		w.Header().Set("Referrer-Policy", "no-referrer")
		writeJSON(w, http.StatusOK, struct {
			Results []cqpLocalResult `json:"results"`
			State   string           `json:"state"`
		}{Results: rows, State: "bounded_local_candidate_only"})
	})
}
