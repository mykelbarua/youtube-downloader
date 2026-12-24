"use strict";

// Popup controller for the YTD extension. Relies on globals loaded earlier
// via script tags in popup.html: YTUrls (lib/yt-urls.js), YtdApi
// (lib/api.js), YtdCmd (lib/cmd.js).

(function () {
  "use strict";

  var DEFAULT_BASE = "http://127.0.0.1:8756";

  // Heights the daemon's validate_options() accepts (plus "best"/"audio").
  // Keep the popup's quality choices inside this enum — same ladder as
  // helper/web/app.js — so probing never offers a height the helper
  // rejects with HTTP 400 (real probes include 240p/144p).
  var QUALITY_LADDER = ["2160", "1440", "1080", "720", "480", "360"];

  // Mirrors helper/ytd_helper/config.py DEFAULTS (minus port/concurrency/
  // token) and the option-model schema. `defaults` saved by the options page
  // is merged over this so a partial save still yields valid job options;
  // when the helper is reachable its Settings (GET /api/settings) are then
  // overlaid so the web UI Settings win (see mergeHelperSettings).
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

  // A parallel-fragments value: integer 1..16 (1 disables parallelism).
  function isFragments(value) {
    return typeof value === "number" &&
      Number.isInteger(value) &&
      value >= 1 &&
      value <= 16;
  }

  // Parallel fragments (yt-dlp -N): integer 1..16, default 4; 1 disables
  // parallelism. Anything invalid in storage falls back to 4.
  function validFragments(value) {
    return isFragments(value) ? value : DEFAULT_OPTIONS.fragments;
  }

  var PANEL_IDS = [
    "helper-down",
    "token-rejected",
    "embeds-panel",
    "probe-error",
    "form-panel",
    "success-panel"
  ];

  var state = {
    base: DEFAULT_BASE,
    token: "",
    defaults: null,
    api: null,
    tab: null,
    url: "",
    videoId: "",
    probe: null,
    embeds: [],
    oembedTitles: {},
    lastProbeUrl: "",
    lastProbeSource: "watch"
  };

  function $(id) {
    return document.getElementById(id);
  }

  function normalizeBase(value) {
    var text = typeof value === "string" ? value.trim() : "";
    return (text || DEFAULT_BASE).replace(/\/+$/, "");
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

  function mergeDefaults(stored) {
    var merged = {
      quality: DEFAULT_OPTIONS.quality,
      codec: DEFAULT_OPTIONS.codec,
      container: DEFAULT_OPTIONS.container,
      fragments: DEFAULT_OPTIONS.fragments,
      subtitles: mergeSection({}, DEFAULT_OPTIONS.subtitles),
      playlist: mergeSection({}, DEFAULT_OPTIONS.playlist),
      cookies: mergeSection({}, DEFAULT_OPTIONS.cookies),
      output: mergeSection({}, DEFAULT_OPTIONS.output),
      postprocess: mergeSection({}, DEFAULT_OPTIONS.postprocess)
    };
    if (stored && typeof stored === "object") {
      if (typeof stored.quality === "string") {
        merged.quality = stored.quality;
      }
      if (typeof stored.codec === "string") {
        merged.codec = stored.codec;
      }
      if (typeof stored.container === "string") {
        merged.container = stored.container;
      }
      if (stored.fragments !== undefined) {
        merged.fragments = validFragments(stored.fragments);
      }
      mergeSection(merged.subtitles, stored.subtitles);
      mergeSection(merged.playlist, stored.playlist);
      mergeSection(merged.cookies, stored.cookies);
      mergeSection(merged.output, stored.output);
      mergeSection(merged.postprocess, stored.postprocess);
    }
    merged.subtitles.langs = Array.isArray(merged.subtitles.langs)
      ? merged.subtitles.langs.slice()
      : [];
    return merged;
  }

  // -- helper settings sync ------------------------------------------------

  function isSettingsText(value) {
    return typeof value === "string" && value.trim() !== "";
  }

  function isSettingsString(value) {
    return typeof value === "string";
  }

  function isSettingsBool(value) {
    return typeof value === "boolean";
  }

  function isSettingsLangs(value) {
    return Array.isArray(value) && value.every(function (lang) {
      return typeof lang === "string";
    });
  }

  // Overlay only the keys whose source value passes its type check; missing
  // or wrong-typed fields leave the target's existing value untouched.
  function overlaySettings(target, source, checks) {
    if (!source || typeof source !== "object" || Array.isArray(source)) {
      return target;
    }
    Object.keys(checks).forEach(function (key) {
      if (
        Object.prototype.hasOwnProperty.call(source, key) &&
        checks[key](source[key])
      ) {
        target[key] = source[key];
      }
    });
    return target;
  }

  // Merge the helper's Settings (GET /api/settings) over the extension's
  // stored defaults. The web UI Settings are the source of truth when the
  // helper is reachable: a Download directory, quality or cookie browser
  // changed there must apply to popup started downloads too. Only valid
  // typed fields are overlaid; anything missing or malformed keeps the
  // stored/default value. Returns a fresh object (no aliasing).
  function mergeHelperSettings(defaults, cfg) {
    var merged = mergeDefaults(defaults);
    if (!cfg || typeof cfg !== "object" || Array.isArray(cfg)) {
      return merged;
    }
    overlaySettings(merged, cfg, {
      quality: isSettingsText,
      codec: isSettingsText,
      container: isSettingsText,
      fragments: isFragments
    });
    overlaySettings(merged.subtitles, cfg.subtitles, {
      langs: isSettingsLangs,
      auto: isSettingsBool,
      mode: isSettingsText,
      sidecar_format: isSettingsText
    });
    overlaySettings(merged.playlist, cfg.playlist, {
      mode: isSettingsText,
      range: isSettingsString
    });
    overlaySettings(merged.cookies, cfg.cookies, {
      browser: isSettingsText
    });
    overlaySettings(merged.output, cfg.output, {
      dir: isSettingsText,
      subfolder: isSettingsText,
      template: isSettingsString,
      restrict_filenames: isSettingsBool
    });
    overlaySettings(merged.postprocess, cfg.postprocess, {
      embed_thumbnail: isSettingsBool,
      add_metadata: isSettingsBool
    });
    merged.subtitles.langs = merged.subtitles.langs.slice();
    return merged;
  }

  // -- panels and status ---------------------------------------------------

  function setStatus(text) {
    var node = $("status");
    node.textContent = text || "";
    node.hidden = !text;
  }

  function showPanel(id) {
    PANEL_IDS.forEach(function (panelId) {
      $(panelId).hidden = panelId !== id;
    });
  }

  function showFormError(message) {
    var box = $("form-error");
    box.textContent = "";
    if (!message) {
      box.hidden = true;
      return;
    }
    var messages = String(message)
      .split(/;\s+/)
      .filter(function (part) {
        return part.length > 0;
      });
    if (messages.length === 0) {
      messages = [String(message)];
    }
    var list = document.createElement("ul");
    messages.forEach(function (text) {
      var item = document.createElement("li");
      item.textContent = text;
      list.appendChild(item);
    });
    box.appendChild(list);
    box.hidden = false;
  }

  // -- clipboard -----------------------------------------------------------

  function legacyCopy(text) {
    var area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    var copied = false;
    try {
      copied = document.execCommand("copy");
    } catch (err) {
      copied = false;
    }
    document.body.removeChild(area);
    return copied;
  }

  function copyText(text) {
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      return navigator.clipboard.writeText(text).then(
        function () {
          return true;
        },
        function () {
          return legacyCopy(text);
        }
      );
    }
    return Promise.resolve(legacyCopy(text));
  }

  // -- chrome helpers ------------------------------------------------------

  function ensureActiveTab(callback) {
    if (state.tab) {
      callback(state.tab);
      return;
    }
    chrome.tabs.query({ active: true, currentWindow: true }, function (tabs) {
      void chrome.runtime.lastError;
      state.tab = tabs && tabs.length > 0 ? tabs[0] : null;
      callback(state.tab);
    });
  }

  function openOptions() {
    try {
      var result = chrome.runtime.openOptionsPage();
      if (result && typeof result.catch === "function") {
        result.catch(function () {});
      }
    } catch (err) {
      chrome.tabs.create({ url: chrome.runtime.getURL("options.html") });
    }
  }

  function openQueue() {
    chrome.tabs.create({ url: state.base + "/#queue" });
  }

  // -- helper-down panel ---------------------------------------------------

  function copyCommandUrl() {
    var tabUrl =
      state.tab && typeof state.tab.url === "string" ? state.tab.url : "";
    var videoId = tabUrl ? YTUrls.toVideoId(tabUrl) : null;
    if (videoId) {
      return YTUrls.canonicalWatchUrl(videoId);
    }
    if (state.videoId) {
      return YTUrls.canonicalWatchUrl(state.videoId);
    }
    return "";
  }

  function showHelperDown() {
    setStatus("");
    showPanel("helper-down");
    $("copy-command").disabled = true;
    $("copy-unavailable").hidden = true;
    $("copy-command-text").hidden = true;
    $("copy-command-text").textContent = "";
    $("copy-feedback").hidden = true;
    $("copy-feedback").textContent = "";
    ensureActiveTab(function () {
      var available = copyCommandUrl() !== "";
      $("copy-command").disabled = !available;
      $("copy-unavailable").hidden = available;
    });
  }

  function onCopyCommand() {
    var url = copyCommandUrl();
    if (!url) {
      return;
    }
    var command = YtdCmd.buildYtdlpCommand(
      url,
      state.defaults || mergeDefaults(null)
    );
    var preview = $("copy-command-text");
    preview.textContent = command;
    preview.hidden = false;
    copyText(command).then(function (copied) {
      var feedback = $("copy-feedback");
      feedback.textContent = copied
        ? "Command copied to clipboard — paste it in a terminal."
        : "Could not copy automatically — select the command above and copy it.";
      feedback.hidden = false;
    });
  }

  function showTokenRejected() {
    setStatus("");
    showPanel("token-rejected");
  }

  // -- startup check and detection -----------------------------------------

  // GET /api/settings proves the helper is reachable and the token valid in
  // one authenticated call, and yields the Settings the web UI edits, so the
  // popup's defaults follow them (mergeHelperSettings). A rejected token or
  // an unreachable helper shows the same panels as before.
  function checkHealth() {
    setStatus("Checking helper…");
    state.api.settings().then(function (result) {
      if (result.ok && result.data) {
        state.defaults = mergeHelperSettings(state.defaults, result.data);
        setStatus("");
        detectVideo();
        return;
      }
      if (result.code === "bad_token") {
        showTokenRejected();
        return;
      }
      showHelperDown();
    });
  }

  function detectVideo() {
    setStatus("Looking for a YouTube video…");
    ensureActiveTab(function (tab) {
      var tabUrl = tab && typeof tab.url === "string" ? tab.url : "";
      if (tabUrl && YTUrls.isWatchUrl(tabUrl)) {
        probeUrl(tabUrl, "watch");
        return;
      }
      loadEmbeds(tab);
    });
  }

  function loadEmbeds(tab) {
    if (!tab || typeof tab.id !== "number") {
      state.embeds = [];
      renderEmbeds();
      return;
    }
    setStatus("Looking for embedded videos…");
    chrome.runtime.sendMessage(
      { type: "ytd-get-embeds", tabId: tab.id },
      function (response) {
        void chrome.runtime.lastError;
        var embeds = Array.isArray(response) ? response : [];
        state.embeds = embeds.filter(function (item) {
          return item && typeof item.id === "string" && item.id.length > 0;
        });
        renderEmbeds();
      }
    );
  }

  function loadEmbedTitle(id, callback) {
    if (Object.prototype.hasOwnProperty.call(state.oembedTitles, id)) {
      callback(state.oembedTitles[id]);
      return;
    }
    state.api.oembed(YTUrls.canonicalWatchUrl(id)).then(function (result) {
      var title =
        result.ok &&
        result.data &&
        typeof result.data.title === "string" &&
        result.data.title
          ? result.data.title
          : id;
      state.oembedTitles[id] = title;
      callback(title);
    });
  }

  function renderEmbeds() {
    setStatus("");
    showPanel("embeds-panel");
    var list = $("embeds-list");
    list.textContent = "";
    $("embeds-empty").hidden = state.embeds.length > 0;
    state.embeds.forEach(function (embed) {
      var item = document.createElement("li");
      var button = document.createElement("button");
      button.type = "button";
      button.className = "embed-button";
      button.textContent = embed.id;
      button.addEventListener("click", function () {
        probeUrl(YTUrls.canonicalWatchUrl(embed.id), "embed");
      });
      item.appendChild(button);
      list.appendChild(item);
      loadEmbedTitle(embed.id, function (title) {
        button.textContent = title;
      });
    });
  }

  // -- probe ---------------------------------------------------------------

  function probeCookiesBrowser() {
    var defaults = state.defaults || {};
    var cookies = defaults.cookies || {};
    var browser = typeof cookies.browser === "string" ? cookies.browser : "";
    return browser === "none" ? "" : browser;
  }

  function probeUrl(url, source) {
    state.lastProbeUrl = url;
    state.lastProbeSource = source || "watch";
    showPanel("");
    setStatus("Probing " + url + "…");
    state.api.probe(url, probeCookiesBrowser()).then(function (result) {
      if (!result.ok) {
        handleProbeFailure(result);
        return;
      }
      setStatus("");
      state.url = url;
      var id = YTUrls.toVideoId(url);
      if (id) {
        state.videoId = id;
      }
      renderForm(url, result.data || {});
    });
  }

  function handleProbeFailure(result) {
    setStatus("");
    if (result.code === "bad_token") {
      showTokenRejected();
      return;
    }
    if (result.code === "unreachable") {
      showHelperDown();
      return;
    }
    $("probe-error-text").textContent = result.message || "Probing failed.";
    $("back-to-embeds").hidden = state.embeds.length === 0;
    showPanel("probe-error");
  }

  function onRetryProbe() {
    if (state.lastProbeUrl) {
      probeUrl(state.lastProbeUrl, state.lastProbeSource);
    }
  }

  function onBackToEmbeds() {
    if (state.embeds.length > 0) {
      renderEmbeds();
    } else {
      showPanel("embeds-panel");
    }
  }

  // -- options form --------------------------------------------------------

  function addOption(select, value, label) {
    var option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    select.appendChild(option);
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

  function populateQuality(qualities, selected) {
    var select = $("quality");
    select.textContent = "";
    var seen = {};
    var heights = [];
    (Array.isArray(qualities) ? qualities : []).forEach(function (item) {
      if (!item || item.height === undefined || item.height === null) {
        return;
      }
      var value = String(item.height);
      if (QUALITY_LADDER.indexOf(value) === -1 || seen[value]) {
        return;
      }
      seen[value] = true;
      heights.push({ value: value, label: item.label || value + "p" });
    });
    var selectedText = typeof selected === "string" ? selected : "";
    if (
      /^\d+$/.test(selectedText) &&
      QUALITY_LADDER.indexOf(selectedText) !== -1 &&
      !seen[selectedText]
    ) {
      heights.push({ value: selectedText, label: selectedText + "p" });
    }
    heights.sort(function (a, b) {
      return Number(b.value) - Number(a.value);
    });
    addOption(select, "best", "Best");
    heights.forEach(function (height) {
      addOption(select, height.value, height.label);
    });
    addOption(select, "audio", "Audio only");
    setSelectValue(select, selected, "best");
  }

  function populateLangGroup(containerId, items, selected) {
    var container = $(containerId);
    container.textContent = "";
    var list = Array.isArray(items) ? items : [];
    if (list.length === 0) {
      var none = document.createElement("span");
      none.className = "hint";
      none.textContent = "None available";
      container.appendChild(none);
      return;
    }
    list.forEach(function (item) {
      if (!item || !item.lang) {
        return;
      }
      var label = document.createElement("label");
      label.className = "check";
      var input = document.createElement("input");
      input.type = "checkbox";
      input.value = item.lang;
      input.checked = selected.indexOf(item.lang) !== -1;
      label.appendChild(input);
      label.appendChild(document.createTextNode(item.name || item.lang));
      container.appendChild(label);
    });
  }

  function formatDuration(seconds) {
    if (typeof seconds !== "number" || !isFinite(seconds) || seconds < 0) {
      return "";
    }
    var total = Math.round(seconds);
    var hours = Math.floor(total / 3600);
    var minutes = Math.floor((total % 3600) / 60);
    var secs = total % 60;
    var two = function (value) {
      return value < 10 ? "0" + value : String(value);
    };
    if (hours > 0) {
      return hours + ":" + two(minutes) + ":" + two(secs);
    }
    return minutes + ":" + two(secs);
  }

  function populateVideoMeta(url, fields) {
    $("video-title").textContent = fields.title || url;
    var bits = [];
    if (fields.channel) {
      bits.push(fields.channel);
    }
    var duration = formatDuration(fields.duration);
    if (duration) {
      bits.push(duration);
    }
    if (fields.is_playlist) {
      bits.push(
        typeof fields.entry_count === "number"
          ? "Playlist — " + fields.entry_count + " videos"
          : "Playlist"
      );
    }
    var sub = $("video-sub");
    sub.textContent = bits.join(" · ");
    sub.hidden = bits.length === 0;
  }

  function populateOptionsForm(fields, defaults) {
    var probe = fields || {};
    var subtitles = probe.subtitles || {};
    var selectedLangs = defaults.subtitles.langs || [];

    populateQuality(probe.qualities, defaults.quality);
    setSelectValue($("sub-mode"), defaults.subtitles.mode, "none");
    $("sub-auto").checked = !!defaults.subtitles.auto;
    populateLangGroup("subs-manual", subtitles.manual, selectedLangs);
    populateLangGroup("subs-auto", subtitles.auto, selectedLangs);

    setSelectValue($("container"), defaults.container, "same");
    setSelectValue($("codec"), defaults.codec, "compatible");

    $("playlist-field").hidden = !probe.is_playlist;
    setSelectValue($("playlist-mode"), defaults.playlist.mode, "all");
    $("playlist-range").value =
      typeof defaults.playlist.range === "string" ? defaults.playlist.range : "";

    setSelectValue($("cookies-browser"), defaults.cookies.browser, "none");
    $("output-dir").value =
      typeof defaults.output.dir === "string" ? defaults.output.dir : "";
    setSelectValue($("output-subfolder"), defaults.output.subfolder, "none");
    $("embed-thumbnail").checked = !!defaults.postprocess.embed_thumbnail;
    $("add-metadata").checked = !!defaults.postprocess.add_metadata;
  }

  function collectCheckedLangs(containerId) {
    var inputs = $(containerId).querySelectorAll('input[type="checkbox"]');
    var langs = [];
    for (var i = 0; i < inputs.length; i += 1) {
      if (inputs[i].checked && langs.indexOf(inputs[i].value) === -1) {
        langs.push(inputs[i].value);
      }
    }
    return langs;
  }

  function collectOptions() {
    var probe = state.probe || {};
    var defaults = state.defaults;
    var langs = collectCheckedLangs("subs-manual");
    collectCheckedLangs("subs-auto").forEach(function (lang) {
      if (langs.indexOf(lang) === -1) {
        langs.push(lang);
      }
    });

    var playlist;
    if (probe.is_playlist) {
      playlist = {
        mode: $("playlist-mode").value,
        range: $("playlist-range").value.trim()
      };
    } else {
      var mode = defaults.playlist.mode === "range" ? "all" : defaults.playlist.mode;
      if (mode !== "all" && mode !== "none") {
        mode = "all";
      }
      playlist = { mode: mode, range: "" };
    }

    // Parity with the web UI (helper/web/app.js collectOptions): when no
    // subtitle language is checked and auto-generated captions are off, a
    // non-"none" mode fails validation ("pick at least one subtitle
    // language..."), so coerce the stored default mode to "none".
    var auto = $("sub-auto").checked;
    var subtitleMode = langs.length || auto ? $("sub-mode").value : "none";

    return {
      quality: $("quality").value,
      codec: $("codec").value,
      container: $("container").value,
      fragments: validFragments(
        defaults && defaults.fragments !== undefined
          ? defaults.fragments
          : DEFAULT_OPTIONS.fragments
      ),
      subtitles: {
        langs: langs,
        auto: auto,
        mode: subtitleMode,
        sidecar_format: defaults.subtitles.sidecar_format || "srt"
      },
      playlist: playlist,
      cookies: { browser: $("cookies-browser").value },
      output: {
        dir: $("output-dir").value,
        subfolder: $("output-subfolder").value,
        template: defaults.output.template || "",
        restrict_filenames: !!defaults.output.restrict_filenames
      },
      postprocess: {
        embed_thumbnail: $("embed-thumbnail").checked,
        add_metadata: $("add-metadata").checked
      }
    };
  }

  function renderForm(url, fields) {
    state.probe = fields;
    populateVideoMeta(url, fields);
    populateOptionsForm(fields, state.defaults);
    showFormError("");
    var button = $("download-button");
    button.disabled = false;
    button.textContent = "Download";
    showPanel("form-panel");
  }

  function submitDownload(event) {
    if (event) {
      event.preventDefault();
    }
    if (!state.url) {
      return;
    }
    showFormError("");
    var button = $("download-button");
    button.disabled = true;
    button.textContent = "Queuing…";
    state.api.addJob(state.url, collectOptions()).then(function (result) {
      if (result.ok) {
        var jobId =
          result.data && result.data.job_id ? String(result.data.job_id) : "";
        $("job-id").textContent = jobId;
        showPanel("success-panel");
        return;
      }
      button.disabled = false;
      button.textContent = "Download";
      if (result.code === "bad_token") {
        showTokenRejected();
        return;
      }
      if (result.code === "unreachable") {
        showHelperDown();
        return;
      }
      showFormError(result.message || result.code || "Download failed.");
    });
  }

  // -- wiring --------------------------------------------------------------

  function bindEvents() {
    $("header-options").addEventListener("click", openOptions);
    $("open-options-down").addEventListener("click", openOptions);
    $("open-options-token").addEventListener("click", openOptions);
    $("copy-command").addEventListener("click", onCopyCommand);
    $("options-form").addEventListener("submit", submitDownload);
    $("open-queue").addEventListener("click", openQueue);
    $("retry-probe").addEventListener("click", onRetryProbe);
    $("back-to-embeds").addEventListener("click", onBackToEmbeds);
  }

  function init() {
    bindEvents();
    chrome.storage.local.get(
      { base: DEFAULT_BASE, token: "", defaults: null },
      function (stored) {
        void chrome.runtime.lastError;
        state.base = normalizeBase(stored && stored.base);
        state.token =
          stored && typeof stored.token === "string" ? stored.token : "";
        state.defaults = mergeDefaults(stored && stored.defaults);
        state.api = YtdApi.createApi(state.base, state.token);
        checkHealth();
      }
    );
  }

  init();
})();
