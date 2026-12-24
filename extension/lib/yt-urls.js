/**
 * Pure YouTube URL helpers shared by the content script, popup, options page
 * and the Node test suite.
 *
 * UMD: exposes `YTUrls` as a browser global and `module.exports` in Node.
 */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.YTUrls = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var VIDEO_ID_RE = /^[A-Za-z0-9_-]{11}$/;
  // Host boundary in front so `notyoutube.com` cannot match; an 11-char id is
  // followed by a non-id character (query string, slash or end of string).
  var EMBED_RE =
    /(?:^|[\/.])youtube(?:-nocookie)?\.com\/embed\/([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])/i;
  var PATH_VIDEO_RE = /^\/(?:shorts|embed|v)\/([A-Za-z0-9_-]{11})(?:\/|$)/;
  var SHORTS_PREFIX = "/shorts/";

  function parseUrl(value) {
    if (typeof value !== "string") {
      return null;
    }
    var trimmed = value.trim();
    if (!trimmed) {
      return null;
    }
    try {
      return new URL(trimmed);
    } catch (err) {
      return null;
    }
  }

  function isHttp(url) {
    return url.protocol === "http:" || url.protocol === "https:";
  }

  function isYoutubeHost(hostname) {
    var host = hostname.toLowerCase();
    return (
      host === "youtube.com" ||
      host === "www.youtube.com" ||
      host === "m.youtube.com" ||
      host === "youtube-nocookie.com" ||
      host === "www.youtube-nocookie.com"
    );
  }

  /**
   * Extract the 11-char video id from a YouTube embed iframe `src`.
   * Accepts youtube.com and youtube-nocookie.com embed URLs with query params.
   * Returns null for anything else.
   */
  function extractEmbedId(src) {
    if (typeof src !== "string") {
      return null;
    }
    var match = EMBED_RE.exec(src);
    return match ? match[1] : null;
  }

  /**
   * Extract a video id from watch, youtu.be, /shorts/, /embed/ and /v/ URLs.
   * Returns null for non-YouTube or malformed URLs/ids.
   */
  function toVideoId(url) {
    var parsed = parseUrl(url);
    if (!parsed || !isHttp(parsed)) {
      return null;
    }
    var host = parsed.hostname.toLowerCase();
    var path = parsed.pathname;

    if (host === "youtu.be" || host === "www.youtu.be") {
      var shortMatch = /^\/([A-Za-z0-9_-]{11})(?:\/|$)/.exec(path);
      return shortMatch ? shortMatch[1] : null;
    }

    if (!isYoutubeHost(host)) {
      return null;
    }

    if (path === "/watch") {
      var v = parsed.searchParams.get("v");
      return v && VIDEO_ID_RE.test(v) ? v : null;
    }

    var pathMatch = PATH_VIDEO_RE.exec(path);
    return pathMatch ? pathMatch[1] : null;
  }

  /**
   * True only for a YouTube watch (`/watch`) or shorts (`/shorts/<id>`) page.
   */
  function isWatchUrl(url) {
    var parsed = parseUrl(url);
    if (!parsed || !isHttp(parsed)) {
      return false;
    }
    var host = parsed.hostname.toLowerCase();
    if (host !== "youtube.com" && host !== "www.youtube.com") {
      return false;
    }
    var path = parsed.pathname;
    if (path === "/watch") {
      return true;
    }
    return path.indexOf(SHORTS_PREFIX) === 0 && path.length > SHORTS_PREFIX.length;
  }

  /**
   * Canonical watch URL for a video id.
   */
  function canonicalWatchUrl(id) {
    return "https://www.youtube.com/watch?v=" + id;
  }

  /**
   * True only for an http:// URL on exactly 127.0.0.1 or localhost (any port).
   * Rejects lookalike hosts such as 127.0.0.1.evil.com and https://.
   */
  function isHelperUrl(u) {
    var parsed = parseUrl(u);
    if (!parsed || parsed.protocol !== "http:") {
      return false;
    }
    var host = parsed.hostname.toLowerCase();
    return host === "127.0.0.1" || host === "localhost";
  }

  return {
    extractEmbedId: extractEmbedId,
    toVideoId: toVideoId,
    isWatchUrl: isWatchUrl,
    canonicalWatchUrl: canonicalWatchUrl,
    isHelperUrl: isHelperUrl
  };
});
