"use strict";

// Scans iframes for YouTube embeds and reports them to the background script.
// Runs at load and rescans on DOM mutations (debounced) so lazily injected
// embeds are caught. Always reports, even an empty list, so the badge clears
// when an SPA navigation removes the iframes.

var REPORT_DEBOUNCE_MS = 300;

function collect() {
  var seen = Object.create(null);
  var embeds = [];
  var frames = document.querySelectorAll("iframe");
  for (var i = 0; i < frames.length; i += 1) {
    var src = frames[i].getAttribute("src") || "";
    var id = YTUrls.extractEmbedId(src);
    if (!id || seen[id]) {
      continue;
    }
    seen[id] = true;
    embeds.push({ id: id, src: src });
  }
  return embeds;
}

function report() {
  var embeds = collect();
  try {
    chrome.runtime.sendMessage({ type: "ytd-embeds", embeds: embeds }, function () {
      // Reading lastError suppresses console noise when no receiver answers.
      void chrome.runtime.lastError;
    });
  } catch (err) {
    // The extension context was invalidated (e.g. add-on reloaded).
  }
}

var debounceTimer = null;

function scheduleReport() {
  if (debounceTimer !== null) {
    clearTimeout(debounceTimer);
  }
  debounceTimer = setTimeout(function () {
    debounceTimer = null;
    report();
  }, REPORT_DEBOUNCE_MS);
}

report();

var observer = new MutationObserver(scheduleReport);
observer.observe(document.documentElement, { childList: true, subtree: true });
