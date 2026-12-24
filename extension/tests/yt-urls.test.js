"use strict";

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const YTUrls = require("../lib/yt-urls.js");

test("extractEmbedId: banglabeed course embed src", () => {
  assert.equal(
    YTUrls.extractEmbedId(
      "https://www.youtube.com/embed/TwssnWvBqws?controls=0&rel=0&modestbranding=1"
    ),
    "TwssnWvBqws"
  );
});

test("extractEmbedId: youtube-nocookie variant", () => {
  assert.equal(
    YTUrls.extractEmbedId(
      "https://www.youtube-nocookie.com/embed/TwssnWvBqws?rel=0"
    ),
    "TwssnWvBqws"
  );
});

test("extractEmbedId: non-YouTube iframe srcs return null", () => {
  assert.equal(YTUrls.extractEmbedId("https://example.com/v.mp4"), null);
  assert.equal(YTUrls.extractEmbedId("https://player.vimeo.com/video/123"), null);
  assert.equal(YTUrls.extractEmbedId("about:blank"), null);
  assert.equal(YTUrls.extractEmbedId(""), null);
  assert.equal(YTUrls.extractEmbedId(null), null);
});

test("extractEmbedId: rejects malformed ids and lookalike hosts", () => {
  assert.equal(YTUrls.extractEmbedId("https://www.youtube.com/embed/TwssnWvBqw"), null);
  assert.equal(YTUrls.extractEmbedId("https://www.youtube.com/embed/TwssnWvBqwsX"), null);
  assert.equal(YTUrls.extractEmbedId("https://notyoutube.com/embed/TwssnWvBqws"), null);
  assert.equal(YTUrls.extractEmbedId("https://www.youtube.com/watch?v=TwssnWvBqws"), null);
});

test("extractEmbedId: trailing slash after id is allowed", () => {
  assert.equal(
    YTUrls.extractEmbedId("https://www.youtube.com/embed/TwssnWvBqws/"),
    "TwssnWvBqws"
  );
});

test("toVideoId: watch URL with extra params", () => {
  assert.equal(
    YTUrls.toVideoId("https://www.youtube.com/watch?v=TwssnWvBqws&t=42s&list=PLabc"),
    "TwssnWvBqws"
  );
  assert.equal(
    YTUrls.toVideoId("https://www.youtube.com/watch?list=PLabc&v=TwssnWvBqws"),
    "TwssnWvBqws"
  );
  assert.equal(
    YTUrls.toVideoId("https://youtube.com/watch?v=TwssnWvBqws"),
    "TwssnWvBqws"
  );
});

test("toVideoId: youtu.be, shorts, embed, v, and nocookie patterns", () => {
  assert.equal(YTUrls.toVideoId("https://youtu.be/TwssnWvBqws"), "TwssnWvBqws");
  assert.equal(YTUrls.toVideoId("https://youtu.be/TwssnWvBqws?si=share"), "TwssnWvBqws");
  assert.equal(
    YTUrls.toVideoId("https://www.youtube.com/shorts/TwssnWvBqws"),
    "TwssnWvBqws"
  );
  assert.equal(
    YTUrls.toVideoId("https://www.youtube.com/embed/TwssnWvBqws"),
    "TwssnWvBqws"
  );
  assert.equal(YTUrls.toVideoId("https://www.youtube.com/v/TwssnWvBqws"), "TwssnWvBqws");
  assert.equal(
    YTUrls.toVideoId("https://www.youtube-nocookie.com/embed/TwssnWvBqws?rel=0"),
    "TwssnWvBqws"
  );
  assert.equal(
    YTUrls.toVideoId(
      "https://www.youtube.com/embed/TwssnWvBqws?controls=0&rel=0&modestbranding=1"
    ),
    "TwssnWvBqws"
  );
});

test("toVideoId: non-video inputs return null", () => {
  assert.equal(YTUrls.toVideoId("hello"), null);
  assert.equal(YTUrls.toVideoId("https://www.youtube.com/watch?v=TwssnWvBqw"), null);
  assert.equal(YTUrls.toVideoId("https://www.youtube.com/watch?v=TwssnWvBqwsX"), null);
  assert.equal(YTUrls.toVideoId("https://www.youtube.com/watch"), null);
  assert.equal(YTUrls.toVideoId("https://www.youtube.com/"), null);
  assert.equal(YTUrls.toVideoId("https://example.com/watch?v=TwssnWvBqws"), null);
  assert.equal(YTUrls.toVideoId("https://vimeo.com/123"), null);
  assert.equal(YTUrls.toVideoId(""), null);
  assert.equal(YTUrls.toVideoId(null), null);
  assert.equal(YTUrls.toVideoId(undefined), null);
});

