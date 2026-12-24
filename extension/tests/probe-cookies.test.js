"use strict";

// Covers the I1 cookie-aware probe wiring on the extension side:
// - lib/api.js probe(url, cookies) appends &cookies= only for a real browser
//   selector (not "none", not empty) while the one-arg call stays unchanged.
// - popup.js passes the stored default cookies browser to api.probe() from
//   both the watch-page probe and the embed-list probe, and nothing when the
//   stored default is "none" or absent.

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const YTUrls = require("../lib/yt-urls.js");
const YtdCmd = require("../lib/cmd.js");
const YtdApi = require("../lib/api.js");

const POPUP_SOURCE = fs.readFileSync(
  path.join(__dirname, "..", "popup.js"),
  "utf8"
);

const WATCH_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";
const EMBED_ID = "abcDEF12345";
const EMBED_PAGE = "https://example.com/article";

const STORED_DEFAULTS = {
  quality: "best",
  codec: "compatible",
  container: "mp4",
  subtitles: { langs: [], auto: false, mode: "none", sidecar_format: "srt" },
  playlist: { mode: "all", range: "" },
  cookies: { browser: "chrome" },
  output: {
    dir: "~/Downloads/Video",
    subfolder: "none",
    template: "%(title)s [%(id)s].%(ext)s",
    restrict_filenames: false
  },
  postprocess: { embed_thumbnail: true, add_metadata: true }
};

const PROBE = {
  title: "Test video",
  is_playlist: false,
  qualities: [{ height: 1080, label: "1080p" }],
  subtitles: {
    manual: [{ lang: "en", name: "English" }],
    auto: []
  }
};

// -- lib/api.js ------------------------------------------------------------

async function fetchProbeUrl(args) {
  const originalFetch = global.fetch;
  const calls = [];
  global.fetch = async (url, init) => {
    calls.push({ url, init });
    return {
      ok: true,
      text: async () => JSON.stringify({ title: "Test video" })
    };
  };
  try {
    const api = YtdApi.createApi("http://127.0.0.1:8756", "tok");
    const result = await api.probe.apply(api, args);
    assert.equal(result.ok, true);
    assert.equal(calls.length, 1);
    return calls[0].url;
  } finally {
    global.fetch = originalFetch;
  }
}

test("api: probe(url) keeps the one-arg URL without a cookies param", async () => {
  const url = await fetchProbeUrl([WATCH_URL]);
  assert.equal(
    url,
    "http://127.0.0.1:8756/api/probe?url=" + encodeURIComponent(WATCH_URL)
  );
  assert.equal(url.indexOf("cookies="), -1);
});

test("api: probe(url, browser) appends the encoded cookies param", async () => {
  const url = await fetchProbeUrl([WATCH_URL, "firefox"]);
  assert.equal(
    url,
    "http://127.0.0.1:8756/api/probe?url=" +
      encodeURIComponent(WATCH_URL) +
      "&cookies=firefox"
  );
});

test("api: probe(url, 'none'|''|null|undefined) omits the cookies param", async () => {
  for (const value of ["none", "", null, undefined]) {
    const url = await fetchProbeUrl([WATCH_URL, value]);
    assert.equal(url.indexOf("cookies="), -1, "unexpected cookies for " + String(value));
  }
});

// -- popup.js ---------------------------------------------------------------

function makeElement(tag) {
  const el = {
    tagName: String(tag).toUpperCase(),
    children: [],
    options: [],
    listeners: {},
    hidden: false,
    disabled: false,
    checked: false,
    value: "",
    type: "",
    className: "",
    style: {},
    _text: "",
    addEventListener(type, fn) {
      (this.listeners[type] = this.listeners[type] || []).push(fn);
    },
    appendChild(child) {
      this.children.push(child);
      if (child.tagName === "OPTION") {
        this.options.push(child);
      }
      return child;
    },
    setAttribute() {},
    select() {},
    focus() {},
    querySelectorAll() {
      return [];
    }
  };
  Object.defineProperty(el, "textContent", {
    get() {
      return this._text;
    },
    set(value) {
      this._text = String(value);
      if (this._text === "") {
        this.children = [];
        this.options = [];
      }
    }
  });
  return el;
}

