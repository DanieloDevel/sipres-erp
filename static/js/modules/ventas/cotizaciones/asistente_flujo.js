function iniciarAsistenteFlujoCotizacion() {

        const modalElement =
            document.getElementById(
                "modalAsistenteFlujoCotizacion"
            );


        if (!modalElement) {
            return;
        }

        if (modalElement.dataset.sipresAutoOpened === "true") {
            return;
        }


        if (
            modalElement.dataset.autoOpen
            !== "true"
        ) {
            return;
        }


        if (
            typeof bootstrap === "undefined"
            ||
            !bootstrap.Modal
        ) {
            return;
        }


        const modal =
            bootstrap.Modal.getOrCreateInstance(
                modalElement
            );

        modalElement.dataset.sipresAutoOpened = "true";
        modal.show();


        /*
         * Quitamos los disparadores de un solo uso de la URL. Así, cerrar el
         * modal o presionar F5 no vuelve a abrir el asistente automáticamente.
         */
        const url =
            new URL(
                window.location.href
            );


        url.searchParams.delete(
            "actualizar"
        );
        url.searchParams.delete(
            "abrir_envio"
        );


        window.history.replaceState(
            {},
            "",
            url.pathname
            + (
                url.search
                    ? url.search
                    : ""
            )
            + (
                url.hash
                    ? url.hash
                    : ""
            )
        );

}

if (document.readyState === "loading") {
    document.addEventListener(
        "DOMContentLoaded",
        iniciarAsistenteFlujoCotizacion,
        { once: true }
    );
} else {
    iniciarAsistenteFlujoCotizacion();
}
