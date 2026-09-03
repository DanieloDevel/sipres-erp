document.addEventListener(
    "DOMContentLoaded",
    function () {

        const modalElement =
            document.getElementById(
                "modalAsistenteFlujoCotizacion"
            );


        if (!modalElement) {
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


        modal.show();


        /*
         * Quitamos ?actualizar=1 de la URL.
         *
         * Así, si después el usuario presiona F5,
         * el asistente no vuelve a abrirse solo.
         */
        const url =
            new URL(
                window.location.href
            );


        url.searchParams.delete(
            "actualizar"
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
);