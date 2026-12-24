"use strict";

// YTD background (MV3 service worker in Chromium, event page in Firefox).
// Tracks per-tab YouTube embeds in chrome.storage.local, drives the toolbar
// badge, and opens the helper web UI from the "Download with YTD" context menu.

var DEFAULT_BASE = "http://127.0.0.1:8756";
var BADGE_COLOR = "#c4302b";
var EMBED_KEY_PREFIX = "embeds_";
var MENU_ID = "ytd-download";
var HEALTH_TIMEOUT_MS = 3000;

function embedsKey(tabId) {
  return EMBED_KEY_PREFIX + tabId;
}

function setBadge(tabId, count) {
  chrome.action.setBadgeBackgroundColor(
    { tabId: tabId, color: BADGE_COLOR },
    function () {
      void chrome.runtime.lastError;
    }
  );
  chrome.action.setBadgeText(
    { tabId: tabId, text: count > 0 ? String(count) : "" },
    function () {
      void chrome.runtime.lastError;
    }
  );
}

function clearTab(tabId) {
  chrome.storage.local.remove(embedsKey(tabId), function () {
    void chrome.runtime.lastError;
  });
  setBadge(tabId, 0);
}

function normalizeBase(value) {
  var text = typeof value === "string" ? value.trim() : "";
  return (text || DEFAULT_BASE).replace(/\/+$/, "");
}

function helperIsUp(base) {
  var controller = new AbortController();
  var timer = setTimeout(function () {
    controller.abort();
  }, HEALTH_TIMEOUT_MS);
  return fetch(base + "/api/health", { signal: controller.signal })
    .then(function (response) {
      return response.ok;
    })
    .catch(function () {
      return false;
    })
    .then(function (up) {
      clearTimeout(timer);
      return up;
    });
}

function openDownloadTab(base, url) {
  helperIsUp(base).then(function (up) {
    if (up) {
      chrome.tabs.create({ url: base + "/#add?url=" + encodeURIComponent(url) });
    } else {
      chrome.tabs.create({
        url: chrome.runtime.getURL("options.html?error=helper-down")
      });
    }
  });
}

function createContextMenu() {
  chrome.contextMenus.removeAll(function () {
    void chrome.runtime.lastError;
    chrome.contextMenus.create(
      {
        id: MENU_ID,
        title: "Download with YTD",
        contexts: ["link", "frame", "video"]
      },
      function () {
        void chrome.runtime.lastError;
      }
    );
  });
}

chrome.runtime.onInstalled.addListener(createContextMenu);
chrome.runtime.onStartup.addListener(createContextMenu);

chrome.runtime.onMessage.addListener(function (message, sender, sendResponse) {
  if (!message || typeof message !== "object") {
    return false;
  }

  if (message.type === "ytd-embeds") {
    // Only the top frame reports: content.js runs in every frame
    // (all_frames: true), and subframes would otherwise overwrite the tab's
    // list with [] and clear the badge.
    if (sender.frameId !== 0) {
      return false;
    }
    var tabId = sender.tab && sender.tab.id;
    if (typeof tabId !== "number") {
      return false;
    }
    var embeds = Array.isArray(message.embeds) ? message.embeds : [];
    chrome.storage.local.set({ [embedsKey(tabId)]: embeds }, function () {
      void chrome.runtime.lastError;
      setBadge(tabId, embeds.length);
    });
    return false;
  }

  if (message.type === "ytd-get-embeds") {
    var requestedTabId = message.tabId;
    if (typeof requestedTabId !== "number") {
      sendResponse([]);
      return false;
    }
    chrome.storage.local.get(
      { [embedsKey(requestedTabId)]: [] },
      function (stored) {
        void chrome.runtime.lastError;
        var storedEmbeds = stored ? stored[embedsKey(requestedTabId)] : [];
        sendResponse(Array.isArray(storedEmbeds) ? storedEmbeds : []);
      }
    );
    return true;
  }

  return false;
});

chrome.tabs.onRemoved.addListener(function (tabId) {
  clearTab(tabId);
});

function onTabUpdated(tabId, changeInfo) {
  if (changeInfo && changeInfo.url) {
    clearTab(tabId);
  }
}

// Firefox accepts a filter so this only fires for URL changes; Chromium does
// not accept the filter argument, so fall back to the guarded listener.
try {
  chrome.tabs.onUpdated.addListener(onTabUpdated, { properties: ["url"] });
} catch (err) {
  chrome.tabs.onUpdated.addListener(onTabUpdated);
}

chrome.contextMenus.onClicked.addListener(function (info) {
  if (!info || info.menuItemId !== MENU_ID) {
    return;
  }
  var url = info.srcUrl || info.linkUrl || info.frameUrl;
  if (!url) {
    return;
  }
  chrome.storage.local.get({ base: DEFAULT_BASE, token: "" }, function (stored) {
    void chrome.runtime.lastError;
    var base = normalizeBase(stored && stored.base);
    openDownloadTab(base, url);
  });
});
