document.addEventListener("DOMContentLoaded", () => {
    const loader = document.getElementById("sipresGlobalLoader");
    const loaderTitle = document.getElementById("sipresLoaderTitle");
    const loaderText = document.getElementById("sipresLoaderText");

    function showLoader(title = "Procesando...", text = "Espere un momento por favor.") {
        if (!loader) return;

        if (loaderTitle) loaderTitle.textContent = title;
        if (loaderText) loaderText.textContent = text;

        loader.classList.remove("d-none");
    }

    function hideLoader() {
        if (!loader) return;
        loader.classList.add("d-none");
    }

    window.SiPREsLoader = {
        show: showLoader,
        hide: hideLoader
    };

    /**
     * FORMULARIOS PESADOS
     * Solo aparecerá si el form tiene data-loader="true"
     */
    document.querySelectorAll("form[data-loader='true']").forEach((form) => {
        form.addEventListener("submit", () => {
            const title = form.dataset.loaderTitle || "Procesando...";
            const text = form.dataset.loaderText || "Espere un momento por favor.";

            showLoader(title, text);

            const buttons = form.querySelectorAll("button[type='submit'], input[type='submit']");
            buttons.forEach((button) => {
                button.disabled = true;
                button.classList.add("disabled");
            });
        });
    });

    /**
     * ENLACES PESADOS
     * Solo aparecerá si el link tiene data-loader-link="true"
     */
    document.querySelectorAll("a[data-loader-link='true']").forEach((link) => {
        link.addEventListener("click", () => {
            const title = link.dataset.loaderTitle || "Cargando...";
            const text = link.dataset.loaderText || "Espere un momento por favor.";

            showLoader(title, text);
        });
    });

    /**
     * Si el usuario regresa con atrás/adelante del navegador,
     * ocultamos el loader para evitar que se quede pegado.
     */
    window.addEventListener("pageshow", () => {
        hideLoader();
    });
});