test("isWatchUrl: true for watch and shorts pages on youtube hosts", () => {
  assert.equal(YTUrls.isWatchUrl("https://www.youtube.com/watch?v=TwssnWvBqws"), true);
  assert.equal(
    YTUrls.isWatchUrl("https://youtube.com/watch?v=TwssnWvBqws&list=PL123"),
    true
  );
  assert.equal(YTUrls.isWatchUrl("https://www.youtube.com/shorts/TwssnWvBqws"), true);
  assert.equal(
    YTUrls.isWatchUrl("https://youtube.com/shorts/TwssnWvBqws?feature=share"),
    true
  );
});

test("isWatchUrl: false elsewhere", () => {
  assert.equal(YTUrls.isWatchUrl("https://www.youtube.com/"), false);
  assert.equal(YTUrls.isWatchUrl("https://www.youtube.com/embed/TwssnWvBqws"), false);
  assert.equal(YTUrls.isWatchUrl("https://www.youtube.com/channel/UC123"), false);
  assert.equal(YTUrls.isWatchUrl("https://www.youtube.com/results?search_query=test"), false);
  assert.equal(YTUrls.isWatchUrl("https://example.com/watch?v=TwssnWvBqws"), false);
  assert.equal(YTUrls.isWatchUrl("https://notyoutube.com/watch?v=TwssnWvBqws"), false);
  assert.equal(
    YTUrls.isWatchUrl("https://www.youtube.com.evil.com/watch?v=TwssnWvBqws"),
    false
  );
  assert.equal(YTUrls.isWatchUrl("https://www.youtube.com/shorts/"), false);
  assert.equal(YTUrls.isWatchUrl("hello"), false);
  assert.equal(YTUrls.isWatchUrl(""), false);
  assert.equal(YTUrls.isWatchUrl(null), false);
});

test("canonicalWatchUrl builds the canonical watch url", () => {
  assert.equal(
    YTUrls.canonicalWatchUrl("TwssnWvBqws"),
    "https://www.youtube.com/watch?v=TwssnWvBqws"
  );
  assert.equal(
    YTUrls.canonicalWatchUrl("jNQXAC9IVRw"),
    "https://www.youtube.com/watch?v=jNQXAC9IVRw"
  );
});

test("isHelperUrl: accepts http loopback on any port", () => {
  assert.equal(YTUrls.isHelperUrl("http://127.0.0.1:8756/x"), true);
  assert.equal(YTUrls.isHelperUrl("http://127.0.0.1:8756"), true);
  assert.equal(YTUrls.isHelperUrl("http://127.0.0.1"), true);
  assert.equal(YTUrls.isHelperUrl("http://localhost"), true);
  assert.equal(YTUrls.isHelperUrl("http://localhost:8756/api/health"), true);
});

test("isHelperUrl: rejects non-loopback hosts, lookalikes, and https", () => {
  assert.equal(YTUrls.isHelperUrl("http://127.0.0.1.evil.com"), false);
  assert.equal(YTUrls.isHelperUrl("http://127.0.0.1.evil.com:8756/api/health"), false);
  assert.equal(YTUrls.isHelperUrl("https://127.0.0.1"), false);
  assert.equal(YTUrls.isHelperUrl("https://127.0.0.1:8756/x"), false);
  assert.equal(YTUrls.isHelperUrl("https://localhost:8756"), false);
  assert.equal(YTUrls.isHelperUrl("http://localhost.evil.com"), false);
  assert.equal(YTUrls.isHelperUrl("http://127.0.0.2:8756"), false);
  assert.equal(YTUrls.isHelperUrl("http://192.168.1.10:8756"), false);
  assert.equal(YTUrls.isHelperUrl("http://evil.com/http://127.0.0.1"), false);
  assert.equal(YTUrls.isHelperUrl("hello"), false);
  assert.equal(YTUrls.isHelperUrl(""), false);
  assert.equal(YTUrls.isHelperUrl(null), false);
});

test("UMD: defines the YTUrls global when module.exports is unavailable", () => {
  const source = fs.readFileSync(
    path.join(__dirname, "..", "lib", "yt-urls.js"),
    "utf8"
  );
  const sandbox = {};
  vm.runInNewContext(source, sandbox);
  assert.equal(typeof sandbox.YTUrls, "object");
  assert.equal(
    sandbox.YTUrls.extractEmbedId(
      "https://www.youtube.com/embed/TwssnWvBqws?controls=0"
    ),
    "TwssnWvBqws"
  );
  assert.equal(typeof sandbox.YTUrls.toVideoId, "function");
  assert.equal(typeof sandbox.YTUrls.isWatchUrl, "function");
  assert.equal(typeof sandbox.YTUrls.canonicalWatchUrl, "function");
  assert.equal(typeof sandbox.YTUrls.isHelperUrl, "function");
});
