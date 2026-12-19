/* SHOPY - Stripe Test Mode checkout page.
 * Server creates the Stripe Checkout Session and verifies payment on return/webhook.
 */
(function () {
    "use strict";

    var configElement = document.getElementById("payment-config");
    var startButton = document.getElementById("payment-start");
    var statusElement = document.getElementById("payment-status");
    if (!configElement || !startButton || !statusElement) return;

    var config;
    try { config = JSON.parse(configElement.textContent); } catch (e) { return; }

    var csrfInput = document.querySelector("[name=csrfmiddlewaretoken]");
    var csrfToken = csrfInput ? csrfInput.value : "";
    var busy = false;

    function setStatus(message, state) {
        statusElement.textContent = message || "";
        statusElement.className = "payment-status";
        if (state) statusElement.classList.add("payment-status--" + state);
    }
    function setBusy(value) {
        busy = value;
        startButton.disabled = value;
        startButton.setAttribute("aria-busy", value ? "true" : "false");
    }
    function readJson(response) { return response.json().catch(function () { return {}; }); }
    function postForm(url, fields) {
        var body = new URLSearchParams();
        Object.keys(fields || {}).forEach(function (key) { body.set(key, fields[key]); });
        if (csrfToken) body.set("csrfmiddlewaretoken", csrfToken);
        return fetch(url, {
            method: "POST",
            credentials: "same-origin",
            headers: { "X-CSRFToken": csrfToken, "X-Requested-With": "XMLHttpRequest" },
            body: body
        });
    }

    startButton.addEventListener("click", function () {
        if (busy) return;
        setBusy(true);
        setStatus("Creating a secure Stripe checkout session…", "pending");

        postForm(config.initiateUrl, {})
            .then(function (result) {
                return readJson(result).then(function (data) { return { ok: result.ok, data: data }; });
            })
            .then(function (result) {
                if (!result.ok || !result.data.checkout_url) {
                    var message = (result.data && result.data.error) || "The payment could not be started. Please try again.";
                    throw new Error(message);
                }
                setStatus("Redirecting to Stripe Checkout…", "pending");
                window.location.assign(result.data.checkout_url);
            })
            .catch(function (err) {
                var message = (err && err.message && err.message !== "initiation_failed")
                    ? err.message
                    : "The payment could not be started. Please try again.";
                setStatus(message, "error");
                setBusy(false);
            });
    });
})();
