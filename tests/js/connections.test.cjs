// Run with node --test tests/js/connections.test.cjs. No browser-test dependencies.
const { test } = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");

function element(extra = {}) {
  return Object.assign({
    hidden: true, innerHTML: "", value: "", dataset: {}, listeners: {}, attributes: {},
    addEventListener(name, callback) { this.listeners[name] = callback; },
    setAttribute(name, value) { this.attributes[name] = value; },
    removeAttribute(name) { delete this.attributes[name]; },
  }, extra);
}

function harness() {
  const nodes = {};
  const listeners = {};
  const inputs = ["m", "d"].map((p) => {
    const retry = element();
    const form = element();
    for (const kind of ["results", "panels", "status", "error"]) {
      nodes[`${p}-conn-${kind}`] = element({ querySelector: () => retry });
    }
    nodes[`${p}-conn-panels`].hidden = false;
    return element({
      dataset: { results: `${p}-conn-results`, panels: `${p}-conn-panels`,
        status: `${p}-conn-status`, error: `${p}-conn-error` },
      closest: () => form, form, retry,
    });
  });
  let timerId = 0;
  const timers = new Map();
  const pending = [];
  const window = { location: { href: "http://localhost/connections?tab=sent" } };
  const tabs = ["m", "d"].flatMap((p) => ["req", "sent", "conn"].map((key, index) => {
    nodes[`${p}-conn-${key}`] = element({ hidden: index !== 0 });
    return element({
      dataset: { tab: `${p}-conn-${key}`, tabValue: ["requests", "sent", "connected"][index] },
      attributes: { "aria-selected": String(index === 0) },
      classList: { toggle() {} },
    });
  }));
  const context = {
    window, URL, AbortController,
    history: { replaceState(_a, _b, url) { window.location.href = String(url); } },
    document: {
      addEventListener(name, callback) { if (name === "DOMContentLoaded") callback(); else listeners[name] = callback; },
      querySelectorAll(selector) { return selector === "[data-people-search]" ? inputs : tabs; },
      getElementById(id) { return nodes[id]; },
    },
    setTimeout(callback) { timers.set(++timerId, callback); return timerId; },
    clearTimeout(id) { timers.delete(id); },
    fetch: () => new Promise((resolve, reject) => pending.push({ resolve, reject })),
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../../static/js/connections.js"), "utf8"), context);
  return {
    nodes, inputs, pending, window, listeners, tabs,
    type(value) { inputs[0].value = value; inputs[0].listeners.input(); },
    flush() { const callbacks = [...timers.values()]; timers.clear(); callbacks.forEach((f) => f()); },
    async settle(index, data, ok = true) {
      pending[index].resolve({ ok, json: async () => data });
      await new Promise(setImmediate);
    },
  };
}

test("typing hides stale actions and announces loading in both layouts", () => {
  const h = harness();
  h.nodes["m-conn-results"].innerHTML = "old action";
  h.type("dana");
  for (const p of ["m", "d"]) {
    assert.equal(h.nodes[`${p}-conn-results`].hidden, true);
    assert.equal(h.nodes[`${p}-conn-panels`].hidden, true);
    assert.equal(h.nodes[`${p}-conn-status`].hidden, false);
  }
  assert.equal(h.inputs[1].value, "dana");
  assert.equal(new URL(h.window.location.href).searchParams.get("tab"), "sent");
});

test("successful search updates both layouts", async () => {
  const h = harness(); h.type("dana"); h.flush();
  await h.settle(0, { ok: true, html: '<button>Accept Dana</button>' });
  for (const p of ["m", "d"]) {
    assert.equal(h.nodes[`${p}-conn-results`].innerHTML, '<button>Accept Dana</button>');
    assert.equal(h.nodes[`${p}-conn-results`].hidden, false);
    assert.equal(h.nodes[`${p}-conn-status`].hidden, true);
  }
});

test("network error shows retry and retry restores results", async () => {
  const h = harness(); h.type("dana"); h.flush();
  h.pending[0].reject(new Error("offline"));
  await new Promise(setImmediate);
  assert.equal(h.nodes["m-conn-error"].hidden, false);
  h.inputs[0].retry.listeners.click(); h.flush();
  await h.settle(1, { ok: true, html: "Dana" });
  assert.equal(h.nodes["m-conn-error"].hidden, true);
  assert.equal(h.nodes["m-conn-results"].innerHTML, "Dana");
});

test("HTTP failures and malformed responses show an error", async () => {
  for (const [data, ok] of [[{ ok: true, html: "failure" }, false], [{}, true], [{ ok: false, html: "failure" }, true]]) {
    const h = harness(); h.type("dana"); h.flush();
    await h.settle(0, data, ok);
    assert.equal(h.nodes["m-conn-error"].hidden, false);
    assert.equal(h.nodes["m-conn-results"].hidden, true);
  }
});

test("an older response cannot overwrite the latest query", async () => {
  const h = harness(); h.type("dana"); h.flush(); h.type("sam"); h.flush();
  await h.settle(1, { ok: true, html: "Sam" });
  await h.settle(0, { ok: true, html: "Dana" });
  assert.equal(h.nodes["m-conn-results"].innerHTML, "Sam");
});

test("clearing search immediately restores panels and ignores outstanding results", async () => {
  const h = harness(); h.type("dana"); h.flush(); h.type("");
  await h.settle(0, { ok: true, html: "Dana" });
  for (const p of ["m", "d"]) {
    assert.equal(h.nodes[`${p}-conn-results`].hidden, true);
    assert.equal(h.nodes[`${p}-conn-panels`].hidden, false);
    assert.equal(h.nodes[`${p}-conn-status`].hidden, true);
  }
  assert.equal(new URL(h.window.location.href).searchParams.has("q"), false);
});

test("selecting a tab keeps mobile and desktop on the same list", () => {
  const h = harness();
  h.listeners["turma:tab"]({ target: {
    matches: () => true,
    querySelector: () => ({ dataset: { tabValue: "connected" } }),
  } });
  for (const p of ["m", "d"]) {
    assert.equal(h.nodes[`${p}-conn-req`].hidden, true);
    assert.equal(h.nodes[`${p}-conn-sent`].hidden, true);
    assert.equal(h.nodes[`${p}-conn-conn`].hidden, false);
    assert.equal(h.tabs.find((tab) => tab.dataset.tab === `${p}-conn-conn`).attributes["aria-selected"], "true");
  }
});
