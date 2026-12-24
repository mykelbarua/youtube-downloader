"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const YtdCmd = require("../lib/cmd.js");

// Golden fixture shared with helper/tests/test_command.py: every case must
// hold for the JS mirror too — parity between the extension's copied command
// and the helper's argv is the point.
const FIXTURE = path.join(__dirname, "..", "..", "tests", "fixtures", "option-cases.json");
const cases = JSON.parse(fs.readFileSync(FIXTURE, "utf8"));

const URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";

// Same rich options dict as helper/tests/test_command.py RICH_OPTIONS: one
// value that exercises every optional branch at once.
const RICH_OPTIONS = {
  quality: "720",
  codec: "compatible",
  container: "mkv",
  fragments: 8,
  subtitles: { langs: ["en", "bn"], auto: true, mode: "sidecar", sidecar_format: "srt" },
  playlist: { mode: "range", range: "3-10" },
  cookies: { browser: "firefox" },
  output: {
    dir: "~/Downloads/Video",
    subfolder: "channel",
    template: "%(title)s.%(ext)s",
    restrict_filenames: true
  },
  postprocess: { embed_thumbnail: true, add_metadata: true }
};

test("golden fixture has at least 11 cases", () => {
  assert.ok(cases.length >= 11, `expected >= 11 cases, got ${cases.length}`);
});

for (const c of cases) {
  test(`golden fixture: ${c.name}`, () => {
    const cmd = YtdCmd.buildYtdlpCommand(c.url, c.options);
    for (const token of c.must_contain) {
      assert.ok(
        cmd.includes(token),
        `${c.name}: missing token ${JSON.stringify(token)} in:\n${cmd}`
      );
    }
    for (const token of c.must_not_contain) {
      assert.ok(
        !cmd.includes(token),
        `${c.name}: forbidden token ${JSON.stringify(token)} found in:\n${cmd}`
      );
    }
  });
}

test("full assembly order mirrors Python build_command", () => {
  const cmd = YtdCmd.buildYtdlpCommand(URL, RICH_OPTIONS);
  assert.equal(
    cmd,
    [
      "yt-dlp --newline",
      "--playlist-items '3-10'",
      "-f 'bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/bestvideo[height<=720]+bestaudio/best'",
      "--merge-output-format 'mkv'",
      "--write-subs --write-auto-subs --convert-subs 'srt' --sub-langs 'en,bn'",
      "--cookies-from-browser 'firefox'",
      "-P '~/Downloads/Video'",
      "--output '%(channel)s/%(title)s.%(ext)s'",
      "--restrict-filenames --embed-thumbnail --add-metadata",
      "-N '8'",
      "'https://www.youtube.com/watch?v=dQw4w9WgXcQ'"
    ].join(" ")
  );
});

test("missing fragments defaults to -N 4 before the url", () => {
  const cmd = YtdCmd.buildYtdlpCommand(URL, { quality: "best" });
  assert.ok(
    cmd.endsWith("-N '4' 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'"),
    cmd
  );
});

test("fragments 1 omits -N, fragments 8 emits -N '8'", () => {
  const serial = YtdCmd.buildYtdlpCommand(URL, { fragments: 1 });
  assert.ok(!serial.includes("-N"), serial);
  assert.ok(
    serial.endsWith("'https://www.youtube.com/watch?v=dQw4w9WgXcQ'"),
    serial
  );
  const parallel = YtdCmd.buildYtdlpCommand(URL, { fragments: 8 });
  assert.ok(
    parallel.endsWith("-N '8' 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'"),
    parallel
  );
});

test("missing sections emit only the unconditional flags", () => {
  assert.equal(
    YtdCmd.buildYtdlpCommand(URL, {}),
    "yt-dlp --newline " +
      "-f 'bestvideo[ext=mp4]+bestaudio[ext=m4a]/bestvideo*+bestaudio/best' " +
      "-P '' --output '' -N '4' 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'"
  );
});

test("never emits --print or after_move:filepath", () => {
  for (const options of [RICH_OPTIONS, {}]) {
    const cmd = YtdCmd.buildYtdlpCommand(URL, options);
    assert.ok(!cmd.includes("--print"), cmd);
    assert.ok(!cmd.includes("after_move:filepath"), cmd);
  }
});

test("selector branches: best codec, 1080p compatible, unknown quality throws", () => {
  const best = YtdCmd.buildYtdlpCommand(URL, { quality: "best", codec: "best" });
  assert.ok(best.includes("-f 'bestvideo*+bestaudio/best'"), best);
  const hd = YtdCmd.buildYtdlpCommand(URL, { quality: "1080", codec: "compatible" });
  assert.ok(
    hd.includes(
      "-f 'bestvideo[height<=1080][ext=mp4]+bestaudio[ext=m4a]" +
        "/bestvideo[height<=1080]+bestaudio/best'"
    ),
    hd
  );
  assert.throws(
    () => YtdCmd.buildYtdlpCommand(URL, { quality: "bogus" }),
    /unknown quality/
  );
});

test("sidecar subtitles without sidecar_format default to srt", () => {
  const cmd = YtdCmd.buildYtdlpCommand(URL, {
    subtitles: { mode: "sidecar", langs: ["en"] }
  });
  assert.ok(cmd.includes("--convert-subs 'srt'"), cmd);
});

test("values are single-quoted with embedded apostrophes escaped", () => {
  // output.dir "/tmp/it's here" becomes the shell token '/tmp/it'\''s here'.
  // Manual shell check (bash, reported in the task report):
  //   printf '%s\n' '/tmp/it'\''s here'  →  /tmp/it's here
  const cmd = YtdCmd.buildYtdlpCommand(URL, {
    output: { dir: "/tmp/it's here" }
  });
  assert.ok(cmd.includes("-P '/tmp/it'\\''s here'"), cmd);

  // The URL is quoted too, so a playlist's & cannot background the shell.
  const playlist = YtdCmd.buildYtdlpCommand(
    "https://www.youtube.com/playlist?list=PLbNvGtK123456",
    {}
  );
  assert.ok(
    playlist.endsWith("'https://www.youtube.com/playlist?list=PLbNvGtK123456'"),
    playlist
  );
});

test("UMD: defines the YtdCmd global when module.exports is unavailable", () => {
  const source = fs.readFileSync(
    path.join(__dirname, "..", "lib", "cmd.js"),
    "utf8"
  );
  const sandbox = {};
  vm.runInNewContext(source, sandbox);
  assert.equal(typeof sandbox.YtdCmd, "object");
  assert.equal(typeof sandbox.YtdCmd.buildYtdlpCommand, "function");
  assert.ok(
    sandbox.YtdCmd.buildYtdlpCommand(URL, {}).startsWith("yt-dlp --newline ")
  );
});