function makeDocument() {
  const els = {};
  function get(id) {
    if (!els[id]) {
      els[id] = makeElement("div");
    }
    return els[id];
  }
  return {
    els,
    getElementById: get,
    createElement: makeElement,
    createTextNode: (text) => ({ tagName: "#TEXT", textContent: text }),
    body: { appendChild() {}, removeChild() {} },
    execCommand: () => false
  };
}

function flush() {
  return new Promise((resolve) => setImmediate(resolve));
}

async function runPopup({ storedDefaults, tabUrl }) {
  const document = makeDocument();
  const probeCalls = [];
  const api = {
    settings: () => Promise.resolve({ ok: true, data: storedDefaults || {} }),
    probe: function () {
      probeCalls.push(Array.prototype.slice.call(arguments));
      return Promise.resolve({ ok: true, data: PROBE });
    },
    oembed: () => Promise.resolve({ ok: true, data: { title: "Embed title" } }),
    addJob: () => Promise.resolve({ ok: true, data: { job_id: "job-1" } })
  };
  const sandbox = {
    document,
    navigator: {},
    console,
    YTUrls,
    YtdCmd,
    chrome: {
      runtime: {
        lastError: null,
        openOptionsPage() {},
        getURL: (p) => p,
        sendMessage(_message, callback) {
          callback([{ id: EMBED_ID }, { id: "" }, null]);
        }
      },
      tabs: {
        query(_query, cb) {
          cb([{ id: 1, url: tabUrl }]);
        },
        create() {}
      },
      storage: {
        local: {
          get(_defaults, cb) {
            cb({ base: "http://127.0.0.1:8756", token: "tok", defaults: storedDefaults });
          }
        }
      }
    },
    YtdApi: { createApi: () => api }
  };
  vm.runInNewContext(POPUP_SOURCE, sandbox, { filename: "popup.js" });
  await flush();
  await flush();
  return { document, probeCalls };
}

test("popup: watch-page probe passes the stored cookies browser", async () => {
  const { probeCalls } = await runPopup({
    storedDefaults: STORED_DEFAULTS,
    tabUrl: WATCH_URL
  });
  assert.equal(probeCalls.length, 1);
  assert.deepEqual(probeCalls[0], [WATCH_URL, "chrome"]);
});

test("popup: stored cookies browser 'none' probes without a cookie browser", async () => {
  const defaults = {
    ...STORED_DEFAULTS,
    cookies: { browser: "none" }
  };
  const { probeCalls } = await runPopup({
    storedDefaults: defaults,
    tabUrl: WATCH_URL
  });
  assert.equal(probeCalls.length, 1);
  assert.deepEqual(probeCalls[0], [WATCH_URL, ""]);
});

test("popup: missing stored cookies default probes without a cookie browser", async () => {
  const { probeCalls } = await runPopup({
    storedDefaults: null,
    tabUrl: WATCH_URL
  });
  assert.equal(probeCalls.length, 1);
  assert.deepEqual(probeCalls[0], [WATCH_URL, ""]);
});

test("popup: embed-list probe passes the stored cookies browser", async () => {
  const defaults = {
    ...STORED_DEFAULTS,
    cookies: { browser: "firefox" }
  };
  const { document, probeCalls } = await runPopup({
    storedDefaults: defaults,
    tabUrl: EMBED_PAGE
  });
  assert.equal(probeCalls.length, 0, "no probe until an embed is picked");
  const list = document.els["embeds-list"];
  assert.equal(list.children.length, 1, "one valid embed should render");
  const button = list.children[0].children[0];
  button.listeners.click[0]();
  await flush();
  await flush();
  assert.equal(probeCalls.length, 1);
  assert.deepEqual(probeCalls[0], [
    YTUrls.canonicalWatchUrl(EMBED_ID),
    "firefox"
  ]);
});
