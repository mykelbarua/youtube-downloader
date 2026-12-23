"""Binary resolution for yt-dlp and ffmpeg.

Search order for each binary: PATH first, then the install.sh-managed
``<data_dir>/bin/`` directory. yt-dlp is required (ResolutionError when
missing); ffmpeg is optional-but-warned (None when missing).
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

__all__ = [
    "ResolutionError",
    "find_in_path",
    "resolve_ytdlp",
    "resolve_ffmpeg",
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