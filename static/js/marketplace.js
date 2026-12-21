/* SHOPY marketplace layer — progressive enhancements only, no dependencies. */
(function () {
    "use strict";

    document.querySelectorAll("[data-filter-toggle]").forEach(function (button) {
        var panel = document.getElementById(button.getAttribute("aria-controls"));
        if (!panel) {
            return;
        }

        button.addEventListener("click", function () {
            var isOpen = panel.classList.toggle("is-open");
            button.setAttribute("aria-expanded", isOpen ? "true" : "false");
            button.textContent = isOpen ? "Hide filters" : "Filters";
        });
    });
})();
