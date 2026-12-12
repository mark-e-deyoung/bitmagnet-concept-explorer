"""Native Git revision and issuer-witness controls on owned public/synthetic sources.

The public history is object/ancestry evidence only. A separate generated
signer and verifier demonstrate native Git SSH signature semantics with an
explicit fixture trust root; neither is an external publisher admission.
No private key or repository data is exported from the temporary fixture.
"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile

R14 = "3b1c6ab123a2f9782d4e4f2714c0027f7c14fdcc"
R15 = "3c304890cbd591f898fc337195fd4be7b989e75f"
CHANGED = "research/direct-source-bakeoff/wave-n/durable_window.py"
UNCHANGED = "research/direct-source-bakeoff/wave-l/window_guard.py"


def run(cwd, args, data=None, success=True):
    env = dict(os.environ, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT="0", LC_ALL="C")
    p = subprocess.run(args, cwd=cwd, input=data, capture_output=True, env=env, timeout=15)
    assert (p.returncode == 0) == success, (args[0], args[1], p.returncode, p.stderr[-500:])
    return p.stdout


def git(cwd, *args, data=None, success=True):
    return run(cwd, ["git", *args], data=data, success=success)


def value(cwd, *args):
    return git(cwd, *args).decode().strip()


def emit(case, **kw):
    print(json.dumps({"case": case, **kw}, sort_keys=True), flush=True)


def observed_history(audit, witness):
    assert value(audit, "rev-parse", "HEAD^") == R15
    assert value(witness, "rev-parse", "HEAD") == R15
    git(audit, "merge-base", "--is-ancestor", R14, R15)
    for path in (CHANGED, UNCHANGED):
        a = git(audit, "show", R15 + ":" + path)
        b = git(witness, "show", R15 + ":" + path)
        assert a == b
        expected = value(audit, "rev-parse", R15 + ":" + path)
        assert git(witness, "hash-object", "--stdin", data=b).decode().strip() == expected
        previous = value(audit, "rev-parse", R14 + ":" + path)
        assert (expected != previous) == (path == CHANGED)
    raw = git(witness, "cat-file", "commit", R15)
    assert git(audit, "hash-object", "-t", "commit", "--stdin", data=raw).decode().strip() == R15
    assert b"parent " + R14.encode() + b"\n" in raw
    assert value(audit, "rev-parse", R15 + "^{tree}") == value(witness, "rev-parse", "HEAD^{tree}")
    assert value(audit, "diff", "--name-status", R14, R15, "--", CHANGED) == "M\t" + CHANGED
    assert value(audit, "diff", "--name-status", R14, R15, "--", UNCHANGED) == ""
    emit("actual_owned_git_lineage", verdict="PASS", revision=R15, parent=R14,
         observed_checkout_count=2, independent_publisher_count="UNKNOWN",
         signature_header_present=b"\ngpgsig " in raw, issuer_verified=False)


def signed_fixture(root):
    source, witness = root / "source", root / "verifier"
    source.mkdir()
    git(source, "init", "-q")
    git(source, "config", "user.name", "Fixture Issuer")
    git(source, "config", "user.email", "fixture@example.invalid")
    git(source, "config", "gpg.format", "ssh")
    key, wrong = root / "fixture-signing", root / "wrong-signing"
    for path in (key, wrong):
        run(root, ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(path)])
    git(source, "config", "user.signingkey", str(key))
    allowed, denied = root / "allowed", root / "denied"
    # Establish the expected fixture public key before the verifier reads source objects.
    allowed.write_text("fixture@example.invalid " + key.with_suffix(".pub").read_text().split(" ", 2)[0]
                       + " " + key.with_suffix(".pub").read_text().split(" ", 2)[1] + "\n")
    denied.write_text("fixture@example.invalid " + wrong.with_suffix(".pub").read_text().split(" ", 2)[0]
                      + " " + wrong.with_suffix(".pub").read_text().split(" ", 2)[1] + "\n")

    def commit(message, signed=True):
        git(source, "add", "-A")
        git(source, "commit", "-q", "-S" if signed else "--no-gpg-sign", "-m", message)
        return value(source, "rev-parse", "HEAD")

    file = source / "fixture.txt"
    file.write_text("synthetic original\n")
    first = commit("fixture initial")
    file.write_text("synthetic replacement\n")
    changed = commit("fixture update")
    file.unlink()
    deleted = commit("fixture deletion")
    file.write_text("synthetic original\n")
    restored = commit("fixture restoration")
    (source / "unsigned.txt").write_text("untrusted generated revision\n")
    unsigned = commit("unsigned fixture", signed=False)
    git(root, "clone", "-q", "--no-local", str(source), str(witness))
    def verify(revision, trust=allowed, success=True):
        git(witness, "-c", "gpg.format=ssh", "-c", "gpg.ssh.allowedSignersFile=" + str(trust),
            "verify-commit", revision, success=success)

    for rev in (first, changed, deleted, restored):
        verify(rev)
    verify(unsigned, success=False)
    verify(changed, trust=denied, success=False)
    raw = git(witness, "cat-file", "commit", changed)
    assert raw.count(b"fixture update\n") == 1
    tampered = raw.replace(b"fixture update\n", b"fixture altered\n")
    new = git(witness, "hash-object", "-t", "commit", "-w", "--stdin", data=tampered).decode().strip()
    assert new != changed
    verify(new, success=False)
    assert value(witness, "diff", "--name-status", first, changed, "--", "fixture.txt") == "M\tfixture.txt"
    assert value(witness, "diff", "--name-status", changed, deleted, "--", "fixture.txt") == "D\tfixture.txt"
    git(witness, "cat-file", "-e", deleted + ":fixture.txt", success=False)
    assert value(witness, "diff", "--name-status", deleted, restored, "--", "fixture.txt") == "A\tfixture.txt"
    assert value(witness, "rev-parse", first + ":fixture.txt") == value(witness, "rev-parse", restored + ":fixture.txt")
    assert first != restored
    git(witness, "merge-base", "--is-ancestor", first, restored)
    emit("fixture_issuer_and_revision", verdict="PASS", verified_signed_revisions=4,
         refused_unsigned_wrong_issuer_tampered=3, explicit_delete_and_restore=True,
         identical_content_distinct_revision=True, mirror_independence=False,
         external_publisher_verified=False)


if __name__ == "__main__":
    observed_history(pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2]))
    with tempfile.TemporaryDirectory() as tmp:
        signed_fixture(pathlib.Path(tmp))
    emit("wave_p_revision", verdict="PASS", external_provider=False)
