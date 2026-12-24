"""Probe: a ``yt-dlp -J`` wrapper with field extraction and a TTL cache.

extract_fields() is a pure projection of a yt-dlp -J info dict onto the
flat shape the web UI consumes (title/duration/channel/thumbnail,
playlist flags, video qualities, audio-only formats, subtitle languages).
probe_url() runs the binary for a URL (optionally with
``--cookies-from-browser``), memoizes the result in an optional cache
keyed by (normalize_url(url), effective cookie browser) for a TTL, and
raises ProbingError on any failure (non-zero exit, unparseable output,
timeout, or a binary that cannot be run).
"""

from __future__ import annotations

import json
import subprocess
import time

from .ytdlp import normalize_url

__all__ = [
    "ProbingError",
    "extract_fields",
    "probe_url",
]

# How long a single ``yt-dlp -J`` run is allowed to take, in seconds.
_PROBE_TIMEOUT = 120.0


class ProbingError(Exception):
    """A yt-dlp -J probe failed or returned unusable output."""


def _qualities(formats: list) -> list:
    """Video formats with an integer height, deduped by height.

    For each height the format with the highest ``tbr`` wins; the result
    is sorted by height descending and shaped as
    ``{height, label, ext, vcodec, tbr}`` dicts.
    """
    best: dict = {}
    for fmt in formats:
        vcodec = fmt.get("vcodec")
        height = fmt.get("height")
        if vcodec in (None, "none") or not isinstance(height, int):
            continue
        current = best.get(height)
        if current is None or (fmt.get("tbr") or 0) > (current.get("tbr") or 0):
            best[height] = fmt
    return [
        {
            "height": height,
            "label": f"{height}p",
            "ext": best[height].get("ext"),
            "vcodec": best[height].get("vcodec"),
            "tbr": best[height].get("tbr"),
        }
        for height in sorted(best, reverse=True)
    ]


def _audio_only(formats: list) -> list:
    """Audio-only formats (no video stream, a real audio stream).

    Shaped as ``{ext, abr, acodec}`` dicts, in source order.
    """
    return [
        {
            "ext": fmt.get("ext"),
            "abr": fmt.get("abr"),
            "acodec": fmt.get("acodec"),
        }
        for fmt in formats
        if fmt.get("vcodec") in (None, "none")
        and fmt.get("acodec") not in (None, "none")
    ]


def _subtitle_langs(info: dict, key: str) -> list:
    """``[{lang, name}]`` for each language key under *key* in *info*."""
    subs = info.get(key) or {}
    return [{"lang": lang, "name": lang} for lang in subs]


def extract_fields(info: dict) -> dict:
    """Project a yt-dlp -J info dict onto the UI-facing field schema.

    Pure: no subprocesses, no I/O. Returns a dict with exactly the keys
    ``title, duration, channel, thumbnail, is_playlist, entry_count,
    qualities, audio_only, subtitles``.
    """
    formats = info.get("formats") or []
    # Mirrors the pinned expression exactly: playlist_count when truthy,
    # else len(entries) when the entries key is present, else None.
    entry_count = info.get("playlist_count") or (
        len(info["entries"]) if "entries" in info else None)
    return {
        "title": info.get("title", ""),
        "duration": info.get("duration"),
        "channel": info.get("channel") or info.get("uploader") or "",
        "thumbnail": info.get("thumbnail", ""),
        "is_playlist": info.get("_type") == "playlist",
        "entry_count": entry_count,
        "qualities": _qualities(formats),
        "audio_only": _audio_only(formats),
        "subtitles": {
            "manual": _subtitle_langs(info, "subtitles"),
            "auto": _subtitle_langs(info, "automatic_captions"),
        },
    }


def _effective_cookie_browser(cookies) -> str | None:
    """The cookie browser actually passed to yt-dlp, or None.

    ``None``, ``""`` and the config enum value ``"none"`` all mean
    "probe without cookies".
    """
    if cookies is None:
        return None
    browser = str(cookies)
    if browser in ("", "none"):
        return None
    return browser


def probe_url(url: str, ytdlp: str, cache: dict | None = None,
              ttl: float = 600.0, cookies: str | None = None) -> dict:
    """Probe *url* with ``yt-dlp -J`` and return its extracted fields.

    When *cookies* names a browser (anything but None/""/"none"), the
    probe argv includes ``--cookies-from-browser <browser>`` so
    age-restricted/members-only videos work exactly like downloads do.
    The cache key is ``(normalize_url(url), effective_cookie_browser)``:
    a cached result is only reused for the same effective probe args.
    When *cache* is given and holds an entry younger than *ttl* seconds,
    that entry is returned without running the binary; otherwise
    ``[ytdlp, "-J", (cookie args), url]`` runs (stdout captured, 120 s
    timeout) and the result is stored. A non-zero exit, unparseable or
    non-object JSON, a timeout, or a binary that cannot be run raises
    ProbingError.
    """
    browser = _effective_cookie_browser(cookies)
    key = (normalize_url(url), browser)
    if cache is not None:
        entry = cache.get(key)
        if entry is not None and time.time() - entry["ts"] < ttl:
            return entry["fields"]
    argv = [ytdlp, "-J"]
    if browser is not None:
        argv += ["--cookies-from-browser", browser]
    argv.append(url)
    try:
        proc = subprocess.run(
            argv,
            capture_output=True,
            timeout=_PROBE_TIMEOUT,
        )
    except subprocess.TimeoutExpired:
        raise ProbingError(
            f"yt-dlp -J timed out after {_PROBE_TIMEOUT:g}s for {url}")
    except OSError as exc:
        raise ProbingError(f"could not run {ytdlp}: {exc}")
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", "replace").strip()
        raise ProbingError(
            f"yt-dlp -J exited {proc.returncode} for {url}"
            + (f": {stderr}" if stderr else ""))
    try:
        info = json.loads(proc.stdout)
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        raise ProbingError(f"yt-dlp -J returned invalid JSON for {url}: {exc}")
    if not isinstance(info, dict):
        raise ProbingError(
            f"yt-dlp -J did not return a JSON object for {url}")
    fields = extract_fields(info)
    if cache is not None:
        cache[key] = {"fields": fields, "ts": time.time()}
    return fields