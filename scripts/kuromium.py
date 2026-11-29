#!/usr/bin/env python3
"""Kuromium build, patch, package, and verification CLI."""

from __future__ import annotations

import argparse
import hashlib
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_IMAGE = "kuromium-builder:ubuntu24"
DEFAULT_REMOTE_HOST = os.environ.get("KUROMIUM_REMOTE_HOST", "")
DEFAULT_REMOTE_REPO = os.environ.get("KUROMIUM_REMOTE_REPO", "projects/kuromium")
DEFAULT_WORKSPACE = Path(os.environ.get("KUROMIUM_WORKSPACE", str(Path.home() / "build" / "kuromium")))


def run(cmd: list[str], *, cwd: Path | None = None, env: dict[str, str] | None = None, check: bool = True) -> subprocess.CompletedProcess:
    printable = " ".join(shlex.quote(str(c)) for c in cmd)
    print(f"+ {printable}", flush=True)
    return subprocess.run(cmd, cwd=cwd, env=env, check=check)


def chromium_version() -> str:
    return (REPO_ROOT / "CHROMIUM_VERSION").read_text(encoding="utf-8").strip()


def out_dir_name(profile: str) -> str:
    """Per-milestone GN out dir (e.g. out/release-m158) so main (stable) and beta keep separate incremental builds."""
    major = chromium_version().split(".", 1)[0]
    return f"out/{profile}-m{major}"


def workspace_paths(workspace: Path) -> dict[str, Path]:
    return {
        "root": workspace,
        "chromium": workspace / "chromium",
        "src": workspace / "chromium" / "src",
        "sccache": workspace / "sccache",
        "tmp": workspace / "tmp",
        "home": workspace / "home",
        "dist": workspace / "dist",
    }


def ensure_workspace_dirs(paths: dict[str, Path]) -> None:
    for key in ("root", "chromium", "sccache", "tmp", "home", "dist"):
        paths[key].mkdir(parents=True, exist_ok=True)


def docker_run(
    script: str,
    *,
    workspace: Path,
    image: str = DEFAULT_IMAGE,
    memory: str = "32g",
    shm_size: str = "2g",
    proxy: str | None = None,
    extra_env: dict[str, str] | None = None,
    extra_mounts: list[str] | None = None,
) -> None:
    paths = workspace_paths(workspace)
    ensure_workspace_dirs(paths)

    env_flags: list[str] = [
        "-e", "HOME=/home/builder",
        "-e", "TMPDIR=/work/tmp",
        "-e", "SCCACHE_DIR=/work/sccache",
        "-e", "SCCACHE_CACHE_SIZE=50G",
        "-e", "DEPOT_TOOLS_UPDATE=0",
        "-e", f"CHROMIUM_VERSION={chromium_version()}",
    ]
    if proxy:
        for proxy_var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
            env_flags.extend(["-e", f"{proxy_var}={proxy}"])
        env_flags.extend(["-e", "NO_PROXY=localhost,127.0.0.1,::1", "-e", "no_proxy=localhost,127.0.0.1,::1"])
    else:
        for proxy_var in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "NO_PROXY", "http_proxy", "https_proxy", "all_proxy", "no_proxy"):
            val = os.environ.get(proxy_var)
            if val:
                env_flags.extend(["-e", f"{proxy_var}={val}"])
    if extra_env:
        for k, v in extra_env.items():
            env_flags.extend(["-e", f"{k}={v}"])

    cmd = [
        "docker", "run", "--rm",
        "--network=host",
        f"--memory={memory}",
        f"--shm-size={shm_size}",
        "-v", f"{REPO_ROOT}:/repo",
        "-v", f"{paths['chromium']}:/work/chromium",
        "-v", f"{paths['sccache']}:/work/sccache",
        "-v", f"{paths['tmp']}:/work/tmp",
        "-v", f"{paths['home']}:/home/builder",
        "-v", f"{paths['dist']}:/work/dist",
        *[a for m in (extra_mounts or []) for a in ("-v", m)],
        *env_flags,
        image,
        "bash", "-euo", "pipefail", "-c", script,
    ]
    run(cmd)


