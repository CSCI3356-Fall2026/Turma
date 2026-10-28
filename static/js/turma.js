/* Turma front-end behaviors. Plain JavaScript, no build step.
 *
 * Every page is server-rendered by Django; this file adds the interactive behaviors through
 * data attributes, so templates never need inline scripts. Everything degrades to normal links
 * and form posts without JavaScript.
 *
 *  OVERLAYS (sheets, modals, dropdowns — one open at a time; Esc / scrim / outside click / route change close)
 *    <button data-open="m-filters">           opens #m-filters (.sheet, .modal-scrim or .ndrop)
 *    <button data-close>                      closes the overlay it is inside (or data-close="id")
 *    <div class="sheet" id="x" hidden data-open-on-load>   opens on page load
 *    Overlay events: "turma:open" / "turma:close" fire on the overlay element.
 *
 *  TOASTS     Turma.toast("Saved", {error:false})   · server messages are shown automatically
 *             <a data-toast="Calendar file downloaded">    shows a toast on click (downloads)
 *
 *  TABS       <div class="tabs" data-tabs data-param="tab"><button data-tab="p-posts" class="on">…
 *             panels: <div id="p-posts" role="tabpanel">  · <button data-tab-go="p-events"> switches from elsewhere
 *             .seg[data-tabs] works the same way.
 *  FILTER     <div data-fscope> … <button data-f="market">  hides [data-k] rows whose kind differs ("all" shows all)
 *
 *  CHIPS      <div class="chips" data-chips="single|single-x|multi" data-name="when">
 *               <button type="button" class="chip on" data-value="tonight">Tonight</button>
 *             Keeps hidden inputs named data-name in sync inside the closest form. single-x = deselectable.
 *  SWITCH     <button type="button" class="switch on" role="switch" data-name="email" aria-label="Email">
 *             (hidden input value 1/0). data-bind="visibility" data-on="invite" data-off="public" instead
 *             binds it to a hidden input shared with a chips group that has the same data-bind.
 *  CHECKBOX   <button type="button" class="chk on" role="checkbox" data-name="area" data-value="Upper">
 *  STARS      <div class="stars" data-stars data-name="stars"><button type="button" data-v="1">…
 *
 *  AJAX FORM  <form method="post" data-ajax>  → fetch; JSON {ok,toast,error,redirect,reload,open:id,replace:{sel:html},append:{sel:html},remove:[sel]}
 *             data-ajax="like" (optimistic .liked + count) · data-ajax="save" (optimistic .on/aria-pressed)
 *             data-ajax="toggle" data-toggle-class="on" (optimistic class flip on the submit button)
 *             data-close-on-success closes the surrounding overlay · data-reload reloads the page after success
 *             data-reset clears the form after success
 *  CONFIRM    <form data-confirm="m-confirm-leave"> opens that overlay first; its [data-confirm-go] submits
 *  DISCARD    <a href="/" data-discard="m-discard" data-form="post-form">  confirms when the form is dirty
 *  CARD LINK  <div data-href="/events/e_1">     whole card navigates (buttons/links inside still work)
 *  INFINITE   <div data-infinite data-next="/events/all/page?…" data-end="You’re all caught up.">
 *               … items … then <div class="row xs muted loader">Loading more…</div>   (JSON {html,next})
 *  LIVE COUNT <form data-count-url="/events/count"> + <span data-count-label="Show {n} events">
 *  AUTOSUBMIT <form data-autosubmit>   submits (GET) whenever a control changes
 *  SHARE      <button data-share data-title="…" data-url="/events/e_1">   Web Share or copy link
 *  COPY       <button data-copy="https://…" data-copy-toast="Invite link copied">
 *  INSERT     <button data-insert="Still available?" data-target="msg-input">  quick replies
 *  PREVIEW    <input type="file" data-preview="flyer-box">   shows the chosen image as the box background
 *  RANGE      <div class="range-dual" data-range> two input[type=range] + [data-range-min]/[data-range-max] labels
 *  SCROLL     <div data-scroll-bottom>   scrolled to the bottom on load (message threads)
 *  REPORT     <button data-report="listing:l_fridge" data-report-title="Report listing">  shared report overlay
 *  BLOCK      <button data-block="u_dana" data-block-name="Dana L." data-block-next="/">   shared block confirm
 *  SAFETY     <button data-safety>   shared safety tips overlay
 *  TOGGLE     <button data-toggle="cmts-d-p_1">  shows/hides an inline element (desktop comments)
 */
