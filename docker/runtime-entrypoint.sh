#!/bin/sh
# Kuromium runtime entrypoint.
# - Chrome only binds DevTools to loopback (--remote-debugging-address is a
#   headless-shell flag), so publish it with a TCP forwarder:
#   0.0.0.0:${KUROMIUM_CDP_PORT:-9222} -> 127.0.0.1:9223 (the CMD's port).
# - Run with Chrome's namespace sandbox when the container allows user
#   namespaces (docker run --security-opt seccomp=docker/seccomp-kuromium.json);
#   otherwise fall back to --no-sandbox with a warning instead of failing.
socat "TCP-LISTEN:${KUROMIUM_CDP_PORT:-9222},fork,reuseaddr" TCP:127.0.0.1:9223 &
if unshare --user --map-root-user true 2>/dev/null; then
  exec /opt/kuromium/kuromium "$@"
fi
echo "kuromium: user namespaces unavailable (run with --security-opt seccomp=seccomp-kuromium.json); starting with --no-sandbox" >&2
exec /opt/kuromium/kuromium --no-sandbox "$@"