def cmd_docker_build(args: argparse.Namespace) -> None:
    uid = os.getuid()
    gid = os.getgid()
    proxy_args: list[str] = []
    if args.proxy:
        for var in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            proxy_args.extend(["--build-arg", f"{var}={args.proxy}"])
        proxy_args.extend(["--build-arg", "NO_PROXY=localhost,127.0.0.1,::1"])
    cmd = [
        "docker", "build",
        "--network=host",
        "--build-arg", f"USER_UID={uid}",
        "--build-arg", f"USER_GID={gid}",
        *proxy_args,
        "-f", str(REPO_ROOT / "docker" / "Dockerfile.builder"),
        "-t", args.image,
        str(REPO_ROOT / "docker"),
    ]
    run(cmd)


def cmd_sync(args: argparse.Namespace) -> None:
    ver = chromium_version()
    script = f"""
set -euo pipefail
mkdir -p /work/chromium
cd /work/chromium

cat > .gclient <<'EOF'
solutions = [
  {{
    "name": "src",
    "url": "https://chromium.googlesource.com/chromium/src.git",
    "managed": False,
    "custom_deps": {{}},
    "custom_vars": {{
      "checkout_pgo_profiles": False,
    }},
  }},
]
target_os = ["linux"]
EOF

if [ ! -d src/.git ]; then
  echo "=== Shallow cloning Chromium {ver} ==="
  git clone --depth=1 --branch "{ver}" https://chromium.googlesource.com/chromium/src.git src
else
  if ! git -C src rev-parse --verify -q "refs/tags/{ver}^{{commit}}" >/dev/null; then
    echo "=== Fetching Chromium tag {ver} (shallow) ==="
    git -C src fetch --depth=1 origin "refs/tags/{ver}:refs/tags/{ver}"
  fi
  echo "=== Ensuring checkout at tag {ver} ==="
  git -C src am --abort 2>/dev/null || true
  rm -rf src/.git/rebase-apply
  git -C src checkout -f "refs/tags/{ver}"
  if [ -d src/v8/.git ]; then
    git -C src/v8 am --abort 2>/dev/null || true
    git -C src/v8 rebase --abort 2>/dev/null || true
    rm -rf src/v8/.git/rebase-apply src/v8/.git/rebase-merge
    if git -C src/v8 rev-parse --verify -q refs/tags/kuromium-base >/dev/null; then
      git -C src/v8 checkout -f --detach refs/tags/kuromium-base
    else
      git -C src/v8 checkout -f --detach HEAD
    fi
    git -C src/v8 branch -D kuromium-dev 2>/dev/null || true
    git -C src/v8 tag -d kuromium-base 2>/dev/null || true
    git -C src/v8 tag -d "kuromium-base-{ver}" 2>/dev/null || true
  fi
fi

echo "=== Running gclient sync (shallow, jobs={args.jobs}) ==="
# src/ is unmanaged and already checked out at exact tag {ver}; omitting --revision src@...
# prevents gclient from triggering an unshallow full-history git fetch on chromium/src.
gclient sync \
  --no-history \
  --shallow \
  --force \
  --delete_unversioned_trees \
  -j {args.jobs}

echo "=== Sync complete: Chromium {ver} ==="
"""
    docker_run(script, workspace=args.workspace, image=args.image, memory=args.memory, proxy=args.proxy)


def read_patch_series() -> list[tuple[str, Path]]:
    series_file = REPO_ROOT / "patches" / "series"
    patches: list[tuple[str, Path]] = []
    for raw in series_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if ":" in line:
            subrepo, rel = line.split(":", 1)
            subrepo = subrepo.strip()
            rel = rel.strip()
        else:
            subrepo, rel = ".", line
        p = REPO_ROOT / "patches" / rel
        if not p.is_file():
            raise FileNotFoundError(f"Patch listed in series does not exist: {p}")
        patches.append((subrepo, p))
    return patches


