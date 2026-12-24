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
CANON_DATA=""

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

validate_data_dir() {
  # Set CANON_DATA; return 0 only when DATA_DIR is a canonicalized, confirmed
  # ytd-helper data directory that is safe to delete. Refusals return 1.
  local canon_home canon_data unsafe=""
  if [ -z "$DATA_DIR" ]; then
    printf 'error: refusing to remove empty data directory path\n' >&2
    return 1
  fi
  if [ ! -d "$DATA_DIR" ]; then
    printf 'error: refusing to remove %s: not a directory\n' "$DATA_DIR" >&2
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
    printf 'error: refusing to remove unsafe data directory: %s\n' "$canon_data" >&2
    return 1
  fi
  # Positive marker: only a directory laid out by install.sh may be deleted.
  if [ ! -f "$canon_data/app/ytd_helper/__init__.py" ]; then
    printf 'error: refusing to remove %s: not a ytd-helper data directory (missing app/ytd_helper/__init__.py)\n' "$canon_data" >&2
    return 1
  fi
  CANON_DATA=$canon_data
  return 0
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

# 3. data directory — ask unless --yes. Only a confirmed ytd-helper data
# directory is removed; the configured download folders live elsewhere and
# are never touched.
exit_code=0
manifest_stale=0

if [ -z "$DATA_DIR" ]; then
  printf 'error: refusing to remove empty data directory path\n' >&2
  exit_code=1
elif [ ! -e "$DATA_DIR" ] && [ ! -L "$DATA_DIR" ]; then
  say "Data directory not found (nothing to remove): $DATA_DIR"
  manifest_stale=1
else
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
    if validate_data_dir; then
      rm -rf -- "$CANON_DATA"
      say "Removed data directory: $DATA_DIR"
      manifest_stale=1
    else
      exit_code=1
    fi
  fi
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

if [ "$exit_code" -eq 0 ]; then
  say "Uninstall complete."
else
  printf 'Uninstall incomplete: data directory was not removed (see error above).\n' >&2
fi
exit "$exit_code"
