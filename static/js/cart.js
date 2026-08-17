/*
 * Cart quantity stepper.
 *
 * The +/- buttons and typing both save automatically -- there is no Update
 * button to forget to press. Typing is debounced so we don't POST on every
 * keystroke, and quantity is clamped to available stock before submitting.
 */
(function () {
  "use strict";

  document.querySelectorAll(".qty-form").forEach(function (form) {
    var input = form.querySelector(".qty-input");
    var max   = parseInt(form.dataset.max, 10) || 99;
    var minus = form.querySelector('[data-step="-1"]');
    var plus  = form.querySelector('[data-step="1"]');
    var timer = null;

    function clamp(v) {
      v = parseInt(v, 10);
      if (isNaN(v) || v < 0) { v = 0; }
      if (v > max) { v = max; }
      return v;
    }

    function refresh() {
      var v = clamp(input.value);
      minus.disabled = v <= 0;
      plus.disabled  = v >= max;
    }

    function save() {
      input.value = clamp(input.value);
      form.classList.add("qty-saving");
      form.submit();
    }

    [minus, plus].forEach(function (b) {
      b.onclick = function () {
        input.value = clamp(parseInt(input.value, 10) + parseInt(b.dataset.step, 10));
        refresh();
        save();
      };
    });

    input.addEventListener("input", function () {
      refresh();
      clearTimeout(timer);
      timer = setTimeout(save, 700);   // wait until they stop typing
    });

    input.addEventListener("keydown", function (e) {
      if (e.key === "Enter") { e.preventDefault(); clearTimeout(timer); save(); }
    });

    refresh();
  });
})();