def cmd_patch(args: argparse.Namespace) -> None:
    ver = chromium_version()
    patches = read_patch_series()
    subrepos = sorted({sr for sr, _ in patches if sr != "."})

    if args.reset:
        sub_reset = "\n".join(
            f'git -C /work/chromium/src/{shlex.quote(sr)} reset --hard HEAD && git -C /work/chromium/src/{shlex.quote(sr)} checkout -f'
            for sr in subrepos
        )
        script = f"""
set -euo pipefail
rsync -rlp --checksum /repo/src_overlay/ /work/chromium/src/
cd /work/chromium/src
git reset --hard "refs/tags/{ver}"
git clean -fd components/kuromium
{sub_reset}
echo "=== Reset src/ back to clean upstream tag {ver} ==="
"""
        docker_run(script, workspace=args.workspace, image=args.image, memory="8g")
        return

    if args.check:
        lines = []
        for sr, p in patches:
            rp = f"/repo/{p.relative_to(REPO_ROOT)}"
            target = "/work/chromium/src" if sr == "." else f"/work/chromium/src/{sr}"
            lines.append(f'echo "Checking [{sr}] {rp} ..." && git -C {shlex.quote(target)} apply --check {shlex.quote(rp)}')
        body = "\n".join(lines)
        script = f"""
set -euo pipefail
{body}
echo "=== All {len(patches)} patches apply cleanly ==="
"""
    else:
        sub_prep = []
        base_tag = f"kuromium-base-{ver}"
        for sr in subrepos:
            target = f"/work/chromium/src/{sr}"
            sub_prep.append(
                f'git -C {shlex.quote(target)} am --abort 2>/dev/null || true\n'
                f'rm -rf {shlex.quote(target)}/.git/rebase-apply\n'
                f'if ! git -C {shlex.quote(target)} rev-parse --verify -q refs/tags/{shlex.quote(base_tag)} >/dev/null; then '
                f'git -C {shlex.quote(target)} tag {shlex.quote(base_tag)} HEAD; fi\n'
                f'git -C {shlex.quote(target)} checkout -f {shlex.quote(base_tag)}\n'
                f'git -C {shlex.quote(target)} branch -f kuromium-dev {shlex.quote(base_tag)}\n'
                f'git -C {shlex.quote(target)} checkout kuromium-dev\n'
                f'git -C {shlex.quote(target)} config user.name "Kuromium Builder"\n'
                f'git -C {shlex.quote(target)} config user.email "builder@kuromium.local"'
            )
        sub_prep_str = "\n".join(sub_prep)

        apply_lines = []
        for sr, p in patches:
            rp = f"/repo/{p.relative_to(REPO_ROOT)}"
            target = "/work/chromium/src" if sr == "." else f"/work/chromium/src/{sr}"
            apply_lines.append(f'echo "Applying [{sr}] {rp} ..." && git -C {shlex.quote(target)} am {shlex.quote(rp)}')
        apply_str = "\n".join(apply_lines)

        script = f"""
set -euo pipefail
rsync -rlp --checksum /repo/src_overlay/ /work/chromium/src/
cd /work/chromium/src
git am --abort 2>/dev/null || true
rm -rf .git/rebase-apply
git checkout -f "refs/tags/{ver}"
git branch -f kuromium-dev "refs/tags/{ver}"
git checkout kuromium-dev
git config user.name "Kuromium Builder"
git config user.email "builder@kuromium.local"

{sub_prep_str}

echo "=== Syncing src_overlay/ into src/ ==="
rsync -rlp --checksum /repo/src_overlay/ /work/chromium/src/

{apply_str}
echo "=== Applied {len(patches)} patches on branch kuromium-dev ({ver}) ==="
"""
    docker_run(script, workspace=args.workspace, image=args.image, memory="8g")


