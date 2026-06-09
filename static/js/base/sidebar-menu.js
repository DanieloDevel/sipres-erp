document.addEventListener("DOMContentLoaded", () => {
    const groups = document.querySelectorAll(".sidebar-group");
    const sidebarLinks = document.querySelectorAll(".sidebar-link");

    function closeAllMenus() {
        groups.forEach((group) => {
            group.classList.remove("open");
        });
    }

    function clearSidebarActive() {
        sidebarLinks.forEach((link) => {
            link.classList.remove("active");
        });
    }

    function positionSubmenu(toggle, submenu) {
        const rect = toggle.getBoundingClientRect();
        const viewportHeight = window.innerHeight;
        const margin = 12;

        submenu.style.top = `${rect.top}px`;

        const submenuHeight = submenu.offsetHeight;

        if (rect.top + submenuHeight > viewportHeight - margin) {
            const newTop = Math.max(margin, viewportHeight - submenuHeight - margin);
            submenu.style.top = `${newTop}px`;
        }
    }

    groups.forEach((group) => {
        const toggle = group.querySelector(".sidebar-toggle");
        const submenu = group.querySelector(".sidebar-submenu");

        if (!toggle || !submenu) return;

        toggle.addEventListener("click", (event) => {
            event.stopPropagation();

            const isOpen = group.classList.contains("open");

            closeAllMenus();
            clearSidebarActive();

            toggle.classList.add("active");

            if (!isOpen) {
                group.classList.add("open");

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
                clearSidebarActive();
                toggle.classList.add("active");
                closeAllMenus();
            });
        });
    });

    document.querySelectorAll(".app-sidebar > .sidebar-nav > .sidebar-link").forEach((link) => {
        link.addEventListener("click", () => {
            clearSidebarActive();
            link.classList.add("active");
            closeAllMenus();
        });
    });

    document.addEventListener("click", () => {
        closeAllMenus();
    });

    window.addEventListener("resize", () => {
        closeAllMenus();
    });

    document.querySelector(".app-sidebar")?.addEventListener("scroll", () => {
        closeAllMenus();
    });
});