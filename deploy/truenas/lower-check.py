#!/usr/bin/env python3
"""Preflight lowering check for the TrueNAS bitmagnet-concept-explorer app.

Verifies host mTLS assets and required environment variables before a TrueNAS
App Foundry / midclt lowering pass. Never prints secret values.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

REQUIRED_TLS_FILES = ("Caddyfile", "server.crt", "server.key", "ca.crt")
REQUIRED_ENV_VARS = ("BCE_AUTH_PASSWORD",)


def check(tls_dir: Path) -> dict:
    missing_tls = [
        name for name in REQUIRED_TLS_FILES if not (tls_dir / name).is_file()
    ]
    missing_env = [name for name in REQUIRED_ENV_VARS if not os.environ.get(name)]
    ok = not missing_tls and not missing_env
    return {
        "app": "bitmagnet-concept-explorer",
        "ok": ok,
        "tls_dir": str(tls_dir),
        "tls_dir_exists": tls_dir.is_dir(),
        "missing_tls_files": missing_tls,
        "missing_env_vars": missing_env,
        "resource_limits": {
            "explorer": {"cpus": 1.0, "memory": "512m"},
            "caddy": {"cpus": 0.5, "memory": "256m"},
        },
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tls-dir",
        default=os.environ.get("BCE_TLS_DIR", "/mnt/Apps/sf-bitmagnet-concept-explorer/tls"),
        help="Host directory containing Caddyfile, server.crt, server.key, and ca.crt",
    )
    args = parser.parse_args()
    receipt = check(Path(args.tls_dir))
    print(json.dumps(receipt, indent=2))
    return 0 if receipt["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
