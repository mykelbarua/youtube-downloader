"use strict";

// Options page controller for the YTD extension. Relies on globals loaded
// earlier via script tags in options.html: YTUrls (lib/yt-urls.js) and
// YtdApi (lib/api.js).

(function () {
  "use strict";

  var DEFAULT_BASE = "http://127.0.0.1:8756";
  var BASE_ERROR = "must be http://127.0.0.1 or http://localhost";

  // Mirrors helper/ytd_helper/config.py DEFAULTS and popup.js's
  // DEFAULT_OPTIONS so a saved `defaults` object always has the shape the
  // popup merges over. Fields this page does not edit (playlist, cookies,
  // subtitle langs/sidecar_format, output template/restrict_filenames) are
  // preserved from whatever was already stored.
  var DEFAULT_OPTIONS = {
    quality: "best",
    codec: "compatible",
    container: "mp4",
    fragments: 4,
    subtitles: {
      langs: [],
      auto: false,
      mode: "none",
      sidecar_format: "srt"
    },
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

  var state = {
    defaults: DEFAULT_OPTIONS
  };

  function $(id) {
    return document.getElementById(id);
  }

  function normalizeBase(value) {
    var text = typeof value === "string" ? value.trim() : "";
    return text.replace(/\/+$/, "");
  }

  function mergeSection(target, source) {
    if (!source || typeof source !== "object" || Array.isArray(source)) {
      return target;
    }
    Object.keys(source).forEach(function (key) {
      if (source[key] !== undefined) {
        target[key] = source[key];
      }
    });
    return target;
  }

  function sectionWithDefaults(source, fallback) {
    return mergeSection(mergeSection({}, fallback), source);
  }

  function normalizeDefaults(stored) {
    var source = stored && typeof stored === "object" ? stored : {};
    var merged = {
      quality:
        typeof source.quality === "string"
          ? source.quality
          : DEFAULT_OPTIONS.quality,
      codec:
        typeof source.codec === "string" ? source.codec : DEFAULT_OPTIONS.codec,
      container:
        typeof source.container === "string"
          ? source.container
          : DEFAULT_OPTIONS.container,
      fragments:
        typeof source.fragments === "number" &&
        Number.isInteger(source.fragments) &&
        source.fragments >= 1 &&
        source.fragments <= 16
          ? source.fragments
          : DEFAULT_OPTIONS.fragments,
      subtitles: sectionWithDefaults(source.subtitles, DEFAULT_OPTIONS.subtitles),
      playlist: sectionWithDefaults(source.playlist, DEFAULT_OPTIONS.playlist),
      cookies: sectionWithDefaults(source.cookies, DEFAULT_OPTIONS.cookies),
      output: sectionWithDefaults(source.output, DEFAULT_OPTIONS.output),
      postprocess: sectionWithDefaults(
        source.postprocess,
        DEFAULT_OPTIONS.postprocess
      )
    };
    merged.subtitles.langs = Array.isArray(merged.subtitles.langs)
      ? merged.subtitles.langs.slice()
      : [];
    return merged;
  }

  function setSelectValue(select, value, fallback) {
    var text = typeof value === "string" ? value : "";
    var found = false;
    for (var i = 0; i < select.options.length; i += 1) {
      if (select.options[i].value === text) {
        found = true;
        break;
      }
    }
    select.value = found ? text : fallback;
  }

  // -- defaults form -------------------------------------------------------

  function populateDefaults(defaults) {
    setSelectValue($("quality"), defaults.quality, "best");
    setSelectValue($("codec"), defaults.codec, "compatible");
    setSelectValue($("container"), defaults.container, "mp4");
    setSelectValue($("fragments"), String(defaults.fragments), "4");
    setSelectValue($("sub-mode"), defaults.subtitles.mode, "none");
    $("sub-auto").checked = !!defaults.subtitles.auto;
    $("output-dir").value =
      typeof defaults.output.dir === "string" ? defaults.output.dir : "";
    setSelectValue($("output-subfolder"), defaults.output.subfolder, "none");
    $("embed-thumbnail").checked = !!defaults.postprocess.embed_thumbnail;
    $("add-metadata").checked = !!defaults.postprocess.add_metadata;
  }

  function collectDefaults() {
    var defaults = normalizeDefaults(state.defaults);
    defaults.quality = $("quality").value;
    defaults.codec = $("codec").value;
    defaults.container = $("container").value;
    var fragments = Number.parseInt($("fragments").value, 10);
    defaults.fragments =
      Number.isInteger(fragments) && fragments >= 1 && fragments <= 16
        ? fragments
        : DEFAULT_OPTIONS.fragments;
    defaults.subtitles.mode = $("sub-mode").value;
    defaults.subtitles.auto = $("sub-auto").checked;
    defaults.output.dir = $("output-dir").value;
    defaults.output.subfolder = $("output-subfolder").value;
    defaults.postprocess.embed_thumbnail = $("embed-thumbnail").checked;
    defaults.postprocess.add_metadata = $("add-metadata").checked;
    return defaults;
  }

  // -- helper URL validation -----------------------------------------------

  function showBaseError() {
    var error = $("base-error");
    error.textContent = BASE_ERROR;
    error.hidden = false;
    $("base").setAttribute("aria-invalid", "true");
  }

  function hideBaseError() {
    $("base-error").hidden = true;
    $("base").removeAttribute("aria-invalid");
  }

  // Returns the normalized base when valid, null after showing the inline
  // error. Used before saving and before testing the connection so an invalid
  // base is never stored or fetched.
  function validateBase() {
    var base = normalizeBase($("base").value);
    $("base").value = base;
    if (!YTUrls.isHelperUrl(base)) {
      showBaseError();
      return null;
    }
    hideBaseError();
    return base;
  }

  function updateTokenHint() {
    $("token-hint").hidden = $("token").value.trim() !== "";
  }

  function onToggleToken() {
    var input = $("token");
    var button = $("toggle-token");
    var show = input.type === "password";
    input.type = show ? "text" : "password";
    button.textContent = show ? "Hide" : "Show";
    button.setAttribute("aria-pressed", show ? "true" : "false");
    button.setAttribute("aria-label", show ? "Hide token" : "Show token");
  }

  // -- connection test -----------------------------------------------------

  function setConnectionStatus(text, stateName) {
    var node = $("connection-status");
    node.textContent = text || "";
    node.hidden = !text;
    if (stateName) {
      node.setAttribute("data-state", stateName);
    } else {
      node.removeAttribute("data-state");
    }
  }

  function reportConnectionFailure(result) {
    if (result.code === "bad_token") {
      setConnectionStatus(
        "Token rejected (401) — copy the token from the web UI → Settings tab",
        "error"
      );
      return;
    }
    if (result.code === "unreachable") {
      setConnectionStatus("Helper not running — start ytd-helper first", "error");
      return;
    }
    setConnectionStatus(
      "Connection failed — " + (result.message || result.code || "unknown error"),
      "error"
    );
  }

  function onTestConnection() {
    var base = validateBase();
    if (!base) {
      setConnectionStatus("", "");
      return;
    }
    var token = $("token").value.trim();
    var api = YtdApi.createApi(base, token);
    var button = $("test-connection");
    button.disabled = true;
    setConnectionStatus("Testing connection…", "");
    api
      .settings()
      .then(function (result) {
        if (!result.ok) {
          reportConnectionFailure(result);
          return null;
        }
        // The authenticated settings call proves the token; the
        // unauthenticated health call supplies the version for the status.
        return api.health().then(function (health) {
          var version =
            health &&
            health.ok &&
            health.data &&
            typeof health.data.version === "string" &&
            health.data.version
              ? health.data.version
              : "unknown";
          setConnectionStatus("Connected — helper v" + version, "ok");
        });
      })
      .then(
        function () {
          button.disabled = false;
        },
        function () {
          button.disabled = false;
          setConnectionStatus("Connection failed — unexpected error", "error");
        }
      );
  }

  // -- storage -------------------------------------------------------------

  function setSaveStatus(text, stateName) {
    var node = $("save-status");
    node.textContent = text || "";
    node.hidden = !text;
    if (stateName) {
      node.setAttribute("data-state", stateName);
    } else {
      node.removeAttribute("data-state");
    }
  }

  function loadSettings() {
    chrome.storage.local.get(
      { base: DEFAULT_BASE, token: "", defaults: null },
      function (stored) {
        void chrome.runtime.lastError;
        var storedBase =
          stored && typeof stored.base === "string" && stored.base.trim()
            ? stored.base
            : DEFAULT_BASE;
        state.defaults = normalizeDefaults(stored && stored.defaults);
        $("base").value = storedBase;
        $("token").value =
          stored && typeof stored.token === "string" ? stored.token : "";
        populateDefaults(state.defaults);
        updateTokenHint();
        if (!YTUrls.isHelperUrl(normalizeBase(storedBase))) {
          showBaseError();
        }
      }
    );
  }

  function onSave(event) {
    if (event && typeof event.preventDefault === "function") {
      event.preventDefault();
    }
    var base = validateBase();
    if (!base) {
      setSaveStatus("Not saved — fix the helper URL above.", "error");
      $("base").focus();
      return;
    }
    var token = $("token").value.trim();
    var defaults = collectDefaults();
    chrome.storage.local.set(
      { base: base, token: token, defaults: defaults },
      function () {
        var err = chrome.runtime.lastError;
        if (err) {
          setSaveStatus(
            "Could not save — " + (err.message || "storage error"),
            "error"
          );
          return;
        }
        state.defaults = defaults;
        $("token").value = token;
        updateTokenHint();
        setSaveStatus("Saved.", "ok");
      }
    );
  }

  function maybeShowHelperDownBanner() {
    if (window.location.search.indexOf("error=helper-down") !== -1) {
      $("helper-down-banner").hidden = false;
    }
  }

  function bindEvents() {
    $("settings-form").addEventListener("submit", onSave);
    $("test-connection").addEventListener("click", onTestConnection);
    $("toggle-token").addEventListener("click", onToggleToken);
    $("token").addEventListener("input", updateTokenHint);
    $("base").addEventListener("blur", validateBase);
    $("base").addEventListener("input", function () {
      if (YTUrls.isHelperUrl(normalizeBase($("base").value))) {
        hideBaseError();
      }
    });
    $("settings-form").addEventListener("input", function () {
      setSaveStatus("", "");
    });
  }

  function init() {
    maybeShowHelperDownBanner();
    bindEvents();
    loadSettings();
  }

  init();
})();
