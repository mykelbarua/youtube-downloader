"""Tests for ytd_helper.probe: extract_fields and probe_url.

The real-fixture cases read tests/fixtures/ytinfo-single.json at the
repo root — a verbatim ``yt-dlp -J`` recording of "Me at the zoo"
(https://www.youtube.com/watch?v=jNQXAC9IVRw). probe_url is exercised
only against fake yt-dlp shell scripts in temp dirs, so no test here
touches the network.
"""

import json
import shlex
import tempfile
import time
import unittest
from pathlib import Path

from ytd_helper.probe import ProbingError, extract_fields, probe_url

# Repo root is two levels up from helper/tests/test_probe.py.
FIXTURE = (Path(__file__).resolve().parents[2]
           / "tests" / "fixtures" / "ytinfo-single.json")

URL = "https://www.youtube.com/watch?v=jNQXAC9IVRw"


def write_fake_ytdlp(root: Path, body: str) -> str:
    """Write an executable fake yt-dlp shell script under *root*.

    Returns the script path; *body* is the script minus its shebang.
    Callers must shlex.quote() any paths they embed — the repo lives
    on a mount whose name contains a space.
    """
    path = root / "fake-ytdlp"
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)
    return str(path)


class ExtractFieldsRealFixtureTest(unittest.TestCase):
    """extract_fields against the verbatim yt-dlp -J recording."""

    def setUp(self):
        self.info = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.fields = extract_fields(self.info)

    def test_extract_fields_real_fixture(self):
        fields = self.fields
        self.assertEqual(fields["title"], "Me at the zoo")
        self.assertEqual(fields["duration"], 19)
        self.assertEqual(fields["channel"], "jawed")
        self.assertTrue(fields["thumbnail"])
        self.assertFalse(fields["is_playlist"])
        self.assertIsNone(fields["entry_count"])
        # Qualities: deduped by height (240p appears three times in
        # the recording; the max-tbr entry wins), sorted desc, with
        # "<h>p" labels.
        heights = [q["height"] for q in fields["qualities"]]
        self.assertEqual(heights, [240, 144])
        self.assertEqual(heights, sorted(heights, reverse=True))
        for quality in fields["qualities"]:
            self.assertEqual(quality["label"], f"{quality['height']}p")
        # audio_only is a list; this recording happens to contain no
        # audio-only formats (YouTube serves SABR-only streams to this
        # network), so the extraction branch is covered synthetically.
        self.assertIsInstance(fields["audio_only"], list)
        # Subtitles: manual and auto language lists exist.
        subtitles = fields["subtitles"]
        self.assertEqual(set(subtitles), {"manual", "auto"})
        self.assertEqual({s["lang"] for s in subtitles["manual"]},
                         {"de", "en"})
        self.assertEqual({s["lang"] for s in subtitles["auto"]},
                         {"de", "en"})

    def test_output_schema(self):
        self.assertEqual(
            set(self.fields),
            {"title", "duration", "channel", "thumbnail", "is_playlist",
             "entry_count", "qualities", "audio_only", "subtitles"})


