/* Dashboard behaviors (templates/analytics). Plain JavaScript; every page works without it.
 *
 *  RANGE FORM  <form data-range-form>: choosing a period, comparison or filter reloads at once, except
 *              "Custom", which reveals the date fields and waits for Apply. With a custom period the
 *              comparison can be custom dates too (its own fields, also waiting for Apply).
 *  TREND       <figure data-trend>: a crosshair snaps to the nearest bucket and a readout lists
 *              the value (and the comparison's). Values come from the hit columns' data-* and are
 *              inserted with textContent.
 */
(function () {
  "use strict";

  function initRange(form) {
    form.classList.add("js");
    var range = form.querySelector("select[name=range]");
    var custom = form.querySelector(".an-custom");
    var apply = form.querySelector(".an-apply");
    var compare = form.querySelector("select[name=compare]");
    var customCompare = form.querySelector(".an-custom-compare");
    var compareOpt = compare && compare.querySelector("option[value=custom]");
    // "Custom dates" to compare with is offered only alongside a custom period.
    function sync() {
      var isCustom = range.value === "custom";
      custom.hidden = !isCustom;
      if (compareOpt) {
        compareOpt.hidden = compareOpt.disabled = !isCustom;
        if (!isCustom && compare.value === "custom") compare.value = "prev";
      }
      if (customCompare) customCompare.hidden = !(isCustom && compare && compare.value === "custom");
      if (isCustom) apply.removeAttribute("data-auto"); else apply.setAttribute("data-auto", "");
      return isCustom;
    }
    sync();
    range.addEventListener("change", function () {
      if (sync()) { var from = custom.querySelector("input"); if (from) from.focus(); }
      else form.requestSubmit ? form.requestSubmit() : form.submit();
    });
    // Tabs switch without a reload (turma.js updates ?tab=), so carry the current one along.
    form.addEventListener("submit", function () {
      var keep = form.querySelector("input[type=hidden][name=tab]");
      var now = new URL(window.location.href).searchParams.get("tab");
      if (keep && now) keep.value = now;
    });
    form.querySelectorAll("select[data-filter]").forEach(function (sel) {
      sel.addEventListener("change", function () {
        if (range.value !== "custom") form.requestSubmit ? form.requestSubmit() : form.submit();
      });
    });
    if (compare) compare.addEventListener("change", function () {
      sync();
      if (compare.value === "custom") { var cf = customCompare && customCompare.querySelector("input"); if (cf) cf.focus(); }
      else if (range.value !== "custom") form.requestSubmit ? form.requestSubmit() : form.submit();
    });
  }

  function row(what, value, cls) {
    var div = document.createElement("div");
    var key = document.createElement("i");
    key.className = "key " + cls;
    var strong = document.createElement("strong");
    strong.textContent = value;
    var name = document.createElement("span");
    name.className = "muted";
    name.textContent = what;
    div.append(key, strong, name);
    return div;
  }

  function initTrend(fig) {
    var canvas = fig.querySelector(".an-canvas");
    var hits = Array.prototype.slice.call(fig.querySelectorAll(".an-hit"));
    var cross = fig.querySelector(".an-cross");
    var tip = fig.querySelector(".an-tip");
    if (!canvas || !hits.length || !tip) return;
    var xs = hits.map(function (h) { return parseFloat(h.dataset.x); });

    function show(clientX) {
      var box = canvas.getBoundingClientRect();
      var pct = (clientX - box.left) / box.width * 100;
      var best = 0;
      for (var i = 1; i < xs.length; i++) if (Math.abs(xs[i] - pct) < Math.abs(xs[best] - pct)) best = i;
      var h = hits[best];
      cross.hidden = false;
      cross.style.left = xs[best] + "%";
      var title = document.createElement("b");
      title.textContent = h.dataset.label;
      var cols = tip.dataset.shape === "columns";
      if (h.dataset.parts) {
        tip.replaceChildren(title);
        h.dataset.parts.split("|").forEach(function (part) {
          var bits = part.split(":");
          tip.append(row(bits[1], bits[2], "bar " + bits[0]));
        });
      } else {
        tip.replaceChildren(title, row(tip.dataset.what, h.dataset.v, cols ? "bar" : "cur"));
      }
      if (h.dataset.p !== undefined) tip.append(row(tip.dataset.prevWhat, h.dataset.p, cols ? "bar prevbar" : "prev"));
      tip.hidden = false;
      var x = xs[best] / 100 * box.width;
      var w = tip.offsetWidth;
      tip.style.left = Math.max(0, Math.min(box.width - w, x + 12 + w > box.width ? x - w - 12 : x + 12)) + "px";
    }
    function hide() { cross.hidden = true; tip.hidden = true; }
    canvas.addEventListener("pointermove", function (e) { show(e.clientX); });
    canvas.addEventListener("pointerdown", function (e) { show(e.clientX); });
    canvas.addEventListener("pointerleave", hide);
  }

  function init() {
    document.querySelectorAll("form[data-range-form]").forEach(initRange);
    document.querySelectorAll("figure[data-trend]").forEach(initTrend);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
})();
