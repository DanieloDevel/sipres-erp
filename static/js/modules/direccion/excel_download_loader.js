document.addEventListener("DOMContentLoaded", () => {
    const downloadLinks = document.querySelectorAll("[data-excel-download='true']");

    if (!downloadLinks.length) return;

    function createLoader() {
        let loader = document.getElementById("excelDownloadLoader");

        if (loader) return loader;

        loader = document.createElement("div");
        loader.id = "excelDownloadLoader";
        loader.className = "excel-download-loader";
        loader.innerHTML = `
            <div class="excel-download-loader__box">
                <img src="/static/img/loading_sipres.gif" alt="Cargando" class="excel-download-loader__gif">
                <h4>Generando archivo Excel...</h4>
                <p>Espera un momento, el archivo se descargará automáticamente.</p>
            </div>
        `;

        document.body.appendChild(loader);

        return loader;
    }

    function showLoader() {
        const loader = createLoader();
        loader.classList.add("is-active");
    }

    function hideLoader() {
        const loader = document.getElementById("excelDownloadLoader");

        if (loader) {
            loader.classList.remove("is-active");
        }
    }

    function getFilenameFromDisposition(disposition) {
        if (!disposition) {
            return "reporte.xlsx";
        }

        const filenameMatch = disposition.match(/filename="?([^"]+)"?/);

        if (filenameMatch && filenameMatch[1]) {
            return filenameMatch[1];
        }

        return "reporte.xlsx";
    }

    async function downloadExcel(url) {
        showLoader();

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

    downloadLinks.forEach((link) => {
        link.addEventListener("click", (event) => {
            event.preventDefault();

            const url = link.getAttribute("href");

            if (!url || url === "#") {
                window.SiPREsModal.informar({ titulo: "Ruta no disponible", mensaje: "No se encontró la ruta de descarga.", variante: "warning" });
                return;
            }

            downloadExcel(url);
        });
    });
});
