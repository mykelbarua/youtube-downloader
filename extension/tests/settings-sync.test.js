"use strict";

// Popup settings sync: the popup's startup check calls the helper's
// GET /api/settings (which proves reachability and the token in one
// authenticated call) and merges valid typed fields over the extension's
// stored defaults. Covers:
// - an ok settings() response pre-fills the output-dir field and
//   collectOptions()/addJob sends the helper's Download directory;
// - the rest of the helper Settings (quality, fragments, subtitles,
//   playlist, cookies, output, postprocess) overlay the stored defaults;
// - wrong-typed or missing helper fields are ignored (stored defaults win);
// - bad_token -> token-rejected panel; unreachable (or any other failure,
//   including ok without data) -> helper-down panel; no probe is attempted;
// - lib/api.js settings() is a bounded (abort-signal) authenticated request
//   so a hung helper still surfaces as "unreachable" in the popup.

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

const STORED_DEFAULTS = {
  quality: "best",
  codec: "compatible",
  container: "mp4",
  fragments: 4,
  subtitles: { langs: [], auto: false, mode: "none", sidecar_format: "srt" },
  playlist: { mode: "all", range: "" },
  cookies: { browser: "none" },
  output: {
    dir: "~/Downloads/Video",
    subfolder: "none",
    template: "%(title)s [%(id)s].%(ext)s",
    restrict_filenames: false
  },
  postprocess: { embed_thumbnail: true, add_metadata: true }
};

// The helper's Settings payload (GET /api/settings): differs from the
// stored extension defaults in every merged field so the test can tell
// which side won.
const HELPER_SETTINGS = {
  port: 8756,
  concurrency: 2,
  fragments: 8,
  output: {
    dir: "/home/x/Video",
    subfolder: "channel",
    template: "%(channel)s/%(title)s.%(ext)s",
    restrict_filenames: true
  },
  quality: "720",
  codec: "best",
  container: "mkv",
  subtitles: { langs: ["en"], auto: false, mode: "sidecar", sidecar_format: "vtt" },
  playlist: { mode: "range", range: "3-10" },
  cookies: { browser: "firefox" },
  postprocess: { embed_thumbnail: false, add_metadata: false },
  token: "0123456789abcdef0123456789abcdef"
};

const PROBE = {
  title: "Test video",
  is_playlist: true,
  qualities: [
    { height: 1080, label: "1080p" },
    { height: 720, label: "720p" },
    { height: 480, label: "480p" }
  ],
  subtitles: {
    manual: [{ lang: "en", name: "English" }],
    auto: []
  }
};

const SELECT_OPTIONS = {
  quality: ["best", "2160", "1440", "1080", "720", "480", "360", "audio"],
  codec: ["compatible", "best"],
  container: ["same", "mp4", "mkv", "webm"],
  "sub-mode": ["none", "sidecar", "embed"],
  "playlist-mode": ["all", "range", "none"],
  "cookies-browser": [
    "none",
    "firefox",
    "chrome",
    "chromium",
    "edge",
    "brave",
    "opera",
    "vivaldi",
    "safari"
  ],
  "output-subfolder": ["none", "channel", "playlist"]
};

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
    removeAttribute() {},
    select() {},
    focus() {},
    querySelectorAll() {
      const out = [];
      const visit = (node) => {
        for (const child of node.children || []) {
          if (child.tagName === "INPUT" && child.type === "checkbox") {
            out.push(child);
          }
          visit(child);
        }
      };
      visit(this);
      return out;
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
      els[id] = makeElement(SELECT_OPTIONS[id] ? "select" : "div");
      if (SELECT_OPTIONS[id]) {
        els[id].options = SELECT_OPTIONS[id].map((value) => ({ value }));
      }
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

// Let every pending microtask settle: settings() -> detectVideo() ->
// tabs.query() -> probe() -> renderForm().
async function settle() {
  for (let i = 0; i < 8; i += 1) {
    await new Promise((resolve) => setImmediate(resolve));
  }
}

// Options come from the vm realm; normalize prototypes before strict compare.
function plain(value) {
  return JSON.parse(JSON.stringify(value));
}

async function runPopup(options = {}) {
  const storedDefaults =
    options.storedDefaults === undefined
      ? STORED_DEFAULTS
      : options.storedDefaults;
  const settingsResult =
    options.settingsResult === undefined
      ? { ok: true, data: HELPER_SETTINGS }
      : options.settingsResult;
  const tabUrl = options.tabUrl === undefined ? WATCH_URL : options.tabUrl;
  const document = makeDocument();
  const probeCalls = [];
  let settingsCalls = 0;
  let addJobCall = null;
  // Deliberately no health(): startup must use the authenticated settings
  // endpoint, not the unauthenticated liveness check.
  const api = {
    settings() {
      settingsCalls += 1;
      return Promise.resolve(settingsResult);
    },
    probe() {
      probeCalls.push(Array.prototype.slice.call(arguments));
      return Promise.resolve({ ok: true, data: PROBE });
    },
    oembed: () => Promise.resolve({ ok: true, data: { title: "Embed title" } }),
    addJob(url, opts) {
      addJobCall = { url, options: opts };
      return Promise.resolve({ ok: true, data: { job_id: "job-1" } });
    }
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
          callback([]);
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
            cb({
              base: "http://127.0.0.1:8756",
              token: "tok",
              defaults: storedDefaults
            });
          }
        }
      }
    },
    YtdApi: { createApi: () => api }
  };
  vm.runInNewContext(POPUP_SOURCE, sandbox, { filename: "popup.js" });
  await settle();
  if (options.submit) {
    const handlers = document.els["options-form"].listeners.submit || [];
    assert.equal(handlers.length, 1, "popup should wire one submit handler");
    handlers[0]({ preventDefault() {} });
    await settle();
  }
  return { document, probeCalls, settingsCalls, addJobCall };
}

