"use strict";

// Parallel-fragment plumbing on the extension side:
// - popup.js: DEFAULT_OPTIONS/mergeDefaults carry fragments (default 4,
//   invalid stored values fall back to 4) and collectOptions() sends it
//   with every job.
// - options.js: the defaults page pre-selects fragments from storage,
//   persists the chosen 1/2/4/8/16 value, and falls back to 4 when the
//   stored value is missing or out of range.

const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const YTUrls = require("../lib/yt-urls.js");
const YtdCmd = require("../lib/cmd.js");

const POPUP_SOURCE = fs.readFileSync(
  path.join(__dirname, "..", "popup.js"),
  "utf8"
);
const OPTIONS_SOURCE = fs.readFileSync(
  path.join(__dirname, "..", "options.js"),
  "utf8"
);
const OPTIONS_HTML = fs.readFileSync(
  path.join(__dirname, "..", "options.html"),
  "utf8"
);

const WATCH_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";

const STORED_DEFAULTS = {
  quality: "best",
  codec: "compatible",
  container: "mp4",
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

const PROBE = {
  title: "Test video",
  is_playlist: false,
  qualities: [{ height: 1080, label: "1080p" }],
  subtitles: { manual: [], auto: [] }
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
  const subMode = makeElement("select");
  subMode.options = ["none", "sidecar", "embed"].map((value) => ({ value }));
  els["sub-mode"] = subMode;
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

async function collectFromPopup(defaults) {
  const document = makeDocument();
  let captured = null;
  const api = {
    settings: () => Promise.resolve({ ok: true, data: defaults || {} }),
    probe: () => Promise.resolve({ ok: true, data: PROBE }),
    addJob: (url, options) => {
      captured = { url, options };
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
        sendMessage() {}
      },
      tabs: {
        query(_query, cb) {
          cb([{ id: 1, url: WATCH_URL }]);
        },
        create() {}
      },
      storage: {
        local: {
          get(_defaults, cb) {
            cb({ base: "http://127.0.0.1:8756", token: "tok", defaults });
          }
        }
      }
    },
    YtdApi: { createApi: () => api }
  };
  vm.runInNewContext(POPUP_SOURCE, sandbox, { filename: "popup.js" });
  await flush();
  const handlers = document.els["options-form"].listeners.submit || [];
  assert.equal(handlers.length, 1, "popup should wire one submit handler");
  handlers[0]({ preventDefault() {} });
  await flush();
  assert.ok(captured, "addJob should have been called");
  return captured.options;
}

// -- popup.js ---------------------------------------------------------------

test("popup: stored fragments 8 is sent with the job", async () => {
  const options = await collectFromPopup({
    ...STORED_DEFAULTS,
    fragments: 8
  });
  assert.equal(options.fragments, 8);
});

test("popup: stored fragments 1 is sent with the job", async () => {
  const options = await collectFromPopup({
    ...STORED_DEFAULTS,
    fragments: 1
  });
  assert.equal(options.fragments, 1);
});

test("popup: missing fragments falls back to 4", async () => {
  const options = await collectFromPopup(STORED_DEFAULTS);
  assert.equal(options.fragments, 4);
  const fresh = await collectFromPopup(null);
  assert.equal(fresh.fragments, 4);
});

test("popup: invalid stored fragments fall back to 4", async () => {
  for (const bad of [0, 17, -1, "8", null, true]) {
    const options = await collectFromPopup({
      ...STORED_DEFAULTS,
      fragments: bad
    });
    assert.equal(options.fragments, 4, `fragments=${JSON.stringify(bad)}`);
  }
});

// -- options.js + options.html ---------------------------------------------

function makeSelect(values) {
  const el = makeElement("select");
  el.options = values.map((value) => ({ value }));
  return el;
}

function saveOptionsPage({ defaults, formValues }) {
  const selects = {
    quality: ["best", "2160", "1440", "1080", "720", "480", "360", "audio"],
    codec: ["compatible", "best"],
    container: ["mp4", "mkv", "webm", "same"],
    "sub-mode": ["none", "sidecar", "embed"],
    "output-subfolder": ["none", "channel", "playlist"],
    fragments: ["1", "2", "4", "8", "16"]
  };
  const els = {};
  Object.keys(selects).forEach((id) => {
    els[id] = makeSelect(selects[id]);
  });
  function get(id) {
    if (!els[id]) {
      els[id] = makeElement("div");
    }
    return els[id];
  }
  const document = {
    els,
    getElementById: get,
    createElement: makeElement,
    createTextNode: (text) => ({ tagName: "#TEXT", textContent: text }),
    body: { appendChild() {}, removeChild() {} }
  };
  let saved = null;
  const chrome = {
    runtime: { lastError: null, getURL: (p) => p, openOptionsPage() {} },
    storage: {
      local: {
        get(_defaults, cb) {
          cb({ base: "http://127.0.0.1:8756", token: "tok", defaults });
        },
        set(obj, cb) {
          saved = obj;
          if (cb) {
            cb();
          }
        }
      }
    }
  };
  const sandbox = {
    document,
    window: { location: { search: "" } },
    navigator: {},
    console,
    chrome,
    YTUrls,
    YtdApi: { createApi() {} }
  };
  vm.runInNewContext(OPTIONS_SOURCE, sandbox, { filename: "options.js" });
  const handlers = els["settings-form"].listeners.submit || [];
  assert.equal(handlers.length, 1, "options page should wire one submit handler");
  if (formValues) {
    Object.keys(formValues).forEach((id) => {
      els[id].value = formValues[id];
    });
  }
  handlers[0]({ preventDefault() {} });
  assert.ok(saved, "options page should save");
  return { saved, els };
}

test("options page: stored fragments 8 is pre-selected and saved", () => {
  const { saved, els } = saveOptionsPage({
    defaults: { ...STORED_DEFAULTS, fragments: 8 }
  });
  assert.equal(els["fragments"].value, "8");
  assert.equal(saved.defaults.fragments, 8);
});

test("options page: missing or out-of-range stored fragments saves 4", () => {
  for (const stored of [undefined, 0, 17, "8", null]) {
    const defaults = { ...STORED_DEFAULTS };
    if (stored !== undefined) {
      defaults.fragments = stored;
    }
    const { saved, els } = saveOptionsPage({ defaults });
    assert.equal(els["fragments"].value, "4", `stored=${String(stored)}`);
    assert.equal(saved.defaults.fragments, 4, `stored=${String(stored)}`);
  }
});

test("options page: choosing fragments 1 or 16 saves the integer", () => {
  const serial = saveOptionsPage({
    defaults: { ...STORED_DEFAULTS, fragments: 4 },
    formValues: { fragments: "1" }
  });
  assert.equal(serial.saved.defaults.fragments, 1);
  const max = saveOptionsPage({
    defaults: { ...STORED_DEFAULTS, fragments: 4 },
    formValues: { fragments: "16" }
  });
  assert.equal(max.saved.defaults.fragments, 16);
});

test("options page HTML offers the 1/2/4/8/16 fragments select", () => {
  assert.ok(OPTIONS_HTML.includes('<select id="fragments">'), "missing select");
  assert.ok(OPTIONS_HTML.includes("Parallel fragments"), "missing label");
  for (const value of ["1", "2", "4", "8", "16"]) {
    assert.ok(
      OPTIONS_HTML.includes(`<option value="${value}">`),
      `missing fragments option ${value}`
    );
  }
});
