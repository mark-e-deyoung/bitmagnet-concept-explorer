"""Public-synthetic BCE lowering-prerequisite regression tests.

Creates disposable certificates and keys; never uses a real TLS directory or
performs a deployment. Run with python3 -m unittest discover.
"""

import importlib.util
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

SCRIPT = Path(__file__).with_name("lower-check.py")
PASSWORD = "synthetic-bce-passphrase"


class LowerCheckTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.openssl = shutil.which("openssl", path=os.defpath)
        if not cls.openssl:
            raise RuntimeError("OpenSSL required for synthetic TLS tests")
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        cls.root = Path(cls.tmp.name)
        cls.good = cls.root / "good"
        cls.good.mkdir()
        (cls.good / "Caddyfile").write_text("# PUBLIC-SYNTHETIC\n:3443 { respond \"fixture\" }\n")

        # Use different issuing and client trust CAs to confirm that ca.crt,
        # the CLIENT trust bundle, is not mistaken for the server issuer.
        for label in ("issuer", "client"):
            cls.run_openssl(
                "req", "-x509", "-newkey", "ec",
                "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
                "-subj", f"/CN=synthetic-{label}.invalid", "-days", "2",
                "-addext", "basicConstraints=critical,CA:TRUE",
                "-addext", "keyUsage=critical,keyCertSign,cRLSign",
                "-keyout", str(cls.root / f"{label}.key"),
                "-out", str(cls.root / f"{label}.crt"),
            )
        cls.run_openssl(
            "req", "-new", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes",
            "-subj", "/CN=synthetic-server.invalid",
            "-keyout", str(cls.good / "server.key"),
            "-out", str(cls.root / "server.csr"),
        )
        (cls.good / "server.key").chmod(0o600)
        cls.ext = cls.root / "server.ext"
        cls.ext.write_text(
            "basicConstraints=critical,CA:FALSE\n"
            "keyUsage=critical,digitalSignature\n"
            "extendedKeyUsage=serverAuth\n"
            "subjectAltName=DNS:synthetic-server.invalid\n"
        )
        cls.sign_server(cls.good / "server.crt", days="1", serial="1")
        # openssl ca supports explicit validity dates across OpenSSL releases.
        (cls.root / "index.txt").touch()
        (cls.root / "serial").write_text("02\n")
        config = cls.root / "issuer.cnf"
        config.write_text(
            "[ ca ]\ndefault_ca=fixture\n[ fixture ]\n"
            f"database={cls.root / 'index.txt'}\n"
            f"serial={cls.root / 'serial'}\nnew_certs_dir={cls.root}\n"
            f"certificate={cls.root / 'issuer.crt'}\nprivate_key={cls.root / 'issuer.key'}\n"
            "default_md=sha256\npolicy=fixture_policy\n"
            "[ fixture_policy ]\ncommonName=supplied\n"
        )
        cls.run_openssl(
            "ca", "-batch", "-notext", "-config", str(config),
            "-in", str(cls.root / "server.csr"), "-extfile", str(cls.ext),
            "-startdate", "20000101000000Z", "-enddate", "20010101000000Z",
            "-out", str(cls.root / "expired.crt"),
        )
        cls.ext.write_text("basicConstraints=critical,CA:FALSE\nextendedKeyUsage=clientAuth\n")
        cls.sign_server(cls.root / "wrong-purpose.crt", days="1", serial="3")
        shutil.copyfile(cls.root / "client.crt", cls.good / "ca.crt")
        cls.run_openssl(
            "pkey", "-in", str(cls.good / "server.key"), "-aes-256-cbc",
            "-passout", "pass:synthetic-fixture-only", "-out", str(cls.root / "encrypted.key")
        )

    @classmethod
    def run_openssl(cls, *args):
        subprocess.run(
            [cls.openssl, *args], check=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            timeout=10, env={"PATH": os.defpath, "LC_ALL": "C"},
        )

    @classmethod
    def sign_server(cls, out, *, days, serial):
        cls.run_openssl(
            "x509", "-req", "-in", str(cls.root / "server.csr"),
            "-CA", str(cls.root / "issuer.crt"), "-CAkey", str(cls.root / "issuer.key"),
            "-set_serial", serial, "-days", days, "-extfile", str(cls.ext),
            "-out", str(out),
        )

    def setUp(self):
        self.case = tempfile.TemporaryDirectory()
        self.addCleanup(self.case.cleanup)
        self.tls = Path(self.case.name) / "tls"
        shutil.copytree(self.good, self.tls)

    def cli(self, password=PASSWORD, user=None, tls=None, ready=False):
        env = {"PATH": os.defpath, "LC_ALL": "C"}
        if password is not None:
            env["BCE_AUTH_PASSWORD"] = password
        if user is not None:
            env["BCE_AUTH_USER"] = user
        result = subprocess.run(
            [sys.executable, "-IB", str(SCRIPT), "--tls-dir", str(tls or self.tls)],
            env=env, text=True, capture_output=True, timeout=20,
        )
        self.assertEqual(result.returncode, 0 if ready else 2, result.stdout)
        self.assertEqual(result.stderr, "")
        receipt = json.loads(result.stdout)
        self.assertIs(receipt["ok"], ready)
        self.assertIs(receipt["deployment_qualified"], False)
        self.assertEqual(receipt["scope"], "prerequisites_only")
        self.assertNotIn(PASSWORD, result.stdout)
        self.assertNotIn(str(self.tls), result.stdout)
        return receipt

    def assert_tls_code(self, file, code):
        receipt = self.cli()
        self.assertIn({"file": file, "code": code}, receipt["invalid_tls_files"])

    def test_valid_distinct_client_trust_ca(self):
        self.assertNotEqual((self.root / "issuer.crt").read_bytes(),
                            (self.good / "ca.crt").read_bytes())
        self.cli(ready=True)

    def test_valid_server_chain_and_client_ca_bundle(self):
        with (self.tls / "server.crt").open("ab") as f:
            f.write((self.root / "issuer.crt").read_bytes())
        with (self.tls / "ca.crt").open("ab") as f:
            f.write((self.root / "issuer.crt").read_bytes())
        self.cli(ready=True)

    def test_original_false_ready(self):
        for name in ("Caddyfile", "server.crt", "server.key", "ca.crt"):
            (self.tls / name).write_bytes(b"")
        (self.tls / "server.key").chmod(0o644)
        receipt = self.cli(password="x")
        self.assertEqual(receipt["invalid_env_vars"], ["BCE_AUTH_PASSWORD"])
        self.assertEqual(len(receipt["invalid_tls_files"]), 4)

    def test_password_bounds_follow_go_bytes(self):
        for password in ("x", "é" * 7, "a" * 1025, "a" * 16 + "\r", "a" * 16 + "\n"):
            with self.subTest(length=len(password)):
                receipt = self.cli(password=password)
                self.assertEqual(receipt["invalid_env_vars"], ["BCE_AUTH_PASSWORD"])
        for password in ("é" * 8, "a" * 1024, "a" * 15 + ":"):
            with self.subTest(length=len(password)):
                self.cli(password=password, ready=True)

    def test_missing_and_empty_password(self):
        for password in (None, ""):
            with self.subTest(empty=password == ""):
                receipt = self.cli(password=password)
                self.assertEqual(receipt["missing_env_vars"], ["BCE_AUTH_PASSWORD"])

    def test_username_bounds_follow_go_bytes_and_compose_default(self):
        for user in ("a:b", "a\rx", "a\nx", "é" * 129):
            with self.subTest(length=len(user)):
                receipt = self.cli(user=user)
                self.assertEqual(receipt["invalid_env_vars"], ["BCE_AUTH_USER"])
        for user in (None, "", "é" * 128):
            with self.subTest(default=not user):
                self.cli(user=user, ready=True)

    def test_missing_ca(self):
        (self.tls / "ca.crt").unlink()
        self.assertIn("ca.crt", self.cli()["missing_tls_files"])

    def test_unavailable_directory(self):
        receipt = self.cli(tls=self.tls / "missing")
        self.assertFalse(receipt["tls_dir_exists"])
        self.assertEqual(len(receipt["missing_tls_files"]), 4)

    def test_key_mode(self):
        (self.tls / "server.key").chmod(0o640)
        self.assert_tls_code("server.key", "unsafe_key_mode")

    def test_unreadable_file_even_for_privileged_checker(self):
        (self.tls / "Caddyfile").chmod(0)
        self.assert_tls_code("Caddyfile", "not_readable")

    def test_empty_and_oversized_file(self):
        for data in (b"\n \n", b"a" * (1024 * 1024 + 1)):
            with self.subTest(size=len(data)):
                (self.tls / "Caddyfile").write_bytes(data)
                self.assert_tls_code("Caddyfile", "empty_or_oversized")

    def test_key_mismatch(self):
        shutil.copyfile(self.root / "client.key", self.tls / "server.key")
        self.assert_tls_code("server.key", "server_key_mismatch")

    def test_encrypted_key_rejected(self):
        shutil.copyfile(self.root / "encrypted.key", self.tls / "server.key")
        self.assert_tls_code("server.key", "invalid_or_encrypted_key_pem")

    def test_malformed_key_not_exposed(self):
        (self.tls / "server.key").write_text(PASSWORD)
        self.assert_tls_code("server.key", "invalid_or_encrypted_key_pem")

    def test_ca_must_be_ca(self):
        shutil.copyfile(self.root / "wrong-purpose.crt", self.tls / "ca.crt")
        self.assert_tls_code("ca.crt", "incorrect_ca_role")

    def test_wrong_server_purpose(self):
        shutil.copyfile(self.root / "wrong-purpose.crt", self.tls / "server.crt")
        self.assert_tls_code("server.crt", "incorrect_certificate_purpose")

    def test_expired_server(self):
        shutil.copyfile(self.root / "expired.crt", self.tls / "server.crt")
        self.assert_tls_code("server.crt", "certificate_not_currently_valid")

    def test_malformed_and_trailing_certificate_material(self):
        (self.tls / "ca.crt").write_bytes(b"not-a-certificate")
        self.assert_tls_code("ca.crt", "invalid_certificate_bundle")
        shutil.copyfile(self.good / "ca.crt", self.tls / "ca.crt")
        with (self.tls / "ca.crt").open("ab") as f:
            f.write(PASSWORD.encode())
        self.assert_tls_code("ca.crt", "invalid_certificate_bundle")

    def test_symlink_tls_file_rejected(self):
        (self.tls / "ca.crt").unlink()
        (self.tls / "ca.crt").symlink_to(self.good / "ca.crt")
        self.assert_tls_code("ca.crt", "not_readable_regular_file")

    def test_symlink_tls_directory_rejected(self):
        linked = Path(self.case.name) / "linked"
        linked.symlink_to(self.tls, target_is_directory=True)
        receipt = self.cli(tls=linked)
        self.assertIn({"file": "tls_directory", "code": "not_readable_directory"},
                      receipt["invalid_tls_files"])

    def test_fifo_file_rejected_without_blocking(self):
        (self.tls / "ca.crt").unlink()
        os.mkfifo(self.tls / "ca.crt")
        self.assert_tls_code("ca.crt", "not_regular_file")

    @staticmethod
    def module():
        spec = importlib.util.spec_from_file_location("lower_check", SCRIPT)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    def test_unavailable_openssl_blocks(self):
        mod = self.module()
        with mock.patch.object(mod.shutil, "which", return_value=None):
            issues = mod.check_tls({"server.crt": (self.tls / "server.crt").read_bytes()})
        self.assertEqual(issues, [{"file": "openssl", "code": "openssl_unavailable"}])

    def test_not_yet_valid_certificate(self):
        mod = self.module()
        cert = (self.tls / "server.crt").read_bytes()
        with mock.patch.object(mod.time, "time", return_value=0):
            with self.assertRaisesRegex(mod.TLSProblem, "^certificate_not_currently_valid$"):
                mod.check_certificate(self.openssl, cert, "SSL server", ca=False)


if __name__ == "__main__":
    unittest.main()
