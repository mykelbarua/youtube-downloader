#!/usr/bin/env bash
# YTD Helper installer.
#
# Copies the helper from this repo checkout into a data directory, resolves
# (or downloads) yt-dlp and ffmpeg, writes the `ytd-helper` wrapper, offers
# a systemd user service, and smoke-tests the installed helper.
#
# Any Linux distro with bash, coreutils, python3 >= 3.9 and curl or wget.
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "$0")" && pwd)
YTDLP_URL="https://github.com/yt-dlp/yt-dlp/releases/latest/download/yt-dlp"
FFMPEG_BASE_URL="https://johnvansickle.com/ffmpeg/releases"
SMOKE_PORT=18756

DATA_DIR="${HOME}/.local/share/ytd-helper"
BIN_DIR="${HOME}/.local/bin"
UNIT_FILE="${HOME}/.config/systemd/user/ytd-helper.service"
MANIFEST="${HOME}/.config/ytd-helper/install.conf"

ASSUME_YES=0
NO_SERVICE=0
UPDATE_YTDLP=0

SMOKE_PID=""
WORK_TMP=""

say() { printf '%s\n' "$*"; }
warn() { printf 'warning: %s\n' "$*" >&2; }
die() { printf 'error: %s\n' "$*" >&2; exit 1; }

cleanup() {
  if [ -n "$SMOKE_PID" ]; then
    kill "$SMOKE_PID" 2>/dev/null || true
    wait "$SMOKE_PID" 2>/dev/null || true
  fi
  if [ -n "$WORK_TMP" ]; then
    rm -rf "$WORK_TMP" 2>/dev/null || true
  fi
}
trap cleanup EXIT

usage() {
  cat <<'EOF'
Usage: install.sh [options]

Installs YTD Helper (YouTube downloader daemon) for the current user.

Options:
  --yes             do not prompt (assume yes for downloads and service)
  --no-service      skip the systemd user service setup
  --data-dir PATH   data directory (default: ~/.local/share/ytd-helper)
  --bin-dir PATH    wrapper directory (default: ~/.local/bin)
  --update-ytdlp    re-download the standalone yt-dlp into DATA_DIR/bin/yt-dlp
                    and exit; system yt-dlp installs are never touched and no
                    other install steps run
  -h, --help        show this help
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --yes) ASSUME_YES=1 ;;
    --no-service) NO_SERVICE=1 ;;
    --update-ytdlp) UPDATE_YTDLP=1 ;;
    --data-dir)
      if [ "$#" -lt 2 ]; then
        printf 'error: --data-dir requires a PATH\n' >&2
        exit 2
      fi
      DATA_DIR=$2
      shift
      ;;
    --bin-dir)
      if [ "$#" -lt 2 ]; then
        printf 'error: --bin-dir requires a PATH\n' >&2
        exit 2
      fi
      BIN_DIR=$2
      shift
      ;;
    -h|--help) usage; exit 0 ;;
    *)
      usage >&2
      printf 'error: unknown option: %s\n' "$1" >&2
      exit 2
      ;;
  esac
  shift
done

expand_tilde() {
  case "$1" in
    "~") printf '%s\n' "$HOME" ;;
    "~/"*) printf '%s\n' "${HOME}/${1#"~/"}" ;;
    *) printf '%s\n' "$1" ;;
  esac
}

abs_dir() { # create DIR if needed, print its absolute path
  local dir
  dir=$(expand_tilde "$1")
  mkdir -p "$dir" || die "cannot create directory: $dir"
  (cd "$dir" && pwd -P)
}

work_tmp() {
  if [ -z "$WORK_TMP" ]; then
    WORK_TMP=$(mktemp -d "${TMPDIR:-/tmp}/ytd-install.XXXXXX")
  fi
}

fetch() { # fetch URL DEST
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL --retry 2 --connect-timeout 20 -o "$2" "$1"
  elif command -v wget >/dev/null 2>&1; then
    wget -q -O "$2" "$1"
  else
    printf 'error: curl or wget is required to download %s\n' "$1" >&2
    return 1
  fi
}

confirm() { # confirm PROMPT — default yes; returns 1 when declined
  if [ "$ASSUME_YES" -eq 1 ]; then
    return 0
  fi
  local reply=""
  printf '%s [Y/n] ' "$1"
  read -r reply || true
  case "$reply" in
    [nN]*) return 1 ;;
    *) return 0 ;;
  esac
}

