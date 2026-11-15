document.addEventListener("DOMContentLoaded", () => {
    const MESSAGE_EVENT_TYPE = "SIPRES_GLOBAL_MESSAGES";
    const AUTO_HIDE_MS = 6500;

    const iconByLevel = {
        success: "bi-check-circle-fill",
        error: "bi-exclamation-octagon-fill",
        warning: "bi-exclamation-triangle-fill",
        info: "bi-info-circle-fill",
    };

    let messageQueue = [];
    let activeMessage = false;
    let activeTimeout = null;
    let modalQueue = [];
    let activeModal = false;

    function normalizeLevel(tags) {
        const value = String(tags || "info").toLowerCase();

        if (value.includes("success")) return "success";
        if (value.includes("error") || value.includes("danger")) return "error";
        if (value.includes("warning")) return "warning";

        return "info";
    }

    function readDjangoMessages() {
        const container = document.getElementById("sipresDjangoMessages");

        if (!container) {
            return [];
        }

        const messages = Array.from(
            container.querySelectorAll("[data-sipres-message='true']")
        ).map((item) => {
            const rawTags = String(item.dataset.messageLevel || "info").toLowerCase();
            const level = normalizeLevel(rawTags);
            return {
                level,
                text: item.textContent.trim(),
                blocking: level === "error" || /\b(modal|blocking|bloqueante|requires-action)\b/.test(rawTags),
            };
        }).filter((message) => message.text.length > 0);

        container.remove();

        return messages;
    }

    function isInsideIframe() {
        return window.parent && window.parent !== window;
    }

    function sendMessagesToParent(messages) {
        if (!messages.length) return;

        try {
            window.parent.postMessage(
                {
                    type: MESSAGE_EVENT_TYPE,
                    messages: messages,
                },
                window.location.origin
            );
        } catch (error) {
            console.error("No se pudieron enviar los mensajes al panel principal.", error);
        }
    }

    function getMessageContainer() {
        let container = document.getElementById("sipresGlobalMessages");

        if (container) {
            return container;
        }

        container = document.createElement("div");
        container.id = "sipresGlobalMessages";
        container.className = "sipres-global-messages sipres-global-messages--floating";

        document.body.appendChild(container);

        return container;
    }

    function clearActiveTimeout() {
        if (activeTimeout) {
            window.clearTimeout(activeTimeout);
            activeTimeout = null;
        }
    }

    function closeCurrentMessage() {
        clearActiveTimeout();

        const container = getMessageContainer();
        container.innerHTML = "";

        activeMessage = false;
        showNextMessage();
    }

    function renderMessage(message) {
        const container = getMessageContainer();
        const level = normalizeLevel(message.level);
        const iconClass = iconByLevel[level] || iconByLevel.info;

        container.innerHTML = "";

        const box = document.createElement("div");
        box.className = `sipres-global-message sipres-global-message--${level}`;

        const icon = document.createElement("span");
        icon.className = "sipres-global-message__icon";
        icon.innerHTML = `<i class="bi ${iconClass}"></i>`;

        const content = document.createElement("div");
        content.className = "sipres-global-message__content";
        content.textContent = message.text;

        const closeButton = document.createElement("button");
        closeButton.type = "button";
        closeButton.className = "sipres-global-message__close";
        closeButton.title = "Cerrar mensaje";
        closeButton.innerHTML = `<i class="bi bi-x-lg"></i>`;
        closeButton.addEventListener("click", closeCurrentMessage);

        box.appendChild(icon);
        box.appendChild(content);
        box.appendChild(closeButton);

        container.appendChild(box);

        activeMessage = true;

        clearActiveTimeout();
        activeTimeout = window.setTimeout(closeCurrentMessage, AUTO_HIDE_MS);
    }

    function showNextMessage() {
        if (activeMessage) return;

        const nextMessage = messageQueue.shift();

        if (!nextMessage) {
            return;
        }

        renderMessage(nextMessage);
    }

    async function showNextModal() {
        if (activeModal) return;
        const nextMessage = modalQueue.shift();
        if (!nextMessage) return;

        if (!window.SiPREsModal?.informar) {
            messageQueue.unshift(nextMessage);
            showNextMessage();
            return;
        }

        activeModal = true;
        const isError = nextMessage.level === "error";
        await window.SiPREsModal.informar({
            titulo: isError ? "No fue posible completar la operación" : "Revisa esta advertencia",
            mensaje: nextMessage.text,
            variante: isError ? "danger" : "warning",
            icono: isError ? "bi-exclamation-octagon" : "bi-exclamation-triangle",
        });
        activeModal = false;
        showNextModal();
    }

    function enqueueMessages(messages) {
        if (!Array.isArray(messages) || !messages.length) return;

        messages.forEach((message) => {
            if (!message || !message.text) return;

            const normalized = {
                level: normalizeLevel(message.level),
                text: String(message.text),
                blocking: Boolean(message.blocking),
            };
            if (normalized.level === "error" || normalized.blocking) {
                modalQueue.push(normalized);
            } else {
                messageQueue.push(normalized);
            }
        });

        showNextMessage();
        showNextModal();
    }

    const initialMessages = readDjangoMessages();

    if (isInsideIframe()) {
        sendMessagesToParent(initialMessages);
        return;
    }

    window.addEventListener("message", (event) => {
        if (event.origin !== window.location.origin) {
            return;
        }

        const sourceIsWorkspace = Array.from(
            document.querySelectorAll(".workspace-panel iframe")
        ).some((iframe) => iframe.contentWindow === event.source);

        if (!sourceIsWorkspace) return;

        if (!event.data || event.data.type !== MESSAGE_EVENT_TYPE) {
            return;
        }

        enqueueMessages(event.data.messages || []);
    });

    window.SIPRES_SHOW_MESSAGES = enqueueMessages;

    enqueueMessages(initialMessages);
});
