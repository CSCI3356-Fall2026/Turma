/* Marketplace behaviors. Plain JavaScript, no build step; every page still works without it.
 *
 *  SAVE      <form data-mk-save data-id="l_1" action="/market/l_1/save">  flips Save ↔ Saved in place
 *            (on every card for that listing, both shells) and swaps the form between save/unsave.
 *  GALLERY   [data-mk-gallery] with [data-mk-slide] images, [data-mk-step] arrows, [data-mk-thumb] links.
 *  FORM      [data-mk-form]: fields with data-mk-bind="title" update the preview's [data-mk-pv="title"];
 *            typing in the dorm box [data-mk-dorm] picks the "A dorm lobby" option [data-mk-dorm-radio];
 *            [data-mk-photos] shows thumbnails of the chosen photos (✕ removes one) and feeds the preview.
 *  ADD PHOTO <form data-mk-addphoto> uploads as soon as a file is picked.
 */
(function () {
  "use strict";
  const $ = (s, r) => (r || document).querySelector(s);
  const $$ = (s, r) => Array.from((r || document).querySelectorAll(s));
  const toast = (t, o) => window.Turma && window.Turma.toast(t, o);
  document.documentElement.classList.add("mk-js");

  // ------------------------------------------------------------------ save / saved
  function paintSave(id, saved) {
    $$(`form[data-mk-save][data-id="${CSS.escape(id)}"]`).forEach((f) => {
      f.action = `/market/${id}/${saved ? "unsave" : "save"}`;
      const b = $("button", f);
      b.classList.toggle("ev-btn-fill", saved);
      b.classList.toggle("ev-btn-line", !saved);
      b.setAttribute("aria-pressed", String(saved));
      const label = $(".mk-save-label", b);
      if (label) label.textContent = saved ? "Saved" : "Save";
    });
  }

  document.addEventListener("submit", async (e) => {
    const f = e.target.closest("form[data-mk-save]");
    if (!f) return;
    e.preventDefault();
    const id = f.dataset.id;
    const url = f.action;
    const wasSaved = url.endsWith("/unsave");
    const body = new FormData(f);
    paintSave(id, !wasSaved);
    try {
      const r = await fetch(url, { method: "POST", body, headers: { "X-Requested-With": "fetch" }, credentials: "same-origin" });
      const j = await r.json().catch(() => ({}));
      if (!r.ok || j.ok === false) throw new Error(j.error || "Couldn’t save that. Try again.");
      toast(j.toast || (wasSaved ? "Removed from saved" : "Saved"));
    } catch (err) {
      paintSave(id, wasSaved);
      toast(err.message, { error: true });
    }
  });

  // ------------------------------------------------------------------ browse filters: tidy URLs
  // Leave empty and default fields out of the query, so links read /market?category=Bikes.
  document.addEventListener("submit", (e) => {
    const f = e.target.closest("form.mk-filters, form.mk-search");
    if (!f) return;
    const off = $$("input, select", f).filter((el) => el.name && !el.disabled
      && (el.value === "" || (el.name === "sort" && el.value === "newest")));
    off.forEach((el) => { el.disabled = true; });
    setTimeout(() => off.forEach((el) => { el.disabled = false; }), 0);
  });

  // ------------------------------------------------------------------ gallery
  $$("[data-mk-gallery]").forEach((g) => {
    const slides = $$("[data-mk-slide]", g);
    if (slides.length < 2) return;
    const thumbs = $$("[data-mk-thumb]", g);
    const at = $("[data-mk-at]", g);
    let i = 0;
    const show = (n) => {
      i = (n + slides.length) % slides.length;
      slides.forEach((s, k) => { s.hidden = k !== i; });
      thumbs.forEach((t, k) => t.classList.toggle("on", k === i));
      if (at) at.textContent = String(i + 1);
    };
    g.addEventListener("click", (e) => {
      const step = e.target.closest("[data-mk-step]");
      const th = e.target.closest("[data-mk-thumb]");
      if (step) { e.preventDefault(); show(i + Number(step.dataset.mkStep)); }
      else if (th) { e.preventDefault(); show(Number(th.dataset.mkThumb)); }
    });
    g.tabIndex = 0;
    g.addEventListener("keydown", (e) => {
      if (e.key === "ArrowLeft") show(i - 1);
      if (e.key === "ArrowRight") show(i + 1);
    });
  });

  // ------------------------------------------------------------------ listing form + live preview
  const ART = { Textbooks: "g1", Furniture: "g2", Bikes: "g3", Tickets: "g5", Electronics: "g4", Other: "g6" };
  function priceText(raw) {
    const n = Number(String(raw || "").replace(/[$,\s]/g, ""));
    if (!raw || Number.isNaN(n)) return "$0";
    if (n === 0) return "Free";
    return "$" + (Number.isInteger(n) ? n.toLocaleString("en-US") : n.toFixed(2));
  }

  $$("form[data-mk-form]").forEach((form) => {
    const preview = $("[data-mk-preview]", form.parentNode);
    const pv = (k) => preview && $(`[data-mk-pv="${k}"]`, preview);
    const banner = preview && $("[data-mk-pv-banner]", preview);
    const initialCover = banner ? banner.innerHTML : "";
    const dorm = $("[data-mk-dorm]", form);
    const dormRadio = $("[data-mk-dorm-radio]", form);
    const value = (k) => {
      if (k === "meetup_spot" && dormRadio && dormRadio.checked) return dorm.value.trim();
      const els = $$(`[data-mk-bind="${k}"]`, form);
      const el = els.find((x) => x.type !== "radio" || x.checked);
      return el ? el.value : "";
    };
    // Typing a dorm picks "A dorm lobby"; picking a campus spot leaves the dorm box alone.
    if (dorm && dormRadio) {
      const pickDorm = () => { dormRadio.checked = true; dormRadio.closest(".mk-dorm").classList.add("on"); };
      dorm.addEventListener("focus", pickDorm);
      dorm.addEventListener("input", pickDorm);
      form.addEventListener("change", (e) => {
        if (e.target.name === "meetup_spot") dormRadio.closest(".mk-dorm").classList.toggle("on", dormRadio.checked);
        if (e.target === dormRadio) dorm.focus();
      });
    }
    const paint = () => {
      if (!preview) return;
      const t = value("title").trim(), d = value("description").trim(), sfx = value("price_suffix").trim();
      const price = priceText(value("price")), cat = value("category");
      if (pv("title")) pv("title").textContent = t || "Your title";
      if (pv("description")) pv("description").textContent = (d || "Your description shows here.").slice(0, 110);
      if (pv("price")) pv("price").textContent = price;
      if (pv("price_suffix")) pv("price_suffix").textContent = (sfx || "Price").toUpperCase().slice(0, 12);
      if (pv("category")) pv("category").textContent = cat || "Category";
      if (pv("meetup_spot")) pv("meetup_spot").textContent = value("meetup_spot");
      if (banner && !banner.querySelector("img[data-new]")) {
        banner.className = "mk-banner" + (banner.querySelector("img") ? "" : " art " + (ART[cat] || "g6"));
      }
    };
    form.addEventListener("input", paint);
    form.addEventListener("change", paint);
    paint();

    // Chosen photos: thumbnails with ✕, kept in a DataTransfer so removing one really drops it.
    const input = $("[data-mk-photos]", form);
    const box = $("[data-mk-previews]", form);
    if (!input || !box || typeof DataTransfer === "undefined") return;
    const max = Number(input.dataset.max || 6);
    let files = [];
    const sync = () => {
      const dt = new DataTransfer();
      files.forEach((f) => dt.items.add(f));
      input.files = dt.files;
      box.innerHTML = "";
      box.hidden = !files.length;
      files.forEach((f, k) => {
        const url = URL.createObjectURL(f);
        const item = document.createElement("div");
        item.className = "mk-pv-item";
        item.innerHTML = `<img alt="">${k === 0 ? '<span class="mk-pv-cover">Cover</span>' : ""}<button type="button" class="mk-pv-x" aria-label="Remove photo ${k + 1}">✕</button>`;
        $("img", item).src = url;
        $("button", item).addEventListener("click", () => { files.splice(k, 1); sync(); });
        box.appendChild(item);
      });
      if (banner) {
        if (files[0]) {
          banner.className = "mk-banner";
          banner.innerHTML = "";
          const img = document.createElement("img");
          img.dataset.new = "1";
          img.alt = "";
          img.src = URL.createObjectURL(files[0]);
          banner.appendChild(img);
        } else {
          banner.innerHTML = initialCover;
          paint();
        }
      }
    };
    const maxBytes = Number(input.dataset.maxBytes || 0);
    input.addEventListener("change", () => {
      let picked = Array.from(input.files || []);
      const big = maxBytes ? picked.filter((f) => f.size > maxBytes) : [];
      if (big.length) {
        picked = picked.filter((f) => !big.includes(f));
        toast(`Photos can be up to ${Math.round(maxBytes / 2 ** 20)} MB each. Skipped ${big.length === 1 ? big[0].name : big.length + " photos"}.`, { error: true });
      }
      const room = max - files.length;
      if (picked.length > room) toast(`Up to ${max} photos. Kept the first ${Math.max(room, 0)}.`, { error: true });
      files = files.concat(picked.slice(0, Math.max(room, 0)));
      sync();
    });

    // Posting with several photos: the hosting service caps each request at about 4.5 MB, so send
    // the listing with just its cover first, then add the other photos one request at a time.
    const showError = (msg) => {
      let box = $(".state.err[role=alert]", form);
      if (!box) {
        box = document.createElement("div");
        box.className = "state err";
        box.setAttribute("role", "alert");
        box.innerHTML = "<span></span>";
        const head = $(".ev-form-head", form);
        head ? head.after(box) : form.prepend(box);
      }
      $("span", box).textContent = msg;
      box.scrollIntoView({ block: "center", behavior: "smooth" });
    };
    const post = async (url, fd) => {
      try {
        const res = await fetch(url, { method: "POST", body: fd, credentials: "same-origin", headers: { "X-Requested-With": "fetch" } });
        try { return await res.json(); } catch (_) {
          return { ok: false, error: res.status === 413 ? "That photo is too large to upload." : "Something went wrong. Try again." };
        }
      } catch (_) {
        return { ok: false, error: "Couldn’t reach Turma. Check your connection and try again." };
      }
    };
    form.addEventListener("submit", async (e) => {
      if (files.length < 2) return;  // one photo fits in a normal post
      e.preventDefault();
      const btn = e.submitter || $("button[type=submit], button:not([type])", form);
      const label = btn ? btn.textContent : "";
      const setLabel = (t) => { if (btn) btn.textContent = t; };
      if (btn) btn.disabled = true;
      const token = $("input[name=csrfmiddlewaretoken]", form).value;

      setLabel(`Uploading photo 1 of ${files.length}…`);
      const fd = new FormData(form);
      fd.delete("photos");
      fd.append("photos", files[0]);
      const made = await post(form.getAttribute("action"), fd);
      if (!made.ok) {
        if (btn) { btn.disabled = false; setLabel(label); }
        showError(made.error || "Couldn’t post the listing. Try again.");
        return;
      }
      let failed = 0;
      for (let k = 1; k < files.length; k++) {
        setLabel(`Uploading photo ${k + 1} of ${files.length}…`);
        const one = new FormData();
        one.append("csrfmiddlewaretoken", token);
        one.append("photo", files[k]);
        const r = await post(`/market/${made.listing}/photos`, one);
        if (!r.ok) failed++;
      }
      window.location.href = failed ? `/market/${made.listing}/edit?photos_failed=${failed}` : made.redirect;
    });
  });

  // ------------------------------------------------------------------ edit page: add a photo right away
  document.addEventListener("change", (e) => {
    const f = e.target.closest("form[data-mk-addphoto]");
    if (f && e.target.type === "file" && e.target.files.length) f.submit();
  });
})();