python_hint() {
  printf 'error: %s\n' "$1" >&2
  cat >&2 <<'EOF'
YTD Helper needs Python 3.9 or newer. Install it with your package manager:
  Fedora:        sudo dnf install python3
  Debian/Ubuntu: sudo apt install python3
EOF
  exit 1
}

check_python() {
  local py_ver py_major py_minor
  if ! command -v python3 >/dev/null 2>&1; then
    python_hint "python3 was not found on PATH"
  fi
  py_ver=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])' 2>/dev/null || true)
  case "$py_ver" in
    [0-9]*.[0-9]*) ;;
    *) python_hint "could not determine the python3 version" ;;
  esac
  py_major=${py_ver%%.*}
  py_minor=${py_ver#*.}
  case "${py_major}${py_minor}" in
    *[!0-9]*) python_hint "could not parse the python3 version: $py_ver" ;;
  esac
  if [ "$py_major" -lt 3 ] || { [ "$py_major" -eq 3 ] && [ "$py_minor" -lt 9 ]; }; then
    python_hint "python3 >= 3.9 is required (found $py_ver)"
  fi
  say "python3 $py_ver OK"
}

check_helper_source() {
  if [ ! -f "$SCRIPT_DIR/helper/ytd_helper/__init__.py" ]; then
    die "helper/ not found next to install.sh (looked in $SCRIPT_DIR/helper) — run install.sh from the youtube-downloader checkout"
  fi
}

