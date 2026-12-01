# Deploying Kuromium

Kuromium is a browser runtime: it makes one browser context look like one consistent Windows
device. A few properties of that device are set by the machine and network you run it on.
This page covers those, plus the traces the automation layer itself can leave.

## 1. Container image and sandbox

```bash
python3 scripts/kuromium.py pack --profile release          # also runs the Windows-stable release gate
docker build -f docker/Dockerfile.runtime \
  --build-arg TARBALL=dist/kuromium-<version>-release-linux-x64.tar.zst -t kuromium:latest .
docker run --rm -p 9222:9222 --security-opt seccomp=docker/seccomp-kuromium.json kuromium:latest
```

- `docker/seccomp-kuromium.json` is Docker's default seccomp profile with a single addition: it allows
  `clone`/`unshare` with namespace flags, so Chrome's user-namespace sandbox can start. It adds no
  capabilities and does not need `--privileged`.
- Without the profile, the entrypoint detects that user namespaces are unavailable and starts with
  `--no-sandbox`, logging a warning. The SDKs make the same decision (`sandbox=None` probes
  `unshare --user`).
- The release archive never contains Microsoft fonts: `pack` refuses to build if it finds any.
  Real-font mode (`font_dir=` / `KUROMIUM_FONT_DIR`) uses fonts you supply at runtime, through the
  `kuromium` wrapper. Use it in production: compat mode only approximates Latin metrics and has no
  non-Latin script fonts (CJK, Thai, Indic, ... render as missing glyphs), and warns at launch.
- The Widevine CDM is never bundled either. To use one, put it in `~/.kuromium/WidevineCdm`, put it
  next to the binary, or set `KUROMIUM_WIDEVINE_CDM`. Every profile then gets the hint file it needs,
  and `tests/verify_widevine.py` checks it end to end.

## 2. CPU sizing

`navigator.hardwareConcurrency` comes from the persona's catalog entry (4–32). Pages can also measure
real parallelism, for example by timing how a worker pool scales. Two rules follow:

- **Do not give the container fewer CPUs than the persona reports.** A 12-thread persona that scales
  like 2 cores is a mismatch.
- **Avoid giving it far more CPUs than reported.** Visible scaling beyond `hardwareConcurrency` is
  also a mismatch.

Size `--cpus` (or the cgroup quota) close to the persona's `hardwareConcurrency`. When many personas
share a host, give each context its own CPU budget instead of letting them contend. Heavy contention
shows up in timing as a much slower device.

## 3. Egress: one identity, one exit

The persona derives its time zone, languages and WebRTC policy from the egress (`geoip=True`,
`proxy=`). Keep the exit sticky for each identity:

- Reuse the same proxy exit (same IP or at least the same region/ASN) for every launch of a
  persistent profile. Moving one profile between countries contradicts its stored cookies, time zone
  and language.
- With a proxy, WebRTC is `disable_non_proxied_udp`. Kuromium has no SOCKS5 UDP, so WebRTC UDP never
  leaves the proxy.
- DNS goes through the proxy (`remote_dns`, the default). Use `ipv4_only=True` when the exit has no
  IPv6.

## 4. What the automation layer can still leave behind

Kuromium keeps page-visible behaviour in C++, and SDK DOM inspection runs in CDP isolated worlds.
Some Playwright APIs run in the page's main world by design, so they stay visible to that page:

| API | Main-world trace |
|---|---|
| `page.expose_function` / `expose_binding` | a global function on `window`, callable and enumerable by the page |
| `page.add_init_script` / `context.add_init_script` | runs before page scripts; anything it defines or patches is visible to the page |
| `page.evaluate` / `evaluate_handle` | runs as a main-world script; stack traces from page hooks it triggers include Playwright frames |

Use these only where a trace is acceptable. To read the DOM, prefer `kuromium.human` and the
isolated-world helpers (`inspectInIsolatedWorld` in the TS SDK, the `human/` module in Python).
Kuromium does not rewrite these traces: how automation drives the page is the caller's choice.

## 5. Checking it against real anti-bot systems

`tests/bench_antibot.py` compares Kuromium with stock Playwright (negative control) and a real Chrome
over CDP (positive control). Put all setups behind the same egress (`--proxy`) and point `--url` at a
Cloudflare-fronted page you control or a non-commercial personal site (low volume); on an interactive
challenge each setup clicks the checkbox once, as a visitor would. Never commit the URL, and never
run the benchmark against commercial production sites (repeated runs, negative controls). Outside
the benchmark, one click on a checkbox challenge in your own session is ordinary use (see AGENTS.md).
reCAPTCHA demo scores are recorded for context only: they follow IP reputation.

## 6. Tab lifecycle

Playwright's lifecycle switches (no background throttling, no renderer backgrounding, no bfcache)
and its per-page focus emulation (every page stays visible and focused) are kept by default, because
automation reliability depends on them. Pass `strip_automation_lifecycle=True`
(`stripAutomationLifecycle` in TS) to get real Chrome's tab lifecycle: only the front tab of the
identity's foreground window is visible and focused, background tabs get `blur`/`visibilitychange`,
1 s timer alignment and, once loaded, intensive throttling after about a minute, and Chrome's own
freezing. Each identity (BrowserContext) is its own desktop with one foreground window; for the
usual setup, run one identity per browser process.

Kuromium supplies the states; which tab is in front, and when, is up to the caller:

- Switch tabs with `Target.activateTarget` (focus returns to wherever it was in that tab, like
  Ctrl+Tab or a click on the tab) or `page.bringToFront()` (`Page.bringToFront`, which also focuses
  the page). Act only on the front tab: Playwright actions that wait for animation frames do not
  progress in a hidden tab.
- `Kuromium.setWindowState` (`set_window_state` / `setWindowState`) on the window holding a tab
  (`targetId`): `active`, `inactive` (another application in front, Chrome uncovered: `blur` only),
  `occluded` (covered: `blur`, then hidden through native window occlusion), `minimized`. These are
  desktop states: only the window's front tab changes, nothing is frozen. Activating a window by any path also uncovers and restores it; a
  window restored from minimized does not refocus its page unless asked (`Page.bringToFront`).
- `Kuromium.setFreezingVote` (`set_freezing_vote` / `setFreezingVote`): the vote Chrome casts for the
  tabs of a collapsed tab group. Chrome freezes the tab only when its own policy allows it (hidden
  for 5 minutes, not audible, no WebRTC, Web Locks, ...) and resumes it when it is shown.
  `Kuromium.getTabLifecycle` reports `frozen` and Chrome's current `cannotFreezeReasons`.

Windows Chrome stable does not freeze background tabs on its own on a desktop without a battery:
outside collapsed tab groups, freezing needs Energy Saver (on battery at 20% or less by default) and
a CPU-heavy background tab. Memory Saver, which discards rather than freezes, is off by default.
