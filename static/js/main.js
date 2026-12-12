/* SHOPY — small progressive enhancements. No frameworks, no dependencies. */
(function () {
    "use strict";

    var header = document.querySelector("[data-site-header]");
    var toggle = document.querySelector("[data-nav-toggle]");
    var nav = document.querySelector("[data-nav]");

    function closeNav() {
        if (!toggle || !nav) {
            return;
        }
        nav.classList.remove("is-open");
        toggle.setAttribute("aria-expanded", "false");
    }

    if (header && toggle && nav) {
        toggle.addEventListener("click", function () {
            var isOpen = nav.classList.toggle("is-open");
            toggle.setAttribute("aria-expanded", isOpen ? "true" : "false");
        });

        nav.addEventListener("click", function (event) {
            if (event.target.closest("a")) {
                closeNav();
            }
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape") {
                closeNav();
            }
        });

        document.addEventListener("click", function (event) {
            if (!header.contains(event.target)) {
                closeNav();
            }
        });

        window.addEventListener("resize", function () {
            if (window.innerWidth > 1100) {
                closeNav();
            }
        });
    }

    document.querySelectorAll("[data-submit-once]").forEach(function (form) {
        form.addEventListener("submit", function () {
            var button = form.querySelector("button[type='submit']");
            if (!button || button.disabled) {
                return;
            }
            button.disabled = true;
            button.setAttribute("aria-disabled", "true");
            var loadingLabel = button.getAttribute("data-loading-label");
            if (loadingLabel) {
                button.textContent = loadingLabel;
            }
        });
    });

    document.querySelectorAll("[data-dismiss-alert]").forEach(function (button) {
        button.addEventListener("click", function () {
            var alert = button.closest(".alert");
            if (alert) {
                alert.remove();
            }
        });
    });
})();
