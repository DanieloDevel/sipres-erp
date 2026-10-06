document.addEventListener("DOMContentLoaded", () => {
    const DEFAULT_TITLE = "Procesando...";
    const DEFAULT_TEXT = "Espera un momento, SiPREs está cargando la información.";

    function createOverlay() {
        let overlay = document.getElementById("sipresLoadingOverlay");

        if (overlay) return overlay;

        overlay = document.createElement("div");
        overlay.id = "sipresLoadingOverlay";
        overlay.className = "sipres-loading-overlay";

        overlay.innerHTML = `
            <div class="sipres-loading-overlay__box">
                <img src="/static/img/loading_sipres.gif" alt="Cargando" class="sipres-loading-overlay__gif">
                <h4 id="sipresLoadingTitle">${DEFAULT_TITLE}</h4>
                <p id="sipresLoadingText">${DEFAULT_TEXT}</p>
            </div>
        `;

        document.body.appendChild(overlay);

        return overlay;
    }

    function showLoader(title = DEFAULT_TITLE, text = DEFAULT_TEXT) {
        const overlay = createOverlay();
        const titleElement = document.getElementById("sipresLoadingTitle");
        const textElement = document.getElementById("sipresLoadingText");

        if (titleElement) titleElement.textContent = title;
        if (textElement) textElement.textContent = text;

        overlay.classList.add("is-active");
    }

    function hideLoader() {
        const overlay = document.getElementById("sipresLoadingOverlay");

        if (overlay) {
            overlay.classList.remove("is-active");
        }
    }

    function getFilenameFromDisposition(disposition) {
        if (!disposition) {
            return "reporte_asistencias.xlsx";
        }

        const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);

        if (utf8Match && utf8Match[1]) {
            return decodeURIComponent(utf8Match[1]);
        }

        const filenameMatch = disposition.match(/filename="?([^"]+)"?/i);

        if (filenameMatch && filenameMatch[1]) {
            return filenameMatch[1];
        }

        return "reporte_asistencias.xlsx";
    }

    async function downloadExcel(url, link) {
        const title = link.dataset.loaderTitle || "Generando Excel...";
        const text = link.dataset.loaderText || "Espera un momento, el archivo se descargará automáticamente.";

        showLoader(title, text);

        try {
            const response = await fetch(url, {
                method: "GET",
                credentials: "same-origin",
                headers: {
                    "X-Requested-With": "XMLHttpRequest",
                },
            });

            if (!response.ok) {
                throw new Error("No se pudo generar el archivo Excel.");
            }

            const blob = await response.blob();
            const disposition = response.headers.get("Content-Disposition");
            const filename = getFilenameFromDisposition(disposition);

            const downloadUrl = window.URL.createObjectURL(blob);
            const tempLink = document.createElement("a");

            tempLink.href = downloadUrl;
            tempLink.download = filename;

            document.body.appendChild(tempLink);
            tempLink.click();

            tempLink.remove();
            window.URL.revokeObjectURL(downloadUrl);
        } catch (error) {
            console.error(error);
            window.SiPREsModal.informar({ titulo: "Error de descarga", mensaje: "No se pudo descargar el archivo Excel. Intenta nuevamente.", variante: "danger" });
        } finally {
            hideLoader();
        }
    }

    const pageLoaderLinks = document.querySelectorAll("[data-sipres-page-loader='true']");

    pageLoaderLinks.forEach((link) => {
        link.addEventListener("click", () => {
            const title = link.dataset.loaderTitle || "Cargando...";
            const text = link.dataset.loaderText || "Consultando información, espera un momento.";

            showLoader(title, text);
        });
    });

    const formsWithLoader = document.querySelectorAll("[data-sipres-loader='true']");

    formsWithLoader.forEach((form) => {
        form.addEventListener("submit", () => {
            const title = form.dataset.loaderTitle || "Cargando...";
            const text = form.dataset.loaderText || "Consultando información, espera un momento.";

            showLoader(title, text);
        });
    });

    const excelLinks = document.querySelectorAll("[data-sipres-excel-download='true']");

    excelLinks.forEach((link) => {
        link.addEventListener("click", (event) => {
            event.preventDefault();

            const url = link.getAttribute("href");

            if (!url || url === "#") {
                window.SiPREsModal.informar({ titulo: "Ruta no disponible", mensaje: "No se encontró la ruta de descarga.", variante: "warning" });
                return;
            }

            downloadExcel(url, link);
        });
    });
});