validate_data_dir() {
  # Refuse DATA_DIR values that make `rm -rf "$DATA_DIR/app"` dangerous
  # (empty, /, HOME, or an ancestor of HOME) and only replace a pre-existing
  # app/ directory that looks like a previous ytd-helper install.
  local canon_home canon_data unsafe=""
  if [ -z "$DATA_DIR" ] || [ -z "$HOME" ]; then
    printf 'error: refusing to use an empty data directory path\n' >&2
    return 1
  fi
  # Canonicalize both sides so symlinked homes and `..` cannot dodge the guards.
  canon_home="$HOME"
  if [ -d "$HOME" ]; then
    canon_home=$(cd "$HOME" 2>/dev/null && pwd -P) || canon_home="$HOME"
  fi
  canon_data=$(cd "$DATA_DIR" 2>/dev/null && pwd -P) || canon_data=""
  if [ -z "$canon_data" ] || [ "$canon_data" = "/" ] || [ "$canon_data" = "$canon_home" ]; then
    unsafe=1
  elif [ -n "$canon_home" ] && [ "$canon_home" != "/" ]; then
    case "$canon_home" in
      "$canon_data"/*) unsafe=1 ;; # DATA_DIR is an ancestor of HOME
    esac
  fi
  if [ -n "$unsafe" ]; then
    printf 'error: refusing unsafe data directory: %s\n' "${canon_data:-$DATA_DIR}" >&2
    return 1
  fi
  # Positive marker: an existing app/ dir may only be replaced when it was
  # laid out by a previous install.sh run. A missing app/ dir needs no removal.
  if [ -e "$canon_data/app" ] || [ -L "$canon_data/app" ]; then
    if [ ! -f "$canon_data/app/ytd_helper/__init__.py" ]; then
      printf 'error: refusing to replace %s: not a ytd-helper app directory (missing ytd_helper/__init__.py)\n' "$canon_data/app" >&2
      return 1
    fi
  fi
  return 0
}

copy_helper() {
  validate_data_dir || exit 1
  say "Copying helper to $DATA_DIR/app"
  if [ -e "$DATA_DIR/app" ] || [ -L "$DATA_DIR/app" ]; then
    rm -rf -- "$DATA_DIR/app"
  fi
  cp -a "$SCRIPT_DIR/helper" "$DATA_DIR/app"
}

ensure_ytdlp() {
  if command -v yt-dlp >/dev/null 2>&1; then
    say "yt-dlp: using system $(command -v yt-dlp)"
    return 0
  fi
  say "yt-dlp: not found on PATH"
  if ! confirm "yt-dlp is not installed. Download standalone yt-dlp into $DATA_DIR/bin?"; then
    warn "skipping yt-dlp — the helper needs yt-dlp to start (re-run install.sh or install yt-dlp)"
    return 0
  fi
  work_tmp
  say "Downloading $YTDLP_URL"
  if ! fetch "$YTDLP_URL" "$WORK_TMP/yt-dlp"; then
    die "yt-dlp download failed — check your network connection or install yt-dlp with your package manager"
  fi
  mkdir -p "$DATA_DIR/bin"
  mv -f "$WORK_TMP/yt-dlp" "$DATA_DIR/bin/yt-dlp"
  chmod +x "$DATA_DIR/bin/yt-dlp"
  say "yt-dlp: installed $DATA_DIR/bin/yt-dlp"
}

ensure_ffmpeg() {
  if command -v ffmpeg >/dev/null 2>&1; then
    say "ffmpeg: using system $(command -v ffmpeg)"
    return 0
  fi
  say "ffmpeg: not found on PATH"
  local arch
  case "$(uname -m)" in
    x86_64|amd64) arch="amd64" ;;
    aarch64|arm64) arch="arm64" ;;
    *)
      warn "no prebuilt static ffmpeg for architecture $(uname -m) — skipping (install ffmpeg with your package manager)"
      return 0
      ;;
  esac
  local url="$FFMPEG_BASE_URL/ffmpeg-release-${arch}-static.tar.xz"
  if ! confirm "ffmpeg is not installed. Download static ffmpeg + ffprobe ($arch) into $DATA_DIR/bin?"; then
    warn "skipping ffmpeg — merging and subtitle embedding will be unavailable"
    return 0
  fi
  work_tmp
  local tarball="$WORK_TMP/ffmpeg.tar.xz"
  local extract="$WORK_TMP/ffmpeg-extract"
  say "Downloading $url"
  if ! fetch "$url" "$tarball"; then
    warn "ffmpeg download failed — install ffmpeg with your package manager; merging and subtitle embedding will be unavailable"
    return 0
  fi
  mkdir -p "$extract"
  if ! tar -xJf "$tarball" -C "$extract" 2>/dev/null; then
    warn "could not extract the ffmpeg archive (is xz installed?) — skipping static ffmpeg"
    return 0
  fi
  local ffmpeg_bin ffprobe_bin
  ffmpeg_bin=$(find "$extract" -type f -name ffmpeg -print -quit 2>/dev/null || true)
  ffprobe_bin=$(find "$extract" -type f -name ffprobe -print -quit 2>/dev/null || true)
  if [ -z "$ffmpeg_bin" ] || [ -z "$ffprobe_bin" ]; then
    warn "static ffmpeg archive did not contain ffmpeg/ffprobe — skipping"
    return 0
  fi
  mkdir -p "$DATA_DIR/bin"
  cp "$ffmpeg_bin" "$DATA_DIR/bin/ffmpeg"
  cp "$ffprobe_bin" "$DATA_DIR/bin/ffprobe"
  chmod +x "$DATA_DIR/bin/ffmpeg" "$DATA_DIR/bin/ffprobe"
  say "ffmpeg: installed $DATA_DIR/bin/ffmpeg and $DATA_DIR/bin/ffprobe"
}

write_wrapper() {
  local wrapper="$BIN_DIR/ytd-helper"
  mkdir -p "$BIN_DIR"
  cat > "$wrapper" <<EOF
#!/bin/sh
exec env PYTHONPATH="$DATA_DIR/app" python3 -m ytd_helper --data-dir "$DATA_DIR" "\$@"
EOF
  chmod +x "$wrapper"
  say "Wrapper: $wrapper"
  case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) warn "$BIN_DIR is not on your PATH — add it (e.g. export PATH=\"$BIN_DIR:\$PATH\") to run 'ytd-helper' directly" ;;
  esac
}

write_manifest() {
  mkdir -p "$(dirname "$MANIFEST")"
  {
    printf 'DATA_DIR=%s\n' "$DATA_DIR"
    printf 'BIN_DIR=%s\n' "$BIN_DIR"
  } > "$MANIFEST"
}

setup_service() {
  if [ "$NO_SERVICE" -eq 1 ]; then
    say "systemd user service: skipped (--no-service)"
    return 0
  fi
  if ! command -v systemctl >/dev/null 2>&1 || ! systemctl --user show-environment >/dev/null 2>&1; then
    say "systemd user service: skipped (systemctl --user not available)"
    return 0
  fi
  if ! confirm "Install and start the systemd user service (ytd-helper at login)?"; then
    say "systemd user service: skipped"
    return 0
  fi
  mkdir -p "$(dirname "$UNIT_FILE")"
  cat > "$UNIT_FILE" <<EOF
[Unit]
Description=YTD Helper (YouTube downloader daemon)
[Service]
ExecStart=$BIN_DIR/ytd-helper --foreground
Restart=on-failure
[Install]
WantedBy=default.target
EOF
  say "Service unit: $UNIT_FILE"
  if ! systemctl --user daemon-reload; then
    warn "systemctl --user daemon-reload failed"
  fi
  if systemctl --user enable --now ytd-helper.service; then
    say "systemd user service: enabled and started"
  else
    warn "systemd user service was installed but not started — check: systemctl --user status ytd-helper.service"
  fi
}

health_ok() {
  if command -v curl >/dev/null 2>&1; then
    curl -sf --max-time 2 "http://127.0.0.1:${SMOKE_PORT}/api/health" >/dev/null 2>&1
  else
    python3 -c 'import sys, urllib.request; urllib.request.urlopen(sys.argv[1], timeout=2).read()' \
      "http://127.0.0.1:${SMOKE_PORT}/api/health" >/dev/null 2>&1
  fi
}

smoke_test() {
  work_tmp
  local log="$WORK_TMP/smoke.log"
  local i ok=1
  say "Smoke test: starting helper on port $SMOKE_PORT..."
  # Run the wrapper the way the systemd unit does (no --data-dir flag): the
  # wrapper itself supplies the installed data directory.
  "$BIN_DIR/ytd-helper" --foreground --port "$SMOKE_PORT" >"$log" 2>&1 &
  SMOKE_PID=$!
  i=1
  while [ "$i" -le 5 ]; do
    if health_ok; then
      ok=0
      break
    fi
    sleep 0.5
    i=$((i + 1))
  done
  if [ "$ok" -eq 0 ]; then
    say "helper OK"
  else
    say "helper FAILED"
    if [ -s "$log" ]; then
      say "--- helper output ---"
      cat "$log" >&2
    fi
  fi
  kill "$SMOKE_PID" 2>/dev/null || true
  wait "$SMOKE_PID" 2>/dev/null || true
  SMOKE_PID=""
  return "$ok"
}

update_ytdlp() {
  say "Updating standalone yt-dlp in $DATA_DIR/bin/yt-dlp"
  if command -v yt-dlp >/dev/null 2>&1; then
    say "note: a system yt-dlp exists at $(command -v yt-dlp); the helper prefers PATH over $DATA_DIR/bin"
  fi
  work_tmp
  say "Downloading $YTDLP_URL"
  if ! fetch "$YTDLP_URL" "$WORK_TMP/yt-dlp"; then
    die "yt-dlp download failed — check your network connection"
  fi
  mkdir -p "$DATA_DIR/bin"
  mv -f "$WORK_TMP/yt-dlp" "$DATA_DIR/bin/yt-dlp"
  chmod +x "$DATA_DIR/bin/yt-dlp"
  local version=""
  version=$("$DATA_DIR/bin/yt-dlp" --version 2>/dev/null | head -n 1 || true)
  if [ -n "$version" ]; then
    say "yt-dlp updated: $DATA_DIR/bin/yt-dlp (version $version)"
  else
    say "yt-dlp updated: $DATA_DIR/bin/yt-dlp"
  fi
}

if [ "$UPDATE_YTDLP" -eq 1 ]; then
  DATA_DIR=$(abs_dir "$DATA_DIR")
  update_ytdlp
  exit 0
fi

check_python
check_helper_source

DATA_DIR=$(abs_dir "$DATA_DIR")
BIN_DIR=$(abs_dir "$BIN_DIR")

copy_helper
ensure_ytdlp
ensure_ffmpeg
write_wrapper
write_manifest
setup_service

if ! smoke_test; then
  exit 1
fi
say "Installation complete. Start the helper with 'ytd-helper' or open http://127.0.0.1:8756/ while it runs."
