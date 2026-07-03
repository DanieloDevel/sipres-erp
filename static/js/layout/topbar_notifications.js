document.addEventListener("DOMContentLoaded", function () {
    const btn = document.getElementById("topbarNotificationBtn");
    const countBadge = document.getElementById("topbarNotificationCount");
    const panel = document.getElementById("topbarNotificationPanel");
    const list = document.getElementById("topbarNotificationList");
    const summary = document.getElementById("topbarNotificationSummary");

    if (!btn || !countBadge || !panel || !list || !summary) {
        return;
    }

    const notificacionesUrl = btn.dataset.notificacionesUrl;
    const marcarVistaBaseUrl = btn.dataset.marcarVistaBaseUrl || "/sistema/notificaciones/";

    if (!notificacionesUrl) {
        return;
    }

    function obtenerCSRFToken() {
        const cookie = document.cookie
            .split("; ")
            .find(row => row.startsWith("csrftoken="));

        if (!cookie) {
            return "";
        }

        return decodeURIComponent(cookie.split("=")[1]);
    }

    async function marcarVista(notificacionId) {
        const url = `${marcarVistaBaseUrl}${notificacionId}/vista/`;

        try {
            const response = await fetch(url, {
                method: "POST",
                credentials: "same-origin",
                headers: {
                    "X-CSRFToken": obtenerCSRFToken(),
                    "X-Requested-With": "XMLHttpRequest"
                }
            });

            if (!response.ok) {
                console.error("No se pudo marcar la notificación como vista:", response.status);
                return false;
            }

            const data = await response.json();
            return data.ok === true;

        } catch (error) {
            console.error("Error al marcar notificación como vista:", error);
            return false;
        }
    }

    function abrirPestanaNotificacion(notificacion) {
        const tabUrl = notificacion.url_destino || "";
        const tabId = notificacion.tab_id || "notificacion-sistema";
        const tabTitle = notificacion.tab_title || notificacion.titulo || "Notificación";
        const tabIcon = notificacion.tab_icon || "bi-bell";

        panel.classList.remove("show");

        if (!tabUrl) {
            return;
        }

        const sidebarLink = document.querySelector(`[data-tab-url="${tabUrl}"]`);

        if (sidebarLink) {
            sidebarLink.click();
            return;
        }

        const linkTemporal = document.createElement("a");
        linkTemporal.href = tabUrl;
        linkTemporal.dataset.openTab = "true";
        linkTemporal.dataset.tabId = tabId;
        linkTemporal.dataset.tabTitle = tabTitle;
        linkTemporal.dataset.tabIcon = tabIcon;
        linkTemporal.dataset.tabUrl = tabUrl;
        linkTemporal.style.position = "fixed";
        linkTemporal.style.left = "-9999px";

        document.body.appendChild(linkTemporal);
        linkTemporal.click();
        document.body.removeChild(linkTemporal);
    }

    function renderizarNotificaciones(data) {
        const total = Number(data.total_pendientes || 0);
        const notificaciones = data.notificaciones || [];

        if (total > 0) {
            btn.classList.add("has-notifications");
            countBadge.textContent = total > 99 ? "99+" : total;
            summary.textContent = total === 1 ? "1 pendiente" : `${total} pendientes`;
            btn.title = total === 1 ? "1 notificación pendiente" : `${total} notificaciones pendientes`;
        } else {
            btn.classList.remove("has-notifications");
            countBadge.textContent = "0";
            summary.textContent = "Sin pendientes";
            btn.title = "Notificaciones";
        }

        if (!notificaciones.length) {
            list.innerHTML = `
                <div class="topbar-notification-empty">
                    <i class="bi bi-bell-slash"></i>
                    <span>No hay notificaciones pendientes.</span>
                </div>
            `;
            return;
        }

        list.innerHTML = "";

        notificaciones.forEach(function (notificacion) {
            const item = document.createElement("button");
            item.type = "button";
            item.className = "topbar-notification-item";

            item.innerHTML = `
                <div class="topbar-notification-item-icon">
                    <i class="bi ${notificacion.tab_icon || "bi-bell"}"></i>
                </div>
                <div class="topbar-notification-item-body">
                    <strong>${notificacion.titulo}</strong>
                    <span>${notificacion.mensaje}</span>
                    <small>${notificacion.fecha} · ${notificacion.modulo_origen || "Sistema"}</small>
                </div>
            `;

            item.addEventListener("click", async function () {
                const marcada = await marcarVista(notificacion.id);

                if (marcada) {
                    item.remove();
                    await cargarNotificaciones();
                }

                abrirPestanaNotificacion(notificacion);
            });

            list.appendChild(item);
        });
    }

    async function cargarNotificaciones() {
        try {
            const response = await fetch(notificacionesUrl, {
                method: "GET",
                headers: {
                    "X-Requested-With": "XMLHttpRequest"
                }
            });

            if (!response.ok) {
                btn.classList.remove("has-notifications");
                countBadge.textContent = "0";
                summary.textContent = "Sin acceso";
                return;
            }

            const data = await response.json();
            renderizarNotificaciones(data);

        } catch (error) {
            btn.classList.remove("has-notifications");
            countBadge.textContent = "0";
            summary.textContent = "Sin conexión";
        }
    }

    btn.addEventListener("click", function (event) {
        event.stopPropagation();
        panel.classList.toggle("show");
        cargarNotificaciones();
    });

    panel.addEventListener("click", function (event) {
        event.stopPropagation();
    });

    document.addEventListener("click", function () {
        panel.classList.remove("show");
    });

    cargarNotificaciones();

    setInterval(cargarNotificaciones, 15000);
});