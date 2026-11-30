package main

import (
	"os"
	"path/filepath"
	"strings"
	"testing"
)

func TestResolveAuthPassword(t *testing.T) {
	const password = "synthetic-password-2026"
	for _, test := range []struct {
		name, contents, want string
		invalid              bool
	}{
		{name: "raw", contents: password, want: password},
		{name: "LF", contents: password + "\n", want: password},
		{name: "CRLF", contents: password + "\r\n", want: password},
		{name: "spaces kept", contents: " " + password + " \n", want: " " + password + " "},
		{name: "maximum", contents: strings.Repeat("a", maxAuthPasswordBytes) + "\r\n", want: strings.Repeat("a", maxAuthPasswordBytes)},
		{name: "empty", contents: "\n", invalid: true},
		{name: "short", contents: "short", invalid: true},
		{name: "multiple lines", contents: password + "\n\n", invalid: true},
		{name: "oversized", contents: strings.Repeat("a", maxAuthPasswordBytes+8192), invalid: true},
	} {
		t.Run(test.name, func(t *testing.T) {
			path := filepath.Join(t.TempDir(), "password")
			if err := os.WriteFile(path, []byte(test.contents), 0600); err != nil {
				t.Fatal(err)
			}
			got, err := resolveAuthPassword("", path)
			if err == nil {
				err = validateListenAuth("0.0.0.0:3086", "explorer", got)
			}
			if (err != nil) != test.invalid || (!test.invalid && got != test.want) {
				t.Fatal("password file result differs from expected validation")
			}
		})
	}

	dir := t.TempDir()
	for _, input := range [][2]string{{password, dir}, {"", dir}, {"", filepath.Join(dir, "missing")}} {
		if _, err := resolveAuthPassword(input[0], input[1]); err == nil {
			t.Fatal("expected ambiguous or unavailable password file to fail")
		}
	}
	if got, err := resolveAuthPassword(password, ""); err != nil || got != password {
		t.Fatal("existing environment password configuration must still work")
	}
}
