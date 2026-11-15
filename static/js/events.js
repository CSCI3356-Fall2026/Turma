/* Event cards: after an RSVP form posts (turma.js sends it with fetch), redraw that card's button
 * and going count from the JSON the server sends back: {state, going, spots_left}. */
(function () {
  "use strict";

  var CHECK = '<span class="ic" aria-hidden="true"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round"><path d="m5 12 5 5 9-10"/></svg></span>';

  function eventId(form) {
    var m = (form.getAttribute("action") || "").match(/\/events\/([^/]+)\/rsvp/);
    return m ? m[1] : null;
  }

  function csrfField(form) {
    var input = form.querySelector("input[name=csrfmiddlewaretoken]");
    return input ? input.outerHTML : "";
  }

  function control(id, state, csrf, title) {
    var base = "/events/" + id + "/rsvp";
    if (state === "open") {
      return '<form method="post" action="' + base + '" data-ajax data-rsvp>' + csrf +
        '<button type="submit" class="ev-btn ev-btn-fill" aria-label="RSVP to ' + title + '">RSVP</button></form>';
    }
    if (state === "going") {
      return '<form method="post" action="' + base + '/cancel" data-ajax data-rsvp>' + csrf +
        '<button type="submit" class="ev-btn ev-btn-line" aria-label="You’re going to ' + title + '. Cancel RSVP">' + CHECK + "Going</button></form>";
    }
    if (state === "waitlist") {
      return '<form method="post" action="' + base + '/cancel" data-ajax data-rsvp>' + csrf +
        '<button type="submit" class="ev-btn ev-btn-line" aria-label="You’re on the waitlist. Leave the waitlist">Waitlist</button></form>';
    }
    // "full", "host", "past": nothing to click.
    var label = state === "host" ? "Hosting" : state === "past" ? "Ended" : "RSVP";
    return '<button type="button" class="ev-btn ev-btn-off" disabled aria-disabled="true">' + label + "</button>";
  }

  function escapeAttr(s) {
    return String(s).replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;");
  }

  document.addEventListener("turma:done", function (e) {
    var form = e.target;
    if (!form.matches || !form.matches("form[data-rsvp]")) return;
    var data = e.detail || {};
    var card = form.closest("[data-ev-card]");
    var id = eventId(form);
    if (!card || !id || !data.state) return;

    var nameEl = card.querySelector(".ev-name, .ev-title");
    var title = escapeAttr(nameEl ? nameEl.textContent.trim() : "this event");
    var cap = card.getAttribute("data-cap");
    var count = card.querySelector("[data-ev-count]");
    if (count && typeof data.going === "number") {
      count.textContent = (cap ? data.going + "/" + cap : data.going) + " going";
    }
    // turma.js re-enables the submit button after this event; swap the form on the next tick.
    var html = control(id, data.state, csrfField(form), title);
    setTimeout(function () {
      if (document.contains(form)) form.outerHTML = html;
    }, 0);
  });
})();