def cmd_build(args: argparse.Namespace) -> None:
    profile = args.profile
    out_dir = out_dir_name(profile)
    targets = " ".join(shlex.quote(t) for t in args.target)

    common_gn = (REPO_ROOT / "config" / "args.common.gn").read_text(encoding="utf-8")
    profile_gn = (REPO_ROOT / "config" / f"args.{profile}.gn").read_text(encoding="utf-8")
    merged_gn = f"# Auto-generated by kuromium.py ({profile})\n\n{common_gn}\n{profile_gn}\n"

    pgo_hook = ""
    if profile == "release":
        pgo_hook = f"""
PGO_EXPECTED="$(cat chrome/build/linux.pgo.txt 2>/dev/null || true)"
if [ -n "$PGO_EXPECTED" ] && [ -f "chrome/build/pgo_profiles/$PGO_EXPECTED" ]; then
  echo "=== Official Chromium PGO profile detected ($PGO_EXPECTED) -> enabling chrome_pgo_phase = 2 ==="
  sed -i 's/^chrome_pgo_phase = 0/chrome_pgo_phase = 2/' {out_dir}/args.gn
fi
if [ ! -f v8/tools/builtins-pgo/profiles/x64.profile ]; then
  echo "=== V8 builtins PGO profile absent -> disabling v8_builtins_profiling_log_file ==="
  echo 'v8_builtins_profiling_log_file = ""' >> {out_dir}/args.gn
fi
"""

    script = f"""
set -euo pipefail
rsync -rlp --checksum /repo/src_overlay/ /work/chromium/src/
cd /work/chromium/src
mkdir -p {shlex.quote(out_dir)}
cat > {shlex.quote(out_dir)}/args.gn <<'EOF'
{merged_gn}EOF
{pgo_hook}

echo "=== sccache status (before) ==="
sccache --show-stats || true

echo "=== Running gn gen {out_dir} ==="
gn gen {shlex.quote(out_dir)}

echo "=== Building targets: {targets} (-j {args.jobs}) ==="
autoninja -C {shlex.quote(out_dir)} -j {args.jobs} {targets}

echo "=== sccache status (after) ==="
sccache --show-stats || true
"""
    docker_run(script, workspace=args.workspace, image=args.image, memory=args.memory, proxy=args.proxy)


STABLE_MIN_FRACTION = 0.10
VERSIONHISTORY_URL = (
    "https://versionhistory.googleapis.com/v1/chrome/platforms/win64/channels/stable/"
    "versions/all/releases?filter=endtime=none"
)


def check_stable_channel(ver: str, *, offline: bool, allow_stale: bool) -> None:
    """Release gate: CHROMIUM_VERSION must be a milestone Windows stable serves broadly.

    Uses the newest fraction group of the versionhistory API. A milestone below
    STABLE_MIN_FRACTION (e.g. a 0.5% early-stable rollout) or not served at all would
    make Kuromium a beta or stale Chrome. A version that is not itself served inside
    the milestone only warns.
    """
    if offline:
        print("pack: stable-channel check skipped (--offline)")
        return
    import json
    import urllib.request

    try:
        with urllib.request.urlopen(VERSIONHISTORY_URL, timeout=20) as resp:
            releases = json.load(resp).get("releases", [])
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"pack: cannot reach the Chrome versionhistory API ({e}); "
                         "rerun with --offline to skip the stable-channel check") from e
    if not releases:
        raise SystemExit("pack: versionhistory API returned no Windows stable release")
    group = max(int(r.get("fractionGroup", 0)) for r in releases)
    share: dict[str, float] = {}
    for r in releases:
        if int(r.get("fractionGroup", 0)) == group and r.get("version"):
            share[r["version"]] = share.get(r["version"], 0.0) + float(r.get("fraction", 0.0))
    major = ver.split(".")[0]
    milestone_share = sum(f for v, f in share.items() if v.split(".")[0] == major)
    summary = ", ".join(f"{v} {f:.1%}" for v, f in sorted(share.items()) if f > 0)
    if milestone_share < STABLE_MIN_FRACTION:
        msg = (f"pack: M{major} is {milestone_share:.1%} of Windows stable "
               f"(< {STABLE_MIN_FRACTION:.0%}; serving {summary})")
        if allow_stale:
            print(msg + " -- continuing (--allow-stale-version)")
            return
        raise SystemExit(msg + "; use --allow-stale-version for rebuilds of an old release")
    if share.get(ver, 0.0) <= 0:
        print(f"pack: warning: {ver} itself is not served on Windows stable ({summary})")
    print(f"pack: stable-channel check OK (M{major} = {milestone_share:.1%} of Windows stable)")