class ExtractFieldsSyntheticTest(unittest.TestCase):
    """Cases the recording cannot express, on synthetic info dicts."""

    def test_extract_fields_playlist(self):
        fields = extract_fields({"_type": "playlist", "playlist_count": 3})
        self.assertTrue(fields["is_playlist"])
        self.assertEqual(fields["entry_count"], 3)

    def test_playlist_entry_count_from_entries(self):
        fields = extract_fields({"_type": "playlist",
                                 "entries": [{}, {}, {}]})
        self.assertEqual(fields["entry_count"], 3)

    def test_audio_only_extraction(self):
        info = {"formats": [
            {"vcodec": "none", "acodec": "mp4a.40.2", "ext": "m4a",
             "abr": 128},
            {"vcodec": "vp9", "acodec": "none", "ext": "webm",
             "height": 720, "tbr": 900},
            {"vcodec": None, "acodec": None, "ext": "mhtml"},
        ]}
        fields = extract_fields(info)
        self.assertEqual(
            fields["audio_only"],
            [{"ext": "m4a", "abr": 128, "acodec": "mp4a.40.2"}])
        # The vp9 entry is a video quality; mhtml has neither codec.
        self.assertEqual([q["height"] for q in fields["qualities"]], [720])

    def test_quality_dedupe_keeps_max_tbr(self):
        info = {"formats": [
            {"vcodec": "avc1", "height": 720, "tbr": 500, "ext": "mp4"},
            {"vcodec": "avc1", "height": 720, "tbr": 900, "ext": "mp4"},
            {"vcodec": "avc1", "height": 360, "tbr": 300, "ext": "mp4"},
            # vcodec "none" with a huge tbr must not become a quality.
            {"vcodec": "none", "height": 720, "tbr": 9999, "ext": "m4a"},
        ]}
        fields = extract_fields(info)
        self.assertEqual(
            fields["qualities"],
            [{"height": 720, "label": "720p", "ext": "mp4",
              "vcodec": "avc1", "tbr": 900},
             {"height": 360, "label": "360p", "ext": "mp4",
              "vcodec": "avc1", "tbr": 300}])

    def test_channel_falls_back_to_uploader(self):
        self.assertEqual(extract_fields({"uploader": "jawed"})["channel"],
                         "jawed")
        self.assertEqual(extract_fields({"channel": "C", "uploader": "U"})
                         ["channel"], "C")

    def test_empty_info_defaults(self):
        fields = extract_fields({})
        self.assertEqual(fields["title"], "")
        self.assertIsNone(fields["duration"])
        self.assertEqual(fields["channel"], "")
        self.assertEqual(fields["thumbnail"], "")
        self.assertFalse(fields["is_playlist"])
        self.assertIsNone(fields["entry_count"])
        self.assertEqual(fields["qualities"], [])
        self.assertEqual(fields["audio_only"], [])
        self.assertEqual(fields["subtitles"], {"manual": [], "auto": []})


