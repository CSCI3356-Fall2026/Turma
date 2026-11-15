/* Events frontend. Loaded on every page.
 *  1. RSVP      redraw a card's button and count from the RSVP reply {state, going, waitlist_position}.
 *  2. Overlay   links marked data-ev-overlay open the create/edit form in an overlay (?overlay=1).
 *  3. When      month calendar + start time (+ optional end time) wheels in click-open pickers.
 *  4. Tags      selected / recently used / popular chips + search; max 3.
 *  5. Form      field errors, banner preview, delete confirm, where to go after saving. */
(function () {
  "use strict";

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

  // ================================================================== 1. RSVP
  var CHECK = '<span class="ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5 9-10"/></svg></span>';

  // Same markup as templates/events/_rsvp.html.
  function control(id, data, csrf, title, p) {
    var base = "/events/" + id + "/rsvp";
    var form = function (action, extra, button) {
      return '<form method="post" action="' + action + '" data-ajax data-rsvp' + extra + ">" + csrf + button + "</form>";
    };
    switch (data.state) {
      case "open":
        return form(base, "", '<button type="submit" class="ev-btn ev-btn-fill" aria-label="RSVP to ' + title + '">RSVP</button>');
      case "full":
        return form(base, "", '<button type="submit" class="ev-btn ev-btn-wait" aria-label="' + title + ' is full. Join the waitlist">Join waitlist</button>');
      case "going":
        return form(base + "/cancel", ' data-confirm="' + p + '-ev-cancel"',
          '<button type="submit" class="ev-btn ev-btn-line" aria-label="You’re going to ' + title + '. Cancel RSVP">' + CHECK + "Going</button>");
      case "waitlist":
        var n = data.waitlist_position ? " #" + data.waitlist_position : "";
        return form(base + "/cancel", ' data-confirm="' + p + '-ev-leave"',
          '<button type="submit" class="ev-btn ev-btn-waiting" aria-label="You’re on the waitlist for ' + title + '. Leave the waitlist">Waitlist' + n + "</button>");
      case "host":
        return '<a class="ev-btn ev-btn-line" href="/events/' + id + '/edit" data-ev-overlay aria-label="Edit ' + title + '">Edit</a>';
      default:
        return '<button type="button" class="ev-btn ev-btn-off" disabled aria-disabled="true">Ended</button>';
    }
  }

  function onRsvp(form, data) {
    var m = (form.getAttribute("action") || "").match(/\/events\/([^/]+)\/rsvp/);
    if (!m || !data.state) return;
    var id = m[1];
    var card = form.closest("[data-ev-card]");
    var nameEl = card && card.querySelector(".ev-name, .ev-title");
    var title = esc(nameEl ? nameEl.textContent.trim() : "this event");
    var csrfInput = form.querySelector("input[name=csrfmiddlewaretoken]");
    var csrf = csrfInput ? csrfInput.outerHTML : "";
    // The same event can be on the page twice (mobile + desktop shells): update every copy.
    $$('[data-ev-card] form[action^="/events/' + id + '/rsvp"]').forEach(function (f) {
      var c = f.closest("[data-ev-card]");
      var cap = c.getAttribute("data-cap");
      var count = c.querySelector("[data-ev-count]");
      if (count && typeof data.going === "number") count.textContent = (cap ? data.going + "/" + cap : data.going) + " going";
      var html = control(id, data, csrf, title, c.getAttribute("data-p") || "d");
      // turma.js re-enables the submit button right after this event; swap on the next tick.
      setTimeout(function () { if (document.contains(f)) f.outerHTML = html; }, 0);
    });
  }

  // ================================================================== 2. overlay
  var ov = null, lastFocus = null;

  function overlay() {
    if (ov) return ov;
    ov = document.createElement("div");
    ov.className = "ev-ov";
    ov.hidden = true;
    ov.innerHTML = '<div class="ev-ov-scrim" data-ev-close></div><div class="ev-ov-panel" role="dialog" aria-modal="true" aria-label="Event form"></div>';
    document.body.appendChild(ov);
    return ov;
  }

  function openForm(url) {
    if (window.Turma && window.Turma.close) window.Turma.close();
    lastFocus = document.activeElement;
    var sep = url.indexOf("?") === -1 ? "?" : "&";
    fetch(url + sep + "overlay=1", { credentials: "same-origin" })
      .then(function (res) { if (!res.ok) throw new Error(res.status); return res.text(); })
      .then(function (html) {
        var o = overlay();
        var panel = $(".ev-ov-panel", o);
        panel.innerHTML = html;
        o.hidden = false;
        document.documentElement.classList.add("ev-ov-open");
        initForms(panel);
        var first = $("[data-ev-first]", panel);
        if (first) first.focus({ preventScroll: true });
      })
      .catch(function () { window.location.href = url; });
  }

  function closeForm() {
    if (!ov || ov.hidden) return;
    ov.hidden = true;
    $(".ev-ov-panel", ov).innerHTML = "";
    document.documentElement.classList.remove("ev-ov-open");
    if (lastFocus && document.contains(lastFocus)) lastFocus.focus();
  }

  document.addEventListener("click", function (e) {
    var a = e.target.closest("[data-ev-overlay]");
    if (a && !(e.metaKey || e.ctrlKey || e.shiftKey || e.button === 1)) {
      e.preventDefault();
      openForm(a.getAttribute("href") || "/events/new");
      return;
    }
    if (e.target.closest("[data-ev-close]") && ov && ov.contains(e.target)) { closeForm(); return; }
    var ask = e.target.closest("[data-ev-delete-ask]");
    if (ask) { ask.hidden = true; $("[data-ev-delete-confirm]", ask.form).hidden = false; return; }
    var keep = e.target.closest("[data-ev-delete-keep]");
    if (keep) { $("[data-ev-delete-confirm]", keep.form).hidden = true; $("[data-ev-delete-ask]", keep.form).hidden = false; return; }
    var chip = e.target.closest("[data-tag-chip]");
    if (chip) toggleTag(chip);
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && ov && !ov.hidden) { e.preventDefault(); closeForm(); }
    if (e.key === "Tab" && ov && !ov.hidden) trapFocus(e);
  });

  function trapFocus(e) {
    var items = $$('a[href],button:not([disabled]),input:not([type=hidden]):not([tabindex="-1"]),select,textarea,[tabindex="0"]', $(".ev-ov-panel", ov))
      .filter(function (el) { return el.offsetParent !== null; });
    if (!items.length) return;
    var first = items[0], last = items[items.length - 1];
    if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
    else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
  }

  // ================================================================== 3. when: calendar + time wheels
  var ROW = 36;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var pad = function (n) { return String(n).padStart(2, "0"); };

  // Dates and times are wall-clock Boston times ("2025-10-24T19:00"). Do the arithmetic in UTC so the
  // browser's own time zone and daylight saving never shift them.
  function parse(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(s || "");
    return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0))) : null;
  }
  function ymd(d) { return d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate()); }
  function stamp(d) { return ymd(d) + "T" + pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes()); }
  function addMin(d, n) { return new Date(d.getTime() + n * 60000); }
  function dayLabel(d, today) {
    var day = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()); // ignore the time of day
    var diff = Math.round((day - today) / 86400000);
    if (diff === 0) return "Today";
    if (diff === 1) return "Tomorrow";
    var s = DAYS[d.getUTCDay()] + ", " + MONTHS[d.getUTCMonth()] + " " + d.getUTCDate();
    return d.getUTCFullYear() !== today.getUTCFullYear() ? s + ", " + d.getUTCFullYear() : s;
  }
  function clock(d) {
    var h = d.getUTCHours(), m = d.getUTCMinutes();
    return (h % 12 || 12) + ":" + pad(m) + " " + (h < 12 ? "AM" : "PM");
  }

  function buildWheel(el, options, value, onChange) {
    el.innerHTML = options.map(function (o, i) {
      return '<div class="ev-wheel-opt" role="option" data-i="' + i + '" aria-selected="false">' + esc(o.label) + "</div>";
    }).join("");
    el._opts = options;
    el._onChange = onChange;
    var idx = Math.max(0, options.findIndex(function (o) { return o.value === value; }));
    select(el, idx, false, true);
    var timer = null;
    el.addEventListener("scroll", function () {
      clearTimeout(timer);
      timer = setTimeout(function () {
        var i = Math.max(0, Math.min(el._opts.length - 1, Math.round(el.scrollTop / ROW)));
        if (i !== el._index) select(el, i, false, false, false);
      }, 90);
    });
    el.addEventListener("click", function (e) {
      var opt = e.target.closest(".ev-wheel-opt");
      if (opt) select(el, +opt.dataset.i, true, false, true);
    });
    el.addEventListener("keydown", function (e) {
      var step = { ArrowDown: 1, ArrowUp: -1, PageDown: 7, PageUp: -7 }[e.key];
      if (e.key === "Home") step = -el._index;
      if (e.key === "End") step = el._opts.length - 1 - el._index;
      if (step === undefined) return;
      e.preventDefault();
      select(el, Math.max(0, Math.min(el._opts.length - 1, el._index + step)), true, false, true);
    });
    // A wheel built while hidden (the other shell, a collapsed end time) can't scroll yet: line it
    // up once it becomes visible.
    if ("IntersectionObserver" in window) {
      new IntersectionObserver(function (entries) {
        entries.forEach(function (en) { if (en.isIntersecting) el.scrollTop = el._index * ROW; });
      }).observe(el);
    }
  }

  function select(el, i, smooth, silent, scroll) {
    el._index = i;
    $$(".ev-wheel-opt", el).forEach(function (o, j) {
      o.setAttribute("aria-selected", j === i ? "true" : "false");
      o.classList.toggle("on", j === i);
    });
    var opt = el.children[i];
    if (opt) el.setAttribute("aria-activedescendant", opt.id || (opt.id = "evw-" + Math.random().toString(36).slice(2, 9)));
    if (scroll !== false) el.scrollTo({ top: i * ROW, behavior: smooth ? "smooth" : "auto" });
    if (!silent && el._onChange) el._onChange(el._opts[i].value);
  }

  function setWheel(el, value) {
    var i = el._opts.findIndex(function (o) { return o.value === value; });
    if (i >= 0) select(el, i, true, true);
  }

  var HOURS = [12, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11].map(function (h) { return { value: h, label: String(h) }; });
  var AMPM = [{ value: "AM", label: "AM" }, { value: "PM", label: "PM" }];
  function minutes(extra) {
    var list = [];
    for (var m = 0; m < 60; m += 5) list.push(m);
    extra.forEach(function (x) { if (list.indexOf(x) === -1) list.push(x); });
    return list.sort(function (a, b) { return a - b; }).map(function (m) { return { value: m, label: pad(m) }; });
  }
  function parts(d) { var h = d.getUTCHours(); return { h: h % 12 || 12, m: d.getUTCMinutes(), a: h < 12 ? "AM" : "PM" }; }
  function to24(h, a) { return (h % 12) + (a === "PM" ? 12 : 0); }

  var MONTHS_LONG = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December"];
  var DAYS_LONG = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

  function initWhen(fs) {
    if (fs._ready) return;
    fs._ready = true;
    var today = parse(fs.dataset.today);
    var minDay = parse(fs.dataset.firstDay);
    var maxDay = new Date(minDay.getTime() + ((+fs.dataset.days || 366) - 1) * 86400000);
    var start = parse(fs.dataset.start);
    var end = parse(fs.dataset.end);
    var state = { date: ymd(start), sh: parts(start).h, sm: parts(start).m, sa: parts(start).a,
                  eh: parts(end).h, em: parts(end).m, ea: parts(end).a };
    var toggle = $("[data-end-toggle]", fs);
    var endSlot = $("[data-end-wheels]", fs);
    var startIn = $("[data-when-start]", fs), endIn = $("[data-when-end]", fs);
    var summary = $("[data-when-summary]", fs);
    var w = function (k) { return $('[data-wheel="' + k + '"]', fs); };

    function compute() {
      var s = addMin(parse(state.date), to24(state.sh, state.sa) * 60 + state.sm);
      var e;
      if (toggle.checked) {
        e = addMin(parse(state.date), to24(state.eh, state.ea) * 60 + state.em);
        if (e <= s) e = addMin(e, 24 * 60); // an end time before the start means the next day
      } else {
        e = addMin(s, 60);
      }
      startIn.value = stamp(s);
      endIn.value = stamp(e);
      $('[data-time-text="start"]', fs).textContent = clock(s);
      $('[data-time-text="end"]', fs).textContent = clock(e) + (ymd(e) !== ymd(s) ? " (next day)" : "");
      summary.textContent = dayLabel(s, today) + " · " + clock(s) + " – " + clock(e) + (ymd(e) !== ymd(s) ? " (next day)" : "") +
        (toggle.checked ? "" : " · 1 hour");
    }
    function syncEnd() { // end = start + 1 hour
      var e = parts(addMin(parse(state.date), to24(state.sh, state.sa) * 60 + state.sm + 60));
      state.eh = e.h; state.em = e.m; state.ea = e.a;
      ["eh", "em", "ea"].forEach(function (k) { if (w(k)._opts) setWheel(w(k), state[k]); });
    }
    function set(k) { return function (v) { state[k] = v; if (!toggle.checked) syncEnd(); compute(); }; }

    // ---------------------------------------------------------------- calendar
    var cal = $("[data-cal]", fs);
    var grid = $("[data-cal-days]", cal);
    var view = parse(state.date.slice(0, 7) + "-01");

    function monthStart(d) { return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), 1)); }
    function shiftMonth(d, n) { return new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + n, 1)); }
    function inRange(d) { return d >= minDay && d <= maxDay; }

    function renderCal(focusDay) {
      $("[data-cal-title]", cal).textContent = MONTHS_LONG[view.getUTCMonth()] + " " + view.getUTCFullYear();
      $("[data-cal-prev]", cal).disabled = monthStart(minDay) >= view;
      $("[data-cal-next]", cal).disabled = shiftMonth(view, 1) > maxDay;
      var html = "", lead = view.getUTCDay();
      for (var i = 0; i < lead; i++) html += '<span class="ev-cal-blank"></span>';
      var n = new Date(Date.UTC(view.getUTCFullYear(), view.getUTCMonth() + 1, 0)).getUTCDate();
      var sel = state.date, todayS = ymd(today);
      var tabDay = sel.slice(0, 7) === ymd(view).slice(0, 7) ? sel : null;
      for (var d = 1; d <= n; d++) {
        var day = new Date(Date.UTC(view.getUTCFullYear(), view.getUTCMonth(), d));
        var v = ymd(day), ok = inRange(day);
        if (!tabDay && ok) tabDay = v;
        html += '<button type="button" class="ev-cal-day' + (v === sel ? " on" : "") + (v === todayS ? " today" : "") + '"' +
          ' data-day="' + v + '" aria-pressed="' + (v === sel) + '" aria-label="' + DAYS_LONG[day.getUTCDay()] + ", " +
          MONTHS_LONG[day.getUTCMonth()] + " " + d + (v === todayS ? " (today)" : "") + '"' +
          (ok ? "" : " disabled") + ' tabindex="-1">' + d + "</button>";
      }
      grid.innerHTML = html;
      var t = $('[data-day="' + (focusDay || tabDay) + '"]', grid) || $(".ev-cal-day:not([disabled])", grid);
      if (t) { t.tabIndex = 0; if (focusDay) t.focus(); }
    }

    cal.addEventListener("click", function (e) {
      if (e.target.closest("[data-cal-prev]")) { view = shiftMonth(view, -1); renderCal(); return; }
      if (e.target.closest("[data-cal-next]")) { view = shiftMonth(view, 1); renderCal(); return; }
      var b = e.target.closest("[data-day]");
      if (b && !b.disabled) { state.date = b.dataset.day; renderCal(state.date); compute(); }
    });
    grid.addEventListener("keydown", function (e) {
      var b = e.target.closest("[data-day]");
      var step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
      if (!b || step === undefined) return;
      e.preventDefault();
      var next = new Date(parse(b.dataset.day).getTime() + step * 86400000);
      if (!inRange(next)) return;
      if (monthStart(next).getTime() !== view.getTime()) view = monthStart(next);
      renderCal(ymd(next));
    });
    renderCal();

    // ---------------------------------------------------------------- time pickers
    buildWheel(w("sh"), HOURS, state.sh, set("sh"));
    buildWheel(w("sm"), minutes([state.sm, state.em]), state.sm, set("sm"));
    buildWheel(w("sa"), AMPM, state.sa, set("sa"));
    buildWheel(w("eh"), HOURS, state.eh, function (v) { state.eh = v; compute(); });
    buildWheel(w("em"), minutes([state.sm, state.em]), state.em, function (v) { state.em = v; compute(); });
    buildWheel(w("ea"), AMPM, state.ea, function (v) { state.ea = v; compute(); });

    function setOff(off) {
      if (off) { endSlot.setAttribute("data-off", ""); closePops(fs); }
      else endSlot.removeAttribute("data-off");
      $("button", endSlot).tabIndex = off ? -1 : 0;
      endSlot.setAttribute("aria-hidden", off ? "true" : "false");
    }
    toggle.addEventListener("change", function () {
      setOff(!toggle.checked);
      if (toggle.checked) syncEnd();
      compute();
    });
    setOff(!toggle.checked);
    compute();
  }

  // Time popovers: open on click; close with Done, Escape or a click elsewhere.
  function closePops(root, except) {
    $$("[data-time-pop]", root).forEach(function (pop) {
      if (pop === except || pop.hidden) return;
      pop.hidden = true;
      var btn = $('[data-time-btn="' + pop.dataset.timePop + '"]', pop.closest("[data-when]"));
      if (btn) btn.setAttribute("aria-expanded", "false");
    });
  }
  function openPop(btn) {
    var fs = btn.closest("[data-when]");
    var pop = $('[data-time-pop="' + btn.dataset.timeBtn + '"]', fs);
    closePops(document, pop);
    var open = pop.hidden;
    pop.hidden = !open;
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    if (open) {
      $$(".ev-wheel", pop).forEach(function (wh) { wh.scrollTop = wh._index * ROW; });
      var first = $(".ev-wheel", pop);
      if (first) first.focus({ preventScroll: true });
    }
  }
  document.addEventListener("click", function (e) {
    var btn = e.target.closest("[data-time-btn]");
    if (btn) { openPop(btn); return; }
    var done = e.target.closest("[data-time-done]");
    if (done) {
      var pop = done.closest("[data-time-pop]");
      closePops(document);
      var b = $('[data-time-btn="' + pop.dataset.timePop + '"]', pop.closest("[data-when]"));
      if (b) b.focus();
      return;
    }
    if (!e.target.closest("[data-time-pop]")) closePops(document);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key !== "Escape") return;
    var pop = $$("[data-time-pop]").filter(function (p) { return !p.hidden; })[0];
    if (!pop) return;
    e.preventDefault();
    e.stopImmediatePropagation(); // close the time picker, not the whole form
    closePops(document);
    var b = $('[data-time-btn="' + pop.dataset.timePop + '"]', pop.closest("[data-when]"));
    if (b) b.focus();
  }, true);

  // ================================================================== 4. tags
  var MAX_TAGS = 3;

  function pickerOf(el) { return el.closest("[data-tag-picker]"); }
  function boxFor(picker, tag) {
    return $$('input[name="tags"]', picker).filter(function (b) { return b.value === tag; })[0];
  }

  function toggleTag(chip) {
    var picker = pickerOf(chip);
    var box = picker && boxFor(picker, chip.getAttribute("data-tag-chip"));
    if (!box) return;
    var on = $$('input[name="tags"]:checked', picker).length;
    if (!box.checked && on >= MAX_TAGS) {
      if (window.Turma) window.Turma.toast("Pick up to 3 tags. Remove one first.", { error: true });
      return;
    }
    box.checked = !box.checked;
    syncTags(picker);
  }

  function syncTags(picker) {
    var checked = $$('input[name="tags"]:checked', picker).map(function (b) { return b.value; });
    $$("[data-tag-chip]", picker).forEach(function (c) {
      var on = checked.indexOf(c.getAttribute("data-tag-chip")) !== -1;
      c.classList.toggle("on", on);
      c.setAttribute("aria-pressed", on ? "true" : "false");
    });
    var sel = $("[data-tag-selected]", picker);
    sel.innerHTML = checked.map(function (t) {
      return '<button type="button" class="ev-chip on" data-tag-chip="' + esc(t) + '" aria-label="Remove ' + esc(t) + '">' + esc(t) +
        '<span class="ev-chip-x" aria-hidden="true">×</span></button>';
    }).join("");
    $("[data-tag-selected-row]", picker).hidden = !checked.length;
    picker.classList.toggle("is-full", checked.length >= MAX_TAGS);
    var count = $("[data-tag-count]", picker);
    if (count) count.textContent = checked.length + "/" + MAX_TAGS;
  }

  function searchTags(input) {
    var picker = pickerOf(input);
    var q = input.value.trim().toLowerCase();
    var box = $("[data-tag-results]", picker);
    box.hidden = !q;
    var shown = 0;
    $$("[data-tag-result]", picker).forEach(function (c) {
      var hit = q && c.textContent.toLowerCase().indexOf(q) !== -1 && shown < 12;
      c.hidden = !hit;
      if (hit) shown++;
    });
    $("[data-tag-none]", picker).hidden = !q || shown > 0;
  }

  // ================================================================== 5. form
  function initForms(root) {
    $$("[data-tag-picker]", root).forEach(syncTags);
    $$("[data-when]", root).forEach(initWhen);
  }

  function clearErrors(form) {
    $$("[data-err]", form).forEach(function (el) { el.hidden = true; el.textContent = ""; });
    $$("[aria-invalid]", form).forEach(function (el) { el.removeAttribute("aria-invalid"); });
  }

  function showErrors(form, errors) {
    var first = null;
    Object.keys(errors || {}).forEach(function (field) {
      var el = $('[data-err="' + field + '"]', form);
      if (!el) return;
      el.textContent = errors[field];
      el.hidden = false;
      var wrap = el.closest("label, fieldset, .ev-flyer");
      var target = wrap && $("input:not([type=hidden]), textarea, select", wrap);
      if (target) target.setAttribute("aria-invalid", "true");
      if (!first) first = wrap;
    });
    if (first) first.scrollIntoView({ block: "center", behavior: "smooth" });
  }

  document.addEventListener("input", function (e) {
    if (e.target.matches("[data-tag-search]")) searchTags(e.target);
  });

  document.addEventListener("change", function (e) {
    var t = e.target;
    if (t.matches("[data-flyer-input]") && t.files && t.files[0]) {
      var img = $("[data-flyer-preview]", t.closest(".ev-flyer"));
      if (img) img.src = URL.createObjectURL(t.files[0]);
    }
  });

  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (f.matches && f.matches("form[data-ev-form]")) clearErrors(f);
  }, true);

  document.addEventListener("turma:done", function (e) {
    var form = e.target;
    if (!form.matches) return;
    var data = e.detail || {};
    if (form.matches("form[data-rsvp]")) return onRsvp(form, data);
    if (!form.matches("form[data-ev-form]")) return;
    var kind = form.getAttribute("data-ev-form");
    var here = window.location.pathname;
    setTimeout(function () {
      if (kind === "create" && data.event_id) window.location.href = "/events/" + data.event_id;
      else if (kind === "delete") {
        // Leave the deleted event's own page; anywhere else, just refresh the list.
        if (/^\/events\/[^/]+/.test(here) && here !== "/events/new") window.location.href = "/events?tab=hosting";
        else window.location.reload();
      }
      else if (/\/edit$/.test(here)) window.location.href = here.replace(/\/edit$/, "");
      else window.location.reload();
    }, 400);
  });

  document.addEventListener("turma:error", function (e) {
    var form = e.target;
    if (form.matches && form.matches("form[data-ev-form]") && e.detail) showErrors(form, e.detail.errors);
  });

  function boot() { initForms(document); }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
