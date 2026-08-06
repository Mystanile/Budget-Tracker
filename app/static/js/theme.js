/* Theme toggle.
 *
 * Cycles system → light → dark. "System" is the absence of a data-theme
 * attribute, which lets the stylesheet's prefers-color-scheme rule apply; the
 * other two set it explicitly and win over that rule in both directions.
 *
 * The initial read happens in an inline script in <head> rather than here, so
 * the attribute is set before first paint. Deferring it to this file would
 * flash the wrong theme on every page load.
 */

(function () {
  "use strict";

  const ORDER = ["system", "light", "dark"];
  const LABEL = { system: "Auto", light: "Light", dark: "Dark" };

  function current() {
    return document.documentElement.getAttribute("data-theme") || "system";
  }

  function apply(mode) {
    if (mode === "system") {
      document.documentElement.removeAttribute("data-theme");
      localStorage.removeItem("theme");
    } else {
      document.documentElement.setAttribute("data-theme", mode);
      localStorage.setItem("theme", mode);
    }
    document.querySelectorAll("[data-theme-toggle]").forEach((button) => {
      button.textContent = LABEL[mode];
      button.setAttribute("aria-label", "Theme: " + LABEL[mode] + ". Click to change.");
    });
    // Charts read their colours from CSS, so they have to be rebuilt rather
    // than recoloured. They listen for this.
    document.dispatchEvent(new CustomEvent("theme-changed"));
  }

  document.addEventListener("DOMContentLoaded", () => {
    apply(current());
    document.body.addEventListener("click", (event) => {
      const button = event.target.closest("[data-theme-toggle]");
      if (!button) return;
      apply(ORDER[(ORDER.indexOf(current()) + 1) % ORDER.length]);
    });
  });
})();
