/* YTD web UI: one vanilla-JS app for Add / Queue / History / Settings.
 *
 * Every request goes to the daemon that served this page (the origin is
 * implicit in each fetch call, so the page works fully offline) and
 * carries X-YTD-Token read from window.YTD_TOKEN, which the server
 * injects into index.html. A 401 anywhere raises a persistent red
 * banner instead of an alert. Tabs are hash-routed (#add, #queue,
 * #history, #settings); the Add tab also understands the extension's
 * deep link form #add?url=<encoded>.
 */
(function () {
  "use strict";

  const TABS = ["add", "queue", "history", "settings"];
  const POLL_MS = 2000;
  const TOKEN_REJECTED = "Token rejected — check Settings";
  const DEFAULT_TEMPLATE = "%(title)s [%(id)s].%(ext)s";
  // Heights accepted by the daemon's validator (ytdlp._QUALITIES minus
  // best/audio). Probe heights outside this ladder are not offered: the
  // API would reject them, and "Best" already covers lower-res sources.
  const QUALITY_LADDER = ["2160", "1440", "1080", "720", "480", "360"];

  const state = {
    tab: "add",
    settings: null,
    probe: null,
    probeUrl: "",
    probeSeq: 0,
    pollTimer: null,
    pollGen: 0,
  };

  let settingsPromise = null;

  const $ = (id) => document.getElementById(id);

  // -- HTTP ---------------------------------------------------------------

  async function api(method, path, body) {
    const headers = { "X-YTD-Token": window.YTD_TOKEN || "" };
    const init = { method: method, headers: headers };
    if (body !== undefined) {
      headers["Content-Type"] = "application/json";
      init.body = JSON.stringify(body);
    }
    let resp;
    try {
      resp = await fetch(path, init);
    } catch (err) {
      return {
        ok: false,
        status: 0,
        code: "unreachable",
        message: "Helper unreachable — is ytd-helper still running?",
      };
    }
    let payload = null;
    try {
      payload = await resp.json();
    } catch (err) {
      payload = null;
    }
    if (resp.status === 401) {
      showTokenRejected();
    }
    if (!resp.ok) {
      const error = (payload && payload.error) || {};
      return {
        ok: false,
        status: resp.status,
        code: error.code || ("http_" + resp.status),
        message: error.message || ("request failed with HTTP " + resp.status),
      };
    }
    return { ok: true, status: resp.status, data: payload };
  }

  function showTokenRejected() {
    const banner = $("banner");
    banner.textContent = TOKEN_REJECTED;
    banner.classList.remove("hidden");
  }

  // -- small DOM helpers --------------------------------------------------

  function setResult(id, text, kind) {
    const node = $(id);
    if (!node) return;
    node.textContent = text || "";
    node.className = "result" + (kind ? " " + kind : "");
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function addOption(select, value, label) {
    const option = document.createElement("option");
    option.value = value;
    option.textContent = label;
    select.appendChild(option);
    return option;
  }

  function hasOption(select, value) {
    for (const option of select.options) {
      if (option.value === value) return true;
    }
    return false;
  }

  function pick(select, wanted) {
    const value = wanted === undefined || wanted === null ? "" : String(wanted);
    if (hasOption(select, value)) select.value = value;
  }

  // Parallel fragments passed to yt-dlp as -N (1 disables parallelism).
  // Mirrors the daemon's range: integer 1..16, default 4.
  function fragmentCount(value) {
    return Number.isInteger(value) && value >= 1 && value <= 16 ? value : 4;
  }

  // -- routing ------------------------------------------------------------

  function parseHash() {
    const raw = String(location.hash || "").replace(/^#/, "");
    const cut = raw.indexOf("?");
    const name = cut === -1 ? raw : raw.slice(0, cut);
    const query = cut === -1 ? "" : raw.slice(cut + 1);
    return {
      tab: TABS.indexOf(name) !== -1 ? name : "add",
      params: new URLSearchParams(query),
    };
  }

  function navigate(hash) {
    if (location.hash === hash) {
      route();
    } else {
      location.hash = hash;
    }
  }

  function route() {
    const parsed = parseHash();
    showTab(parsed.tab);
    if (parsed.tab === "add") {
      const url = parsed.params.get("url");
      if (url) {
        $("url-input").value = url;
        probeCurrentUrl();
      }
    }
  }

  function showTab(tab) {
    state.tab = tab;
    for (const button of document.querySelectorAll("[data-tab]")) {
      const active = button.getAttribute("data-tab") === tab;
      button.classList.toggle("active", active);
      button.setAttribute("aria-selected", active ? "true" : "false");
    }
    for (const panel of document.querySelectorAll("[data-panel]")) {
      panel.hidden = panel.getAttribute("data-panel") !== tab;
    }
    if (!state.settings) {
      loadSettings();
    }
    if (tab === "queue") {
      setResult("queue-status", "", "");
      startQueuePolling();
    } else {
      stopQueuePolling();
    }
    if (tab === "history") {
      loadHistory();
    }
  }

  // -- settings (shared defaults) -----------------------------------------

  function loadSettings() {
    if (settingsPromise) return settingsPromise;
    settingsPromise = (async () => {
      const res = await api("GET", "/api/settings");
      if (!res.ok) {
        settingsPromise = null;
        setResult("settings-result", res.message, "error");
        return null;
      }
      state.settings = res.data;
      populateSettingsForm(res.data);
      populateAddForm(res.data);
      return res.data;
    })();
    return settingsPromise;
  }

  async function ensureSettings() {
    if (state.settings) return state.settings;
    return loadSettings();
  }

  async function reloadSettings() {
    settingsPromise = null;
    return loadSettings();
  }

  // -- Add tab ------------------------------------------------------------

  async function probeCurrentUrl() {
    if ($("probe-btn").disabled) return;  // one probe at a time
    const url = $("url-input").value.trim();
    const addBtn = $("add-btn");
    if (!url) {
      setResult("probe-result", "Paste a YouTube URL first.", "error");
      return;
    }
    state.probeSeq += 1;
    const seq = state.probeSeq;
    state.probe = null;
    state.probeUrl = "";
    $("probe-btn").disabled = true;
    addBtn.disabled = true;
    $("add-queue-link").hidden = true;
    setResult("add-result", "", "");
    setResult("probe-result", "Probing…", "muted");

    // Probe with the saved cookies browser so cookie-gated videos resolve
    // through the same session the download will use; ensureSettings()
    // must settle before the probe URL is built.
    const cfg = await ensureSettings();
    if (seq !== state.probeSeq) return;  // superseded (URL changed mid-flight)
    let probePath = "/api/probe?url=" + encodeURIComponent(url);
    const browser = cfg && cfg.cookies && typeof cfg.cookies.browser === "string"
      ? cfg.cookies.browser : "";
    if (browser && browser !== "none") {
      probePath += "&cookies=" + encodeURIComponent(browser);
    }
    const res = await api("GET", probePath);
    if (seq !== state.probeSeq) return;  // superseded (URL changed mid-flight)
    $("probe-btn").disabled = false;

    if (!res.ok) {
      state.probe = null;
      state.probeUrl = "";
      $("add-options").hidden = true;
      setResult("probe-result", res.message, "error");
      return;
    }
    state.probe = res.data;
    state.probeUrl = url;
    renderProbeResult(res.data);
    renderProbeOptions(res.data, cfg || {});
    $("add-options").hidden = false;
    addBtn.disabled = false;
  }

  function formatDuration(seconds) {
    if (typeof seconds !== "number" || !isFinite(seconds) || seconds < 0) {
      return "";
    }
    const total = Math.round(seconds);
    const hours = Math.floor(total / 3600);
    const minutes = Math.floor((total % 3600) / 60);
    const secs = total % 60;
    const pad = (value) => String(value).padStart(2, "0");
    if (hours > 0) return hours + ":" + pad(minutes) + ":" + pad(secs);
    return minutes + ":" + pad(secs);
  }

  function renderProbeResult(fields) {
    const parts = [fields.title || "(untitled)"];
    const duration = formatDuration(fields.duration);
    if (duration) parts.push(duration);
    if (fields.channel) parts.push(fields.channel);
    if (fields.is_playlist) {
      parts.push(fields.entry_count
        ? "playlist of " + fields.entry_count + " videos"
        : "playlist");
    }
    setResult("probe-result", parts.join(" — "));
  }

  function renderProbeOptions(fields, cfg) {
    const quality = $("quality");
    quality.textContent = "";
    addOption(quality, "best", "Best");
    const heights = [];
    for (const item of fields.qualities || []) {
      const height = item && item.height;
      if (typeof height !== "number" || heights.indexOf(height) !== -1) continue;
      if (QUALITY_LADDER.indexOf(String(height)) === -1) continue;
      heights.push(height);
    }
    heights.sort((a, b) => b - a);
    for (const height of heights) {
      addOption(quality, String(height), height + "p");
    }
    addOption(quality, "audio", "Audio only");
    const wanted = cfg.quality === undefined ? "best" : String(cfg.quality);
    quality.value = hasOption(quality, wanted) ? wanted : "best";

    const subtitles = fields.subtitles || {};
    renderSubtitleGroup($("subtitles-manual"), subtitles.manual,
                        (cfg.subtitles && cfg.subtitles.langs) || []);
    renderSubtitleGroup($("subtitles-auto"), subtitles.auto, []);

    $("playlist-fields").hidden = !fields.is_playlist;
    populateAddForm(cfg);
  }

  function renderSubtitleGroup(container, languages, wanted) {
    container.textContent = "";
    if (!languages || !languages.length) {
      container.appendChild(el("span", "hint", "None available"));
      return;
    }
    for (const language of languages) {
      const label = el("label", "check");
      const box = document.createElement("input");
      box.type = "checkbox";
      box.value = language.lang;
      if (wanted.indexOf(language.lang) !== -1) box.checked = true;
      label.appendChild(box);
      label.appendChild(
        document.createTextNode(" " + (language.name || language.lang)));
      container.appendChild(label);
    }
  }

  function populateAddForm(cfg) {
    const output = cfg.output || {};
    const subtitles = cfg.subtitles || {};
    const playlist = cfg.playlist || {};
    const cookies = cfg.cookies || {};
    const postprocess = cfg.postprocess || {};

    if (cfg.container) pick($("container"), cfg.container);
    if (cfg.codec) pick($("codec"), cfg.codec);
    if (playlist.mode) pick($("playlist-mode"), playlist.mode);
    $("playlist-range").value = playlist.range || "";
    if (cookies.browser) pick($("cookies-browser"), cookies.browser);
    if (output.dir !== undefined) $("output-dir").value = output.dir || "";
    if (output.subfolder) pick($("output-subfolder"), output.subfolder);
    if (typeof postprocess.embed_thumbnail === "boolean") {
      $("embed-thumbnail").checked = postprocess.embed_thumbnail;
    }
    if (typeof postprocess.add_metadata === "boolean") {
      $("add-metadata").checked = postprocess.add_metadata;
    }
    if (subtitles.mode && subtitles.mode !== "none") {
      pick($("sub-mode"), subtitles.mode);
    }
  }

  function collectSubtitleLangs() {
    const langs = [];
    const boxes = document.querySelectorAll(
      "#subtitles-manual input:checked, #subtitles-auto input:checked");
    for (const box of boxes) {
      if (langs.indexOf(box.value) === -1) langs.push(box.value);
    }
    return langs;
  }

  function collectOptions() {
    const cfg = state.settings || {};
    const probe = state.probe || {};
    const output = cfg.output || {};
    const langs = collectSubtitleLangs();
    const auto = document.querySelectorAll(
      "#subtitles-auto input:checked").length > 0;
    const playlistMode = probe.is_playlist ? $("playlist-mode").value : "none";
    return {
      quality: $("quality").value || "best",
      codec: $("codec").value,
      container: $("container").value,
      fragments: fragmentCount(cfg.fragments),
      subtitles: {
        langs: langs,
        auto: auto,
        mode: langs.length ? $("sub-mode").value : "none",
        sidecar_format: (cfg.subtitles && cfg.subtitles.sidecar_format) || "srt",
      },
      playlist: {
        mode: playlistMode,
        range: playlistMode === "range"
          ? $("playlist-range").value.trim() : "",
      },
      cookies: { browser: $("cookies-browser").value },
      output: {
        dir: $("output-dir").value.trim(),
        subfolder: $("output-subfolder").value,
        template: output.template || DEFAULT_TEMPLATE,
        restrict_filenames: Boolean(output.restrict_filenames),
      },
      postprocess: {
        embed_thumbnail: $("embed-thumbnail").checked,
        add_metadata: $("add-metadata").checked,
      },
    };
  }

  async function submitAdd() {
    const url = $("url-input").value.trim();
    const addBtn = $("add-btn");
    if (!url) {
      setResult("add-result", "Paste a YouTube URL first.", "error");
      return;
    }
    if (!state.probe || !state.probeUrl || state.probeUrl !== url) {
      setResult("add-result",
                "Press Probe first so the options match this URL.", "error");
      return;
    }
    addBtn.disabled = true;
    $("add-queue-link").hidden = true;
    setResult("add-result", "Queueing…", "muted");
    const res = await api("POST", "/api/jobs",
                          { url: url, options: collectOptions() });
    addBtn.disabled = false;
    if (!res.ok) {
      setResult("add-result", res.message, "error");
      return;
    }
    const jobId = res.data && res.data.job_id ? res.data.job_id : "";
    setResult("add-result", "Added to queue (job " + jobId + ").", "success");
    $("add-queue-link").hidden = false;
  }

  // -- Queue tab ----------------------------------------------------------

  function queueVisible() {
    return state.tab === "queue" && !document.hidden;
  }

  function stopQueuePolling() {
    state.pollGen += 1;
    if (state.pollTimer !== null) {
      clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
  }

  function startQueuePolling() {
    stopQueuePolling();
    if (!queueVisible()) return;
    const generation = state.pollGen;
    const tick = async () => {
      if (generation !== state.pollGen || !queueVisible()) return;
      try {
        await refreshQueue();
      } catch (err) {
        // A rendering exception must never kill the poll chain silently.
        setResult("queue-status", "Queue refresh failed — retrying.", "error");
      }
      if (generation !== state.pollGen || !queueVisible()) return;
      state.pollTimer = setTimeout(tick, POLL_MS);
    };
    tick();
  }

  async function refreshQueue() {
    const res = await api("GET", "/api/jobs");
    if (!res.ok) {
      setResult("queue-status", res.message, "error");
      return;
    }
    try {
      renderQueue(res.data.jobs || []);
    } catch (err) {
      setResult("queue-status", "Could not render the queue.", "error");
    }
  }

  function renderQueue(jobs) {
    const list = $("queue-list");
    $("queue-empty").hidden = jobs.length > 0;
    list.textContent = "";
    for (const job of jobs) {
      list.appendChild(renderJobCard(job));
    }
  }

  function clampPercent(value) {
    const number = Number(value);
    if (!isFinite(number) || number < 0) return 0;
    if (number > 100) return 100;
    return Math.round(number * 10) / 10;
  }

  function renderJobCard(job) {
    const card = el("article", "job-card");
    card.setAttribute("data-job-id", job.id || "");

    const head = el("div", "job-head");
    head.appendChild(el("span", "job-title", job.title || job.url || "(untitled)"));
    const status = job.status || "queued";
    head.appendChild(el("span", "badge status-" + status, status));
    card.appendChild(head);

    const percent = clampPercent(job.progress);
    const bar = el("div", "progress");
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-valuemin", "0");
    bar.setAttribute("aria-valuenow", String(percent));
    bar.setAttribute("aria-valuemax", "100");
    const fill = el("div", "progress-fill");
    fill.style.width = percent + "%";
    bar.appendChild(fill);
    card.appendChild(bar);

    const meta = el("div", "job-meta");
    meta.appendChild(el("span", "job-percent", percent + "%"));
    if (job.speed) meta.appendChild(el("span", "job-speed", job.speed));
    if (job.eta) meta.appendChild(el("span", "job-eta", "ETA " + job.eta));
    card.appendChild(meta);

    const cancel = el("button", "btn danger cancel-btn", "Cancel");
    cancel.type = "button";
    cancel.addEventListener("click", () => cancelJob(job.id, cancel));
    card.appendChild(cancel);

    return card;
  }

  async function cancelJob(jobId, button) {
    if (!jobId) return;
    button.disabled = true;
    const res = await api(
      "POST", "/api/jobs/" + encodeURIComponent(jobId) + "/cancel");
    if (res.ok) {
      setResult("queue-status", "Cancelled.", "success");
      await refreshQueue();
      return;
    }
    if (res.status === 404 && res.code === "job_not_found") {
      // A 404 means unknown *or* already-finished: the list is just
      // stale, so refresh it with a quiet note rather than an error.
      setResult("queue-status",
                "That job already finished — refreshing the list.", "muted");
      await refreshQueue();
      return;
    }
    button.disabled = false;
    setResult("queue-status", res.message, "error");
  }

  // -- History tab --------------------------------------------------------

  async function loadHistory() {
    const res = await api("GET", "/api/history?limit=50");
    if (!res.ok) {
      setResult("history-status", res.message, "error");
      return;
    }
    setResult("history-status", "", "");
    renderHistory(res.data.jobs || []);
  }

  function renderHistory(jobs) {
    const body = $("history-body");
    body.textContent = "";
    if (!jobs.length) {
      const row = el("tr");
      const cell = el("td", "empty", "No downloads yet.");
      cell.colSpan = 5;
      row.appendChild(cell);
      body.appendChild(row);
      return;
    }
    for (const job of jobs) {
      body.appendChild(renderHistoryRow(job));
    }
  }

  function renderHistoryRow(job) {
    const row = el("tr");
    row.setAttribute("data-job-id", job.id || "");
    row.appendChild(el("td", "cell-date", formatDate(job.created_at)));
    row.appendChild(el("td", "cell-title", job.title || job.url || "(untitled)"));
    row.appendChild(el("td", "cell-status", job.status || ""));
    row.appendChild(el("td", "cell-size", formatSize(job.file_size)));

    const actions = el("td", "cell-actions");
    const again = el("button", "btn small", "Re-download");
    again.type = "button";
    const url = typeof job.url === "string" ? job.url : "";
    if (url) {
      again.addEventListener("click", () => {
        navigate("#add?url=" + encodeURIComponent(url));
      });
    } else {
      again.disabled = true;
      again.title = "No URL recorded for this job";
    }
    const reveal = el("button", "btn small", "Reveal");
    reveal.type = "button";
    reveal.addEventListener("click", () => revealJob(job.id));
    actions.appendChild(again);
    actions.appendChild(reveal);
    row.appendChild(actions);
    return row;
  }

  function formatDate(epochSeconds) {
    const number = Number(epochSeconds);
    if (!isFinite(number) || number <= 0) return "";
    return new Date(number * 1000).toLocaleString();
  }

  function formatSize(bytes) {
    const number = Number(bytes);
    if (!isFinite(number) || number <= 0) return "—";
    const units = ["B", "KB", "MB", "GB", "TB"];
    let value = number;
    let unit = 0;
    while (value >= 1024 && unit < units.length - 1) {
      value /= 1024;
      unit += 1;
    }
    const shown = unit === 0 ? String(Math.round(value)) : value.toFixed(1);
    return shown + " " + units[unit];
  }

  async function revealJob(jobId) {
    if (!jobId) return;
    setResult("history-status", "Opening…", "muted");
    const res = await api("POST", "/api/reveal", { job_id: jobId });
    if (!res.ok) {
      setResult("history-status", res.message, "error");
      return;
    }
    setResult("history-status", "Opened.", "success");
  }

  // -- Settings tab -------------------------------------------------------

  function populateSettingsForm(cfg) {
    const output = cfg.output || {};
    const subtitles = cfg.subtitles || {};
    const playlist = cfg.playlist || {};
    const cookies = cfg.cookies || {};
    const postprocess = cfg.postprocess || {};

    $("set-port").value = cfg.port === undefined ? "" : String(cfg.port);
    $("set-concurrency").value =
      cfg.concurrency === undefined ? "" : String(cfg.concurrency);
    $("set-fragments").value =
      cfg.fragments === undefined ? "" : String(cfg.fragments);
    if (cfg.quality) pick($("set-quality"), cfg.quality);
    if (cfg.codec) pick($("set-codec"), cfg.codec);
    if (cfg.container) pick($("set-container"), cfg.container);
    $("set-output-dir").value = output.dir || "";
    if (output.subfolder) pick($("set-output-subfolder"), output.subfolder);
    $("set-output-template").value = output.template || "";
    $("set-restrict-filenames").checked = Boolean(output.restrict_filenames);
    if (subtitles.mode) pick($("set-sub-mode"), subtitles.mode);
    $("set-sub-auto").checked = Boolean(subtitles.auto);
    if (subtitles.sidecar_format) {
      pick($("set-sub-sidecar-format"), subtitles.sidecar_format);
    }
    $("set-sub-langs").value = (subtitles.langs || []).join(", ");
    if (playlist.mode) pick($("set-playlist-mode"), playlist.mode);
    $("set-playlist-range").value = playlist.range || "";
    if (cookies.browser) pick($("set-cookies"), cookies.browser);
    $("set-embed-thumbnail").checked = Boolean(postprocess.embed_thumbnail);
    $("set-add-metadata").checked = Boolean(postprocess.add_metadata);
    $("token-display").textContent = maskToken(cfg.token || "");
  }

  function splitLangs(text) {
    return String(text || "").split(/[,\s]+/)
      .map((part) => part.trim())
      .filter((part) => part.length > 0);
  }

  function collectSettings() {
    const port = Number.parseInt($("set-port").value, 10);
    if (!Number.isInteger(port) || port < 1 || port > 65535) {
      setResult("settings-result",
                "Port must be a whole number from 1 to 65535.", "error");
      return null;
    }
    const concurrency = Number.parseInt($("set-concurrency").value, 10);
    if (!Number.isInteger(concurrency) || concurrency < 1 || concurrency > 32) {
      setResult("settings-result",
                "Concurrency must be a whole number of at least 1.", "error");
      return null;
    }
    const fragments = Number.parseInt($("set-fragments").value, 10);
    if (!Number.isInteger(fragments) || fragments < 1 || fragments > 16) {
      setResult("settings-result",
                "Parallel fragments must be a whole number from 1 to 16.",
                "error");
      return null;
    }
    const dir = $("set-output-dir").value.trim();
    if (!dir) {
      setResult("settings-result",
                "Output directory must not be empty.", "error");
      return null;
    }
    const template = $("set-output-template").value.trim();
    if (!template) {
      setResult("settings-result",
                "Filename template must not be empty.", "error");
      return null;
    }
    return {
      port: port,
      concurrency: concurrency,
      fragments: fragments,
      output: {
        dir: dir,
        subfolder: $("set-output-subfolder").value,
        template: template,
        restrict_filenames: $("set-restrict-filenames").checked,
      },
      quality: $("set-quality").value,
      codec: $("set-codec").value,
      container: $("set-container").value,
      subtitles: {
        langs: splitLangs($("set-sub-langs").value),
        auto: $("set-sub-auto").checked,
        mode: $("set-sub-mode").value,
        sidecar_format: $("set-sub-sidecar-format").value,
      },
      playlist: {
        mode: $("set-playlist-mode").value,
        range: $("set-playlist-range").value.trim(),
      },
      cookies: { browser: $("set-cookies").value },
      postprocess: {
        embed_thumbnail: $("set-embed-thumbnail").checked,
        add_metadata: $("set-add-metadata").checked,
      },
    };
  }

  async function saveSettings(event) {
    event.preventDefault();
    const body = collectSettings();
    if (!body) return;
    const button = $("settings-save");
    button.disabled = true;
    setResult("settings-result", "Saving…", "muted");
    const res = await api("PUT", "/api/settings", body);
    button.disabled = false;
    if (!res.ok) {
      setResult("settings-result", res.message, "error");
      return;
    }
    setResult("settings-result", "Saved.", "success");
    await reloadSettings();
  }

  function maskToken(token) {
    const text = String(token || "");
    if (!text) return "—";
    if (text.length <= 8) return "•".repeat(text.length);
    return text.slice(0, 4) + "…" + text.slice(-4);
  }

  async function copyToken() {
    const token = (state.settings && state.settings.token) || "";
    const note = $("token-copy-note");
    if (!token) {
      note.textContent = "No token loaded yet.";
      return;
    }
    let copied = false;
    if (navigator.clipboard && typeof navigator.clipboard.writeText === "function") {
      try {
        await navigator.clipboard.writeText(token);
        copied = true;
      } catch (err) {
        copied = false;
      }
    }
    if (!copied) {
      // Clipboard API can be unavailable or denied: fall back to a
      // temporary textarea and execCommand("copy").
      const area = document.createElement("textarea");
      area.value = token;
      area.setAttribute("readonly", "");
      area.style.position = "fixed";
      area.style.top = "-1000px";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.focus();
      area.select();
      try {
        copied = document.execCommand("copy");
      } catch (err) {
        copied = false;
      }
      document.body.removeChild(area);
    }
    note.textContent = copied
      ? "Copied to clipboard."
      : "Copy failed — read the token from ~/.config/ytd-helper/config.json.";
  }

  // -- wiring -------------------------------------------------------------

  function bindEvents() {
    for (const button of document.querySelectorAll("[data-tab]")) {
      button.addEventListener("click", () => {
        navigate("#" + button.getAttribute("data-tab"));
      });
    }
    $("add-form").addEventListener("submit", (event) => {
      event.preventDefault();
      probeCurrentUrl();
    });
    $("probe-btn").addEventListener("click", probeCurrentUrl);
    $("url-input").addEventListener("input", () => {
      const changed = state.probe
        && $("url-input").value.trim() !== state.probeUrl;
      if (changed || $("probe-btn").disabled) {
        // Drop the stale result and any probe still in flight for the old URL.
        state.probeSeq += 1;
        state.probe = null;
        state.probeUrl = "";
        $("probe-btn").disabled = false;
        $("add-btn").disabled = true;
        setResult("probe-result", "URL changed — press Probe again.", "muted");
      }
    });
    $("add-btn").addEventListener("click", submitAdd);
    $("settings-form").addEventListener("submit", saveSettings);
    $("token-copy").addEventListener("click", copyToken);
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) {
        stopQueuePolling();
      } else if (state.tab === "queue") {
        startQueuePolling();
      }
    });
    window.addEventListener("hashchange", route);
  }

  function init() {
    bindEvents();
    loadSettings();
    route();
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
