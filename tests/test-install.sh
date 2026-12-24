#!/usr/bin/env bash
# Automated installer/uninstaller test — NO network.
#
# Uses a throwaway HOME, data dir and bin dir, a fake yt-dlp earlier on
# PATH (so the installer takes the "system yt-dlp" branch), and the host
# ffmpeg (stubbed if the host has none) so no downloads are triggered.
# A second scenario stubs systemctl to verify the systemd user unit
# content and the uninstall prompt without touching the real user manager.
set -uo pipefail

REPO=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
trap 'rm -rf "$T"' EXIT

PASS=0
FAIL=0
check() { # DESCRIPTION COMMAND...
  local desc="$1"
  shift
  if "$@"; then
    PASS=$((PASS + 1))
    printf 'ok - %s\n' "$desc"
  else
    FAIL=$((FAIL + 1))
    printf 'not ok - %s\n' "$desc"
  fi
}

echo "== syntax =="
check "install.sh passes bash -n" bash -n "$REPO/install.sh"
check "uninstall.sh passes bash -n" bash -n "$REPO/uninstall.sh"

echo "== setup =="
mkdir -p "$T/fakebin" "$T/home" "$T/downloads"
printf 'keep me\n' > "$T/downloads/keep.mp4"
cat > "$T/fakebin/yt-dlp" <<'EOF'
#!/bin/sh
# Fake yt-dlp: the installer only resolves the path; the smoke test
# never invokes it.
exit 0
EOF
chmod +x "$T/fakebin/yt-dlp"
if ! command -v ffmpeg >/dev/null 2>&1; then
  printf '#!/bin/sh\nexit 0\n' > "$T/fakebin/ffmpeg"
  chmod +x "$T/fakebin/ffmpeg"
fi
# Stale copy from a previous install must be wiped before the fresh copy.
mkdir -p "$T/data/app"
printf 'stale\n' > "$T/data/app/stale.txt"

echo "== install (no service) =="
INSTALL_LOG="$T/install.log"
rc=0
(
  cd "$T" || exit 1
  PATH="$T/fakebin:$PATH" HOME="$T/home" bash "$REPO/install.sh" \
    --yes --no-service --data-dir "$T/data" --bin-dir "$T/bin"
) >"$INSTALL_LOG" 2>&1 || rc=$?
check "install.sh exits 0" test "$rc" -eq 0
check "wrapper exists" test -f "$T/bin/ytd-helper"
check "wrapper is executable" test -x "$T/bin/ytd-helper"
check "helper app copied to data dir" test -f "$T/data/app/ytd_helper/config.py"
check "stale app copy wiped" test ! -e "$T/data/app/stale.txt"
check "wrapper bakes absolute PYTHONPATH" \
  grep -qF "PYTHONPATH=\"$T/data/app\"" "$T/bin/ytd-helper"
check "install output contains helper OK" grep -q 'helper OK' "$INSTALL_LOG"
check "system yt-dlp used (no download)" test ! -e "$T/data/bin/yt-dlp"
check "system ffmpeg used (no download)" test ! -e "$T/data/bin/ffmpeg"

if [ "$FAIL" -ne 0 ]; then
  echo "--- install log ---"
  cat "$INSTALL_LOG" 2>/dev/null || true
fi

echo "== uninstall =="
UNINSTALL_LOG="$T/uninstall.log"
rc=0
HOME="$T/home" bash "$REPO/uninstall.sh" --yes >"$UNINSTALL_LOG" 2>&1 || rc=$?
check "uninstall.sh exits 0" test "$rc" -eq 0
check "wrapper removed" test ! -e "$T/bin/ytd-helper"
check "data dir removed" test ! -e "$T/data"
check "download folder untouched" test -f "$T/downloads/keep.mp4"
check "uninstall output names removed wrapper" \
  grep -qF "$T/bin/ytd-helper" "$UNINSTALL_LOG"
check "uninstall output names removed data dir" \
  grep -qF "$T/data" "$UNINSTALL_LOG"

if [ "$FAIL" -ne 0 ]; then
  echo "--- uninstall log ---"
  cat "$UNINSTALL_LOG" 2>/dev/null || true
  echo "test-install.sh: $PASS passed, $FAIL failed"
  exit 1
fi

echo "== service unit + prompt (fake systemctl) =="
mkdir -p "$T/home2"
cat > "$T/fakebin/systemctl" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >> "$T/systemctl.log"
exit 0
EOF
chmod +x "$T/fakebin/systemctl"

SVC_LOG="$T/install-svc.log"
rc=0
(
  cd "$T" || exit 1
  PATH="$T/fakebin:$PATH" HOME="$T/home2" bash "$REPO/install.sh" \
    --yes --data-dir "$T/data2" --bin-dir "$T/bin2"
) >"$SVC_LOG" 2>&1 || rc=$?
check "service install exits 0" test "$rc" -eq 0
UNIT="$T/home2/.config/systemd/user/ytd-helper.service"
check "service unit written" test -f "$UNIT"
cat > "$T/expected-unit" <<EOF
[Unit]
Description=YTD Helper (YouTube downloader daemon)
[Service]
ExecStart=$T/bin2/ytd-helper --foreground
Restart=on-failure
[Install]
WantedBy=default.target
EOF
check "service unit matches the pinned unit" cmp -s "$T/expected-unit" "$UNIT"
check "systemctl --user daemon-reload called" grep -qx -- '--user daemon-reload' "$T/systemctl.log"
check "systemctl --user enable --now ytd-helper.service called" \
  grep -qx -- '--user enable --now ytd-helper.service' "$T/systemctl.log"
check "service install output contains helper OK" grep -q 'helper OK' "$SVC_LOG"

# Prompt path: answering "n" keeps the data dir but removes unit + wrapper.
PROMPT_LOG="$T/uninstall-n.log"
rc=0
printf 'n\n' | HOME="$T/home2" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" \
  >"$PROMPT_LOG" 2>&1 || rc=$?
check "uninstall (answer n) exits 0" test "$rc" -eq 0
check "service unit removed" test ! -e "$UNIT"
check "wrapper removed (service scenario)" test ! -e "$T/bin2/ytd-helper"
check "data dir kept after answering n" test -f "$T/data2/app/ytd_helper/config.py"
check "uninstall reports kept data dir" grep -q 'Kept data directory' "$PROMPT_LOG"
check "systemctl --user disable --now called" \
  grep -qx -- '--user disable --now ytd-helper.service' "$T/systemctl.log"

# Second run with --yes removes the data dir.
rc=0
HOME="$T/home2" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  >"$T/uninstall-yes.log" 2>&1 || rc=$?
check "uninstall --yes exits 0 (second run)" test "$rc" -eq 0
check "data dir removed on second run" test ! -e "$T/data2"

if [ "$FAIL" -ne 0 ]; then
  echo "--- service scenario logs ---"
  cat "$SVC_LOG" "$PROMPT_LOG" "$T/uninstall-yes.log" "$T/systemctl.log" 2>/dev/null || true
  echo "test-install.sh: $PASS passed, $FAIL failed"
  exit 1
fi
echo "test-install.sh: $PASS passed, $FAIL failed"
