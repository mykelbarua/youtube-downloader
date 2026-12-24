#!/usr/bin/env bash
# Automated installer/uninstaller test — NO network.
#
# Uses throwaway HOME/data/bin dirs, a fake yt-dlp earlier on PATH (so the
# installer takes the "system yt-dlp" branch), the host ffmpeg (stubbed if
# the host has none) so no downloads are triggered, and a fake systemctl
# (logged) so the developer's real user manager is never touched.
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
no_prompt() { # log file must contain no interactive prompt
  ! grep -qF '[Y/n]' "$1" && ! grep -qF '[y/N]' "$1"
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
# Fake systemctl: recorded, always succeeds. HOME redirection does NOT isolate
# `systemctl --user` (it talks to the real per-UID manager), so this must be
# on PATH for every scenario.
cat > "$T/fakebin/systemctl" <<EOF
#!/bin/sh
printf '%s\n' "\$*" >> "$T/systemctl.log"
exit 0
EOF
chmod +x "$T/fakebin/systemctl"
# Stale copy from a previous install must be wiped before the fresh copy.
mkdir -p "$T/data/app/ytd_helper"
: > "$T/data/app/ytd_helper/__init__.py"
printf 'stale\n' > "$T/data/app/stale.txt"

wrapper_runs() { "$T/bin/ytd-helper" --version 2>/dev/null | grep -q '^ytd-helper '; }

echo "== install (no service) =="
INSTALL_LOG="$T/install.log"
rc=0
(
  cd "$T" || exit 1
  PATH="$T/fakebin:$PATH" HOME="$T/home" bash "$REPO/install.sh" \
    --yes --no-service --data-dir "$T/data" --bin-dir "$T/bin" </dev/null
) >"$INSTALL_LOG" 2>&1 || rc=$?
check "install.sh exits 0" test "$rc" -eq 0
check "install --yes does not prompt" no_prompt "$INSTALL_LOG"
check "wrapper exists" test -f "$T/bin/ytd-helper"
check "wrapper is executable" test -x "$T/bin/ytd-helper"
check "helper app copied to data dir" test -f "$T/data/app/ytd_helper/config.py"
check "stale app copy wiped" test ! -e "$T/data/app/stale.txt"
check "wrapper bakes absolute PYTHONPATH" \
  grep -qF "PYTHONPATH=\"$T/data/app\"" "$T/bin/ytd-helper"
check "wrapper bakes absolute --data-dir" \
  grep -qF -- "--data-dir \"$T/data\"" "$T/bin/ytd-helper"
check "installed wrapper runs (--version)" wrapper_runs
check "install output contains helper OK" grep -q 'helper OK' "$INSTALL_LOG"
check "smoke test used wrapper's data dir (history.sqlite)" \
  test -f "$T/data/history.sqlite"
check "system yt-dlp used (no download)" test ! -e "$T/data/bin/yt-dlp"
check "system ffmpeg used (no download)" test ! -e "$T/data/bin/ffmpeg"

if [ "$FAIL" -ne 0 ]; then
  echo "--- install log ---"
  cat "$INSTALL_LOG" 2>/dev/null || true
fi

echo "== uninstall =="
UNINSTALL_LOG="$T/uninstall.log"
rc=0
HOME="$T/home" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  </dev/null >"$UNINSTALL_LOG" 2>&1 || rc=$?
check "uninstall.sh exits 0" test "$rc" -eq 0
check "uninstall --yes does not prompt" no_prompt "$UNINSTALL_LOG"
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
SVC_LOG="$T/install-svc.log"
rc=0
(
  cd "$T" || exit 1
  PATH="$T/fakebin:$PATH" HOME="$T/home2" bash "$REPO/install.sh" \
    --yes --data-dir "$T/data2" --bin-dir "$T/bin2" </dev/null
) >"$SVC_LOG" 2>&1 || rc=$?
check "service install exits 0" test "$rc" -eq 0
check "service install --yes does not prompt" no_prompt "$SVC_LOG"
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
SECOND_LOG="$T/uninstall-yes.log"
rc=0
HOME="$T/home2" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  </dev/null >"$SECOND_LOG" 2>&1 || rc=$?
check "uninstall --yes exits 0 (second run)" test "$rc" -eq 0
check "second uninstall --yes does not prompt" no_prompt "$SECOND_LOG"
check "data dir removed on second run" test ! -e "$T/data2"

if [ "$FAIL" -ne 0 ]; then
  echo "--- service scenario logs ---"
  cat "$SVC_LOG" "$PROMPT_LOG" "$SECOND_LOG" "$T/systemctl.log" 2>/dev/null || true
  echo "test-install.sh: $PASS passed, $FAIL failed"
  exit 1
fi

echo "== uninstall safety guards =="
mkdir -p "$T/guard"
# C1: --data-dir points at a directory that is not a ytd-helper data dir.
mkdir -p "$T/guard/prefix/other-app"
printf 'keep\n' > "$T/guard/prefix/other-app/keep.txt"
mkdir -p "$T/guard/g1home"
rc=0
HOME="$T/guard/g1home" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  --data-dir "$T/guard/prefix" </dev/null > "$T/guard/c1.log" 2>&1 || rc=$?
check "refuses non-install dir (missing marker)" test "$rc" -ne 0
check "non-install dir preserved" test -f "$T/guard/prefix/other-app/keep.txt"
check "refusal reports error" grep -q 'refusing to remove' "$T/guard/c1.log"

# C2: truncated/corrupt manifest path (no marker) is refused, manifest kept.
mkdir -p "$T/guard/mhome/.config/ytd-helper" "$T/guard/truncated/sibling"
printf 'keep\n' > "$T/guard/truncated/sibling/keep.txt"
printf 'DATA_DIR=%s\nBIN_DIR=%s\n' "$T/guard/truncated" "$T/guard/mbin" \
  > "$T/guard/mhome/.config/ytd-helper/install.conf"
rc=0
HOME="$T/guard/mhome" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  </dev/null > "$T/guard/c2.log" 2>&1 || rc=$?
check "refuses truncated manifest data dir" test "$rc" -ne 0
check "manifest-target dir preserved" test -f "$T/guard/truncated/sibling/keep.txt"
check "manifest kept after refusal" \
  test -f "$T/guard/mhome/.config/ytd-helper/install.conf"

# C3: data dir == $HOME (even with the install marker present).
mkdir -p "$T/guard/home4/app/ytd_helper"
: > "$T/guard/home4/app/ytd_helper/__init__.py"
printf 'keep\n' > "$T/guard/home4/keep.txt"
rc=0
HOME="$T/guard/home4" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  --data-dir "$T/guard/home4" </dev/null > "$T/guard/c3.log" 2>&1 || rc=$?
check "refuses --data-dir == HOME" test "$rc" -ne 0
check "HOME preserved" test -f "$T/guard/home4/keep.txt"

# C4: symlinked HOME — manifest holds the canonical path, $HOME is the symlink.
mkdir -p "$T/guard/realhome/app/ytd_helper"
: > "$T/guard/realhome/app/ytd_helper/__init__.py"
printf 'keep\n' > "$T/guard/realhome/keep.txt"
ln -s "$T/guard/realhome" "$T/guard/linkhome"
rc=0
HOME="$T/guard/linkhome" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  --data-dir "$T/guard/realhome" </dev/null > "$T/guard/c4.log" 2>&1 || rc=$?
check "refuses data dir == canonical HOME (symlinked home)" test "$rc" -ne 0
check "home preserved (symlinked home guard)" test -f "$T/guard/realhome/keep.txt"

# C5: data dir is an ancestor of $HOME.
mkdir -p "$T/guard/parent/childhome" "$T/guard/parent/app/ytd_helper"
: > "$T/guard/parent/app/ytd_helper/__init__.py"
printf 'keep\n' > "$T/guard/parent/keep.txt"
rc=0
HOME="$T/guard/parent/childhome" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  --data-dir "$T/guard/parent" </dev/null > "$T/guard/c5.log" 2>&1 || rc=$?
check "refuses data dir that is an ancestor of HOME" test "$rc" -ne 0
check "ancestor dir preserved" test -f "$T/guard/parent/keep.txt"

# C6: data dir points at a regular file.
printf 'data\n' > "$T/guard/afile"
rc=0
HOME="$T/guard/g1home" PATH="$T/fakebin:$PATH" bash "$REPO/uninstall.sh" --yes \
  --data-dir "$T/guard/afile" </dev/null > "$T/guard/c6.log" 2>&1 || rc=$?
check "refuses non-directory target" test "$rc" -ne 0
check "file preserved" test -f "$T/guard/afile"

if [ "$FAIL" -ne 0 ]; then
  echo "--- guard logs ---"
  cat "$T/guard"/c*.log 2>/dev/null || true
  echo "test-install.sh: $PASS passed, $FAIL failed"
  exit 1
fi

echo "== install safety guards =="
# G1: --data-dir == $HOME (even with a previous install marker present).
mkdir -p "$T/guard/i1home/app/ytd_helper"
: > "$T/guard/i1home/app/ytd_helper/__init__.py"
printf 'keep\n' > "$T/guard/i1home/app/keep.txt"
rc=0
HOME="$T/guard/i1home" PATH="$T/fakebin:$PATH" bash "$REPO/install.sh" \
  --yes --no-service --data-dir "$T/guard/i1home" --bin-dir "$T/guard/i1bin" \
  </dev/null > "$T/guard/i1.log" 2>&1 || rc=$?
check "install refuses --data-dir == HOME" test "$rc" -ne 0
check "HOME app contents preserved after refusal" test -f "$T/guard/i1home/app/keep.txt"
check "install refusal reports unsafe data dir" grep -q 'refusing unsafe data directory' "$T/guard/i1.log"

# G2: --data-dir is an ancestor of $HOME.
mkdir -p "$T/guard/i2/childhome" "$T/guard/i2/app/ytd_helper"
: > "$T/guard/i2/app/ytd_helper/__init__.py"
printf 'keep\n' > "$T/guard/i2/app/keep.txt"
rc=0
HOME="$T/guard/i2/childhome" PATH="$T/fakebin:$PATH" bash "$REPO/install.sh" \
  --yes --no-service --data-dir "$T/guard/i2" --bin-dir "$T/guard/i2bin" \
  </dev/null > "$T/guard/i2.log" 2>&1 || rc=$?
check "install refuses --data-dir ancestor of HOME" test "$rc" -ne 0
check "ancestor app contents preserved after refusal" test -f "$T/guard/i2/app/keep.txt"

# G3: pre-existing app/ dir without the ytd_helper marker must not be removed.
mkdir -p "$T/guard/i3/data/app" "$T/guard/i3home"
printf 'keep\n' > "$T/guard/i3/data/app/randomfile"
rc=0
HOME="$T/guard/i3home" PATH="$T/fakebin:$PATH" bash "$REPO/install.sh" \
  --yes --no-service --data-dir "$T/guard/i3/data" --bin-dir "$T/guard/i3bin" \
  </dev/null > "$T/guard/i3.log" 2>&1 || rc=$?
check "install refuses app dir without marker" test "$rc" -ne 0
check "unmarked app dir preserved" test -f "$T/guard/i3/data/app/randomfile"
check "no helper copied over unmarked app dir" test ! -e "$T/guard/i3/data/app/ytd_helper"
check "install refusal reports missing marker" grep -q 'missing ytd_helper/__init__.py' "$T/guard/i3.log"

# G4: symlinked HOME — --data-dir points at the canonical home.
mkdir -p "$T/guard/i4real/app/ytd_helper"
: > "$T/guard/i4real/app/ytd_helper/__init__.py"
printf 'keep\n' > "$T/guard/i4real/app/keep.txt"
ln -s "$T/guard/i4real" "$T/guard/i4link"
rc=0
HOME="$T/guard/i4link" PATH="$T/fakebin:$PATH" bash "$REPO/install.sh" \
  --yes --no-service --data-dir "$T/guard/i4real" --bin-dir "$T/guard/i4bin" \
  </dev/null > "$T/guard/i4.log" 2>&1 || rc=$?
check "install refuses canonical HOME (symlinked home)" test "$rc" -ne 0
check "real home app preserved (symlinked home guard)" test -f "$T/guard/i4real/app/keep.txt"

if [ "$FAIL" -ne 0 ]; then
  echo "--- install guard logs ---"
  cat "$T/guard"/i*.log 2>/dev/null || true
  echo "test-install.sh: $PASS passed, $FAIL failed"
  exit 1
fi
echo "test-install.sh: $PASS passed, $FAIL failed"
