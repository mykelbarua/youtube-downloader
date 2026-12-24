"""Config persistence for ytd-helper.

Defaults, deep-merge loading, atomic 0600 saving, and the per-install
auth token used by the localhost HTTP API.
"""

import copy
import json
import os
import secrets
import tempfile
from pathlib import Path

__all__ = [
    "DEFAULTS",
    "CONFIG_PATH_DEFAULT",
    "DATA_DIR_DEFAULT",
    "load_config",
    "save_config",
    "ensure_token",
]

DEFAULTS = {
    "port": 8756,
    "concurrency": 2,
    "fragments": 4,
    "output": {"dir": "~/Downloads/Video", "subfolder": "none",
               "template": "%(title)s [%(id)s].%(ext)s", "restrict_filenames": False},
    "quality": "best", "codec": "compatible", "container": "mp4",
    "subtitles": {"langs": [], "auto": False, "mode": "none", "sidecar_format": "srt"},
    "playlist": {"mode": "all", "range": ""},
    "cookies": {"browser": "none"},
    "postprocess": {"embed_thumbnail": True, "add_metadata": True},
}

CONFIG_PATH_DEFAULT = Path.home() / ".config" / "ytd-helper" / "config.json"
DATA_DIR_DEFAULT = Path.home() / ".local" / "share" / "ytd-helper"


def _is_hex32(value) -> bool:
    """True if value is exactly 32 lowercase hexadecimal characters."""
    if not isinstance(value, str) or len(value) != 32:
        return False
    return all(c in "0123456789abcdef" for c in value)


def _merge(base: dict, loaded: dict) -> dict:
    """Deep-merge *loaded* over a copy of *base*; nested dicts recurse."""
    merged = copy.deepcopy(base)
    for key, value in loaded.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def save_config(cfg: dict, path) -> None:
    """Write *cfg* as JSON (indent 2) to *path*, atomically, mode 0600."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent),
                                    prefix=".config-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(cfg, handle, indent=2)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_config(path) -> dict:
    """Load config from *path*.

    Missing file: DEFAULTS plus a fresh token, saved to disk.
    Existing file: deep-merged over DEFAULTS (saved values win).
    """
    path = Path(path)
    if not path.exists():
        cfg = copy.deepcopy(DEFAULTS)
        cfg["token"] = secrets.token_hex(16)
        save_config(cfg, path)
        return cfg
    with path.open("r", encoding="utf-8") as handle:
        loaded = json.load(handle)
    return _merge(DEFAULTS, loaded)


def ensure_token(cfg: dict, path=None) -> str:
    """Return the config's auth token, generating one if absent or invalid.

    When *path* is given and a token was generated, the config is saved.
    """
    token = cfg.get("token")
    if not _is_hex32(token):
        token = secrets.token_hex(16)
        cfg["token"] = token
        if path is not None:
            save_config(cfg, path)
    return token
