/**
 * Helper API client shared by the popup and options pages.
 *
 * UMD: exposes `YtdApi` as a browser global and `module.exports` in Node.
 *
 * Every method resolves (never rejects) to `{ok: true, data}` or
 * `{ok: false, code, message}`. Requests carry the `X-YTD-Token` header
 * (except /api/health, which needs no auth); HTTP 401 maps to code
 * `bad_token`; a network failure or timeout maps to code `unreachable`.
 */
(function (root, factory) {
  "use strict";
  if (typeof module === "object" && module.exports) {
    module.exports = factory();
  } else {
    root.YtdApi = factory();
  }
})(typeof globalThis !== "undefined" ? globalThis : this, function () {
  "use strict";

  var DEFAULT_BASE = "http://127.0.0.1:8756";
  // Bound the liveness/connection calls so a hung helper surfaces as
  // "unreachable" instead of leaving the popup stuck on "Checking helper…".
  var HEALTH_TIMEOUT_MS = 3000;

  function normalizeBase(value) {
    var text = typeof value === "string" ? value.trim() : "";
    return (text || DEFAULT_BASE).replace(/\/+$/, "");
  }

  function encodeParam(value) {
    return encodeURIComponent(value === undefined || value === null ? "" : String(value));
  }

  function createApi(base, token) {
    var state = {
      base: normalizeBase(base),
      token: typeof token === "string" ? token : ""
    };

    function setAuth(nextBase, nextToken) {
      state = {
        base: normalizeBase(nextBase),
        token: typeof nextToken === "string" ? nextToken : ""
      };
      return api;
    }

    // Map one HTTP response to the pinned result shape.
    function settle(response, text) {
      var payload = null;
      var parsed = false;
      if (text) {
        try {
          payload = JSON.parse(text);
          parsed = true;
        } catch (err) {
          parsed = false;
        }
      }
      if (response.ok) {
        if (!parsed) {
          return {
            ok: false,
            code: "bad_response",
            message: "helper returned invalid JSON"
          };
        }
        return { ok: true, data: payload };
      }
      var error =
        payload && typeof payload === "object" && payload.error
          ? payload.error
          : {};
      var code = typeof error.code === "string" ? error.code : "";
      var message = typeof error.message === "string" ? error.message : "";
      if (response.status === 401) {
        return {
          ok: false,
          code: "bad_token",
          message: message || "token rejected"
        };
      }
      if (!code) {
        code = "http_error";
      }
      if (!message) {
        message = "helper returned HTTP " + response.status;
      }
      return { ok: false, code: code, message: message };
    }

    function request(method, path, opts) {
      opts = opts || {};
      var headers = {};
      if (opts.auth !== false) {
        headers["X-YTD-Token"] = state.token;
      }
      var init = { method: method, headers: headers };
      if (opts.body !== undefined) {
        headers["Content-Type"] = "application/json";
        init.body = JSON.stringify(opts.body);
      }
      var timer = null;
      if (opts.timeoutMs && typeof AbortController === "function") {
        var controller = new AbortController();
        init.signal = controller.signal;
        timer = setTimeout(function () {
          controller.abort();
        }, opts.timeoutMs);
      }
      return fetch(state.base + path, init)
        .then(function (response) {
          return response.text().then(function (text) {
            return settle(response, text);
          });
        })
        .catch(function () {
          return {
            ok: false,
            code: "unreachable",
            message: "could not reach helper"
          };
        })
        .then(function (result) {
          if (timer !== null) {
            clearTimeout(timer);
          }
          return result;
        });
    }

    function health() {
      return request("GET", "/api/health", {
        auth: false,
        timeoutMs: HEALTH_TIMEOUT_MS
      });
    }

    function settings() {
      return request("GET", "/api/settings", {
        timeoutMs: HEALTH_TIMEOUT_MS
      });
    }

    function probe(url, cookies) {
      var query = "/api/probe?url=" + encodeParam(url);
      if (typeof cookies === "string" && cookies !== "" && cookies !== "none") {
        query += "&cookies=" + encodeParam(cookies);
      }
      return request("GET", query);
    }

    function oembed(url) {
      return request("GET", "/api/oembed?url=" + encodeParam(url));
    }

    function addJob(url, options) {
      return request("POST", "/api/jobs", {
        body: { url: url, options: options === undefined ? {} : options }
      });
    }

    function cancelJob(id) {
      return request("POST", "/api/jobs/" + encodeParam(id) + "/cancel");
    }

    function history(limit, offset) {
      var params = [];
      if (limit !== undefined && limit !== null) {
        params.push("limit=" + encodeParam(limit));
      }
      if (offset !== undefined && offset !== null) {
        params.push("offset=" + encodeParam(offset));
      }
      return request(
        "GET",
        "/api/history" + (params.length ? "?" + params.join("&") : "")
      );
    }

    function reveal(jobId) {
      return request("POST", "/api/reveal", { body: { job_id: jobId } });
    }

    var api = {
      health: health,
      settings: settings,
      probe: probe,
      oembed: oembed,
      addJob: addJob,
      cancelJob: cancelJob,
      history: history,
      reveal: reveal,
      setAuth: setAuth
    };
    return api;
  }

  return {
    createApi: createApi
  };
});
