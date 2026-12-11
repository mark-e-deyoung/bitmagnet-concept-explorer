package main

import (
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// A password-file rotation between startup admission and handler registration
// must not split outer HTTP and BTSE inspection authority within one process.
func TestOneStartupCredentialAcrossAuthPlanes(t *testing.T) {
	oldPassword := "synthetic-old-password-2026"
	newPassword := "synthetic-new-password-2026"
	secretFile := filepath.Join(t.TempDir(), "password")
	if err := os.WriteFile(secretFile, []byte(oldPassword+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	t.Setenv("BCE_AUTH_USER", "fixture-operator")
	t.Setenv("BCE_AUTH_PASSWORD", "")
	t.Setenv("BCE_AUTH_PASSWORD_FILE", secretFile)
	t.Setenv("BCE_BTSE_INSPECTION", "1")
	t.Setenv("BCE_BTSE_PREVIEW_TARGET", strings.Repeat("a", 40))
	t.Setenv("BCE_BTSE_PREVIEW_EPOCH", "1")
	t.Setenv("BCE_BTSE_PREVIEW_URL", "http://127.0.0.1:19889")
	t.Setenv("BCE_BTSE_PREVIEW_TOKEN", "synthetic-btse-credential-only")
	accepted, err := resolveAuthPassword("", secretFile)
	if err != nil || accepted != oldPassword {
		t.Fatalf("startup identity failed: %v", err)
	}
	if err := os.WriteFile(secretFile, []byte(newPassword+"\n"), 0600); err != nil {
		t.Fatal(err)
	}
	server := authenticated(handlerWithAuth("fixture-operator", accepted), "fixture-operator", accepted)
	for _, tc := range []struct {
		name, password string
		want           int
	}{
		{"startup authorization survives intervening rotation", oldPassword, http.StatusOK},
		{"new password does not split authority before restart", newPassword, http.StatusUnauthorized},
		{"invalid password", "wrong", http.StatusUnauthorized},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest(http.MethodGet, "/api/v1/inspection/capabilities", nil)
			r.SetBasicAuth("fixture-operator", tc.password)
			w := httptest.NewRecorder()
			server.ServeHTTP(w, r)
			if w.Code != tc.want {
				t.Fatalf("status %d, want %d", w.Code, tc.want)
			}
			if strings.Contains(w.Body.String(), oldPassword) || strings.Contains(w.Body.String(), newPassword) {
				t.Fatal("file-backed credential appeared in response")
			}
		})
	}
}
