#!/usr/bin/env bash
# YTD Helper uninstaller.
#
# Stops and removes the systemd user service, removes the `ytd-helper`
# wrapper, and (after confirmation) removes the data directory recorded by
# install.sh. Download folders are never touched.
set -euo pipefail

DATA_DIR="${HOME}/.local/share/ytd-helper"
BIN_DIR="${HOME}/.local/bin"
UNIT_FILE="${HOME}/.config/systemd/user/ytd-helper.service"
MANIFEST="${HOME}/.config/ytd-helper/install.conf"

ASSUME_YES=0
DATA_DIR_SET=0
BIN_DIR_SET=0

say() { printf '%s\n' "$*"; }

usage() {
  cat <<'EOF'
Usage: uninstall.sh [options]

Removes YTD Helper: stops and deletes the systemd user service, removes the
ytd-helper wrapper, then asks before deleting the data directory. Download
folders are never touched.

Options:
  --yes             do not prompt (also remove the data directory)
  --data-dir PATH   data directory to remove (default: recorded at install,
                    else ~/.local/share/ytd-helper)
  --bin-dir PATH    wrapper directory (default: recorded at install,
                    else ~/.local/bin)
  -h, --help        show this help
EOF
}

while [ "$#" -gt 0 ]; do
  case "$1" in
    --yes) ASSUME_YES=1 ;;
    --data-dir)
      if [ "$#" -lt 2 ]; then
        printf 'error: --data-dir requires a PATH\n' >&2
        exit 2
      fi
      DATA_DIR=$2
      DATA_DIR_SET=1
      shift
      ;;
    --bin-dir)
      if [ "$#" -lt 2 ]; then
        printf 'error: --bin-dir requires a PATH\n' >&2
        exit 2
      fi
      BIN_DIR=$2
      BIN_DIR_SET=1
      shift
      ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; printf 'error: unknown option: %s\n' "$1" >&2; exit 2 ;;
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

# Paths recorded by install.sh (explicit flags above win).
if [ -f "$MANIFEST" ]; then
  key=""
  value=""
  while IFS='=' read -r key value; do
    case "$key" in
      DATA_DIR)
        if [ "$DATA_DIR_SET" -eq 0 ] && [ -n "$value" ]; then
          DATA_DIR=$value
        fi
        ;;
      BIN_DIR)
        if [ "$BIN_DIR_SET" -eq 0 ] && [ -n "$value" ]; then
          BIN_DIR=$value
        fi
        ;;
    esac
  done < "$MANIFEST"
fi
DATA_DIR=$(expand_tilde "$DATA_DIR")
BIN_DIR=$(expand_tilde "$BIN_DIR")

say "Uninstalling YTD Helper..."

# 1. systemd user service (stop/disable failures are ignored).
if command -v systemctl >/dev/null 2>&1; then
  systemctl --user disable --now ytd-helper.service >/dev/null 2>&1 || true
fi
if [ -f "$UNIT_FILE" ]; then
  rm -f "$UNIT_FILE"
  say "Removed service unit: $UNIT_FILE"
  if command -v systemctl >/dev/null 2>&1; then
    systemctl --user daemon-reload >/dev/null 2>&1 || true
  fi
else
  say "Service unit not found (nothing to remove): $UNIT_FILE"
fi

# 2. wrapper.
WRAPPER="$BIN_DIR/ytd-helper"
if [ -e "$WRAPPER" ] || [ -L "$WRAPPER" ]; then
  rm -f "$WRAPPER"
  say "Removed wrapper: $WRAPPER"
else
  say "Wrapper not found (nothing to remove): $WRAPPER"
fi

# 3. data directory — ask unless --yes. Only $DATA_DIR is removed; the
# configured download folders live elsewhere and are never touched.
remove_data=1
if [ "$ASSUME_YES" -eq 0 ]; then
  reply=""
  printf 'Remove data directory %s (installed app, history, managed binaries)? [y/N] ' "$DATA_DIR"
  read -r reply || true
  case "$reply" in
    [yY]|[yY][eE][sS]) remove_data=1 ;;
    *)
      remove_data=0
      say "Kept data directory: $DATA_DIR"
      ;;
  esac
fi

if [ "$remove_data" -eq 1 ]; then
  case "$DATA_DIR" in
    ""|"/"|"$HOME"|"$HOME/")
      printf 'error: refusing to remove unsafe data directory: %q\n' "$DATA_DIR" >&2
      manifest_stale=0
      ;;
    *)
      if [ -e "$DATA_DIR" ]; then
        rm -rf -- "$DATA_DIR"
        say "Removed data directory: $DATA_DIR"
      else
        say "Data directory not found (nothing to remove): $DATA_DIR"
      fi
      manifest_stale=1
      ;;
  esac
else
  manifest_stale=0
fi

# 4. install manifest — kept while the data dir it points at still exists,
# so a later `uninstall.sh --yes` can find it. The helper's
# config.json/token is always left in place.
if [ "$manifest_stale" -eq 1 ] && [ -f "$MANIFEST" ]; then
  rm -f "$MANIFEST"
  say "Removed install manifest: $MANIFEST"
  rmdir "$(dirname "$MANIFEST")" 2>/dev/null || true
elif [ -f "$MANIFEST" ]; then
  say "Kept install manifest: $MANIFEST"
fi
if [ -f "${HOME}/.config/ytd-helper/config.json" ]; then
  say "Kept config: ${HOME}/.config/ytd-helper/config.json (settings and auth token)"
fi

say "Uninstall complete."
