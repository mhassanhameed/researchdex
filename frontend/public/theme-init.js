// Sets the theme class before the page paints, so there is no flash of the wrong theme.
// A file, not an inline script: the site's content security policy allows scripts from itself only.
/* global window, document */
(function () {
  var choice = "system";
  try {
    var stored = window.localStorage.getItem("rdx-theme");
    if (stored === "light" || stored === "dark" || stored === "system") choice = stored;
  } catch {
    // Storage can be blocked (private mode, embedded views): follow the system setting.
  }
  var dark =
    choice === "dark" ||
    (choice === "system" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-color-scheme: dark)").matches);
  var root = document.documentElement;
  root.classList.toggle("dark", dark);
  root.dataset.theme = choice;
})();
