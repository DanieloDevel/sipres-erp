document.addEventListener("DOMContentLoaded", function () {

    const CLAVE_ESPERANDO =
        "sipres_ventas_regreso_whatsapp";


    let esperandoRegreso =
        sessionStorage.getItem(CLAVE_ESPERANDO) === "1";


    let salioDeSipres = false;


    /* ==========================================================
       CUANDO EL USUARIO ABRE WHATSAPP
    ========================================================== */

    document.addEventListener("submit", function (event) {

        const formularioWhatsapp =
            event.target.closest(
                "form.js-cotizacion-envio-whatsapp"
            );


        if (!formularioWhatsapp || event.defaultPrevented) {
            return;
        }


        /*
         * Guardamos la marca en ESTA pestaña de SiPREs.
         *
         * WhatsApp se abrirá en otra pestaña gracias a
         * target="_blank".
         */
        sessionStorage.setItem(
            CLAVE_ESPERANDO,
            "1"
        );


        esperandoRegreso = true;
        salioDeSipres = false;

    });


    /* ==========================================================
       DETECTAR QUE LA PESTAÑA PERDIÓ EL FOCO
    ========================================================== */

    window.addEventListener("blur", function () {

        if (!esperandoRegreso) {
            return;
        }


        salioDeSipres = true;

    });


    document.addEventListener(
        "visibilitychange",
        function () {

            if (!esperandoRegreso) {
                return;
            }


            if (
                document.visibilityState === "hidden"
            ) {

                salioDeSipres = true;

                return;
            }


            if (
                document.visibilityState === "visible"
                &&
                salioDeSipres
            ) {

                actualizarAlRegresar();

            }

        }
    );


    /* ==========================================================
       DETECTAR REGRESO A SIPRES
    ========================================================== */

    window.addEventListener("focus", function () {

        if (
            esperandoRegreso
            &&
            salioDeSipres
        ) {

            actualizarAlRegresar();

        }

    });


    /* ==========================================================
       ACTUALIZAR LA BANDEJA
    ========================================================== */

    function actualizarAlRegresar() {

        /*
         * Lo quitamos ANTES de recargar.
         *
         * Así la página nueva no entra en un ciclo
         * de recargas.
         */
        sessionStorage.removeItem(
            CLAVE_ESPERANDO
        );


        esperandoRegreso = false;
        salioDeSipres = false;


        /*
         * Un retraso pequeño permite que el navegador
         * termine completamente de devolver el foco
         * antes de recargar.
         */
        window.setTimeout(
            function () {

                window.location.reload();

            },
            150
        );

    }

});