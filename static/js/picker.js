/*
 * Product colour + size picker.
 *
 * A flat list of every size x colour combination is unreadable once a product
 * has more than a handful of variants. This is the standard retail pattern:
 * choose a colour, then only the sizes stocked in THAT colour are offered.
 * Out-of-stock sizes stay visible but disabled, so shoppers can see what
 * exists rather than wondering if it was ever made.
 */
(function () {
  "use strict";

  var root = document.getElementById("picker");
  if (!root) { return; }

  var groups   = JSON.parse(root.dataset.variants || "[]");
  var swatches = document.getElementById("swatches");
  var sizesBox = document.getElementById("sizes");
  var nameEl   = document.getElementById("colour-name");
  var noteEl   = document.getElementById("stock-note");
  var form     = document.getElementById("add-form");
  var btn      = document.getElementById("add-btn");

  var colourIndex = 0;
  var chosen = null;

  function renderSwatches() {
    swatches.innerHTML = "";
    groups.forEach(function (g, i) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "swatch" + (i === colourIndex ? " on" : "") + (g.total === 0 ? " out" : "");
      b.title = g.name + (g.total === 0 ? " — sold out" : "");
      b.setAttribute("aria-label", g.name);
      b.innerHTML = '<i style="background:' + g.swatch + '"></i>';
      b.onclick = function () {
        if (g.total === 0) { return; }
        colourIndex = i; chosen = null;
        renderSwatches(); renderSizes(); updateButton();
      };
      swatches.appendChild(b);
    });
    nameEl.textContent = groups[colourIndex] ? groups[colourIndex].name : "";
  }

  function renderSizes() {
    sizesBox.innerHTML = "";
    var g = groups[colourIndex];
    if (!g) { return; }

    g.sizes.forEach(function (s) {
      var b = document.createElement("button");
      b.type = "button";
      b.className = "size-btn"
        + (chosen && chosen.id === s.id ? " on" : "")
        + (s.stock > 0 && s.stock <= 3 ? " low" : "");
      b.disabled = s.stock === 0;
      b.innerHTML = (s.label || s.size) + (s.stock > 0 && s.stock <= 3
        ? "<small>" + s.stock + " left</small>" : "");
      b.onclick = function () {
        chosen = s;
        renderSizes(); updateButton();
      };
      sizesBox.appendChild(b);
    });

    var avail = g.sizes.filter(function (s) { return s.stock > 0; }).length;
    noteEl.textContent = avail
      ? avail + " size" + (avail === 1 ? "" : "s") + " available"
      : "Sold out in this colour";
  }

  function updateButton() {
    if (chosen) {
      form.action = "/cart/add/" + chosen.id + "/";
      btn.disabled = false;
      btn.textContent = "Add to bag, size " + (chosen.label || chosen.size) +
        ", " + groups[colourIndex].name;
    } else {
      btn.disabled = true;
      btn.textContent = "Select a size";
    }
  }

  // Open on the first colour that actually has stock
  var firstInStock = groups.findIndex(function (g) { return g.total > 0; });
  if (firstInStock > -1) { colourIndex = firstInStock; }

  renderSwatches();
  renderSizes();
  updateButton();
})();
