"""yt-dlp helper: binary resolution, option validation, format selectors.

Search order for each binary: PATH first, then the install.sh-managed
``<data_dir>/bin/`` directory. yt-dlp is required (ResolutionError when
missing); ffmpeg is optional-but-warned (None when missing).

validate_options() checks a user options dict and returns
human-readable error strings (empty list = valid); format_selector()
maps quality/codec choices to a yt-dlp ``-f`` format string.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path

__all__ = [
    "ResolutionError",
    "find_in_path",
    "resolve_ytdlp",
    "resolve_ffmpeg",
    "validate_options",
    "format_selector",
]


class ResolutionError(RuntimeError):
    """A required binary could not be located."""


def find_in_path(name: str) -> str | None:
    """Return the path to *name* found on PATH, or None."""
    return shutil.which(name)


def _resolve(data_dir, name: str) -> str | None:
    """Locate *name* on PATH, else <data_dir>/bin/<name> if executable."""
    found = find_in_path(name)
    if found:
        return found
    local = Path(data_dir) / "bin" / name
    if local.is_file() and os.access(local, os.X_OK):
        return str(local)
    return None


def resolve_ytdlp(data_dir) -> str:
    """Return the yt-dlp binary path.

    Raises ResolutionError (message mentions install.sh) when neither
    PATH nor <data_dir>/bin/yt-dlp provides an executable yt-dlp.
    """
    found = _resolve(data_dir, "yt-dlp")
    if found is None:
        raise ResolutionError(
            "yt-dlp not found on PATH or in "
            f"{Path(data_dir) / 'bin'}; run install.sh to install it"
        )
    return found


def resolve_ffmpeg(data_dir) -> str | None:
    """Return the ffmpeg binary path, or None when missing (optional)."""
    return _resolve(data_dir, "ffmpeg")


_QUALITIES = ("best", "2160", "1440", "1080", "720", "480", "360", "audio")
_CODECS = ("compatible", "best")
_CONTAINERS = ("mp4", "mkv", "webm", "same")
_SUBTITLE_MODES = ("none", "sidecar", "embed")
_PLAYLIST_MODES = ("all", "range", "none")
_COOKIES_BROWSERS = ("none", "firefox", "chrome", "chromium", "edge",
                     "brave", "opera", "vivaldi", "safari")
_RANGE_RE = re.compile(r"^\d+(-\d+)?$")


def validate_options(options: dict) -> list[str]:
    """Return human-readable errors for *options*; empty list = valid."""
    errors: list[str] = []

    quality = options.get("quality")
    if quality not in _QUALITIES:
        errors.append("quality must be one of " + ", ".join(_QUALITIES))

    codec = options.get("codec")
    if codec not in _CODECS:
        errors.append("codec must be one of " + ", ".join(_CODECS))

    container = options.get("container")
    if container not in _CONTAINERS:
        errors.append("container must be one of " + ", ".join(_CONTAINERS))

    subtitles = options.get("subtitles") or {}
    mode = subtitles.get("mode")
    if mode not in _SUBTITLE_MODES:
        errors.append("subtitles.mode must be one of "
                      + ", ".join(_SUBTITLE_MODES))
    elif mode != "none":
        if not (subtitles.get("langs") or []) and not subtitles.get("auto"):
            errors.append("pick at least one subtitle language or "
                          "enable auto-generated captions")
        if mode == "embed" and container == "webm":
            errors.append("webm cannot embed subtitles — choose mp4 or mkv")

    playlist = options.get("playlist") or {}
    pl_mode = playlist.get("mode")
    if pl_mode not in _PLAYLIST_MODES:
        errors.append("playlist.mode must be one of "
                      + ", ".join(_PLAYLIST_MODES))
    elif pl_mode == "range":
        rng = str(playlist.get("range") or "")
        if not _RANGE_RE.fullmatch(rng):
            errors.append("playlist range must look like 3-10 or 5")

    browser = (options.get("cookies") or {}).get("browser")
    if browser not in _COOKIES_BROWSERS:
        errors.append("cookies.browser must be one of "
                      + ", ".join(_COOKIES_BROWSERS))

    out_dir = (options.get("output") or {}).get("dir")
    if not isinstance(out_dir, str) or not os.path.expanduser(out_dir).strip():
        errors.append("output.dir must not be empty")

    postprocess = options.get("postprocess") or {}
    for flag in ("embed_thumbnail", "add_metadata"):
        if not isinstance(postprocess.get(flag), bool):
            errors.append(f"postprocess.{flag} must be true or false")

    return errors


def format_selector(options: dict) -> str:
    """Return the yt-dlp ``-f`` format string for *options*.

    Raises ValueError for a quality outside the known set.
    """
    quality = str(options.get("quality", "best"))
    compatible = options.get("codec", "compatible") == "compatible"
    if quality == "audio":
        return "bestaudio/best"
    if quality == "best":
        if compatible:
            return ("bestvideo[ext=mp4]+bestaudio[ext=m4a]"
                    "/bestvideo*+bestaudio/best")
        return "bestvideo*+bestaudio/best"
    if not quality.isdigit():
        raise ValueError(f"unknown quality: {quality!r}")
    if compatible:
        return (f"bestvideo[height<={quality}][ext=mp4]+bestaudio[ext=m4a]"
                f"/bestvideo[height<={quality}]+bestaudio/best")
    return f"bestvideo[height<={quality}]+bestaudio/best"