def cmd_pack(args: argparse.Namespace) -> None:
    ver = chromium_version()
    check_stable_channel(ver, offline=args.offline, allow_stale=args.allow_stale_version)
    profile = args.profile
    out_dir = f"/work/chromium/src/{out_dir_name(profile)}"
    archive_name = f"kuromium-{ver}-{profile}-linux-x64.tar.zst"

    script = f"""
set -euo pipefail
OUT={shlex.quote(out_dir)}
STAGE="/work/tmp/stage-kuromium-{profile}"
rm -rf "$STAGE"
mkdir -p "$STAGE/locales"

copy_if_exists() {{
  for f in "$@"; do
    if [ -e "$f" ]; then
      cp -a "$f" "$STAGE/"
    fi
  done
}}

copy_if_exists \
  "$OUT/chrome" \
  "$OUT/chrome_crashpad_handler" \
  "$OUT/chrome_100_percent.pak" \
  "$OUT/chrome_200_percent.pak" \
  "$OUT/resources.pak" \
  "$OUT/icudtl.dat" \
  "$OUT/v8_context_snapshot.bin" \
  "$OUT/snapshot_blob.bin" \
  "$OUT/vk_swiftshader_icd.json" \
  "$OUT/libEGL.so" \
  "$OUT/libGLESv2.so" \
  "$OUT/libvk_swiftshader.so" \
  "$OUT/libvulkan.so.1" \
  "$OUT/chromedriver"

# In component builds (dev profile), copy shared libraries so the bundle is runnable standalone.
if [ "{profile}" = "dev" ]; then
  find "$OUT" -maxdepth 1 \\( -name '*.so' -o -name '*.so.*' \\) | while read -r lib; do
    cp -a --update=none "$lib" "$STAGE/"
  done
fi

if [ -d "$OUT/locales" ]; then
  cp -a "$OUT/locales/"*.pak "$STAGE/locales/" 2>/dev/null || true
fi

cp -a /repo/packaging/kuromium "$STAGE/kuromium"
chmod +x "$STAGE/kuromium" "$STAGE/chrome"

mkdir -p "$STAGE/fonts"
if [ -d /repo/assets/fonts ]; then
  cp -a /repo/assets/fonts/. "$STAGE/fonts/"
fi
# Bundle metric-compatible open-source fonts from the builder image.
for fdir in /usr/share/fonts/truetype/liberation /usr/share/fonts/truetype/crosextra /usr/share/fonts/truetype/croscore /usr/share/fonts/truetype/noto /usr/share/fonts/opentype/noto /usr/share/fonts/truetype/dejavu /usr/share/fonts/opentype/urw-base35; do
  if [ -d "$fdir" ]; then
    find "$fdir" -type f \\( -name '*.ttf' -o -name '*.otf' -o -name '*.ttc' \\) -exec cp -a --update=none {{}} "$STAGE/fonts/" \\;
  fi
done
# Compat mode: Windows has no flag emoji (regional indicators render as letters).
/opt/verify-venv/bin/python /repo/scripts/strip_flag_emoji.py "$STAGE/fonts/NotoColorEmoji.ttf" "$STAGE/fonts/.emoji.tmp" \\
  && mv "$STAGE/fonts/.emoji.tmp" "$STAGE/fonts/NotoColorEmoji.ttf"

# Font guard: real Windows fonts are private and must never ship.
python3 - "$STAGE/fonts" <<'PYEOF'
import subprocess, sys
out = subprocess.run(["fc-scan", "--format", "%{{foundry}}|%{{family[0]}}|%{{file}}\\n", sys.argv[1]],
                     capture_output=True, text=True).stdout
bad = [l for l in out.splitlines() if l.split("|")[0].strip().upper() in ("MS", "MICROSOFT")
       or l.split("|")[1] in ("Segoe UI", "Calibri", "Cambria", "Consolas", "Arial", "Times New Roman",
                                "Microsoft YaHei", "SimSun", "Yu Gothic", "Malgun Gothic", "Segoe UI Emoji")]
if bad:
    sys.exit("pack: Microsoft font files must not be packaged:\\n" + "\\n".join(bad))
print("pack: font guard OK (%d faces, no Microsoft fonts)" % len(out.splitlines()))
PYEOF

if [ "{profile}" = "release" ]; then
  strip --strip-unneeded "$STAGE/chrome" 2>/dev/null || true
  strip --strip-unneeded "$STAGE/chrome_crashpad_handler" 2>/dev/null || true
  for so in "$STAGE"/*.so "$STAGE"/*.so.*; do
    [ -e "$so" ] && strip --strip-unneeded "$so" 2>/dev/null || true
  done
  # Trim unused locale paks to reduce bundle footprint while keeping core locales.
  if [ -d "$STAGE/locales" ]; then
    find "$STAGE/locales" -type f -name '*.pak' \
      ! -name 'en-US.pak' ! -name 'en-GB.pak' ! -name 'ja.pak' ! -name 'zh-CN.pak' \
      ! -name 'de.pak' ! -name 'fr.pak' ! -name 'es.pak' ! -name 'ko.pak' -delete
  fi
fi

mkdir -p /work/dist
tar -C "$STAGE" -cf - . | zstd -f -T0 -9 -o "/work/dist/{archive_name}"
(cd /work/dist && sha256sum "{archive_name}" > "{archive_name}.sha256" && sha256sum kuromium-*.tar.zst > SHA256SUMS)
ls -lh "/work/dist/{archive_name}" "/work/dist/{archive_name}.sha256" "/work/dist/SHA256SUMS"
rm -rf "$STAGE"
"""
    docker_run(script, workspace=args.workspace, image=args.image, memory="12g")