class ProbeUrlTest(unittest.TestCase):
    """probe_url against fake yt-dlp shell scripts — never network."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.counter = self.root / "calls"

    def counter_script(self) -> str:
        """A fake yt-dlp that logs each call, then cats the fixture."""
        return write_fake_ytdlp(self.root, (
            f"echo call >> {shlex.quote(str(self.counter))}\n"
            f"cat {shlex.quote(str(FIXTURE))}\n"
        ))

    def argv_script(self) -> str:
        """A fake yt-dlp that records its args and cats the fixture."""
        self.argv_log = self.root / "argv.log"
        return write_fake_ytdlp(self.root, (
            "printf '%s\\n' \"$@\" > " + shlex.quote(str(self.argv_log)) + "\n"
            "cat " + shlex.quote(str(FIXTURE)) + "\n"
        ))

    def calls(self) -> int:
        """How many times the fake binary has been invoked."""
        if not self.counter.exists():
            return 0
        return self.counter.read_text(encoding="utf-8").count("call")

    def test_probe_url_uses_fake_binary(self):
        log = self.root / "argv.log"
        script = write_fake_ytdlp(self.root, (
            # Log $0 (the binary path) plus every argument so the
            # assertion below pins the full argv, not just the args.
            "printf '%s\\n' \"$0\" \"$@\" > " + shlex.quote(str(log)) + "\n"
            "for arg in \"$@\"; do\n"
            "  if [ \"$arg\" = \"-J\" ]; then\n"
            "    cat " + shlex.quote(str(FIXTURE)) + "\n"
            "    exit 0\n"
            "  fi\n"
            "done\n"
            "echo 'fake-ytdlp: no -J in argv' >&2\n"
            "exit 2\n"
        ))
        fields = probe_url(URL, script)
        self.assertEqual(fields["title"], "Me at the zoo")
        # The binary was invoked exactly as [ytdlp, "-J", url].
        self.assertEqual(log.read_text(encoding="utf-8").splitlines(),
                         [script, "-J", URL])

    def test_probe_url_cookies_argv(self):
        script = self.argv_script()
        fields = probe_url(URL, script, cookies="firefox")
        self.assertEqual(fields["title"], "Me at the zoo")
        self.assertEqual(
            self.argv_log.read_text(encoding="utf-8").splitlines(),
            ["-J", "--cookies-from-browser", "firefox", URL])

    def test_probe_url_cookies_none_argv_unchanged(self):
        script = self.argv_script()
        probe_url(URL, script, cookies="none")
        self.assertEqual(
            self.argv_log.read_text(encoding="utf-8").splitlines(),
            ["-J", URL])

    def test_probe_cache(self):
        script = self.counter_script()
        cache = {}
        first = probe_url(URL, script, cache=cache)
        self.assertEqual(self.calls(), 1)
        # Second call with the shared cache: the counter is unchanged.
        second = probe_url(URL, script, cache=cache)
        self.assertEqual(self.calls(), 1)
        self.assertEqual(second, first)

    def test_probe_cache_normalized_key(self):
        script = self.counter_script()
        cache = {}
        probe_url(URL, script, cache=cache)
        # m.youtube.com plus a t= param normalizes to the same key.
        probe_url("https://m.youtube.com/watch?v=jNQXAC9IVRw&t=42s",
                  script, cache=cache)
        self.assertEqual(self.calls(), 1)
        # A different video is a different key, so it probes again.
        probe_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ",
                  script, cache=cache)
        self.assertEqual(self.calls(), 2)

    def test_probe_cache_separates_cookie_browser(self):
        script = self.counter_script()
        cache = {}
        probe_url(URL, script, cache=cache, cookies="firefox")
        probe_url(URL, script, cache=cache, cookies="firefox")
        self.assertEqual(self.calls(), 1)
        # No cookie context (None or the explicit "none") is its own entry.
        probe_url(URL, script, cache=cache)
        probe_url(URL, script, cache=cache, cookies="none")
        self.assertEqual(self.calls(), 2)
        # A different browser probes again, then caches under its own key.
        probe_url(URL, script, cache=cache, cookies="chrome")
        self.assertEqual(self.calls(), 3)
        probe_url(URL, script, cache=cache, cookies="chrome")
        self.assertEqual(self.calls(), 3)

    def test_probe_cache_ttl_expiry(self):
        script = self.counter_script()
        cache = {}
        probe_url(URL, script, cache=cache, ttl=0.05)
        time.sleep(0.1)
        probe_url(URL, script, cache=cache, ttl=0.05)
        self.assertEqual(self.calls(), 2)

    def test_probe_url_without_cache(self):
        script = self.counter_script()
        probe_url(URL, script)
        probe_url(URL, script)
        self.assertEqual(self.calls(), 2)

    def test_probe_error(self):
        script = write_fake_ytdlp(self.root, (
            "echo 'fake-ytdlp: boom' >&2\n"
            "exit 1\n"
        ))
        with self.assertRaises(ProbingError):
            probe_url(URL, script)

    def test_probe_bad_json(self):
        script = write_fake_ytdlp(self.root, "echo 'not json'\n")
        with self.assertRaises(ProbingError):
            probe_url(URL, script)

    def test_probe_json_non_object(self):
        # exit 0 with `null` on stdout is valid JSON but not an info
        # dict — exactly what a bot-blocked probe emitted here.
        script = write_fake_ytdlp(self.root, "echo 'null'\n")
        with self.assertRaises(ProbingError):
            probe_url(URL, script)

    def test_probe_missing_binary(self):
        with self.assertRaises(ProbingError):
            probe_url(URL, str(self.root / "no-such-ytdlp"))


if __name__ == "__main__":
    unittest.main()