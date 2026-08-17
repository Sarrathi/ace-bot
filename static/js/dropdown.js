/*
 * DRAPE dropdowns.
 *
 * WHY THIS EXISTS
 * A native <select> cannot be styled where it matters. The closed control
 * accepts CSS, but the OPEN LIST is drawn by the operating system, not the
 * page -- which is why Malaysian states appeared as a square white box with a
 * Windows-blue highlight in the middle of a rounded pink layout. No stylesheet
 * can reach it. The only fix is to draw the list ourselves.
 *
 * This enhances every <select> on the page automatically. The real <select>
 * stays in the form, keeps its name and value, and still submits, so:
 *   - server-side code needs no changes at all,
 *   - required/validation still works,
 *   - with JavaScript off the page falls back to plain native selects.
 *
 * Choosing an option fires a normal "change" event on the hidden select, so
 * existing handlers -- including onchange="this.form.submit()" -- keep working.
 *
 * Opt out on any individual select with data-plain.
 */
(function () {
  "use strict";

  var CHEVRON =
    '<svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor"' +
    ' stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="m6 9 6 6 6-6"/></svg>';

  var open = [];

  function closeAll(except) {
    open.forEach(function (d) { if (d.el !== except) { d.close(); } });
  }

  function enhance(select) {
    if (select.dataset.enhanced === "1") { return; }
    if (select.multiple || select.size > 1 || select.hasAttribute("data-plain")) { return; }
    if (!select.options.length) { return; }
    select.dataset.enhanced = "1";

    var wrap = document.createElement("div");
    wrap.className = "fdrop " + (select.className || "");
    select.parentNode.insertBefore(wrap, select);
    wrap.appendChild(select);

    var btn = document.createElement("button");
    btn.type = "button";
    btn.className = "fdrop-btn";
    btn.setAttribute("aria-haspopup", "listbox");
    btn.setAttribute("aria-expanded", "false");

    // Keep the accessible name: prefer aria-label, else the field's <label>.
    var name = select.getAttribute("aria-label");
    if (!name) {
      var lbl = select.closest(".field") && select.closest(".field").querySelector("label");
      if (lbl) { name = lbl.textContent.trim(); }
    }
    if (name) { btn.setAttribute("aria-label", name); }

    var text = document.createElement("span");
    text.className = "fdrop-text";
    btn.appendChild(text);
    btn.insertAdjacentHTML("beforeend", CHEVRON);

    var list = document.createElement("div");
    list.className = "fdrop-list";
    list.setAttribute("role", "listbox");

    var cursor = select.selectedIndex < 0 ? 0 : select.selectedIndex;

    Array.prototype.forEach.call(select.options, function (opt, i) {
      var row = document.createElement("div");
      row.className = "fdrop-opt";
      row.setAttribute("role", "option");
      row.setAttribute("aria-selected", i === select.selectedIndex ? "true" : "false");
      if (opt.disabled) { row.classList.add("disabled"); }

      var label = document.createElement("span");
      label.textContent = opt.textContent;
      var tick = document.createElement("span");
      tick.className = "tick";
      tick.innerHTML = "&#10003;";
      row.appendChild(label);
      row.appendChild(tick);

      row.addEventListener("click", function (e) {
        e.stopPropagation();
        if (opt.disabled) { return; }
        choose(i);
      });
      list.appendChild(row);
    });

    wrap.appendChild(btn);
    wrap.appendChild(list);
    select.setAttribute("tabindex", "-1");
    select.setAttribute("aria-hidden", "true");

    function paint() {
      var sel = select.selectedIndex;
      text.textContent = sel >= 0 ? select.options[sel].textContent : "";
      Array.prototype.forEach.call(list.children, function (row, i) {
        row.setAttribute("aria-selected", i === sel ? "true" : "false");
        row.classList.toggle("cursor", i === cursor);
      });
    }

    function openList() {
      closeAll(wrap);
      wrap.classList.add("open");
      btn.setAttribute("aria-expanded", "true");
      cursor = select.selectedIndex < 0 ? 0 : select.selectedIndex;
      paint();
      // Drop upwards if there is not room below.
      var box = wrap.getBoundingClientRect();
      wrap.classList.toggle("up", window.innerHeight - box.bottom < 260 && box.top > 260);
      scrollTo();
    }

    function close() {
      wrap.classList.remove("open");
      btn.setAttribute("aria-expanded", "false");
    }

    function choose(i) {
      select.selectedIndex = i;
      cursor = i;
      paint();
      close();
      // A real change event, so onchange="this.form.submit()" still fires.
      select.dispatchEvent(new Event("change", { bubbles: true }));
    }

    btn.addEventListener("click", function (e) {
      e.stopPropagation();
      wrap.classList.contains("open") ? close() : openList();
    });

    wrap.addEventListener("keydown", function (e) {
      var isOpen = wrap.classList.contains("open");
      if (e.key === "Escape") { close(); btn.focus(); return; }
      if (!isOpen) {
        if (e.key === "Enter" || e.key === " " || e.key === "ArrowDown") {
          e.preventDefault(); openList();
        }
        return;
      }
      if (e.key === "ArrowDown") { e.preventDefault(); cursor = Math.min(cursor + 1, select.options.length - 1); paint(); scrollTo(); }
      else if (e.key === "ArrowUp") { e.preventDefault(); cursor = Math.max(cursor - 1, 0); paint(); scrollTo(); }
      else if (e.key === "Home") { e.preventDefault(); cursor = 0; paint(); scrollTo(); }
      else if (e.key === "End") { e.preventDefault(); cursor = select.options.length - 1; paint(); scrollTo(); }
      else if (e.key === "Enter" || e.key === " ") { e.preventDefault(); choose(cursor); }
      else if (e.key === "Tab") { close(); }
      else if (/^[a-z0-9]$/i.test(e.key)) {
        // Type-ahead, the way a native select behaves.
        var start = cursor + 1;
        for (var n = 0; n < select.options.length; n++) {
          var i = (start + n) % select.options.length;
          if (select.options[i].textContent.trim().toLowerCase().indexOf(e.key.toLowerCase()) === 0) {
            cursor = i; paint(); scrollTo(); break;
          }
        }
      }
    });

    function scrollTo() {
      var active = list.children[cursor];
      // Guarded: not every environment implements scrollIntoView, and an
      // exception here would leave the dropdown open and unusable.
      if (active && active.scrollIntoView) {
        active.scrollIntoView({ block: "nearest" });
      }
    }

    // Keep in sync if something else changes the select programmatically.
    select.addEventListener("change", paint);

    open.push({ el: wrap, close: close });
    paint();
  }

  function scan(root) {
    (root || document).querySelectorAll("select").forEach(enhance);
  }

  document.addEventListener("click", function () { closeAll(null); });
  document.addEventListener("DOMContentLoaded", function () { scan(document); });
  if (document.readyState !== "loading") { scan(document); }

  // Exposed so anything that injects markup later can re-run it.
  window.aceDropdowns = scan;
})();
