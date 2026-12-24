"""Tests for ytd_helper.ytdlp: build_command and normalize_url.

The golden cases come from tests/fixtures/option-cases.json at the repo
root — the same shared file the extension's node tests consume — so a
case passes here only when every must_contain token is an exact argv
element and every must_not_contain token is absent. The remaining
tests pin what the fixture cannot express: the exact assembly order,
the --print exclusion, --ffmpeg-location handling, and URL
normalization.
"""

import copy
import json
import os
import tempfile
import unittest
from pathlib import Path

from ytd_helper import ytdlp

# Repo root is two levels up from helper/tests/test_command.py.
FIXTURE = (Path(__file__).resolve().parents[2]
           / "tests" / "fixtures" / "option-cases.json")

YT = "/usr/bin/yt-dlp"
URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

# One options dict that exercises every optional branch at once.
RICH_OPTIONS = {
    "quality": "720",
    "codec": "compatible",
    "container": "mkv",
    "fragments": 8,
    "subtitles": {"langs": ["en", "bn"], "auto": True, "mode": "sidecar",
                  "sidecar_format": "srt"},
    "playlist": {"mode": "range", "range": "3-10"},
    "cookies": {"browser": "firefox"},
    "output": {"dir": "~/Downloads/Video", "subfolder": "channel",
               "template": "%(title)s.%(ext)s",
               "restrict_filenames": True},
    "postprocess": {"embed_thumbnail": True, "add_metadata": True},
}


class GoldenFixtureTest(unittest.TestCase):
    """The shared golden fixture must hold for build_command."""

    def test_golden_cases(self):
        cases = json.loads(FIXTURE.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(cases), 11)
        for case in cases:
            with self.subTest(case=case["name"]):
                args = ytdlp.build_command(case["url"], case["options"], YT)
                for token in case["must_contain"]:
                    self.assertIn(token, args)
                for token in case["must_not_contain"]:
                    self.assertNotIn(token, args)


class NormalizeUrlTest(unittest.TestCase):
    """normalize_url: pinned patterns in, canonical forms out."""

    CANON = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

    def test_normalize_url(self):
        for host in ("youtube.com", "www.youtube.com", "m.youtube.com",
                     "youtube-nocookie.com", "www.youtube-nocookie.com",
                     "music.youtube.com"):
            with self.subTest(host=host):
                url = f"https://{host}/watch?v=dQw4w9WgXcQ"
                self.assertEqual(ytdlp.normalize_url(url), self.CANON)
        self.assertEqual(
            ytdlp.normalize_url("https://youtu.be/dQw4w9WgXcQ"), self.CANON)
        for path in ("/shorts/dQw4w9WgXcQ", "/embed/dQw4w9WgXcQ"):
            with self.subTest(path=path):
                self.assertEqual(
                    ytdlp.normalize_url("https://www.youtube.com" + path),
                    self.CANON)
        # The real banglabeed embed src; query params are dropped.
        self.assertEqual(
            ytdlp.normalize_url(
                "https://www.youtube.com/embed/TwssnWvBqws?controls=0"
                "&rel=0"),
            "https://www.youtube.com/watch?v=TwssnWvBqws")
        for bad in ("https://vimeo.com/123", "hello"):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError) as ctx:
                    ytdlp.normalize_url(bad)
                self.assertEqual(str(ctx.exception), "not a YouTube URL")
        # A 10-character id is not a valid video id.
        with self.assertRaises(ValueError):
            ytdlp.normalize_url(
                "https://www.youtube.com/watch?v=dQw4w9WgXc")

    def test_watch_extra_params_dropped(self):
        self.assertEqual(
            ytdlp.normalize_url(
                "https://m.youtube.com/watch?v=dQw4w9WgXcQ&t=42s"),
            self.CANON)

    def test_nocookie_embed_and_music_hosts(self):
        # The repo's own embed fixture uses www.youtube-nocookie.com; the
        # extension already accepts it, so the helper must too.
        self.assertEqual(
            ytdlp.normalize_url(
                "https://www.youtube-nocookie.com/embed/TwssnWvBqws?rel=0"),
            "https://www.youtube.com/watch?v=TwssnWvBqws")
        self.assertEqual(
            ytdlp.normalize_url(
                "https://music.youtube.com/watch?v=dQw4w9WgXcQ"
                "&feature=share"),
            self.CANON)

    def test_playlist_becomes_canonical(self):
        self.assertEqual(
            ytdlp.normalize_url(
                "https://www.youtube.com/playlist?list=PLrAXtmErZg"),
            "https://www.youtube.com/playlist?list=PLrAXtmErZg")

    def test_other_youtube_paths_unchanged(self):
        for url in ("https://www.youtube.com/feed/trending",
                    "https://m.youtube.com/results?search_query=cats",
                    "https://www.youtube.com/"):
            with self.subTest(url=url):
                self.assertEqual(ytdlp.normalize_url(url), url)


