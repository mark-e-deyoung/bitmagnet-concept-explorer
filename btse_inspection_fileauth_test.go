package main

import (
    "net/http"
    "net/http/httptest"
    "os"
    "path/filepath"
    "strings"
    "testing"
)

// The private inspection route must resolve exactly the same file-backed
// credentials as the primary server. It must not probe BTSE for capabilities.
func TestBTSEInspectionFileBackedAuth(t *testing.T) {
    secret := "synthetic-inspection-password-2026"
    path := filepath.Join(t.TempDir(), "password")
    if err := os.WriteFile(path, []byte(secret+"\n"), 0600); err != nil {
        t.Fatal(err)
    }
    t.Setenv("BCE_AUTH_USER", "fixture-operator")
    t.Setenv("BCE_AUTH_PASSWORD", "")
    t.Setenv("BCE_AUTH_PASSWORD_FILE", path)
    t.Setenv("BCE_BTSE_INSPECTION", "1")
    t.Setenv("BCE_BTSE_PREVIEW_TARGET", strings.Repeat("a", 40))
    t.Setenv("BCE_BTSE_PREVIEW_EPOCH", "1")
    t.Setenv("BCE_BTSE_PREVIEW_URL", "http://127.0.0.1:19889")
    t.Setenv("BCE_BTSE_PREVIEW_TOKEN", "synthetic-btse-credential-only")
    mux := http.NewServeMux()
    if !registerBTSEInspection(mux) {
        t.Fatal("valid file-backed operator did not admit inspection capability")
    }
    for _, tc := range []struct {
        name, username, password string
        want int
    }{
        {"authorized file", "fixture-operator", secret, 200},
        {"bad password", "fixture-operator", "wrong", 401},
        {"bad user", "other", secret, 401},
        {"missing", "", "", 401},
    } {
        t.Run(tc.name, func(t *testing.T) {
            req := httptest.NewRequest(http.MethodGet, "/api/v1/inspection/capabilities", nil)
            if tc.username != "" {
                req.SetBasicAuth(tc.username, tc.password)
            }
            w := httptest.NewRecorder()
            mux.ServeHTTP(w, req)
            if w.Code != tc.want {
                t.Fatalf("got status %d, want %d", w.Code, tc.want)
            }
            if strings.Contains(w.Body.String(), secret) {
                t.Fatal("password escaped in capability response")
            }
        })
    }
    // Multiple password sources must not activate any inspection route.
    t.Setenv("BCE_AUTH_PASSWORD", secret)
    denied := http.NewServeMux()
    if registerBTSEInspection(denied) {
        t.Fatal("ambiguous auth sources admitted inspection")
    }
    req := httptest.NewRequest(http.MethodGet, "/api/v1/inspection/capabilities", nil)
    w := httptest.NewRecorder()
    denied.ServeHTTP(w, req)
    if w.Code != http.StatusNotFound {
        t.Fatalf("ambiguous inspection path exposed: %d", w.Code)
    }
}