(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  const csrf = () => {
    const m = document.cookie.match(/(?:^|;\s*)csrftoken=([^;]+)/);
    return m ? decodeURIComponent(m[1]) : ($("input[name=csrfmiddlewaretoken]") || {}).value || "";
  };
  const isDesk = () => window.matchMedia("(min-width: 768px)").matches;

  // ------------------------------------------------------------------ toasts
  const ICON_CHECK = '<i class="ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5 9-10"/></svg></i>';
  const ICON_X = '<i class="ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"><path d="M6 6l12 12M18 6 6 18"/></svg></i>';
  let toastTimer = null;
  function toast(text, opts) {
    if (!text) return;
    const el = $("#toast");
    if (!el) return;
    el.innerHTML = ((opts && opts.error) ? ICON_X : ICON_CHECK) + "<span></span>";
    el.querySelector("span").textContent = text;
    el.classList.toggle("d", isDesk());
    el.classList.toggle("m-nonav", !isDesk() && document.body.dataset.tabbar === "off");
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 2600);
  }

  // ------------------------------------------------------------------ overlays
  let current = null; // {el, trigger}
  let scrim = null;
  const FOCUSABLE = 'a[href],button:not([disabled]),input:not([disabled]):not([type=hidden]),select:not([disabled]),textarea:not([disabled]),[tabindex]:not([tabindex="-1"])';

  function kind(el) {
    if (el.classList.contains("sheet")) return "sheet";
    if (el.classList.contains("modal-scrim")) return "modal";
    return "drop";
  }

  function ensureScrim(sheet) {
    if (!scrim) {
      scrim = document.createElement("div");
      scrim.className = "scrim";
      scrim.hidden = true;
      scrim.addEventListener("click", () => close());
    }
    sheet.parentNode.insertBefore(scrim, sheet);
    return scrim;
  }

  function open(el, trigger) {
    if (!el) return;
    if (current && current.el === el) return;
    if (current) close();
    const k = kind(el);
    el.hidden = false;
    if (k === "sheet") ensureScrim(el).hidden = false;
    if (k !== "drop") {
      document.body.style.overflow = "hidden";
      el.setAttribute("role", el.getAttribute("role") || "dialog");
      el.setAttribute("aria-modal", "true");
    }
    if (k === "drop" && el.classList.contains("menu") && trigger) {
      const r = trigger.getBoundingClientRect();
      el.style.left = "12px";
      el.style.top = (r.bottom + 8) + "px";
      el.style.bottom = "auto";
    }
    if (trigger) trigger.setAttribute("aria-expanded", "true");
    current = { el, trigger };
    const first = k === "drop" ? null : $(FOCUSABLE, el.classList.contains("modal-scrim") ? $(".modal", el) || el : el);
    if (first) setTimeout(() => first.focus({ preventScroll: true }), 0);
    el.dispatchEvent(new CustomEvent("turma:open", { bubbles: true }));
  }

  function close(force) {
    if (!current) return;
    const { el, trigger } = current;
    const discard = el.dataset.dirtyConfirm;
    if (!force && discard && isDirty(el)) {
      current = null;
      el.hidden = true;
      open($("#" + discard), trigger);
      const go = $("[data-discard-go]", $("#" + discard));
      if (go) go.onclick = () => { resetDirty(el); close(true); };
      const keep = $("[data-keep-editing]", $("#" + discard));
      if (keep) keep.onclick = () => { close(true); open(el, trigger); };
      return;
    }
    el.hidden = true;
    if (scrim) scrim.hidden = true;
    document.body.style.overflow = "";
    if (trigger) {
      trigger.setAttribute("aria-expanded", "false");
      if (document.contains(trigger)) trigger.focus({ preventScroll: true });
    }
    current = null;
    el.dispatchEvent(new CustomEvent("turma:close", { bubbles: true }));
  }

  // Dirty tracking for forms (discard confirms).
  function snapshot(form) {
    return Array.from(new FormData(form).entries()).filter(([k]) => k !== "csrfmiddlewaretoken").map(([k, v]) => k + "=" + (v instanceof File ? v.name : v)).join("&");
  }
  function isDirty(root) {
    return $$("form[data-track]", root.tagName === "FORM" ? root.parentNode : root).concat(root.tagName === "FORM" ? [root] : [])
      .some((f) => f.dataset.initial !== undefined && snapshot(f) !== f.dataset.initial);
  }
  function resetDirty(root) {
    $$("form[data-track]", root).forEach((f) => { f.reset(); f.dataset.initial = snapshot(f); });
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && current) { e.preventDefault(); close(); return; }
    if (e.key === "Tab" && current && kind(current.el) !== "drop") {
      const box = current.el.classList.contains("modal-scrim") ? ($(".modal", current.el) || current.el) : current.el;
      const items = $$(FOCUSABLE, box).filter((x) => x.offsetParent !== null);
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1];
      if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
    if (e.key === "Enter" && e.target.matches && e.target.matches("[data-href]")) {
      window.location.href = e.target.dataset.href;
    }
  });

  // ------------------------------------------------------------------ click delegation
  document.addEventListener("click", (e) => {
    const t = e.target;
    let el;

    if ((el = t.closest("[data-report],[data-block],[data-safety]"))) {
      // Shared overlays live once per shell: m-report / d-report, m-block / d-block, m-safety / d-safety.
      e.preventDefault();
      e.stopPropagation();
      const p = isDesk() ? "d-" : "m-";
      if (el.dataset.report !== undefined) {
        const box = document.getElementById(p + "report");
        const [type, id] = (el.dataset.report || "problem:").split(":");
        $("[name=target_type]", box).value = type;
        $("[name=target_id]", box).value = id || "";
        const title = $("[data-report-title]", box);
        if (title) title.textContent = el.dataset.reportTitle || "Report";
        open(box, el);
      } else if (el.dataset.block !== undefined) {
        const box = document.getElementById(p + "block");
        $("form", box).action = "/people/" + el.dataset.block + "/block";
        $$("[data-block-name]", box).forEach((n) => { n.textContent = el.dataset.blockName || "this person"; });
        const nxt = $("[name=next]", box);
        if (nxt) nxt.value = el.dataset.blockNext || "/";
        open(box, el);
      } else {
        open(document.getElementById(p + "safety"), el);
      }
      return;
    }
    if ((el = t.closest("[data-toggle]"))) {
      e.preventDefault();
      const target = document.getElementById(el.dataset.toggle);
      if (target) { target.hidden = !target.hidden; el.setAttribute("aria-expanded", String(!target.hidden)); }
      return;
    }
    if ((el = t.closest("[data-open]"))) {
      e.preventDefault();
      e.stopPropagation();
      const target = document.getElementById(el.dataset.open);
      if (current && current.el === target) close(); else open(target, el);
      return;
    }
    if ((el = t.closest("[data-close]"))) {
      e.preventDefault();
      if (el.dataset.close) { if (current && current.el.id === el.dataset.close) close(); }
      else close();
      return;
    }
    // Modal scrim click (outside the panel) / dropdown outside click.
    if (current) {
      const k = kind(current.el);
      if (k === "modal" && t === current.el) { close(); return; }
      if (k === "drop" && !current.el.contains(t)) close();
    }

    if ((el = t.closest("[data-tab]"))) { switchTab(el); return; }
    if ((el = t.closest("[data-tab-go]"))) {
      e.preventDefault();
      const btn = $(`[data-tab="${el.dataset.tabGo}"]`);
      if (btn) switchTab(btn);
      return;
    }
    if ((el = t.closest("[data-f]")) && el.closest("[data-fscope]")) {
      const scope = el.closest("[data-fscope]");
      $$("[data-f]", scope).forEach((b) => b.classList.toggle("on", b === el));
      $$("[data-k]", scope).forEach((row) => { row.hidden = el.dataset.f !== "all" && row.dataset.k !== el.dataset.f; });
      return;
    }
    if ((el = t.closest(".chips[data-chips] .chip, [data-chips] > .chip"))) { e.preventDefault(); chipClick(el); return; }
    if ((el = t.closest("button.switch"))) { e.preventDefault(); switchClick(el); return; }
    if ((el = t.closest("button.chk[role=checkbox]"))) { e.preventDefault(); checkClick(el); return; }
    if ((el = t.closest("[data-stars] [data-v]"))) { e.preventDefault(); starClick(el); return; }
    if ((el = t.closest("[data-share]"))) { e.preventDefault(); share(el); return; }
    if ((el = t.closest("[data-copy]"))) { e.preventDefault(); copy(el.dataset.copy, el.dataset.copyToast || "Link copied"); return; }
    if ((el = t.closest("[data-insert]"))) {
      e.preventDefault();
      const input = document.getElementById(el.dataset.target);
      if (input) { input.value = el.dataset.insert; input.focus(); input.setSelectionRange(input.value.length, input.value.length); input.dispatchEvent(new Event("input", { bubbles: true })); }
      return;
    }
    if ((el = t.closest("a[data-toast]"))) { setTimeout(() => toast(el.dataset.toast), 50); }
    if ((el = t.closest("[data-discard]"))) {
      const form = document.getElementById(el.dataset.form);
      if (form && form.dataset.initial !== undefined && snapshot(form) !== form.dataset.initial) {
        e.preventDefault();
        const sheet = document.getElementById(el.dataset.discard);
        open(sheet, el);
        const go = $("[data-discard-go]", sheet);
        const href = el.getAttribute("href") || el.dataset.href || "/";
        if (go) go.onclick = (ev) => { ev.preventDefault(); form.dataset.initial = snapshot(form); window.location.href = href; };
        const keep = $("[data-keep-editing]", sheet);
        if (keep) keep.onclick = (ev) => { ev.preventDefault(); close(true); };
        return;
      }
      if (el.dataset.back !== undefined && history.length > 1 && document.referrer.startsWith(location.origin)) {
        e.preventDefault();
        history.back();
      }
      return;
    }
    if ((el = t.closest("[data-back]"))) {
      if (history.length > 1 && document.referrer.startsWith(location.origin)) { e.preventDefault(); history.back(); }
      return;
    }
    if ((el = t.closest("[data-href]"))) {
      if (t.closest("a,button,input,select,textarea,label,form,summary") && t.closest("a,button,input,select,textarea,label,form,summary") !== el) return;
      window.location.href = el.dataset.href;
    }
  });

  // ------------------------------------------------------------------ tabs
  function switchTab(btn) {
    const group = btn.closest("[data-tabs]");
    if (!group) return;
    $$("[data-tab]", group).forEach((b) => {
      const on = b === btn;
      b.classList.toggle("on", on);
      b.setAttribute("aria-selected", on ? "true" : "false");
      const panel = document.getElementById(b.dataset.tab);
      if (panel) panel.hidden = !on;
    });
    if (group.dataset.param) {
      const url = new URL(window.location.href);
      url.searchParams.set(group.dataset.param, btn.dataset.tabValue || btn.dataset.tab);
      history.replaceState(null, "", url);
    }
    group.dispatchEvent(new CustomEvent("turma:tab", { bubbles: true, detail: btn.dataset.tab }));
  }

  // ------------------------------------------------------------------ chips, switches, checks, stars
  function formOf(el) { return el.closest("form") || document; }

  function syncHidden(container, name, values) {
    const root = formOf(container);
    const holder = container.dataset.bind ? null : container;
    if (container.dataset.bind) {
      const input = $(`input[type=hidden][name="${container.dataset.bind}"]`, root);
      if (input) { input.value = values[0] || ""; input.dispatchEvent(new Event("change", { bubbles: true })); }
      refreshBound(root, container.dataset.bind);
      return;
    }
    $$(`input[type=hidden][data-chip-input="${name}"]`, holder).forEach((i) => i.remove());
    values.forEach((v) => {
      const i = document.createElement("input");
      i.type = "hidden"; i.name = name; i.value = v; i.dataset.chipInput = name;
      holder.appendChild(i);
    });
    container.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function chipClick(chip) {
    const group = chip.closest("[data-chips]");
    const mode = group.dataset.chips;
    const chips = $$(".chip", group).filter((c) => c.closest("[data-chips]") === group);
    if (mode === "multi") chip.classList.toggle("on");
    else if (mode === "single-x") { const was = chip.classList.contains("on"); chips.forEach((c) => c.classList.remove("on")); if (!was) chip.classList.add("on"); }
    else { chips.forEach((c) => c.classList.toggle("on", c === chip)); }
    chips.forEach((c) => c.setAttribute("aria-pressed", c.classList.contains("on") ? "true" : "false"));
    if (group.dataset.name || group.dataset.bind) syncHidden(group, group.dataset.name, chips.filter((c) => c.classList.contains("on")).map((c) => c.dataset.value));
    else group.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function initChips(root) {
    $$("[data-chips]", root).forEach((group) => {
      const chips = $$(".chip", group).filter((c) => c.closest("[data-chips]") === group);
      chips.forEach((c) => { if (c.tagName === "BUTTON" && !c.type) c.type = "button"; c.setAttribute("aria-pressed", c.classList.contains("on") ? "true" : "false"); });
      if (group.dataset.name && !group.dataset.bind) {
        $$(`input[type=hidden][data-chip-input]`, group).forEach((i) => i.remove());
        chips.filter((c) => c.classList.contains("on")).forEach((c) => {
          const i = document.createElement("input");
          i.type = "hidden"; i.name = group.dataset.name; i.value = c.dataset.value; i.dataset.chipInput = group.dataset.name;
          group.appendChild(i);
        });
      }
    });
  }

  function refreshBound(root, name) {
    const input = $(`input[type=hidden][name="${name}"]`, root);
    if (!input) return;
    $$(`[data-bind="${name}"]`, root).forEach((ctl) => {
      if (ctl.classList.contains("switch")) {
        const on = input.value === ctl.dataset.on;
        ctl.classList.toggle("on", on);
        ctl.setAttribute("aria-checked", on ? "true" : "false");
      } else if (ctl.dataset.chips !== undefined) {
        $$(".chip", ctl).forEach((c) => { const on = c.dataset.value === input.value; c.classList.toggle("on", on); c.setAttribute("aria-pressed", on ? "true" : "false"); });
      }
    });
  }

  function switchClick(sw) {
    if (sw.disabled) return;
    const on = !sw.classList.contains("on");
    if (sw.dataset.bind) {
      const root = formOf(sw);
      const input = $(`input[type=hidden][name="${sw.dataset.bind}"]`, root);
      if (input) { input.value = on ? sw.dataset.on : sw.dataset.off; input.dispatchEvent(new Event("change", { bubbles: true })); }
      refreshBound(root, sw.dataset.bind);
    } else {
      sw.classList.toggle("on", on);
      sw.setAttribute("aria-checked", on ? "true" : "false");
      if (sw.dataset.name) {
        let input = sw.nextElementSibling;
        if (!input || input.dataset.switchInput === undefined) {
          input = document.createElement("input");
          input.type = "hidden"; input.name = sw.dataset.name; input.dataset.switchInput = "";
          sw.after(input);
        }
        input.value = on ? "1" : "0";
        input.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
    sw.dispatchEvent(new CustomEvent("turma:switch", { bubbles: true, detail: on }));
    if (sw.dataset.group) {
      $$(`button.switch[data-group="${sw.dataset.group}"]`).forEach((o) => { if (o !== sw) { o.classList.toggle("on", on); o.setAttribute("aria-checked", on ? "true" : "false"); } });
    }
  }

  function initSwitches(root) {
    $$("button.switch", root).forEach((sw) => {
      if (!sw.type) sw.type = "button";
      sw.setAttribute("role", "switch");
      sw.setAttribute("aria-checked", sw.classList.contains("on") ? "true" : "false");
      if (sw.dataset.name && !sw.dataset.bind) {
        const next = sw.nextElementSibling;
        if (!next || next.dataset.switchInput === undefined) {
          const input = document.createElement("input");
          input.type = "hidden"; input.name = sw.dataset.name; input.value = sw.classList.contains("on") ? "1" : "0"; input.dataset.switchInput = "";
          sw.after(input);
        }
      }
    });
    $$("input[type=hidden]", root).forEach((i) => { if ($$(`[data-bind="${i.name}"]`, formOf(i)).length) refreshBound(formOf(i), i.name); });
  }

  function checkClick(box) {
    const on = !box.classList.contains("on");
    box.classList.toggle("on", on);
    box.setAttribute("aria-checked", on ? "true" : "false");
    const group = box.dataset.radio ? $$(`button.chk[data-radio="${box.dataset.radio}"]`, formOf(box)) : null;
    if (group && on) group.forEach((b) => { if (b !== box) { b.classList.remove("on"); b.setAttribute("aria-checked", "false"); } });
    if (group && !on && box.dataset.required !== undefined) { box.classList.add("on"); box.setAttribute("aria-checked", "true"); }
    syncCheckInputs(box);
    box.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function syncCheckInputs(box) {
    if (!box.dataset.name) return;
    const root = formOf(box);
    const boxes = $$(`button.chk[data-name="${box.dataset.name}"]`, root);
    $$(`input[type=hidden][data-chk-input="${box.dataset.name}"]`, root).forEach((i) => i.remove());
    const holder = root === document ? box.parentNode : root;
    boxes.filter((b) => b.classList.contains("on")).forEach((b) => {
      const i = document.createElement("input");
      i.type = "hidden"; i.name = b.dataset.name; i.value = b.dataset.value; i.dataset.chkInput = b.dataset.name;
      holder.appendChild(i);
    });
  }

  function initChecks(root) {
    const seen = new Map(); // form -> Set of group names already synced
    $$("button.chk[role=checkbox]", root).forEach((b) => {
      if (!b.type) b.type = "button";
      b.setAttribute("aria-checked", b.classList.contains("on") ? "true" : "false");
      const name = b.dataset.name;
      if (!name) return;
      const form = formOf(b);
      if (!seen.has(form)) seen.set(form, new Set());
      if (!seen.get(form).has(name)) { seen.get(form).add(name); syncCheckInputs(b); }
    });
  }

  function starClick(btn) {
    const box = btn.closest("[data-stars]");
    const v = +btn.dataset.v;
    $$("[data-v]", box).forEach((b) => { const on = +b.dataset.v <= v; b.classList.toggle("on", on); b.setAttribute("aria-pressed", on ? "true" : "false"); });
    const input = $(`input[name="${box.dataset.name || "stars"}"]`, formOf(box));
    if (input) input.value = String(v);
    const submit = $("button[type=submit]", formOf(box));
    if (submit) submit.disabled = false;
  }

  // ------------------------------------------------------------------ share / copy
  function copy(text, msg) {
    const done = () => toast(msg || "Link copied");
    if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(text).then(done, done);
    else {
      const ta = document.createElement("textarea");
      ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); } catch (_) { /* ignore */ }
      ta.remove(); done();
    }
  }
  function share(el) {
    const url = new URL(el.dataset.url || window.location.pathname, window.location.origin).href;
    const title = el.dataset.title || document.title;
    if (navigator.share) navigator.share({ title, url }).catch(() => {});
    else copy(url, "Link copied");
  }

  // ------------------------------------------------------------------ ajax forms
  async function send(form, submitter) {
    const fd = new FormData(form);
    if (submitter && submitter.name) fd.append(submitter.name, submitter.value);
    // getAttribute, not form.action: a field named "action" (e.g. the photo forms) shadows that property.
    const res = await fetch(form.getAttribute("action") || window.location.href, {
      method: "POST", body: fd, credentials: "same-origin",
      headers: { "X-Requested-With": "fetch", "X-CSRFToken": csrf() },
    });
    let data = {};
    try { data = await res.json(); } catch (_) { data = { ok: false, error: "Something went wrong. Try again." }; }
    if (!res.ok && data.ok === undefined) data.ok = false;
    return data;
  }

  function applyResult(data, form) {
    if (data.replace) Object.entries(data.replace).forEach(([sel, html]) => { $$(sel).forEach((n) => { n.outerHTML = html; }); });
    if (data.append) Object.entries(data.append).forEach(([sel, html]) => { $$(sel).forEach((n) => { n.insertAdjacentHTML("beforeend", html); }); });
    if (data.remove) data.remove.forEach((sel) => $$(sel).forEach((n) => n.remove()));
    initAll(document);
    if (form && form.dataset.closeOnSuccess !== undefined) close(true);
    if (data.toast) toast(data.toast);
    if (data.open) setTimeout(() => open(document.getElementById(data.open), null), 0);
    if (data.redirect) { setTimeout(() => { window.location.href = data.redirect; }, data.toast ? 350 : 0); return; }
    if (data.reload || (form && form.dataset.reload !== undefined)) setTimeout(() => window.location.reload(), data.toast ? 450 : 0);
  }

  document.addEventListener("submit", async (e) => {
    const form = e.target;
    if (form.dataset.confirm && !form.dataset.confirmed) {
      e.preventDefault();
      const sheet = document.getElementById(form.dataset.confirm);
      if (form.dataset.confirmName) $$("[data-confirm-name]", sheet).forEach((n) => { n.textContent = form.dataset.confirmName; });
      open(sheet, e.submitter || form);
      const go = $("[data-confirm-go]", sheet);
      if (go) go.onclick = (ev) => {
        ev.preventDefault();
        form.dataset.confirmed = "1";
        close(true);
        if (form.requestSubmit) form.requestSubmit(e.submitter || undefined); else form.submit();
        setTimeout(() => { delete form.dataset.confirmed; }, 0);
      };
      return;
    }
    if (form.dataset.ajax === undefined) {
      if (form.dataset.track !== undefined) form.dataset.initial = snapshot(form);
      return;
    }
    e.preventDefault();
    e.stopPropagation();
    const mode = form.dataset.ajax;
    const btn = e.submitter || $("button[type=submit],button:not([type])", form);
    let revert = null;
    if (mode === "like" && btn) {
      const b = btn.querySelector("b");
      const was = btn.classList.contains("liked");
      btn.classList.toggle("liked", !was);
      btn.setAttribute("aria-pressed", String(!was));
      if (b) b.textContent = String((+b.textContent || 0) + (was ? -1 : 1));
      revert = () => { btn.classList.toggle("liked", was); btn.setAttribute("aria-pressed", String(was)); if (b) b.textContent = String((+b.textContent || 0) + (was ? 1 : -1)); };
    } else if ((mode === "save" || mode === "toggle") && btn) {
      const cls = form.dataset.toggleClass || "on";
      const was = btn.classList.contains(cls) || btn.getAttribute("aria-pressed") === "true";
      btn.classList.toggle(cls, !was);
      btn.setAttribute("aria-pressed", String(!was));
      revert = () => { btn.classList.toggle(cls, was); btn.setAttribute("aria-pressed", String(was)); };
    } else if (btn) {
      btn.disabled = true;
      btn.setAttribute("aria-busy", "true");
    }
    try {
      const data = await send(form, e.submitter);
      if (!data.ok) {
        if (revert) revert();
        toast(data.error || form.querySelector("[name=_err]")?.value || "Couldn’t save. Try again.", { error: true });
        form.dispatchEvent(new CustomEvent("turma:error", { bubbles: true, detail: data }));
      } else {
        if (form.dataset.reset !== undefined) form.reset();
        form.dispatchEvent(new CustomEvent("turma:done", { bubbles: true, detail: data }));
        applyResult(data, form);
      }
    } catch (_) {
      if (revert) revert();
      toast(form.querySelector("[name=_err]")?.value || "Couldn’t save. Check your connection and try again.", { error: true });
      form.dispatchEvent(new CustomEvent("turma:error", { bubbles: true }));
    } finally {
      if (btn && !revert && document.contains(btn)) { btn.disabled = false; btn.removeAttribute("aria-busy"); }
    }
  });

  // Like/save/RSVP buttons inside clickable cards must not open the card.
  document.addEventListener("click", (e) => {
    const f = e.target.closest("form[data-stop], [data-stop]");
    if (f && e.target.closest("button,a,input,label,select")) e.stopPropagation();
  }, true);

  // ------------------------------------------------------------------ infinite lists
  function initInfinite(root) {
    $$("[data-infinite]", root).forEach((list) => {
      if (list.dataset.bound) return;
      list.dataset.bound = "1";
      const loader = $(".loader", list.parentNode) || list.nextElementSibling;
      let busy = false;
      const more = async () => {
        if (busy || !list.dataset.next) return;
        busy = true;
        const skel = document.createElement("div");
        skel.className = "skel";
        skel.style.minHeight = (list.dataset.skel || "220") + "px";
        list.appendChild(skel);
        const started = Date.now();
        try {
          const res = await fetch(list.dataset.next, { headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
          const data = await res.json();
          await new Promise((r) => setTimeout(r, Math.max(0, 500 - (Date.now() - started))));
          skel.remove();
          if (!res.ok || data.ok === false) throw new Error("load");
          list.insertAdjacentHTML("beforeend", data.html || "");
          list.dataset.next = data.next || "";
          initAll(list);
          if (!data.next && loader) loader.textContent = list.dataset.end || "You’re all caught up.";
        } catch (_) {
          skel.remove();
          if (loader) loader.textContent = "Couldn’t load more. Scroll to retry.";
        } finally {
          busy = false;
        }
      };
      if (!list.dataset.next && loader) loader.textContent = list.dataset.end || "You’re all caught up.";
      if (loader && "IntersectionObserver" in window) {
        new IntersectionObserver((es) => es.forEach((en) => { if (en.isIntersecting) more(); }), { rootMargin: "300px" }).observe(loader);
      }
    });
  }

  // ------------------------------------------------------------------ live counts / autosubmit
  function initForms(root) {
    $$("form[data-track]", root).forEach((f) => { if (f.dataset.initial === undefined) f.dataset.initial = snapshot(f); });
    $$("form[data-count-url]", root).forEach((f) => {
      if (f.dataset.countBound) return;
      f.dataset.countBound = "1";
      const update = async () => {
        const q = new URLSearchParams(new FormData(f));
        q.delete("csrfmiddlewaretoken");
        try {
          const res = await fetch(f.dataset.countUrl + "?" + q.toString(), { headers: { "X-Requested-With": "fetch" } });
          const data = await res.json();
          $$("[data-count-label]", f).forEach((el) => { el.textContent = el.dataset.countLabel.replace("{n}", data.count); });
        } catch (_) { /* keep last count */ }
      };
      f.addEventListener("change", update);
      f.addEventListener("input", update);
    });
    $$("form[data-autosubmit]", root).forEach((f) => {
      if (f.dataset.autoBound) return;
      f.dataset.autoBound = "1";
      let t = null;
      const go = () => { clearTimeout(t); t = setTimeout(() => f.requestSubmit ? f.requestSubmit() : f.submit(), 150); };
      f.addEventListener("change", go);
    });
  }

  // ------------------------------------------------------------------ file previews & range sliders
  function initPreviews(root) {
    $$("input[type=file][data-preview]", root).forEach((input) => {
      if (input.dataset.bound) return;
      input.dataset.bound = "1";
      input.addEventListener("change", () => {
        const box = document.getElementById(input.dataset.preview);
        const file = input.files && input.files[0];
        if (!box || !file) return;
        const max = +(input.dataset.maxMb || 5) * 1024 * 1024;
        if (file.size > max) { toast(`Images can be up to ${input.dataset.maxMb || 5} MB.`, { error: true }); input.value = ""; return; }
        const url = URL.createObjectURL(file);
        if (input.multiple) {
          const strip = document.getElementById(input.dataset.thumbs);
          if (strip) {
            strip.innerHTML = "";
            Array.from(input.files).slice(0, 6).forEach((f) => {
              const img = document.createElement("img");
              img.src = URL.createObjectURL(f); img.alt = ""; img.style.cssText = "width:64px;height:64px;object-fit:cover;border-radius:10px";
              strip.appendChild(img);
            });
            strip.hidden = false;
          }
        }
        let img = box.querySelector("img.photo");
        if (!img) { img = document.createElement("img"); img.className = "photo"; img.alt = ""; box.prepend(img); }
        img.src = url;
        box.classList.add("has-photo");
        $$("[data-preview-hide]", box).forEach((n) => { n.hidden = true; });
        $$("[data-preview-show]", box).forEach((n) => { n.hidden = false; });
      });
    });
  }

  function initRanges(root) {
    $$("[data-range]", root).forEach((box) => {
      if (box.dataset.bound) return;
      box.dataset.bound = "1";
      const [a, b] = $$("input[type=range]", box);
      const bar = $(".range", box);
      const scope = box.closest("form") || box.parentNode;
      const paint = () => {
        let lo = +a.value, hi = +b.value;
        if (lo > hi) { [lo, hi] = [hi, lo]; }
        const max = +a.max || 500;
        const p1 = (lo / max) * 100, p2 = (hi / max) * 100;
        if (bar) bar.style.background = `linear-gradient(90deg,var(--line) 0 ${p1}%,var(--accent) ${p1}% ${p2}%,var(--line) ${p2}%)`;
        $$("[data-range-min]", scope).forEach((n) => { n.textContent = "$" + lo; });
        $$("[data-range-max]", scope).forEach((n) => { n.textContent = "$" + hi; });
      };
      [a, b].forEach((i) => i.addEventListener("input", paint));
      paint();
    });
  }

  // ------------------------------------------------------------------ init
  function initAll(root) {
    initChips(root);
    initSwitches(root);
    initChecks(root);
    initForms(root);
    initInfinite(root);
    initPreviews(root);
    initRanges(root);
    $$("[data-scroll-bottom]", root).forEach((el) => { el.scrollTop = el.scrollHeight; window.scrollTo(0, document.body.scrollHeight); });
  }

  document.addEventListener("DOMContentLoaded", () => {
    initAll(document);
    // Server-side messages → toast.
    const box = $("#server-toasts");
    if (box) {
      try {
        const list = JSON.parse(box.textContent || "[]");
        const last = list[list.length - 1];
        if (last) toast(last.text, { error: last.level === "error" });
      } catch (_) { /* ignore */ }
    }
    const auto = $$("[data-open-on-load]").filter((el) => el.offsetParent !== null || el.closest(isDesk() ? ".d-shell" : ".m-shell") || el.closest(".lp"));
    if (auto[0]) open(auto[0], null);
    // Notifications: opening marks all as seen and clears the bell dots.
    $$(".notif-panel").forEach((panel) => panel.addEventListener("turma:open", () => {
      $$(".bell-dot").forEach((d) => d.remove());
      fetch("/notifications/seen", { method: "POST", headers: { "X-CSRFToken": csrf(), "X-Requested-With": "fetch" }, credentials: "same-origin" });
    }));
    // Message dock: remember open/closed for the session.
    const dock = $(".dock-panel");
    if (dock) {
      try { if (sessionStorage.getItem("turma:dock") === "open") dock.hidden = false; } catch (_) { /* storage blocked */ }
      $$("[data-dock]").forEach((b) => b.addEventListener("click", () => {
        dock.hidden = !dock.hidden;
        $$("[data-dock]").forEach((x) => x.setAttribute("aria-expanded", String(!dock.hidden)));
        try { sessionStorage.setItem("turma:dock", dock.hidden ? "closed" : "open"); } catch (_) { /* storage blocked */ }
      }));
    }
  });

  window.addEventListener("pagehide", () => { if (current) close(true); });
  window.Turma = { toast, open: (id) => open(document.getElementById(id), null), close: () => close(true) };
})();
