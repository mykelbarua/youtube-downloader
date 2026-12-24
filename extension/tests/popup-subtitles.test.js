"use strict";

// Drives extension/popup.js in a vm with a minimal DOM/chrome stub so the
// real collectOptions() (reached through the options-form submit handler) is
// exercised. Pins the subtitle-mode coercion that matches helper/web/app.js:
// no checked languages + auto off => mode "none"; otherwise the select wins.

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

const WATCH_URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ";

const STORED_DEFAULTS = {
  quality: "best",
  codec: "compatible",
  container: "mp4",
  subtitles: { langs: [], auto: false, mode: "sidecar", sidecar_format: "srt" },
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
  subtitles: {
    manual: [{ lang: "en", name: "English" }],
    auto: [{ lang: "en", name: "English (auto)" }]
  }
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

// Options come from the vm realm; normalize prototypes before strict compare.
function plain(value) {
  return JSON.parse(JSON.stringify(value));
}

async function collectFromPopup({ defaults, probe, setForm }) {
  const document = makeDocument();
  let captured = null;
  const api = {
    settings: () => Promise.resolve({ ok: true, data: defaults || {} }),
    probe: () => Promise.resolve({ ok: true, data: probe }),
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
  if (setForm) {
    setForm(document.els);
  }
  const handlers = document.els["options-form"].listeners.submit || [];
  assert.equal(handlers.length, 1, "popup should wire one submit handler");
  handlers[0]({ preventDefault() {} });
  await flush();
  assert.ok(captured, "addJob should have been called");
  return captured.options;
}

test("popup: no subtitle langs and auto off coerces stored mode to none", async () => {
  const options = await collectFromPopup({
    defaults: STORED_DEFAULTS,
    probe: PROBE
  });
  assert.deepEqual(plain(options.subtitles), {
    langs: [],
    auto: false,
    mode: "none",
    sidecar_format: "srt"
  });
  assert.equal(options.output.dir, "~/Downloads/Video");
  assert.equal(options.quality, "best");
});

test("popup: auto on with no langs keeps the selected mode", async () => {
  const options = await collectFromPopup({
    defaults: STORED_DEFAULTS,
    probe: PROBE,
    setForm: (els) => {
      els["sub-auto"].checked = true;
    }
  });
  assert.deepEqual(plain(options.subtitles), {
    langs: [],
    auto: true,
    mode: "sidecar",
    sidecar_format: "srt"
  });
});

test("popup: a checked manual language keeps the selected mode", async () => {
  const defaults = {
    ...STORED_DEFAULTS,
    subtitles: { ...STORED_DEFAULTS.subtitles, langs: ["en"], mode: "embed" }
  };
  const options = await collectFromPopup({ defaults, probe: PROBE });
  assert.deepEqual(plain(options.subtitles), {
    langs: ["en"],
    auto: false,
    mode: "embed",
    sidecar_format: "srt"
  });
});

test("popup: a checked auto-generated language keeps the selected mode", async () => {
  const defaults = {
    ...STORED_DEFAULTS,
    subtitles: { ...STORED_DEFAULTS.subtitles, langs: ["en"], mode: "sidecar" }
  };
  const probe = {
    ...PROBE,
    subtitles: {
      manual: [],
      auto: [{ lang: "en", name: "English (auto)" }]
    }
  };
  const options = await collectFromPopup({ defaults, probe });
  assert.deepEqual(plain(options.subtitles), {
    langs: ["en"],
    auto: false,
    mode: "sidecar",
    sidecar_format: "srt"
  });
});
