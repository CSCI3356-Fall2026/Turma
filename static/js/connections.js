/* Connections search: one request updates both responsive layouts. */
document.addEventListener("DOMContentLoaded", () => {
  "use strict";
  const inputs = Array.from(document.querySelectorAll("[data-people-search]"));
  if (!inputs.length) return;
  const views = inputs.map((input) => ({
    input,
    results: document.getElementById(input.dataset.results),
    panels: document.getElementById(input.dataset.panels),
    status: document.getElementById(input.dataset.status),
    error: document.getElementById(input.dataset.error),
  }));
  let timer, controller, version = 0;

  async function search(q, current) {
    controller = new AbortController();
    try {
      const response = await fetch("/connections?q=" + encodeURIComponent(q), {
        headers: { "X-Requested-With": "fetch" }, credentials: "same-origin", signal: controller.signal,
      });
      if (!response.ok) throw new Error("Search failed");
      const data = await response.json();
      if (!data.ok || typeof data.html !== "string") throw new Error("Invalid search response");
      if (current !== version) return;
      views.forEach(({ results }) => { results.innerHTML = data.html; results.hidden = false; });
    } catch (error) {
      if (current !== version || error.name === "AbortError") return;
      views.forEach(({ error }) => { error.hidden = false; });
    } finally {
      if (current === version) views.forEach(({ status }) => { status.hidden = true; });
    }
  }

  function update(value, immediate = false) {
    clearTimeout(timer);
    if (controller) controller.abort();
    const current = ++version;
    const q = value.trim();
    inputs.forEach((input) => { input.value = value; });
    const url = new URL(window.location.href);
    if (q) url.searchParams.set("q", q); else url.searchParams.delete("q");
    history.replaceState(null, "", url);
    views.forEach(({ results, panels, status, error }) => {
      results.hidden = true;
      results.innerHTML = "";
      panels.hidden = !!q;
      status.hidden = !q;
      error.hidden = true;
    });
    if (q) {
      if (immediate) search(q, current);
      else timer = setTimeout(() => search(q, current), 200);
    }
  }

  views.forEach(({ input, error }) => {
    input.addEventListener("input", () => update(input.value));
    input.closest("form").addEventListener("submit", (event) => {
      event.preventDefault(); update(input.value, true);
    });
    error.querySelector("[data-people-retry]").addEventListener("click", () => update(input.value, true));
  });

  // The shared tab controller emits this after selection. Keep the hidden layout
  // synchronized so rotating/resizing the viewport preserves the selected list.
  document.addEventListener("turma:tab", (event) => {
    if (!event.target.matches("[data-connection-tabs]")) return;
    const selected = event.target.querySelector('[aria-selected="true"]').dataset.tabValue;
    document.querySelectorAll("[data-connection-tabs] [data-tab]").forEach((button) => {
      const on = button.dataset.tabValue === selected;
      button.classList.toggle("on", on);
      button.setAttribute("aria-selected", String(on));
      document.getElementById(button.dataset.tab).hidden = !on;
    });
  });
});