test("popup: helper settings output.dir pre-fills output-dir and is sent with the job", async () => {
  const { document, settingsCalls, addJobCall } = await runPopup({
    submit: true
  });
  assert.equal(settingsCalls, 1, "startup should call /api/settings once");
  assert.equal(document.els["output-dir"].value, "/home/x/Video");
  assert.ok(addJobCall, "addJob should have been called");
  const options = plain(addJobCall.options);
  assert.equal(options.output.dir, "/home/x/Video");
  // The rest of the helper Settings overlay the stored extension defaults.
  assert.equal(options.output.subfolder, "channel");
  assert.equal(options.output.template, "%(channel)s/%(title)s.%(ext)s");
  assert.equal(options.output.restrict_filenames, true);
  assert.equal(options.quality, "720");
  assert.equal(options.codec, "best");
  assert.equal(options.container, "mkv");
  assert.equal(options.fragments, 8);
  assert.deepEqual(options.subtitles, {
    langs: ["en"],
    auto: false,
    mode: "sidecar",
    sidecar_format: "vtt"
  });
  assert.deepEqual(options.playlist, { mode: "range", range: "3-10" });
  assert.deepEqual(options.cookies, { browser: "firefox" });
  assert.deepEqual(options.postprocess, {
    embed_thumbnail: false,
    add_metadata: false
  });
});

test("popup: wrong-typed helper fields are ignored and missing ones keep stored defaults", async () => {
  const stored = {
    ...STORED_DEFAULTS,
    quality: "480",
    fragments: 2,
    output: {
      dir: "~/StoredOut",
      subfolder: "none",
      template: "%(title)s.%(ext)s",
      restrict_filenames: false
    },
    postprocess: { embed_thumbnail: true, add_metadata: true }
  };
  const settingsResult = {
    ok: true,
    data: {
      quality: 42,
      fragments: "8",
      subtitles: { mode: 7, langs: "en", auto: "yes" },
      cookies: { browser: null },
      output: {
        dir: 42,
        subfolder: "playlist",
        template: 9,
        restrict_filenames: "no"
      },
      postprocess: { embed_thumbnail: "yes", add_metadata: 0 },
      token: "t"
    }
  };
  const { document, addJobCall } = await runPopup({
    storedDefaults: stored,
    settingsResult,
    submit: true
  });
  assert.equal(document.els["output-dir"].value, "~/StoredOut");
  assert.ok(addJobCall, "addJob should have been called");
  const options = plain(addJobCall.options);
  assert.equal(options.output.dir, "~/StoredOut");
  // Valid fields still apply...
  assert.equal(options.output.subfolder, "playlist");
  // ...while wrong-typed/missing fields keep the stored extension defaults.
  assert.equal(options.output.template, "%(title)s.%(ext)s");
  assert.equal(options.output.restrict_filenames, false);
  assert.equal(options.quality, "480");
  assert.equal(options.fragments, 2);
  assert.equal(options.cookies.browser, "none");
  assert.equal(options.postprocess.embed_thumbnail, true);
  assert.equal(options.postprocess.add_metadata, true);
  assert.deepEqual(options.subtitles, {
    langs: [],
    auto: false,
    mode: "none",
    sidecar_format: "srt"
  });
});

test("popup: bad_token from settings shows the token-rejected panel", async () => {
  const { document, probeCalls } = await runPopup({
    settingsResult: { ok: false, code: "bad_token", message: "token rejected" }
  });
  assert.equal(document.els["token-rejected"].hidden, false);
  assert.equal(document.els["helper-down"].hidden, true);
  assert.equal(document.els["form-panel"].hidden, true);
  assert.equal(document.els["status"].textContent, "");
  assert.equal(probeCalls.length, 0, "no probe after a rejected token");
});

test("popup: unreachable settings shows the helper-down panel", async () => {
  const { document, probeCalls } = await runPopup({
    settingsResult: {
      ok: false,
      code: "unreachable",
      message: "could not reach helper"
    }
  });
  assert.equal(document.els["helper-down"].hidden, false);
  assert.equal(document.els["token-rejected"].hidden, true);
  assert.equal(document.els["form-panel"].hidden, true);
  assert.equal(probeCalls.length, 0, "no probe while the helper is down");
});

test("popup: ok settings without data falls back to the helper-down panel", async () => {
  const { document, probeCalls } = await runPopup({
    settingsResult: { ok: true, data: null }
  });
  assert.equal(document.els["helper-down"].hidden, false);
  assert.equal(document.els["form-panel"].hidden, true);
  assert.equal(probeCalls.length, 0);
});

test("api: settings() sends the token and a request timeout signal", async () => {
  const originalFetch = global.fetch;
  const calls = [];
  global.fetch = async (url, init) => {
    calls.push({ url, init });
    return {
      ok: true,
      text: async () => JSON.stringify({ output: { dir: "/home/x/Video" } })
    };
  };
  try {
    const api = YtdApi.createApi("http://127.0.0.1:8756", "tok");
    const result = await api.settings();
    assert.equal(result.ok, true);
    assert.equal(result.data.output.dir, "/home/x/Video");
    assert.equal(calls.length, 1);
    assert.equal(calls[0].url, "http://127.0.0.1:8756/api/settings");
    assert.equal(calls[0].init.headers["X-YTD-Token"], "tok");
    assert.ok(calls[0].init.signal, "timeoutMs should set an abort signal");
  } finally {
    global.fetch = originalFetch;
  }
});