def cmd_verify(args: argparse.Namespace) -> None:
    profile = args.profile
    if args.binary:
        binary_expr = shlex.quote(args.binary)
        prep = ""
    else:
        # Run directly via wrapper in out dir with staged bundled fonts so FONTCONFIG_FILE is active.
        out_dir = f"/work/chromium/src/{out_dir_name(profile)}"
        binary_expr = f"{out_dir}/kuromium"
        prep = f"""
cp -a /repo/packaging/kuromium {shlex.quote(binary_expr)}
chmod +x {shlex.quote(binary_expr)}
mkdir -p {shlex.quote(out_dir)}/fonts
if [ -d /repo/assets/fonts ]; then
  cp -a /repo/assets/fonts/. {shlex.quote(out_dir)}/fonts/
fi
for fdir in /usr/share/fonts/truetype/liberation /usr/share/fonts/truetype/crosextra /usr/share/fonts/truetype/croscore /usr/share/fonts/truetype/noto /usr/share/fonts/opentype/noto /usr/share/fonts/truetype/dejavu /usr/share/fonts/opentype/urw-base35; do
  if [ -d "$fdir" ]; then
    find "$fdir" -type f \\( -name '*.ttf' -o -name '*.otf' -o -name '*.ttc' \\) -exec cp -a --update=none {{}} {shlex.quote(out_dir)}/fonts/ \\;
  fi
done
/opt/verify-venv/bin/python /repo/scripts/strip_flag_emoji.py {shlex.quote(out_dir)}/fonts/NotoColorEmoji.ttf {shlex.quote(out_dir)}/fonts/.emoji.tmp \\
  && mv {shlex.quote(out_dir)}/fonts/.emoji.tmp {shlex.quote(out_dir)}/fonts/NotoColorEmoji.ttf
"""

    extra_flags = " --include-live-tls" if getattr(args, "include_live_tls", False) else ""
    mounts: list[str] = []
    env: dict[str, str] = {}
    if getattr(args, "include_widevine", False):
        cdm = Path(args.widevine_cdm or args.workspace / "widevine" / "WidevineCdm").expanduser()
        if not (cdm / "manifest.json").is_file():
            raise SystemExit(f"--include-widevine needs a Widevine CDM directory (manifest.json) at {cdm}; "
                             "pass --widevine-cdm (the CDM is user-provided and never packaged)")
        mounts.append(f"{cdm.resolve()}:/work/widevine:ro")
        env["KUROMIUM_WIDEVINE_CDM"] = "/work/widevine"
        extra_flags += " --include-widevine"
    script = f"""
set -euo pipefail
{prep}
PYTHONPATH=/repo/sdk/python /opt/verify-venv/bin/python /repo/tests/run_all.py --binary {shlex.quote(binary_expr)}{extra_flags}
"""
    docker_run(script, workspace=args.workspace, image=args.image, memory="8g", extra_env=env, extra_mounts=mounts)


