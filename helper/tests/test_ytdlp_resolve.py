"""Tests for ytd_helper.ytdlp: yt-dlp/ffmpeg binary resolution.

PATH is controlled per test (saved/restored in setUp/tearDown) so
resolution never depends on binaries actually installed on the machine.
"""

import os
import tempfile
import unittest
from pathlib import Path

from ytd_helper import ytdlp


def _write_executable(path: Path) -> None:
    """Create *path* as a runnable-looking executable file."""
    path.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    path.chmod(0o755)


class ResolveTest(unittest.TestCase):
    """Behavior of resolve_ytdlp / resolve_ffmpeg / find_in_path."""

    def setUp(self):
        self._saved_path = os.environ.get("PATH")
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        # Isolate PATH to a single controlled tmp dir: real yt-dlp/ffmpeg
        # installs on this machine can never leak into resolution.
        self.path_dir = root / "fakebin"
        self.path_dir.mkdir()
        os.environ["PATH"] = str(self.path_dir)
        self.data_dir = root / "data"

    def tearDown(self):
        if self._saved_path is None:
            os.environ.pop("PATH", None)
        else:
            os.environ["PATH"] = self._saved_path

    # -- resolve_ytdlp -------------------------------------------------

    def test_resolves_from_path(self):
        fake = self.path_dir / "yt-dlp"
        _write_executable(fake)
        self.assertEqual(ytdlp.resolve_ytdlp(self.data_dir), str(fake))

    def test_resolves_from_data_dir(self):
        local = self.data_dir / "bin" / "yt-dlp"
        local.parent.mkdir(parents=True)
        _write_executable(local)
        self.assertEqual(ytdlp.resolve_ytdlp(self.data_dir), str(local))

    def test_data_dir_requires_executable(self):
        local = self.data_dir / "bin" / "yt-dlp"
        local.parent.mkdir(parents=True)
        local.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        local.chmod(0o644)  # present but not executable
        with self.assertRaises(ytdlp.ResolutionError):
            ytdlp.resolve_ytdlp(self.data_dir)

    def test_missing_raises(self):
        with self.assertRaises(ytdlp.ResolutionError) as ctx:
            ytdlp.resolve_ytdlp(self.data_dir)
        self.assertIn("install.sh", str(ctx.exception))

    # -- resolve_ffmpeg -------------------------------------------------

    def test_ffmpeg_optional(self):
        _write_executable(self.path_dir / "yt-dlp")  # yt-dlp present...
        self.assertIsNone(ytdlp.resolve_ffmpeg(self.data_dir))  # ffmpeg absent

    def test_ffmpeg_resolves_from_path(self):
        fake = self.path_dir / "ffmpeg"
        _write_executable(fake)
        self.assertEqual(ytdlp.resolve_ffmpeg(self.data_dir), str(fake))

    # -- find_in_path ---------------------------------------------------

    def test_find_in_path(self):
        fake = self.path_dir / "yt-dlp"
        _write_executable(fake)
        self.assertEqual(ytdlp.find_in_path("yt-dlp"), str(fake))
        self.assertIsNone(ytdlp.find_in_path("definitely-not-a-binary-xyz"))


if __name__ == "__main__":
    unittest.main()