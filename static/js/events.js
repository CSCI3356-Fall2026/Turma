/* Events frontend. Loaded on every page.
 *  1. RSVP      redraw a card's button and count from the RSVP reply {state, going, waitlist_position}.
 *  2. Overlay   links marked data-ev-overlay open the create/edit form in an overlay (?overlay=1).
 *  3. When      native date / start time (+ optional end time) fields → hidden start/end fields.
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

  // ================================================================== 3. when: native date + time fields
  // The fields hold wall-clock Boston times; do date arithmetic in UTC so the browser's own time zone
  // and daylight saving never shift them. Rules (also enforced in events.services.validate_event):
  // start by 10:30 PM, end after the start on the same day, 1 hour long unless an end time is set.
  var LATEST_START = 22 * 60 + 30;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  var DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
  var pad = function (n) { return String(n).padStart(2, "0"); };

  function parse(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}):(\d{2}))?/.exec(s || "");
    return m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +(m[4] || 0), +(m[5] || 0))) : null;
  }
  function stamp(d) {
    return d.getUTCFullYear() + "-" + pad(d.getUTCMonth() + 1) + "-" + pad(d.getUTCDate()) + "T" + pad(d.getUTCHours()) + ":" + pad(d.getUTCMinutes());
  }
  function mins(t) { var m = /^(\d{2}):(\d{2})/.exec(t || ""); return m ? +m[1] * 60 + +m[2] : null; }
  function hhmm(n) { return pad(Math.floor(n / 60)) + ":" + pad(n % 60); }
  function dayLabel(d, today) {
    var diff = Math.round((d - today) / 86400000);
    if (diff === 0) return "Today";
    if (diff === 1) return "Tomorrow";
    var s = DAYS[d.getUTCDay()] + ", " + MONTHS[d.getUTCMonth()] + " " + d.getUTCDate();
    return d.getUTCFullYear() !== today.getUTCFullYear() ? s + ", " + d.getUTCFullYear() : s;
  }
  function clock(n) { var h = Math.floor(n / 60), m = n % 60; return (h % 12 || 12) + ":" + pad(m) + " " + (h < 12 ? "AM" : "PM"); }

  function updateWhen(fs, changed) {
    var today = parse(fs.dataset.today);
    var dateIn = $("[data-when-date]", fs);
    var startT = $('[data-when-time="start"]', fs), endT = $('[data-when-time="end"]', fs);
    var toggle = $("[data-end-toggle]", fs), slot = $("[data-end-slot]", fs);
    var hint = $("[data-when-hint]", fs), summary = $("[data-when-summary]", fs);
    var problem = "";

    var s = mins(startT.value);
    if (s !== null && s > LATEST_START) {
      s = LATEST_START;
      startT.value = hhmm(s);
      fs._tooLate = true;    // keep the note until they pick another start time
    } else if (changed === startT && s !== LATEST_START) {
      fs._tooLate = false;
    }
    if (fs._tooLate) problem = "Events can start at 10:30 PM at the latest.";
    var on = toggle.checked;
    if (slot.hasAttribute("data-off") === on) {   // the switch changed: show or empty the Ends slot
      if (on) slot.removeAttribute("data-off"); else slot.setAttribute("data-off", "");
      endT.tabIndex = on ? 0 : -1;
      if (on && changed === toggle && s !== null) endT.value = hhmm(Math.min(s + 60, 23 * 60 + 55));
    }
    if (!on && s !== null) endT.value = hhmm(s + 60);   // ≤ 11:30 PM, so always the same day
    var e = mins(endT.value);
    if (on && s !== null && e !== null && e <= s) {
      problem = problem || "The end time must be after the start. Events end the same day they start.";
      endT.setAttribute("aria-invalid", "true");
    } else {
      endT.removeAttribute("aria-invalid");
    }

    var day = parse(dateIn.value);
    if (day && s !== null) {
      $("[data-when-start]", fs).value = stamp(new Date(day.getTime() + s * 60000));
      if (e !== null) $("[data-when-end]", fs).value = stamp(new Date(day.getTime() + e * 60000));
      summary.textContent = dayLabel(day, today) + " · " + clock(s) + (e !== null ? " – " + clock(e) : "") + (on ? "" : " · 1 hour");
    } else {
      summary.textContent = "";
    }
    hint.textContent = problem;
    hint.hidden = !problem;
  }

  function initWhen(fs) { if (!fs._ready) { fs._ready = true; updateWhen(fs, null); } }

  document.addEventListener("change", function (e) {
    var fs = e.target.closest && e.target.closest("[data-when]");
    if (fs) updateWhen(fs, e.target);
  });
  document.addEventListener("input", function (e) {
    var fs = e.target.closest && e.target.closest("[data-when]");
    if (fs && e.target.matches("[data-when-date], [data-when-time]")) updateWhen(fs, e.target);
  });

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
    // Selected tags show once, in Selected: hide them from the suggestion rows, and hide a row
    // that has nothing left to suggest (#29).
    $$("[data-tag-suggest]", picker).forEach(function (row) {
      var left = 0;
      $$("[data-tag-chip]", row).forEach(function (c) {
        c.hidden = checked.indexOf(c.getAttribute("data-tag-chip")) !== -1;
        if (!c.hidden) left += 1;
      });
      row.hidden = !left;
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
    if (t.matches('[data-post-as] input[name="host"]')) {
      // "Club members" only makes sense when posting as a club.
      var form = t.form, asClub = !!t.value;
      $$("[data-members-only]", form).forEach(function (row) {
        row.hidden = !asClub;
        var radio = $("input", row);
        if (!asClub && radio.checked) $('input[name="visibility"][value="public"]', form).checked = true;
      });
    }
    if (t.matches("[data-flyer-input]") && t.files && t.files[0]) {
      var box = t.closest(".ev-flyer"), img = $("[data-flyer-preview]", box), none = $("[data-flyer-none]", box);
      if (img) { img.src = URL.createObjectURL(t.files[0]); img.hidden = false; }
      if (none) none.hidden = true;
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
