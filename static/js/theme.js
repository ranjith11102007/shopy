/* SHOPY — theme switcher: light / dark / system. No dependencies. */
(function () {
    "use strict";

    var KEY = "shopy-theme";
    var VALID = { light: true, dark: true, system: true };
    var media = window.matchMedia
        ? window.matchMedia("(prefers-color-scheme: dark)")
        : null;
    var switcher = document.querySelector("[data-theme-switch]");
    var buttons = switcher
        ? Array.prototype.slice.call(switcher.querySelectorAll("[data-theme-value]"))
        : [];

    function storedMode() {
        try {
            var value = localStorage.getItem(KEY);
            return VALID[value] ? value : "system";
        } catch (error) {
            return "system";
        }
    }

    function isDark(mode) {
        return mode === "dark" || (mode === "system" && !!media && media.matches);
    }

    function apply(mode) {
        var resolved = isDark(mode) ? "dark" : "light";
        document.documentElement.dataset.theme = resolved;
        document.documentElement.dataset.themeMode = mode;

        buttons.forEach(function (button) {
            var active = button.getAttribute("data-theme-value") === mode;
            button.classList.toggle("is-active", active);
            button.setAttribute("aria-pressed", active ? "true" : "false");
        });
    }

    function select(mode) {
        if (!VALID[mode]) {
            return;
        }
        try {
            localStorage.setItem(KEY, mode);
        } catch (error) {
            /* Storage can be blocked; the theme still applies for this page. */
        }
        apply(mode);
    }

    buttons.forEach(function (button) {
        button.addEventListener("click", function () {
            select(button.getAttribute("data-theme-value"));
        });
    });

    function onSystemChange() {
        if (storedMode() === "system") {
            apply("system");
        }
    }

    if (media) {
        if (media.addEventListener) {
            media.addEventListener("change", onSystemChange);
        } else if (media.addListener) {
            media.addListener(onSystemChange);
        }
    }

    apply(storedMode());
})();
