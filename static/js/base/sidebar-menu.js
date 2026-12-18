document.addEventListener("DOMContentLoaded", () => {
    const sidebar = document.querySelector(".app-sidebar");
    const groups = document.querySelectorAll(".sidebar-group");
    const moduleToggles = document.querySelectorAll(".sidebar-module-toggle");
    const mobileSidebarToggle = document.getElementById("mobileSidebarToggle");

    let mobileOverlay = document.querySelector(".sidebar-mobile-overlay");

    if (!mobileOverlay) {
        mobileOverlay = document.createElement("div");
        mobileOverlay.className = "sidebar-mobile-overlay";
        document.body.appendChild(mobileOverlay);
    }

    function isMobileSidebarMode() {
        return window.matchMedia("(max-width: 768px)").matches;
    }

    function openMobileSidebar() {
        if (!isMobileSidebarMode()) return;

        document.body.classList.add("mobile-sidebar-open");
        mobileSidebarToggle?.setAttribute("aria-expanded", "true");
        mobileSidebarToggle?.setAttribute("aria-label", "Cerrar menú principal");
    }

    function closeMobileSidebar() {
        document.body.classList.remove("mobile-sidebar-open");
        mobileSidebarToggle?.setAttribute("aria-expanded", "false");
        mobileSidebarToggle?.setAttribute("aria-label", "Abrir menú principal");
        closeAllMenus();
    }

    function toggleMobileSidebar() {
        if (document.body.classList.contains("mobile-sidebar-open")) {
            closeMobileSidebar();
        } else {
            openMobileSidebar();
        }
    }

    mobileSidebarToggle?.addEventListener("click", (event) => {
        event.preventDefault();
        event.stopPropagation();
        toggleMobileSidebar();
    });

    mobileOverlay?.addEventListener("click", () => {
        closeMobileSidebar();
    });

    function setGroupOpen(group, isOpen) {
        const toggle = group.querySelector(":scope > .sidebar-toggle");

        group.classList.toggle("open", isOpen);
        toggle?.setAttribute("aria-expanded", String(isOpen));
    }

    function closeAllMenus() {
        groups.forEach((group) => {
            setGroupOpen(group, false);
        });
    }

    function clearSidebarActive() {
        document.querySelectorAll(".sidebar-link, .sidebar-sublink").forEach((link) => {
            link.classList.remove("active");
        });

        document.querySelectorAll(".sidebar-toggle").forEach((toggle) => {
            toggle.classList.remove("active");
        });
    }

    function activarOpcionSidebarPorTabId(tabId) {
        if (!tabId) return false;

        const opcion = Array.from(
            document.querySelectorAll(".sidebar-sublink[data-tab-id]")
        ).find((link) => link.dataset.tabId === tabId);

        if (!opcion) return false;

        clearSidebarActive();
        opcion.classList.add("active");

        const group = opcion.closest(".sidebar-group");
        group?.querySelector(":scope > .sidebar-toggle")?.classList.add("active");

        const module = opcion.closest("[data-sidebar-module]");
        const moduleToggle = module?.querySelector(":scope > .sidebar-module-toggle");
        if (moduleToggle) {
            setModuleOpen(moduleToggle, true);
        }

        return true;
    }

    function setModuleOpen(toggle, isOpen) {
        const items = toggle.nextElementSibling;

        if (!items?.classList.contains("sidebar-module-items")) return;

        toggle.setAttribute("aria-expanded", String(isOpen));
        items.hidden = !isOpen;

        // SIPRES-SIDEBAR-SCROLL-01: reposicionar cualquier módulo, incluso al restaurar su estado.
        const group = toggle.closest(".sidebar-group");
        const groupToggle = group?.querySelector(":scope > .sidebar-toggle");
        const submenu = group?.querySelector(":scope > .sidebar-submenu");
        if (!isMobileSidebarMode() && group?.classList.contains("open") && groupToggle && submenu) {
            requestAnimationFrame(() => {
                if (group.classList.contains("open")) positionSubmenu(groupToggle, submenu);
            });
        }
    }

    moduleToggles.forEach((toggle) => {
        const module = toggle.closest("[data-sidebar-module]");
        const moduleName = module?.dataset.sidebarModule;
        const storageKey = moduleName ? `sipres.sidebar.rrhh.${moduleName}` : null;
        const savedState = storageKey ? window.localStorage.getItem(storageKey) : null;

        if (savedState !== null) {
            setModuleOpen(toggle, savedState === "open");
        }

        toggle.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();

            const isOpen = toggle.getAttribute("aria-expanded") === "true";
            setModuleOpen(toggle, !isOpen);

            if (storageKey) {
                window.localStorage.setItem(storageKey, isOpen ? "closed" : "open");
            }
        });
    });

    function normalizarTexto(texto) {
        return (texto || "")
            .toLowerCase()
            .normalize("NFD")
            .replace(/[\u0300-\u036f]/g, "")
            .trim();
    }

    function activarModuloSidebarPorNombre(nombreModulo) {
        const moduloBuscado = normalizarTexto(nombreModulo);

        clearSidebarActive();

        document.querySelectorAll(".sidebar-link, .sidebar-toggle").forEach((item) => {
            const texto = normalizarTexto(item.textContent);

            if (texto === moduloBuscado) {
                item.classList.add("active");
            }
        });
    }

    function detectarModuloDesdeTitulo(titulo) {
        const texto = normalizarTexto(titulo);

        if (texto.startsWith("direccion")) {
            return "Dirección";
        }

        if (
            texto.startsWith("rh") ||
            texto.startsWith("rrhh") ||
            texto.includes("asistencia diaria") ||
            texto.includes("incapacidades") ||
            texto.includes("vacaciones") ||
            texto.includes("constancias") ||
            texto.includes("horarios") ||
            texto.includes("expedientes")
        ) {
            return "RRHH";
        }

        if (texto.startsWith("ventas")) {
            return "Ventas";
        }

        if (texto.startsWith("proyectos")) {
            return "Proyectos";
        }

        if (texto.startsWith("compras")) {
            return "Compras";
        }

        if (texto.startsWith("almacen")) {
            return "Almacén";
        }

        if (texto.startsWith("finanzas")) {
            return "Finanzas";
        }

        if (texto.startsWith("mesa")) {
            return "Mesa";
        }

        if (texto.startsWith("sistema")) {
            return "Sistema";
        }

        if (texto.startsWith("mi espacio")) {
            return "Mi espacio";
        }

        return null;
    }

    function moduloPorRuta(ruta) {
        if (!ruta) return null;
        try {
            const url = new URL(ruta, window.location.origin);
            if (url.origin !== window.location.origin) return null;
            if (url.pathname.startsWith("/proyectos/")) return "Proyectos";
            if (url.pathname.startsWith("/almacen/")) return "Almacén";
            if (url.pathname.startsWith("/compras/")) return "Compras";
            if (url.pathname.startsWith("/direccion/")) return "Dirección";
            if (url.pathname.startsWith("/ventas/")) return "Ventas";
            if (url.pathname.startsWith("/finanzas/")) return "Finanzas";
            if (url.pathname.startsWith("/sistema/")) return "Sistema";
            if (url.pathname.startsWith("/rh/") || url.pathname.startsWith("/rrhh/")) return "RRHH";
            return null;
        } catch (_) {
            return null;
        }
    }

    function sincronizarSidebarConPestanaActiva() {
        const pestanaActiva = document.querySelector(".workspace-tab.active");
        if (!pestanaActiva) return;

        const moduloContexto = pestanaActiva.dataset.module;
        if (moduloContexto) {
            const etiquetas = {
                almacen: "Almacén", compras: "Compras", direccion: "Dirección",
                finanzas: "Finanzas", licitaciones: "Licitaciones", mesa_ayuda: "Mesa",
                mi_espacio: "Mi espacio", proyectos: "Proyectos",
                recursos_humanos: "RRHH", reglamento: "Reglamento",
                sistema: "Sistema", ventas: "Ventas",
            };
            if (etiquetas[moduloContexto]) {
                activarModuloSidebarPorNombre(etiquetas[moduloContexto]);
                return;
            }
        }

        const tabId = pestanaActiva.dataset.tabId;
        const iframe = Array.from(document.querySelectorAll(".workspace-panel.active iframe"))
            .find((element) => element.dataset.tabId === tabId);
        let rutaActual = "";
        try {
            // Navegación dentro del iframe no actualiza data-url de su pestaña.
            rutaActual = iframe?.contentWindow?.location?.pathname || "";
        } catch (_) {
            // No inspeccionar iframes de otros orígenes.
        }
        const rutaInicial = new URL(pestanaActiva.dataset.url || "/", window.location.origin).pathname;
        if (rutaActual && rutaActual !== rutaInicial) {
            const moduloActual = moduloPorRuta(rutaActual);
            if (moduloActual) {
                activarModuloSidebarPorNombre(moduloActual);
                return;
            }
        }
        if (activarOpcionSidebarPorTabId(tabId)) return;

        const modulo = moduloPorRuta(rutaActual || rutaInicial)
            || detectarModuloDesdeTitulo(pestanaActiva.dataset.title || pestanaActiva.textContent);
        if (modulo) activarModuloSidebarPorNombre(modulo);
        else clearSidebarActive();
    }

    function positionSubmenu(toggle, submenu) {
        if (isMobileSidebarMode()) {
            submenu.style.removeProperty("top");
            return;
        }
        const rect = toggle.getBoundingClientRect();
        const viewportHeight = window.innerHeight;
        const margin = 12;
        // Medir después de expandir y limitar siempre ambos bordes al viewport.
        const submenuHeight = submenu.getBoundingClientRect().height;
        const maxTop = Math.max(margin, viewportHeight - submenuHeight - margin);
        const top = Math.min(Math.max(margin, rect.top), maxTop);
        submenu.style.top = `${top}px`;
    }

    groups.forEach((group, index) => {
        const toggle = group.querySelector(".sidebar-toggle");
        const submenu = group.querySelector(".sidebar-submenu");

        if (!toggle || !submenu) return;

        if (!submenu.id) {
            submenu.id = `sidebar-submenu-${index + 1}`;
        }
        toggle.setAttribute("aria-controls", submenu.id);
        toggle.setAttribute("aria-expanded", "false");
        toggle.setAttribute("aria-haspopup", "true");

        toggle.addEventListener("click", (event) => {
            event.preventDefault();
            event.stopPropagation();

            const isOpen = group.classList.contains("open");

            closeAllMenus();
            clearSidebarActive();

            toggle.classList.add("active");

            if (!isOpen) {
                setGroupOpen(group, true);

                requestAnimationFrame(() => {
                    positionSubmenu(toggle, submenu);
                });
            }
        });

        submenu.addEventListener("click", (event) => {
            event.stopPropagation();
        });

        submenu.querySelectorAll(".sidebar-sublink").forEach((sublink) => {
            sublink.addEventListener("click", () => {
                if (sublink.getAttribute("aria-disabled") === "true") return;

                const module = sublink.closest("[data-sidebar-module]");
                if (module?.dataset.sidebarModule) {
                    window.localStorage.setItem(
                        `sipres.sidebar.rrhh.${module.dataset.sidebarModule}`,
                        "open"
                    );
                }

                clearSidebarActive();
                toggle.classList.add("active");
                sublink.classList.add("active");
                closeAllMenus();

                if (isMobileSidebarMode()) {
                    closeMobileSidebar();
                }
            });
        });
    });

    document.querySelectorAll(".app-sidebar > .sidebar-nav > .sidebar-link").forEach((link) => {
        link.addEventListener("click", () => {
            clearSidebarActive();
            link.classList.add("active");
            closeAllMenus();

            if (isMobileSidebarMode()) {
                closeMobileSidebar();
            }
        });
    });

    /*
     * Cerrar al dar clic fuera del sidebar.
     */
    document.addEventListener("click", (event) => {
        if (!sidebar) {
            closeAllMenus();
            return;
        }

        const clickDentroSidebar = sidebar.contains(event.target);

        if (!clickDentroSidebar) {
            closeAllMenus();
        }
    });

    document.addEventListener("sipres:workspace-context-updated", () => {
        sincronizarSidebarConPestanaActiva();
    });

    document.addEventListener("sipres:workspace-tab-activated", () => {
        sincronizarSidebarConPestanaActiva();
    });

    /*
     * Cerrar al presionar Escape.
     */
    document.addEventListener("keydown", (event) => {
        if (event.key === "Escape") {
            const openToggle = document.querySelector(
                ".sidebar-group.open > .sidebar-toggle"
            );
            const mobileMode = isMobileSidebarMode();

            closeAllMenus();
            closeMobileSidebar();

            if (mobileMode) {
                mobileSidebarToggle?.focus();
            } else {
                openToggle?.focus();
            }
        }
    });

    /*
     * Cerrar si se cambia tamaño, scroll o se toca una pestaña.
     */
    window.addEventListener("resize", () => {
        closeAllMenus();

        if (!isMobileSidebarMode()) {
            closeMobileSidebar();
        }
    });

    sidebar?.addEventListener("scroll", () => {
        if (!isMobileSidebarMode()) {
            closeAllMenus();
        }
    });

    document.querySelectorAll(".workspace-tab, .workspace-tabs, .workspace-panel, .app-main, .main-content").forEach((element) => {
        element.addEventListener("click", () => {
            closeAllMenus();

            if (isMobileSidebarMode()) {
                closeMobileSidebar();
            }
        });
    });

    /*
     * Cerrar submenús cuando el usuario interactúa realmente con los
     * iframes. La entrada del puntero no es interacción: puede formar
     * parte del recorrido natural desde el botón hasta el menú flotante.
     */
    function bindIframeCloseEvents() {
        document.querySelectorAll("iframe").forEach((iframe) => {
            if (iframe.dataset.sidebarCloseBound === "true") return;

            iframe.dataset.sidebarCloseBound = "true";

            iframe.addEventListener("focus", () => {
                closeAllMenus();
            });

            iframe.addEventListener("load", () => {
                closeAllMenus();
                if (iframe.closest(".workspace-panel.active")) {
                    sincronizarSidebarConPestanaActiva();
                }
            });
        });
    }

    bindIframeCloseEvents();

    const iframeObserver = new MutationObserver(() => {
        bindIframeCloseEvents();
    });

    const observarIframes = () => {
        if (!document.body) return;
        iframeObserver.observe(document.body, {
            childList: true,
            subtree: true,
        });
    };

    if (document.body) {
        observarIframes();
    } else {
        document.addEventListener("DOMContentLoaded", observarIframes, { once: true });
    }

    /*
 * Sincronizar sidebar cuando el usuario cambia de pestaña.
 */
    document.addEventListener("click", (event) => {
        const tab = event.target.closest(".workspace-tab, .workspace-tabs button, [data-tab-id]");

        if (!tab) return;

        setTimeout(() => {
            sincronizarSidebarConPestanaActiva();
        }, 50);
    });

    /*
     * Sincronizar también cuando se crean nuevas pestañas dinámicamente.
     */
    const tabsObserver = new MutationObserver(() => {
        setTimeout(() => {
            sincronizarSidebarConPestanaActiva();
        }, 50);
    });

    const tabsContainer =
        document.querySelector(".workspace-tabs") ||
        document.querySelector(".tabs-container") ||
        document.querySelector("[data-workspace-tabs]");

    if (tabsContainer) {
        tabsObserver.observe(tabsContainer, {
            childList: true,
            subtree: true,
            attributes: true,
            attributeFilter: ["class"],
        });
    }

    /*
     * Sincronizar al cargar la página.
     */
    setTimeout(() => {
        sincronizarSidebarConPestanaActiva();
    }, 100);
});
