#!/usr/bin/env python3
"""Check BCE deployment prerequisites for a local TrueNAS lowering pass.

This is not a Foundry deployment-plan, runtime, or ingress qualification.
Only fixed file/variable names and diagnostic codes are emitted.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import ssl
import stat
import subprocess
import sys
import time
from pathlib import Path

REQUIRED_TLS_FILES = ("Caddyfile", "server.crt", "server.key", "ca.crt")
REQUIRED_ENV_VARS = ("BCE_AUTH_PASSWORD",)
MAX_TLS_FILE_BYTES = 1024 * 1024
MAX_BUNDLE_CERTS = 16
OPENSSL_TIMEOUT_SECONDS = 5
PEM_CERT = re.compile(
    rb"-----BEGIN CERTIFICATE-----\r?\n[A-Za-z0-9+/=\r\n]+"
    rb"-----END CERTIFICATE-----"
)
PEM_KEY = re.compile(
    rb"-----BEGIN (RSA PRIVATE KEY|EC PRIVATE KEY|PRIVATE KEY)-----\r?\n"
    rb"[A-Za-z0-9+/=\r\n]+-----END \1-----"
)


class TLSProblem(Exception):
    """Fixed diagnostic code; never contains a path or credential."""


def read_regular_file(directory_fd: int, name: str) -> bytes:
    """Read one bounded snapshot, without following a final-component symlink."""
    # O_NONBLOCK prevents waiting on a FIFO before the regular-file check.
    fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory_fd)
    try:
        before = os.fstat(fd)
        if not stat.S_ISREG(before.st_mode):
            raise TLSProblem("not_regular_file")
        if name == "server.key" and stat.S_IMODE(before.st_mode) != 0o600:
            raise TLSProblem("unsafe_key_mode")
        if not before.st_mode & 0o444:
            raise TLSProblem("not_readable")
        if not 0 < before.st_size <= MAX_TLS_FILE_BYTES:
            raise TLSProblem("empty_or_oversized")
        data = bytearray()
        while len(data) <= MAX_TLS_FILE_BYTES:
            chunk = os.read(fd, min(65536, MAX_TLS_FILE_BYTES + 1 - len(data)))
            if not chunk:
                break
            data.extend(chunk)
        after = os.fstat(fd)
        if (
            len(data) != before.st_size
            or before.st_size != after.st_size
            or before.st_mtime_ns != after.st_mtime_ns
            or before.st_ctime_ns != after.st_ctime_ns
        ):
            raise TLSProblem("file_changed_during_read")
        if not data.strip():
            raise TLSProblem("empty_or_oversized")
        return bytes(data)
    finally:
        os.close(fd)


def openssl(binary: str, data: bytes, *args: str) -> bytes:
    """Use stdin for certificates and keys, never argv, disk copies, or logs."""
    try:
        result = subprocess.run(
            [binary, *args],
            input=data,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=OPENSSL_TIMEOUT_SECONDS,
            check=False,
            # Do not provide application credentials or OpenSSL overrides.
            env={"PATH": os.defpath, "LC_ALL": "C"},
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise TLSProblem("openssl_execution_failed") from exc
    if result.returncode:
        raise TLSProblem("tls_parse_or_validation_failed")
    return result.stdout


def certificate_blocks(data: bytes) -> list[bytes]:
    """Accept bounded PEM certificate bundles, with no trailing other material."""
    certificates = []
    end = 0
    for match in PEM_CERT.finditer(data):
        if data[end:match.start()].strip():
            raise TLSProblem("invalid_certificate_bundle")
        certificates.append(match.group() + b"\n")
        end = match.end()
        if len(certificates) > MAX_BUNDLE_CERTS:
            raise TLSProblem("too_many_certificates")
    if not certificates or data[end:].strip():
        raise TLSProblem("invalid_certificate_bundle")
    return certificates


def check_certificate(binary: str, pem: bytes, purpose: str, ca: bool) -> None:
    # Do not combine -purpose with -ext filtering: some OpenSSL builds
    # incorrectly report a permitted purpose when the EKU is filtered out.
    result = openssl(binary, pem, "x509", "-noout", "-dates", "-purpose").decode("ascii", "replace")
    constraints = openssl(
        binary, pem, "x509", "-noout", "-ext", "basicConstraints"
    ).decode("ascii", "replace")
    lines = result.splitlines()
    try:
        not_before, = [ssl.cert_time_to_seconds(line.split("=", 1)[1])
                       for line in lines if line.startswith("notBefore=")]
        not_after, = [ssl.cert_time_to_seconds(line.split("=", 1)[1])
                      for line in lines if line.startswith("notAfter=")]
    except (ValueError, OverflowError) as exc:
        raise TLSProblem("invalid_certificate_dates") from exc
    if not not_before <= time.time() < not_after:
        raise TLSProblem("certificate_not_currently_valid")
    is_ca = bool(re.search(r"\bCA:TRUE\b", constraints))
    if is_ca != ca:
        raise TLSProblem("incorrect_ca_role")
    if not any(line.strip() == f"{purpose} : Yes" for line in lines):
        raise TLSProblem("incorrect_certificate_purpose")


def check_tls(data: dict[str, bytes]) -> list[dict[str, str]]:
    """Validate server/key pairing and independent mTLS client trust anchors.

    ca.crt is the CLIENT trust bundle and need not issue server.crt.
    """
    issues = []
    binary = shutil.which("openssl", path=os.defpath)
    if binary is None:
        return [{"file": "openssl", "code": "openssl_unavailable"}]

    leaf = None
    if "server.crt" in data:
        try:
            chain = certificate_blocks(data["server.crt"])
            check_certificate(binary, chain[0], "SSL server", ca=False)
            for intermediate in chain[1:]:
                check_certificate(binary, intermediate, "SSL server CA", ca=True)
            leaf = openssl(binary, chain[0], "x509", "-noout", "-pubkey")
        except TLSProblem as exc:
            issues.append({"file": "server.crt", "code": str(exc)})

    if "server.key" in data:
        try:
            # This deployment has no passphrase mechanism. Require exactly one
            # unencrypted PKCS#8, PKCS#1 RSA or SEC1 EC PEM private key.
            if not PEM_KEY.fullmatch(data["server.key"].strip()):
                raise TLSProblem("invalid_or_encrypted_key_pem")
            openssl(binary, data["server.key"], "pkey", "-check", "-noout", "-passin", "pass:")
            key = openssl(binary, data["server.key"], "pkey", "-pubout", "-passin", "pass:")
            if leaf is not None and leaf != key:
                raise TLSProblem("server_key_mismatch")
        except TLSProblem as exc:
            issues.append({"file": "server.key", "code": str(exc)})

    if "ca.crt" in data:
        try:
            for anchor in certificate_blocks(data["ca.crt"]):
                check_certificate(binary, anchor, "SSL client CA", ca=True)
        except TLSProblem as exc:
            issues.append({"file": "ca.crt", "code": str(exc)})
    return issues


def check(tls_dir: Path) -> dict:
    missing_tls = []
    invalid_tls = []
    data = {}
    dir_exists = False
    try:
        fd = os.open(tls_dir, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        missing_tls.extend(REQUIRED_TLS_FILES)
    except OSError:
        invalid_tls.append({"file": "tls_directory", "code": "not_readable_directory"})
    else:
        dir_exists = True
        try:
            for name in REQUIRED_TLS_FILES:
                try:
                    data[name] = read_regular_file(fd, name)
                except FileNotFoundError:
                    missing_tls.append(name)
                except TLSProblem as exc:
                    invalid_tls.append({"file": name, "code": str(exc)})
                except PermissionError:
                    invalid_tls.append({"file": name, "code": "not_readable"})
                except OSError:
                    invalid_tls.append({"file": name, "code": "not_readable_regular_file"})
        finally:
            os.close(fd)

    if data:
        invalid_tls.extend(check_tls(data))

    # Match the wrapper default and validate byte lengths, like Go main.go.
    # An empty/missing username is replaced by Compose's explorer default.
    user = os.environ.get("BCE_AUTH_USER") or "explorer"
    password = os.environ.get("BCE_AUTH_PASSWORD", "")
    missing_env = [name for name in REQUIRED_ENV_VARS if not os.environ.get(name)]
    invalid_env = []
    if len(os.fsencode(user)) > 256 or any(c in user for c in ":\r\n"):
        invalid_env.append("BCE_AUTH_USER")
    if password and (
        not 16 <= len(os.fsencode(password)) <= 1024
        or any(c in password for c in "\r\n")
    ):
        invalid_env.append("BCE_AUTH_PASSWORD")

    return {
        "app": "bitmagnet-concept-explorer",
        "scope": "prerequisites_only",
        "deployment_qualified": False,
        "ok": not (missing_tls or invalid_tls or missing_env or invalid_env),
        "tls_dir_exists": dir_exists,
        "missing_tls_files": missing_tls,
        "invalid_tls_files": invalid_tls,
        "missing_env_vars": missing_env,
        "invalid_env_vars": invalid_env,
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
