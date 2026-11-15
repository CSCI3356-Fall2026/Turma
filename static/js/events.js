/* Events frontend. Loaded on every page (event cards also appear on profiles).
 *  1. RSVP: after an RSVP form posts (turma.js sends it with fetch), redraw that card's button and
 *     going count from the JSON reply {state, going, spots_left, waitlist_position}.
 *  2. Event form: field errors, 3-tag limit, banner preview, and where to go after saving. */
(function () {
  "use strict";

  // ------------------------------------------------------------------ 1. RSVP
  var CHECK = '<span class="ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5 9-10"/></svg></span>';

  function esc(s) {
    return String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }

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
        return '<a class="ev-btn ev-btn-line" href="/events/' + id + '/edit" aria-label="Edit ' + title + '">Edit</a>';
      default:
        return '<button type="button" class="ev-btn ev-btn-off" disabled aria-disabled="true">Ended</button>';
    }
  }

  function onRsvp(form, data) {
    var card = form.closest("[data-ev-card]");
    var m = (form.getAttribute("action") || "").match(/\/events\/([^/]+)\/rsvp/);
    if (!card || !m || !data.state) return;
    var id = m[1];
    var nameEl = card.querySelector(".ev-name, .ev-title");
    var title = esc(nameEl ? nameEl.textContent.trim() : "this event");
    var cap = card.getAttribute("data-cap");
    var p = card.getAttribute("data-p") || "d";
    var csrfInput = form.querySelector("input[name=csrfmiddlewaretoken]");
    var csrf = csrfInput ? csrfInput.outerHTML : "";

    // The same event can be on the page twice (mobile + desktop shells): update every copy.
    document.querySelectorAll('[data-ev-card] form[action^="/events/' + id + '/rsvp"]').forEach(function (f) {
      var c = f.closest("[data-ev-card]");
      var count = c.querySelector("[data-ev-count]");
      if (count && typeof data.going === "number") count.textContent = (cap ? data.going + "/" + cap : data.going) + " going";
      var html = control(id, data, csrf, title, c.getAttribute("data-p") || p);
      // turma.js re-enables the submit button right after this event; swap on the next tick.
      setTimeout(function () { if (document.contains(f)) f.outerHTML = html; }, 0);
    });
  }

  // ------------------------------------------------------------------ 2. event form
  var MAX_TAGS = 3;

  function clearErrors(form) {
    form.querySelectorAll("[data-err]").forEach(function (el) { el.hidden = true; el.textContent = ""; });
    form.querySelectorAll("[aria-invalid]").forEach(function (el) { el.removeAttribute("aria-invalid"); });
  }

  function showErrors(form, errors) {
    var first = null;
    Object.keys(errors || {}).forEach(function (field) {
      var el = form.querySelector('[data-err="' + field + '"]');
      if (!el) return;
      el.textContent = errors[field];
      el.hidden = false;
      var input = el.closest("label, fieldset, .ev-flyer");
      var target = input && input.querySelector("input, textarea, select");
      if (target) target.setAttribute("aria-invalid", "true");
      if (!first) first = el;
    });
    if (first) first.closest("label, fieldset, .ev-flyer").scrollIntoView({ block: "center", behavior: "smooth" });
  }

  function syncTags(picker) {
    var boxes = picker.querySelectorAll('input[name="tags"]');
    var on = 0;
    boxes.forEach(function (b) { if (b.checked) on++; });
    boxes.forEach(function (b) { b.disabled = !b.checked && on >= MAX_TAGS; });
    var count = picker.querySelector("[data-tag-count]");
    if (count) count.textContent = on + "/" + MAX_TAGS;
  }

  function initForms(root) {
    (root || document).querySelectorAll("[data-tag-picker]").forEach(syncTags);
  }

  document.addEventListener("change", function (e) {
    var t = e.target;
    if (t.matches('[data-tag-picker] input[name="tags"]')) syncTags(t.closest("[data-tag-picker]"));
    if (t.matches("[data-flyer-input]") && t.files && t.files[0]) {
      var img = t.closest(".ev-flyer").querySelector("[data-flyer-preview]");
      if (img) img.src = URL.createObjectURL(t.files[0]);
    }
    if (t.matches("[data-start]")) {
      // Keep "Ends" after "Starts": default it to two hours later when it's empty or earlier.
      var end = t.form.querySelector("[data-end]");
      if (end && t.value) {
        end.min = t.value;
        if (!end.value || end.value <= t.value) {
          var d = new Date(t.value);
          d.setHours(d.getHours() + 2);
          var pad = function (n) { return String(n).padStart(2, "0"); };
          end.value = d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + "T" + pad(d.getHours()) + ":" + pad(d.getMinutes());
        }
      }
    }
  });

  document.addEventListener("submit", function (e) {
    var f = e.target;
    if (f.matches && f.matches("form[data-ev-form]")) clearErrors(f);
  }, true);

  // ------------------------------------------------------------------ results from turma.js
  document.addEventListener("turma:done", function (e) {
    var form = e.target;
    if (!form.matches) return;
    var data = e.detail || {};
    if (form.matches("form[data-rsvp]")) return onRsvp(form, data);
    if (form.matches("form[data-ev-form]")) {
      var kind = form.getAttribute("data-ev-form");
      var to = kind === "delete" ? "/events" : data.event_id ? "/events/" + data.event_id : null;
      if (to) setTimeout(function () { window.location.href = to; }, 400);
    }
  });

  document.addEventListener("turma:error", function (e) {
    var form = e.target;
    if (form.matches && form.matches("form[data-ev-form]") && e.detail) showErrors(form, e.detail.errors);
  });

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { initForms(); });
  else initForms();
})();