def _remote_path_expr(remote_repo: str) -> str:
    """Safely expand leading ~/ on the remote shell without quoting the tilde."""
    if remote_repo == "~":
        return '"$HOME"'
    if remote_repo.startswith("~/"):
        return f'"$HOME"/{shlex.quote(remote_repo[2:])}'
    return shlex.quote(remote_repo)


def cmd_remote(args: argparse.Namespace) -> None:
    host = args.host
    if not host:
        raise SystemExit("remote requires --host <ssh-host> or KUROMIUM_REMOTE_HOST env var")
    remote_repo = args.remote_repo
    remote_expr = _remote_path_expr(remote_repo)
    # Sync lightweight meta-repo to build host (rsync if available, otherwise tar over ssh).
    if shutil.which("rsync"):
        run([
            "rsync", "-az", "--delete",
            "--exclude", ".git",
            "--exclude", "workspace/",
            "--exclude", "dist/",
            "--exclude", "__pycache__/",
            f"{REPO_ROOT}/",
            f"{host}:{remote_repo}/",
        ])
    else:
        excludes = ["--exclude=.git", "--exclude=workspace", "--exclude=dist", "--exclude=__pycache__", "--exclude=*.pyc"]
        tar_cmd = ["tar", *excludes, "-C", str(REPO_ROOT), "-czf", "-", "."]
        ssh_unpack = ["ssh", host, f"mkdir -p {remote_expr} && tar -C {remote_expr} -xzf -"]
        print(f"+ {' '.join(shlex.quote(c) for c in tar_cmd)} | {' '.join(shlex.quote(c) for c in ssh_unpack)}", flush=True)
        p1 = subprocess.Popen(tar_cmd, stdout=subprocess.PIPE)
        p2 = subprocess.Popen(ssh_unpack, stdin=p1.stdout)
        assert p1.stdout is not None
        p1.stdout.close()
        rc2 = p2.wait()
        rc1 = p1.wait()
        if rc1 != 0 or rc2 != 0:
            raise subprocess.CalledProcessError(rc2 or rc1, tar_cmd)

    remote_prefix = ["python3", "scripts/kuromium.py"]
    if args.proxy:
        remote_prefix.extend(["--proxy", args.proxy])
    if args.workspace != DEFAULT_WORKSPACE:
        remote_prefix.extend(["--workspace", str(args.workspace)])
    if args.image != DEFAULT_IMAGE:
        remote_prefix.extend(["--image", args.image])
    if args.memory != "32g":
        remote_prefix.extend(["--memory", args.memory])
    remote_cmd = [
        *remote_prefix,
        *args.remote_args,
    ]
    quoted = " ".join(shlex.quote(c) for c in remote_cmd)
    ssh_cmd = ["ssh"]
    if sys.stdin.isatty():
        ssh_cmd.append("-t")
    ssh_cmd.extend([host, f"cd {remote_expr} && {quoted}"])
    run(ssh_cmd)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Kuromium build & verification CLI")
    parser.add_argument("--workspace", type=Path, default=DEFAULT_WORKSPACE, help=f"Heavy build workspace (default: {DEFAULT_WORKSPACE})")
    parser.add_argument("--image", default=DEFAULT_IMAGE, help=f"Builder Docker image (default: {DEFAULT_IMAGE})")
    parser.add_argument("--memory", default="32g", help="Docker memory limit (default: 32g)")
    parser.add_argument("--proxy", default=None, help="Optional proxy URL for docker-build/sync/build (e.g. http://127.0.0.1:17890)")

    sub = parser.add_subparsers(dest="command", required=True)

    p_db = sub.add_parser("docker-build", help="Build Ubuntu 24.04 builder Docker image")
    p_db.set_defaults(func=cmd_docker_build)

    p_sync = sub.add_parser("sync", help="Shallow-sync Chromium source & toolchains via depot_tools")
    p_sync.add_argument("--jobs", type=int, default=16, help="Parallel gclient sync jobs (default: 16)")
    p_sync.set_defaults(func=cmd_sync)

    p_patch = sub.add_parser("patch", help="Apply src_overlay/ and patches/series to chromium/src")
    p_patch.add_argument("--check", action="store_true", help="Dry-run check patches only")
    p_patch.add_argument("--reset", action="store_true", help="Reset chromium/src back to clean upstream tag")
    p_patch.set_defaults(func=cmd_patch)

    p_build = sub.add_parser("build", help="Compile Kuromium with GN + autoninja + sccache")
    p_build.add_argument("--profile", choices=["dev", "release"], default="dev")
    p_build.add_argument("--target", nargs="+", default=["chrome"], help="Ninja target(s), e.g. chrome chromedriver")
    p_build.add_argument("--jobs", type=int, default=24, help="Ninja parallelism (default: 24 for 32T/32G)")
    p_build.set_defaults(func=cmd_build)

    p_pack = sub.add_parser("pack", help="Package minimal standalone .tar.zst distribution")
    p_pack.add_argument("--profile", choices=["dev", "release"], default="release")
    p_pack.add_argument("--offline", action="store_true", help="Skip the online Windows stable-channel check")
    p_pack.add_argument("--allow-stale-version", action="store_true",
                        help="Pack even if CHROMIUM_VERSION's milestone is not on Windows stable")
    p_pack.set_defaults(func=cmd_pack)

    p_verify = sub.add_parser("verify", help="Run Kuromium verification suites against built binary")
    p_verify.add_argument("--profile", choices=["dev", "release"], default="dev")
    p_verify.add_argument("--binary", default=None, help="Explicit path to chrome/kuromium binary inside container")
    p_verify.add_argument("--include-live-tls", action="store_true", help="Also run live TLS JA4 / HTTP/2 parity check")
    p_verify.add_argument("--include-widevine", action="store_true",
                          help="Also run the Widevine end-to-end check with a user-provided CDM")
    p_verify.add_argument("--widevine-cdm", default=None,
                          help="Host path of the WidevineCdm directory (default: <workspace>/widevine/WidevineCdm)")
    p_verify.set_defaults(func=cmd_verify)

    p_remote = sub.add_parser("remote", help="Sync meta-repo to a remote SSH build host and execute a subcommand there")
    p_remote.add_argument("--host", default=DEFAULT_REMOTE_HOST, help="SSH host alias (or set KUROMIUM_REMOTE_HOST)")
    p_remote.add_argument("--remote-repo", default=DEFAULT_REMOTE_REPO, help=f"Remote repo path (default: {DEFAULT_REMOTE_REPO})")
    p_remote.add_argument("remote_args", nargs=argparse.REMAINDER, help="Subcommand and flags to run remotely")
    p_remote.set_defaults(func=cmd_remote)

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "remote" and not args.remote_args:
        parser.error("remote requires a subcommand, e.g.: kuromium.py remote docker-build")
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
