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

    const STORAGE_NOTIFICACIONES_CHROME = "sipres_notificaciones_chrome_mostradas";

    let primeraCargaNotificaciones = true;
    let temporizadorAnimacionCampana = null;

    const sonidoNotificacion = new Audio(
        "/static/sounds/notificacion.mp3"
    );

    sonidoNotificacion.preload = "auto";

    let sonidoNotificacionesHabilitado = false;

    if (!notificacionesUrl) {
        return;
    }

    function obtenerCSRFToken() {
        const tokenRenderizado = String(btn.dataset.csrfToken || "").trim();
        if (tokenRenderizado && tokenRenderizado !== "NOTPROVIDED") {
            return tokenRenderizado;
        }

        const cookie = document.cookie
            .split("; ")
            .find(row => row.startsWith("csrftoken="));

        if (!cookie) {
            return "";
        }

        return decodeURIComponent(cookie.split("=")[1]);
    }

    async function habilitarSonidoNotificaciones() {
        if (sonidoNotificacionesHabilitado) {
            return;
        }

        try {
            sonidoNotificacion.volume = 0;

            await sonidoNotificacion.play();

            sonidoNotificacion.pause();
            sonidoNotificacion.currentTime = 0;
            sonidoNotificacion.volume = 1;

            sonidoNotificacionesHabilitado = true;
        } catch (error) {
            sonidoNotificacion.volume = 1;
        }
    }

    function reproducirSonidoNotificacion() {
        if (!sonidoNotificacionesHabilitado) {
            return;
        }

        try {
            sonidoNotificacion.pause();
            sonidoNotificacion.currentTime = 0;

            const reproduccion = sonidoNotificacion.play();

            if (reproduccion) {
                reproduccion.catch(function (error) {
                    console.debug(
                        "El navegador bloqueó temporalmente el sonido de notificación.",
                        error
                    );
                });
            }
        } catch (error) {
            console.debug(
                "No se pudo reproducir el sonido de notificación.",
                error
            );
        }
    }

    function navegadorSoportaNotificaciones() {
        return "Notification" in window;
    }

    async function solicitarPermisoNotificacionesChrome() {
        if (!navegadorSoportaNotificaciones()) {
            return "unsupported";
        }

        if (Notification.permission === "granted") {
            return "granted";
        }

        if (Notification.permission === "denied") {
            return "denied";
        }

        try {
            return await Notification.requestPermission();
        } catch (error) {
            console.error("No se pudo solicitar permiso de notificaciones:", error);
            return "denied";
        }
    }

    function obtenerIdsNotificacionesChromeMostradas() {
        try {
            const datos = localStorage.getItem(STORAGE_NOTIFICACIONES_CHROME);

            if (!datos) {
                return new Set();
            }

            const ids = JSON.parse(datos);

            if (!Array.isArray(ids)) {
                return new Set();
            }

            return new Set(ids.map(String));
        } catch (error) {
            return new Set();
        }
    }

    function guardarIdsNotificacionesChromeMostradas(idsSet) {
        const ids = Array.from(idsSet).slice(-200);
        localStorage.setItem(STORAGE_NOTIFICACIONES_CHROME, JSON.stringify(ids));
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

    function establecerPanelAbierto(abierto, devolverFoco = false) {
        panel.classList.toggle("show", abierto);
        panel.hidden = !abierto;
        btn.setAttribute("aria-expanded", String(abierto));
        if (devolverFoco) btn.focus();
    }

    function animarCampanaNueva() {
        window.clearTimeout(temporizadorAnimacionCampana);
        btn.classList.remove("has-new-notifications");
        void btn.offsetWidth;
        btn.classList.add("has-new-notifications");
        temporizadorAnimacionCampana = window.setTimeout(function () {
            btn.classList.remove("has-new-notifications");
        }, 650);
    }

    function abrirPestanaNotificacion(notificacion) {
        const rawUrl = String(notificacion.url_destino || "");
        const tabUrl = rawUrl.startsWith("/") && !rawUrl.startsWith("//")
            ? (window.SiPREsNavigationContext?.safeUrl(rawUrl, window.location.origin) || "")
            : "";
        const tabId = notificacion.tab_id || "notificacion-sistema";
        const tabTitle = notificacion.tab_title || notificacion.titulo || "Notificación";
        const tabIcon = notificacion.tab_icon || "bi-bell";

        establecerPanelAbierto(false);

        if (!tabUrl) {
            return;
        }

        if (typeof window.sipresOpenWorkspaceTab === "function") {
            window.sipresOpenWorkspaceTab({
                id: tabId,
                title: tabTitle,
                url: tabUrl,
                icon: tabIcon,
                reload: true
            });
            return;
        }

        const sidebarLink = Array.from(document.querySelectorAll("[data-tab-url]"))
            .find(link => link.dataset.tabUrl === tabUrl);

        if (sidebarLink) {
            sidebarLink.click();
            return;
        }

        /*
         * Respaldo para páginas antiguas sin workspace: quitamos embed=1
         * para que la navegación directa conserve el layout completo.
         */
        const urlCompleta = new URL(tabUrl, window.location.origin);
        urlCompleta.searchParams.delete("embed");
        window.location.assign(urlCompleta.toString());
    }

    function mostrarNotificacionChrome(notificacion) {
        if (!navegadorSoportaNotificaciones()) {
            return;
        }

        if (Notification.permission !== "granted") {
            return;
        }

        const titulo = notificacion.titulo || "Notificación SiPREs";
        const mensaje = notificacion.mensaje || "Tienes una nueva notificación pendiente.";

        const notificacionChrome = new Notification(titulo, {
            body: mensaje,
            tag: `sipres-notificacion-${notificacion.id}`,
            renotify: false,
            silent: false
        });

        notificacionChrome.onclick = async function () {
            window.focus();

            const marcada = await marcarVista(notificacion.id);
            if (marcada) {
                await cargarNotificaciones();
            }

            abrirPestanaNotificacion(notificacion);
            notificacionChrome.close();
        };
    }

    function procesarNotificacionesChrome(notificaciones) {
        if (!Array.isArray(notificaciones)) {
            return;
        }

        const idsMostradas =
            obtenerIdsNotificacionesChromeMostradas();

        let hayNotificacionesNuevas = false;

        notificaciones.forEach(function (notificacion) {
            const id = String(notificacion.id);
            const claveVisualizacion = String(
                notificacion.clave_visualizacion || id
            );

            if (!id || idsMostradas.has(claveVisualizacion)) {
                return;
            }

            if (
                notificacion.tab_id
                && typeof window.sipresMarkWorkspaceTabStale === "function"
            ) {
                window.sipresMarkWorkspaceTabStale(notificacion.tab_id);
            }

            /*
            * En la primera carga solamente registramos
            * las notificaciones existentes.
            *
            * Así evitamos que al iniciar SiPREs suenen
            * o aparezcan todas las pendientes anteriores.
            */
            const esSonora = ["ALERTA", "ADVERTENCIA"].includes(
                String(notificacion.tipo || "").toUpperCase()
            );

            if (!primeraCargaNotificaciones && esSonora) {
                hayNotificacionesNuevas = true;

                mostrarNotificacionChrome(
                    notificacion
                );
            }

            idsMostradas.add(claveVisualizacion);
        });

        guardarIdsNotificacionesChromeMostradas(
            idsMostradas
        );

        if (hayNotificacionesNuevas) {
            reproducirSonidoNotificacion();
            animarCampanaNueva();
        }

        primeraCargaNotificaciones = false;
    }

    function renderizarNotificaciones(data) {
        const total = Number(data.total_pendientes || 0);
        const notificaciones = data.notificaciones || [];

        if (total > 0) {
            btn.classList.add("has-notifications");
            countBadge.textContent = total > 99 ? "99+" : total;
            summary.textContent = total === 1 ? "1 pendiente" : `${total} pendientes`;
            btn.title = total === 1 ? "1 notificación pendiente" : `${total} notificaciones pendientes`;
            btn.setAttribute("aria-label", btn.title);
        } else {
            btn.classList.remove("has-notifications");
            countBadge.textContent = "0";
            summary.textContent = "Sin pendientes";
            btn.title = "Notificaciones";
            btn.setAttribute("aria-label", "Notificaciones. Sin pendientes");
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

            const iconoContenedor = document.createElement("div");
            iconoContenedor.className = "topbar-notification-item-icon";
            const icono = document.createElement("i");
            const claseIcono = /^bi-[a-z0-9-]+$/i.test(notificacion.tab_icon || "")
                ? notificacion.tab_icon
                : "bi-bell";
            icono.className = `bi ${claseIcono}`;
            iconoContenedor.appendChild(icono);

            const cuerpo = document.createElement("div");
            cuerpo.className = "topbar-notification-item-body";
            const titulo = document.createElement("strong");
            titulo.textContent = notificacion.titulo || "Notificación";
            const mensaje = document.createElement("span");
            mensaje.textContent = notificacion.mensaje || "";
            const fecha = document.createElement("small");
            fecha.textContent = `${notificacion.fecha || ""} · ${notificacion.modulo_origen || "Sistema"}`;
            cuerpo.append(titulo, mensaje, fecha);
            item.append(iconoContenedor, cuerpo);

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
                summary.textContent = "Sin acceso";
                return;
            }

            const data = await response.json();

            procesarNotificacionesChrome(data.notificaciones || []);
            renderizarNotificaciones(data);

        } catch (error) {
            summary.textContent = "Sin conexión";
        }
    }

    document.addEventListener(
        "pointerdown",
        habilitarSonidoNotificaciones,
        { once: true }
    );

    document.addEventListener(
        "keydown",
        habilitarSonidoNotificaciones,
        { once: true }
    );

    btn.addEventListener("click", async function (event) {
        event.stopPropagation();

        await solicitarPermisoNotificacionesChrome();

        establecerPanelAbierto(panel.hidden);
        cargarNotificaciones();
    });

    panel.addEventListener("click", function (event) {
        event.stopPropagation();
    });

    document.addEventListener("click", function () {
        establecerPanelAbierto(false);
    });

    document.addEventListener("keydown", function (event) {
        if (event.key !== "Escape" || panel.hidden) return;
        event.preventDefault();
        establecerPanelAbierto(false, true);
    });

    cargarNotificaciones();

    setInterval(cargarNotificaciones, 5000);
});
