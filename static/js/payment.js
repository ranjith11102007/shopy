/* SHOPY Phase 5 — Razorpay Test Mode checkout page.
 *
 * The server creates the gateway order and verifies every callback. This file
 * only opens Razorpay Checkout and forwards the signed result to the server.
 * It never reads, stores or submits card numbers, CVVs, UPI PINs or OTPs.
 */
(function () {
    "use strict";

    var configElement = document.getElementById("payment-config");
    var startButton = document.getElementById("payment-start");
    var statusElement = document.getElementById("payment-status");

    if (!configElement || !startButton || !statusElement) {
        return;
    }

    var config;
    try {
        config = JSON.parse(configElement.textContent);
    } catch (error) {
        return;
    }

    var csrfInput = document.querySelector("[name=csrfmiddlewaretoken]");
    var csrfToken = csrfInput ? csrfInput.value : "";
    var busy = false;
    var activePayload = null;

    function setStatus(message, state) {
        statusElement.textContent = message || "";
        statusElement.className = "payment-status";
        if (state) {
            statusElement.classList.add("payment-status--" + state);
        }
    }

    function setBusy(value) {
        busy = value;
        startButton.disabled = value;
        startButton.setAttribute("aria-busy", value ? "true" : "false");
    }

    function readJson(response) {
        return response.json().catch(function () {
            return {};
        });
    }

    function postForm(url, fields) {
        var body = new URLSearchParams();
        Object.keys(fields || {}).forEach(function (key) {
            body.set(key, fields[key]);
        });
        if (csrfToken) {
            body.set("csrfmiddlewaretoken", csrfToken);
        }
        return fetch(url, {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "X-CSRFToken": csrfToken,
                "X-Requested-With": "XMLHttpRequest"
            },
            body: body
        });
    }

    function verifyPayment(response) {
        activePayload = null;
        setBusy(true);
        setStatus("Verifying your payment securely…", "pending");

        postForm(config.callbackUrl, {
            razorpay_order_id: response.razorpay_order_id || "",
            razorpay_payment_id: response.razorpay_payment_id || "",
            razorpay_signature: response.razorpay_signature || ""
        })
            .then(function (result) {
                return readJson(result).then(function (data) {
                    return { ok: result.ok, data: data };
                });
            })
            .then(function (result) {
                var data = result.data || {};
                if (
                    result.ok &&
                    (data.status === "captured" ||
                        data.status === "already_processed")
                ) {
                    setStatus("Payment verified. Redirecting…", "success");
                    window.location.assign(
                        data.redirect_url || config.confirmationUrl
                    );
                    return;
                }
                if (data.status === "failed") {
                    setStatus(
                        "The payment failed. You can retry from the order page.",
                        "error"
                    );
                    window.location.assign(data.redirect_url || config.orderUrl);
                    return;
                }
                if (data.status === "not_captured") {
                    setStatus(
                        "The payment is not captured yet. Check the order page for the latest status.",
                        "warning"
                    );
                    window.location.assign(data.redirect_url || config.orderUrl);
                    return;
                }
                throw new Error(data.error || "verification_failed");
            })
            .catch(function () {
                setStatus(
                    "We could not verify the payment. Check your order page before trying again.",
                    "error"
                );
                setBusy(false);
            });
    }

    function openCheckout(payload) {
        if (typeof window.Razorpay !== "function") {
            throw new Error("checkout_unavailable");
        }

        activePayload = payload;

        var checkout = new window.Razorpay({
            key: payload.key_id,
            amount: payload.amount,
            currency: payload.currency,
            order_id: payload.gateway_order_id,
            name: "SHOPY",
            description: "Order " + (config.orderNumber || ""),
            image: config.logoUrl || undefined,
            handler: verifyPayment,
            modal: {
                ondismiss: function () {
                    var payload = activePayload;
                    activePayload = null;
                    setStatus(
                        "Payment was cancelled. Nothing was captured. You can try again when ready.",
                        "warning"
                    );
                    setBusy(false);
                    if (payload && payload.gateway_order_id) {
                        postForm(config.cancelUrl, {
                            gateway_order_id: payload.gateway_order_id
                        }).catch(function () {
                            /* The order stays safely payment pending. */
                        });
                    }
                }
            },
            theme: {
                color: "#6C3CE9"
            }
        });

        checkout.on("payment.failed", function () {
            setStatus(
                "The payment failed. Nothing was captured. You can try again.",
                "error"
            );
            setBusy(false);
        });

        checkout.open();
    }

    startButton.addEventListener("click", function () {
        if (busy) {
            return;
        }
        setBusy(true);
        setStatus("Creating a secure payment order…", "pending");

        postForm(config.initiateUrl, {})
            .then(function (result) {
                return readJson(result).then(function (data) {
                    return { ok: result.ok, data: data };
                });
            })
            .then(function (result) {
                if (!result.ok || !result.data.gateway_order_id) {
                    throw new Error(
                        (result.data && result.data.error) || "initiation_failed"
                    );
                }
                openCheckout(result.data);
            })
            .catch(function (error) {
                if (error && error.message === "checkout_unavailable") {
                    setStatus(
                        "Razorpay Checkout could not load. Check your connection and try again.",
                        "error"
                    );
                } else {
                    setStatus(
                        "The payment could not be started. Please try again.",
                        "error"
                    );
                }
                setBusy(false);
            });
    });
})();
