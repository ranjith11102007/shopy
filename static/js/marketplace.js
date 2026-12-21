/* SHOPY marketplace layer — progressive enhancements only, no dependencies. */
(function () {
    "use strict";

    /* Mobile filter panel. */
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

    /* Back to top. */
    var backToTop = document.querySelector("[data-back-to-top]");
    if (backToTop) {
        backToTop.removeAttribute("hidden");

        var updateBackToTop = function () {
            var visible = window.scrollY > 320;
            backToTop.classList.toggle("is-visible", visible);
            backToTop.setAttribute("aria-hidden", visible ? "false" : "true");
            backToTop.tabIndex = visible ? 0 : -1;
        };

        window.addEventListener("scroll", updateBackToTop, { passive: true });
        backToTop.addEventListener("click", function () {
            window.scrollTo({ top: 0, behavior: "smooth" });
        });
        updateBackToTop();
    }

    /* Category mega menu. */
    var megaToggle = document.querySelector("[data-mega-toggle]");
    var megaPanel = megaToggle
        ? document.getElementById(megaToggle.getAttribute("aria-controls"))
        : null;

    if (megaToggle && megaPanel) {
        var setMega = function (open) {
            megaPanel.hidden = !open;
            megaToggle.setAttribute("aria-expanded", open ? "true" : "false");
        };

        megaToggle.addEventListener("click", function (event) {
            event.stopPropagation();
            setMega(megaPanel.hidden);
        });

        megaPanel.addEventListener("click", function (event) {
            event.stopPropagation();
        });

        document.addEventListener("click", function () {
            setMega(false);
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape") {
                setMega(false);
            }
        });
    }

    /* Home promo slider — slides are rendered from real catalogue products. */
    document.querySelectorAll("[data-promo-slider]").forEach(function (slider) {
        var slides = Array.prototype.slice.call(slider.querySelectorAll("[data-promo-slide]"));
        if (slides.length < 2) {
            return;
        }

        var dotsWrap = slider.querySelector("[data-promo-dots]");
        var index = 0;
        var timer = null;

        var dots = slides.map(function (slide, position) {
            if (!dotsWrap) {
                return null;
            }
            var dot = document.createElement("button");
            dot.type = "button";
            dot.className = "promo-slider__dot";
            dot.setAttribute("type", "button");
            dot.setAttribute("aria-label", "Show featured product " + (position + 1));
            dot.addEventListener("click", function () {
                show(position);
                restart();
            });
            dotsWrap.appendChild(dot);
            return dot;
        });

        function show(next) {
            index = (next + slides.length) % slides.length;
            slides.forEach(function (slide, position) {
                var active = position === index;
                slide.classList.toggle("is-active", active);
                slide.setAttribute("aria-hidden", active ? "false" : "true");
            });
            dots.forEach(function (dot, position) {
                if (dot) {
                    dot.classList.toggle("is-active", position === index);
                    dot.setAttribute("aria-current", position === index ? "true" : "false");
                }
            });
        }

        function nextSlide() {
            show(index + 1);
        }

        function start() {
            if (timer === null) {
                timer = window.setInterval(nextSlide, 5000);
            }
        }

        function stop() {
            if (timer !== null) {
                window.clearInterval(timer);
                timer = null;
            }
        }

        function restart() {
            stop();
            start();
        }

        var prev = slider.querySelector("[data-promo-prev]");
        var next = slider.querySelector("[data-promo-next]");
        if (prev) {
            prev.addEventListener("click", function () {
                show(index - 1);
                restart();
            });
        }
        if (next) {
            next.addEventListener("click", function () {
                nextSlide();
                restart();
            });
        }

        slider.addEventListener("mouseenter", stop);
        slider.addEventListener("mouseleave", start);
        slider.addEventListener("focusin", stop);
        slider.addEventListener("focusout", start);
        document.addEventListener("visibilitychange", function () {
            if (document.hidden) {
                stop();
            } else {
                start();
            }
        });

        show(0);
        start();
    });

    /* Product image lightbox. */
    var lightbox = document.querySelector("[data-lightbox]");
    if (lightbox) {
        var lightboxImage = lightbox.querySelector("[data-lightbox-image]");
        var lightboxCaption = lightbox.querySelector("[data-lightbox-caption]");
        var lightboxClose = lightbox.querySelector("[data-lightbox-close]");
        var previousFocus = null;

        var closeLightbox = function () {
            lightbox.hidden = true;
            document.body.style.overflow = "";
            if (previousFocus && typeof previousFocus.focus === "function") {
                previousFocus.focus();
            }
        };

        document.querySelectorAll("[data-lightbox-trigger]").forEach(function (trigger) {
            trigger.addEventListener("click", function () {
                previousFocus = trigger;
                if (lightboxImage) {
                    var source = trigger.getAttribute("data-lightbox-src");
                    var caption = trigger.getAttribute("data-lightbox-caption") || "";
                    lightboxImage.src = source;
                    lightboxImage.alt = caption;
                    if (lightboxCaption) {
                        lightboxCaption.textContent = caption;
                    }
                }
                lightbox.hidden = false;
                document.body.style.overflow = "hidden";
                if (lightboxClose) {
                    lightboxClose.focus();
                }
            });
        });

        if (lightboxClose) {
            lightboxClose.addEventListener("click", closeLightbox);
        }

        lightbox.addEventListener("click", function (event) {
            if (event.target === lightbox) {
                closeLightbox();
            }
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && !lightbox.hidden) {
                closeLightbox();
            }
        });
    }

    /* Quick view modal — populated from real product-card data. */
    var quickView = document.querySelector("[data-quick-view-modal]");
    if (quickView) {
        var qv = {
            image: quickView.querySelector("[data-quick-view-image]"),
            category: quickView.querySelector("[data-quick-view-category]"),
            name: quickView.querySelector("[data-quick-view-name]"),
            availability: quickView.querySelector("[data-quick-view-availability]"),
            price: quickView.querySelector("[data-quick-view-price]"),
            description: quickView.querySelector("[data-quick-view-description]"),
            details: quickView.querySelector("[data-quick-view-details]"),
            form: quickView.querySelector("[data-quick-view-form]"),
            next: quickView.querySelector("[data-quick-view-next]"),
            soldOut: quickView.querySelector("[data-quick-view-sold-out]")
        };
        var qvClose = quickView.querySelector(".quick-view__close");
        var qvPreviousFocus = null;

        var closeQuickView = function () {
            quickView.hidden = true;
            document.body.style.overflow = "";
            if (qvPreviousFocus && typeof qvPreviousFocus.focus === "function") {
                qvPreviousFocus.focus();
            }
        };

        document.querySelectorAll("[data-quick-view]").forEach(function (button) {
            button.addEventListener("click", function () {
                qvPreviousFocus = button;

                var name = button.getAttribute("data-name") || "";
                var image = button.getAttribute("data-image") || "";
                var inStock = button.getAttribute("data-in-stock") === "1";

                if (qv.image) {
                    qv.image.src = image;
                    qv.image.alt = name;
                }
                if (qv.category) {
                    qv.category.textContent = button.getAttribute("data-category") || "";
                    qv.category.href = button.getAttribute("data-category-url") || "#";
                }
                if (qv.name) {
                    qv.name.textContent = name;
                }
                if (qv.availability) {
                    qv.availability.textContent = button.getAttribute("data-availability") || "";
                }
                if (qv.price) {
                    qv.price.textContent = button.getAttribute("data-price") || "";
                }
                if (qv.description) {
                    qv.description.textContent = button.getAttribute("data-description") || "";
                }
                if (qv.details) {
                    qv.details.href = button.getAttribute("data-url") || "#";
                }
                if (qv.form) {
                    qv.form.action = button.getAttribute("data-cart-url") || "#";
                    qv.form.hidden = !inStock;
                }
                if (qv.next) {
                    qv.next.value = button.getAttribute("data-next") || "";
                }
                if (qv.soldOut) {
                    qv.soldOut.hidden = inStock;
                }

                quickView.hidden = false;
                document.body.style.overflow = "hidden";
                if (qvClose) {
                    qvClose.focus();
                }
            });
        });

        quickView.querySelectorAll("[data-quick-view-close]").forEach(function (element) {
            element.addEventListener("click", closeQuickView);
        });

        document.addEventListener("keydown", function (event) {
            if (event.key === "Escape" && !quickView.hidden) {
                closeQuickView();
            }
        });
    }

    /* Lightweight skeleton state while product images load. */
    document.querySelectorAll(
        ".product-card__media, .product-detail__media, .cart-item__media, .promo-slide__media"
    ).forEach(function (wrapper) {
        var image = wrapper.querySelector("img");
        if (!image) {
            return;
        }
        wrapper.classList.add("is-loading");
        var done = function () {
            wrapper.classList.remove("is-loading");
        };
        if (image.complete && image.naturalWidth > 0) {
            done();
        } else {
            image.addEventListener("load", done);
            image.addEventListener("error", done);
        }
    });
})();
