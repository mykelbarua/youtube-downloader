"""yt-dlp helper: binary resolution, options, command building, URLs.

Search order for each binary: PATH first, then the install.sh-managed
``<data_dir>/bin/`` directory. yt-dlp is required (ResolutionError when
missing); ffmpeg is optional-but-warned (None when missing).

validate_options() checks a user options dict and returns
human-readable error strings (empty list = valid); format_selector()
maps quality/codec choices to a yt-dlp ``-f`` format string;
build_command() assembles the full yt-dlp argv from a url and options
(it never emits ``--print`` — the job runner appends that itself);
normalize_url() canonicalizes YouTube watch/playlist urls and rejects
non-YouTube hosts.
"""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from urllib.parse import parse_qs, urlparse

__all__ = [
    "ResolutionError",
    "find_in_path",
    "resolve_ytdlp",
    "resolve_ffmpeg",
    "validate_options",
    "format_selector",
    "build_command",
    "normalize_url",
    "QUALITIES",
    "CODECS",
    "CONTAINERS",
    "SUBTITLE_MODES",
    "PLAYLIST_MODES",
    "COOKIES_BROWSERS",
    "SUBFOLDERS",
    "template_error",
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
_SUBFOLDERS = ("none", "channel", "playlist")
# Public spellings for the server's settings validation and tests.
QUALITIES = _QUALITIES
CODECS = _CODECS
CONTAINERS = _CONTAINERS
SUBTITLE_MODES = _SUBTITLE_MODES
PLAYLIST_MODES = _PLAYLIST_MODES
COOKIES_BROWSERS = _COOKIES_BROWSERS
SUBFOLDERS = _SUBFOLDERS
_RANGE_RE = re.compile(r"^\d+(-\d+)?$")
# YouTube hosts accepted by normalize_url, plus the canonical output host.
_YT_HOSTS = frozenset({
    "youtube.com", "www.youtube.com", "m.youtube.com",
    "youtube-nocookie.com", "www.youtube-nocookie.com",
    "music.youtube.com",
})
_CANONICAL_HOST = "www.youtube.com"
# A video id is exactly 11 chars from this alphabet; fullmatch (not match)
# so a trailing newline cannot sneak past the $.
_VIDEO_ID_RE = re.compile(r"[A-Za-z0-9_-]{11}")


def template_error(template) -> str | None:
    """Return an error for an output template, or None when it is safe.

    Output templates are relative to output.dir (the allowed root):
    an absolute path or a ``..`` path segment would let a job write
    outside that root, so both are rejected. ``%(...)s`` placeholders
    are left alone; only the static path structure is inspected.
    """
    if not isinstance(template, str):
        return "output.template must be a string"
    if "\x00" in template:
        return "output.template is not a valid path"
    if template.startswith("/") or os.path.isabs(template):
        return "output.template must not be an absolute path"
    if ".." in template.split("/"):
        return "output.template must not contain '..' path segments"
    return None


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

    # fragments is optional (missing = default 4) but when present it must
    # be a real int (bool is rejected) between 1 and 16.
    if "fragments" in options:
        fragments = options["fragments"]
        if isinstance(fragments, bool) or not isinstance(fragments, int) \
                or not 1 <= fragments <= 16:
            errors.append("fragments must be an integer between 1 and 16")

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
    else:
        expanded = os.path.expanduser(out_dir)
        if "\x00" in expanded:
            errors.append("output.dir is not a valid path")
        else:
            try:
                os.path.realpath(expanded)
            except (OSError, ValueError):
                errors.append("output.dir is not a valid path")

    output = options.get("output") or {}
    subfolder = output.get("subfolder")
    if subfolder is not None and subfolder not in _SUBFOLDERS:
        errors.append("output.subfolder must be one of "
                      + ", ".join(_SUBFOLDERS))

    template = output.get("template")
    if template is not None:
        problem = template_error(template)
        if problem:
            errors.append(problem)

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


def normalize_url(url: str) -> str:
    """Canonicalize a YouTube watch/shorts/embed/playlist url.

    Returns ``https://www.youtube.com/watch?v=<id>`` for the accepted
    video patterns, or the canonical playlist url for ``/playlist?list=X``.
    Other paths on a YouTube host are returned unchanged.

    Raises ValueError("not a YouTube URL") for a host outside
    ``_YT_HOSTS``/youtu.be, and ValueError for a video pattern whose id
    does not match ``[A-Za-z0-9_-]{11}``.
    """
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    is_youtube = host in _YT_HOSTS or host == "youtu.be"
    if not is_youtube:
        raise ValueError("not a YouTube URL")

    path = parsed.path or "/"
    segments = [s for s in path.split("/") if s]

    # youtu.be/<id> — the id is the whole (first) path segment.
    if host == "youtu.be":
        video_id = segments[0] if segments else ""
        if not _VIDEO_ID_RE.fullmatch(video_id):
            raise ValueError("not a YouTube URL")
        return f"https://{_CANONICAL_HOST}/watch?v={video_id}"

    # /watch?v=<id> — extra query params (t, list, ...) are dropped.
    if segments and segments[0] == "watch":
        video_id = (parse_qs(parsed.query).get("v") or [""])[0]
        if not _VIDEO_ID_RE.fullmatch(video_id):
            raise ValueError("not a YouTube URL")
        return f"https://{_CANONICAL_HOST}/watch?v={video_id}"

    # /shorts/<id> and /embed/<id> — query params (controls, rel, ...) dropped.
    if segments and segments[0] in ("shorts", "embed"):
        video_id = segments[1] if len(segments) > 1 else ""
        if not _VIDEO_ID_RE.fullmatch(video_id):
            raise ValueError("not a YouTube URL")
        return f"https://{_CANONICAL_HOST}/watch?v={video_id}"

    # /playlist?list=<id> — canonicalize host, keep the list param.
    if segments and segments[0] == "playlist":
        playlist_id = (parse_qs(parsed.query).get("list") or [""])[0]
        if playlist_id:
            return (f"https://{_CANONICAL_HOST}/playlist"
                    f"?list={playlist_id}")
        return url

    # Any other YouTube path (feed, results, channel, root, ...) unchanged.
    return url


def build_command(url: str, options: dict, ytdlp: str,
                  ffmpeg: str | None = None) -> list[str]:
    """Assemble the yt-dlp argv for ``url`` under ``options``.

    Follows the pinned assembly order: binary + ``--newline``, playlist
    mode, ``-f`` selector, merge-output-format, subtitle flags, cookies,
    ``-P`` output dir, ``--output`` template, restrict-filenames,
    postprocess flags, ``--ffmpeg-location`` (only when the ffmpeg
    binary's directory is not already on PATH), ``-N`` parallel
    fragments (only when fragments > 1), then the url last.

    ``--print`` is deliberately never emitted; the job runner appends
    ``--print after_move:filepath`` itself.
    """
    args: list[str] = [ytdlp, "--newline"]

    # 2. playlist mode
    playlist = options.get("playlist") or {}
    pl_mode = playlist.get("mode")
    if pl_mode == "none":
        args.append("--no-playlist")
    elif pl_mode == "range":
        args += ["--playlist-items", str(playlist.get("range") or "")]
    # "all" (or missing) emits nothing

    # 3. format selector
    args += ["-f", format_selector(options)]

    # 4. container (anything but "same" forces a merge output format)
    container = options.get("container")
    if container and container != "same":
        args += ["--merge-output-format", str(container)]

    # 5. subtitles
    subtitles = options.get("subtitles") or {}
    sub_mode = subtitles.get("mode")
    if sub_mode and sub_mode != "none":
        args.append("--write-subs")
        if subtitles.get("auto"):
            args.append("--write-auto-subs")
        if sub_mode == "sidecar":
            sidecar = subtitles.get("sidecar_format") or "srt"
            args += ["--convert-subs", str(sidecar)]
        elif sub_mode == "embed":
            args.append("--embed-subs")
        langs = subtitles.get("langs") or []
        if langs:
            args += ["--sub-langs", ",".join(str(lang) for lang in langs)]

    # 6. cookies from browser
    browser = (options.get("cookies") or {}).get("browser")
    if browser and browser != "none":
        args += ["--cookies-from-browser", str(browser)]

    # 7. output directory (always; expanduser so ~ works)
    output = options.get("output") or {}
    out_dir = output.get("dir")
    expanded_dir = os.path.expanduser(str(out_dir)) if out_dir else ""
    args += ["-P", expanded_dir]

    # 8. output template (always); subfolder prefixes the template
    template = output.get("template")
    if template is None:
        template = ""
    problem = template_error(template)
    if problem:
        raise ValueError(problem)
    subfolder = output.get("subfolder")
    if subfolder is not None and subfolder not in _SUBFOLDERS:
        raise ValueError("output.subfolder must be one of "
                         + ", ".join(_SUBFOLDERS))
    if subfolder == "channel":
        template = "%(channel)s/" + template
    elif subfolder == "playlist":
        template = "%(playlist_title)s/" + template
    if expanded_dir:
        # The configured output dir is the allowed root: every path the
        # static template resolves to must stay inside its realpath
        # (catches e.g. a pre-existing symlink in the template's dir).
        root = os.path.realpath(expanded_dir)
        try:
            candidate = os.path.realpath(os.path.join(root, template))
        except (OSError, ValueError) as exc:
            raise ValueError(
                f"output.template is not a valid path: {exc}") from exc
        if os.path.commonpath([root, candidate]) != root:
            raise ValueError("output.template escapes the output directory")
    args += ["--output", template]

    # 9. restrict filenames
    if output.get("restrict_filenames"):
        args.append("--restrict-filenames")

    # 10. postprocess flags
    postprocess = options.get("postprocess") or {}
    if postprocess.get("embed_thumbnail"):
        args.append("--embed-thumbnail")
    if postprocess.get("add_metadata"):
        args.append("--add-metadata")

    # 11. ffmpeg location, only when its dir is not already on PATH
    if ffmpeg is not None:
        ffmpeg_dir = str(Path(ffmpeg).parent)
        path_dirs = os.environ.get("PATH", "").split(os.pathsep)
        if ffmpeg_dir not in path_dirs:
            args += ["--ffmpeg-location", ffmpeg_dir]

    # 12. parallel fragments (yt-dlp -N); 1 disables parallelism
    fragments = options.get("fragments", 4)
    if int(fragments) > 1:
        args += ["-N", str(fragments)]

    # 13. the url is always the final element
    args.append(url)
    return args
