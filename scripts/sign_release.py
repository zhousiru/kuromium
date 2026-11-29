#!/usr/bin/env python3
"""Ed25519 signing and verification utility for Kuromium release SHA256SUMS manifests."""

from __future__ import annotations

import argparse
import base64
import subprocess
import sys
from pathlib import Path


def _openssl(args: list[str], *, input_bytes: bytes | None = None) -> bytes:
    proc = subprocess.run(
        ["openssl", *args],
        input=input_bytes,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        check=True,
    )
    return proc.stdout


def cmd_keygen(args: argparse.Namespace) -> int:
    priv = Path(args.private_key)
    pub = Path(args.public_key)
    priv.parent.mkdir(parents=True, exist_ok=True)
    _openssl(["genpkey", "-algorithm", "ED25519", "-out", str(priv)])
    _openssl(["pkey", "-in", str(priv), "-pubout", "-out", str(pub)])
    print(f"Generated Ed25519 keypair: {priv} / {pub}")
    return 0


def cmd_sign(args: argparse.Namespace) -> int:
    manifest = Path(args.manifest)
    sig_out = Path(args.output or f"{manifest}.sig")
    raw_sig = _openssl([
        "pkeyutl", "-sign",
        "-inkey", str(args.private_key),
        "-rawin",
        "-in", str(manifest),
    ])
    sig_out.write_text(base64.b64encode(raw_sig).decode("ascii") + "\n", encoding="ascii")
    print(f"Signed {manifest} -> {sig_out}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    manifest = Path(args.manifest)
    sig_path = Path(args.signature or f"{manifest}.sig")
    raw_sig = base64.b64decode(sig_path.read_text(encoding="ascii").strip())
    tmp_sig = sig_path.with_suffix(".rawsig.tmp")
    try:
        tmp_sig.write_bytes(raw_sig)
        _openssl([
            "pkeyutl", "-verify",
            "-pubin",
            "-inkey", str(args.public_key),
            "-rawin",
            "-in", str(manifest),
            "-sigfile", str(tmp_sig),
        ])
    finally:
        tmp_sig.unlink(missing_ok=True)
    print(f"OK: valid Ed25519 signature for {manifest}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Kuromium Ed25519 release signing tool")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_k = sub.add_parser("keygen")
    p_k.add_argument("--private-key", required=True)
    p_k.add_argument("--public-key", required=True)
    p_k.set_defaults(func=cmd_keygen)

    p_s = sub.add_parser("sign")
    p_s.add_argument("--private-key", required=True)
    p_s.add_argument("--manifest", required=True)
    p_s.add_argument("--output", default=None)
    p_s.set_defaults(func=cmd_sign)

    p_v = sub.add_parser("verify")
    p_v.add_argument("--public-key", required=True)
    p_v.add_argument("--manifest", required=True)
    p_v.add_argument("--signature", default=None)
    p_v.set_defaults(func=cmd_verify)

    args = ap.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
