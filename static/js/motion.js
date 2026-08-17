/*
 * DRAPE motion.
 *
 * Scroll-reveal and micro-interactions, applied from here rather than by
 * editing every template. The script tags elements itself, so any new page
 * picks the behaviour up for free.
 *
 * Two rules kept throughout:
 *   - Nothing moves far. Everything travels under 20px; the effect should
 *     register as polish, not as an animation demanding attention.
 *   - prefers-reduced-motion is honoured by revealing everything instantly.
 *     Someone who has asked their OS to stop moving things gets a still page,
 *     not a page with content stuck invisible waiting for an animation.
 */
(function () {
  "use strict";

  var still = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  /* Elements that already animate themselves (the hero, the login panels, the
     chat widget) must not be reveal-tagged as well, or they fade twice. */
  var SKIP = ".login-form,.reg-form,.login-aside,.reg-aside,#ace-panel," +
             "#ace-launcher,.hero-collage,.hero-grid,.reveal";

  function tag() {
    var picks = [];

    // Product and category grids: children stagger in a row at a time.
    document.querySelectorAll(".grid").forEach(function (grid) {
      Array.prototype.forEach.call(grid.children, function (child, i) {
        child.style.setProperty("--d", (i % 4) * 60 + "ms");
        picks.push(child);
      });
    });

    // Standalone blocks that read as sections.
    document.querySelectorAll(".panel,.module,.stat").forEach(function (el) {
      picks.push(el);
    });

    picks.forEach(function (el) {
      if (el.closest(SKIP)) { return; }
      el.classList.add("reveal");
    });
  }

  function observe() {
    var targets = document.querySelectorAll(".reveal");
    if (still || !("IntersectionObserver" in window)) {
      targets.forEach(function (el) { el.classList.add("in"); });
      return;
    }

    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        if (!entry.isIntersecting) { return; }
        entry.target.classList.add("in");
        io.unobserve(entry.target);      // reveal once, never re-hide
      });
    }, { rootMargin: "0px 0px -40px 0px", threshold: 0.05 });

    targets.forEach(function (el) {
      // Anything already on screen at load reveals immediately, so the first
      // viewport is never blank while waiting for a scroll that may not come.
      if (el.getBoundingClientRect().top < window.innerHeight) {
        el.classList.add("in");
      } else {
        io.observe(el);
      }
    });
  }

  /* The nav gains a shadow once you leave the top of the page, so it reads as
     floating above the content rather than welded to it. */
  function navShadow() {
    var nav = document.querySelector(".nav");
    if (!nav) { return; }
    var on = false;
    function check() {
      var should = window.scrollY > 8;
      if (should !== on) { on = should; nav.classList.toggle("scrolled", should); }
    }
    check();
    window.addEventListener("scroll", check, { passive: true });
  }

  /* Wishlist heart gives a little kick when clicked, so the action is
     acknowledged before the page has finished reloading. */
  function heartPop() {
    document.addEventListener("click", function (e) {
      var wish = e.target.closest(".wish");
      if (!wish || still) { return; }
      wish.classList.remove("pop");
      void wish.offsetWidth;              // restart the animation
      wish.classList.add("pop");
    });
  }

  /* The cart badge bumps when its number changes. */
  function cartBump() {
    var badge = document.querySelector(".cart-count");
    if (!badge || still) { return; }
    var seen = sessionStorage.getItem("drape_cart");
    var now = badge.textContent.trim();
    if (seen !== null && seen !== now) {
      badge.classList.add("bump");
    }
    sessionStorage.setItem("drape_cart", now);
  }

  function start() {
    tag();
    observe();
    navShadow();
    heartPop();
    try { cartBump(); } catch (e) { /* storage blocked, not important */ }
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