class BuildCommandTest(unittest.TestCase):
    """build_command: exact assembly, --print exclusion, guards."""

    def test_full_assembly_order(self):
        args = ytdlp.build_command(URL, RICH_OPTIONS, YT)
        selector = ("bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]"
                    "/bestvideo[height<=720]+bestaudio/best")
        self.assertEqual(args, [
            YT, "--newline",
            "--playlist-items", "3-10",
            "-f", selector,
            "--merge-output-format", "mkv",
            "--write-subs", "--write-auto-subs",
            "--convert-subs", "srt",
            "--sub-langs", "en,bn",
            "--cookies-from-browser", "firefox",
            "-P", os.path.expanduser("~/Downloads/Video"),
            "--output", "%(channel)s/%(title)s.%(ext)s",
            "--restrict-filenames",
            "--embed-thumbnail", "--add-metadata",
            "-N", "8",
            URL,
        ])

    def test_missing_fragments_defaults_to_four(self):
        # Missing fragments means the default 4: -N 4 right before the url.
        args = ytdlp.build_command(URL, {"quality": "best"}, YT)
        self.assertEqual(args[-3:], ["-N", "4", URL])

    def test_fragments_one_omits_the_flag(self):
        args = ytdlp.build_command(URL, {"fragments": 1}, YT)
        self.assertNotIn("-N", args)
        self.assertEqual(args[-1], URL)

    def test_fragments_eight_adds_flag_before_url(self):
        args = ytdlp.build_command(URL, {"fragments": 8}, YT)
        self.assertEqual(args[-3:], ["-N", "8", URL])

    def test_never_emits_print(self):
        for options in (RICH_OPTIONS, {}):
            with self.subTest(options=sorted(options)):
                args = ytdlp.build_command(URL, options, YT)
                self.assertNotIn("--print", args)
                self.assertNotIn("after_move:filepath", args)

    def test_missing_sections_emit_only_unconditional_flags(self):
        # -P, --output and the default -N 4 are always emitted;
        # format_selector falls back to best+compatible for an empty
        # options dict.
        args = ytdlp.build_command(URL, {}, YT)
        self.assertEqual(args, [
            YT, "--newline",
            "-f", "bestvideo[ext=mp4]+bestaudio[ext=m4a]"
                  "/bestvideo*+bestaudio/best",
            "-P", "", "--output", "",
            "-N", "4",
            URL,
        ])

    def test_sidecar_without_format_defaults_to_srt(self):
        args = ytdlp.build_command(
            URL, {"subtitles": {"mode": "sidecar", "langs": ["en"]}}, YT)
        self.assertEqual(args[args.index("--convert-subs") + 1], "srt")

    def test_rejects_template_escape_and_bad_subfolder(self):
        for bad in ("../x/%(title)s.%(ext)s", "/etc/x"):
            opts = copy.deepcopy(RICH_OPTIONS)
            opts["output"]["template"] = bad
            with self.subTest(template=bad):
                with self.assertRaises(ValueError):
                    ytdlp.build_command(URL, opts, YT)
        opts = copy.deepcopy(RICH_OPTIONS)
        opts["output"]["subfolder"] = "bogus"
        with self.assertRaises(ValueError):
            ytdlp.build_command(URL, opts, YT)

    def test_rejects_symlinked_subdir_escaping_output_root(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        root = base / "root"
        outside = base / "outside"
        root.mkdir()
        outside.mkdir()
        (root / "linked").symlink_to(outside, target_is_directory=True)
        opts = copy.deepcopy(RICH_OPTIONS)
        opts["output"].update({"dir": str(root), "subfolder": "none",
                               "template": "linked/%(title)s.%(ext)s"})
        with self.assertRaises(ValueError):
            ytdlp.build_command(URL, opts, YT)
        # A plain subdirectory under the root is accepted unchanged.
        opts["output"]["template"] = "keep/%(title)s.%(ext)s"
        args = ytdlp.build_command(URL, opts, YT)
        self.assertEqual(args[args.index("--output") + 1],
                         "keep/%(title)s.%(ext)s")


class FfmpegLocationTest(unittest.TestCase):
    """--ffmpeg-location only when the binary's dir is not on PATH."""

    def setUp(self):
        self._saved_path = os.environ.get("PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.ffmpeg = str(root / "tools" / "ffmpeg")
        self.parent = str(Path(self.ffmpeg).parent)
        # A PATH that does not contain the ffmpeg directory.
        os.environ["PATH"] = str(root / "elsewhere")

    def tearDown(self):
        if self._saved_path is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = self._saved_path

    def test_off_path_adds_location_before_url(self):
        args = ytdlp.build_command(URL, {}, YT, ffmpeg=self.ffmpeg)
        # -N (default 4) still sits right before the url, after ffmpeg.
        self.assertEqual(args[-5:],
                         ["--ffmpeg-location", self.parent, "-N", "4", URL])

    def test_on_path_omits_location(self):
        os.environ["PATH"] = (self.parent + os.pathsep
                              + os.environ["PATH"])
        args = ytdlp.build_command(URL, {}, YT, ffmpeg=self.ffmpeg)
        self.assertNotIn("--ffmpeg-location", args)

    def test_no_ffmpeg_omits_location(self):
        args = ytdlp.build_command(URL, {}, YT)
        self.assertNotIn("--ffmpeg-location", args)


if __name__ == "__main__":
    unittest.main()
