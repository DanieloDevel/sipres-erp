document.addEventListener("DOMContentLoaded", function () {

    const formularios =
        document.querySelectorAll(".js-anticipo-form");


    const formatoMoneda =
        new Intl.NumberFormat(
            "es-MX",
            {
                style: "currency",
                currency: "MXN",
            }
        );


    function numero(valor) {

        const resultado =
            Number.parseFloat(
                String(valor || "0")
                    .replace(",", ".")
            );

        return Number.isFinite(resultado)
            ? resultado
            : 0;

    }


    function fechaHoyLocal() {

        const ahora =
            new Date();

        const local =
            new Date(
                ahora.getTime()
                -
                ahora.getTimezoneOffset()
                * 60000
            );

        return local
            .toISOString()
            .slice(0, 10);

    }


    formularios.forEach(function (formulario) {

        const total =
            numero(
                formulario.dataset.total
            );


        const porcentaje =
            formulario.querySelector(
                ".js-anticipo-porcentaje"
            );


        const montoRecibido =
            formulario.querySelector(
                ".js-anticipo-monto-recibido"
            );


        const montoRequeridoTexto =
            formulario.querySelector(
                ".js-anticipo-monto-requerido"
            );


        const restanteTexto =
            formulario.querySelector(
                ".js-anticipo-restante"
            );


        const estado =
            formulario.querySelector(
                ".js-anticipo-estado"
            );


        const botonAnticipoCompleto =
            formulario.querySelector(
                ".js-anticipo-completo"
            );


        const botonPagoTotal =
            formulario.querySelector(
                ".js-pago-total"
            );


        const noRequiere =
            formulario.querySelector(
                ".js-anticipo-no-requiere"
            );


        const datosPago =
            formulario.querySelector(
                ".js-anticipo-datos-pago"
            );


        const formaPago =
            formulario.querySelector(
                ".js-anticipo-forma-pago"
            );


        const referencia =
            formulario.querySelector(
                ".js-anticipo-referencia"
            );


        const fechaPago =
            formulario.querySelector(
                ".js-anticipo-fecha-pago"
            );


        function calcularMontoRequerido() {

            return (
                total
                *
                numero(porcentaje.value)
                /
                100
            );

        }


        function actualizar() {

            const requerido =
                calcularMontoRequerido();


            const recibido =
                numero(
                    montoRecibido.value
                );


            const restante =
                Math.max(
                    requerido - recibido,
                    0
                );


            montoRequeridoTexto.textContent =
                formatoMoneda.format(
                    requerido
                );


            restanteTexto.textContent =
                formatoMoneda.format(
                    restante
                );


            /* ==========================================
               NO REQUIERE ANTICIPO
            =========================================== */

            if (noRequiere.checked) {

                datosPago.classList.add(
                    "d-none"
                );


                botonAnticipoCompleto.disabled = true;
                botonPagoTotal.disabled = true;


                estado.className =
                    "badge bg-secondary js-anticipo-estado";


                estado.textContent =
                    "No requiere anticipo";


                formaPago.required =
                    false;


                referencia.required =
                    false;


                fechaPago.required =
                    false;


                return;

            }


            botonAnticipoCompleto.disabled = false;
            botonPagoTotal.disabled = false;


            /* ==========================================
               MOSTRAR DATOS DE PAGO
            =========================================== */

            const hayPago =
                recibido > 0;


            datosPago.classList.toggle(
                "d-none",
                !hayPago
            );


            formaPago.required =
                hayPago;


            fechaPago.required =
                hayPago;


            /*
             * En efectivo puede no existir
             * una referencia bancaria.
             */
            referencia.required =
                hayPago
                &&
                formaPago.value !== "Efectivo";


            if (
                hayPago
                &&
                !fechaPago.value
            ) {

                fechaPago.value =
                    fechaHoyLocal();

            }


            /* ==========================================
               ESTADO VISUAL
            =========================================== */

            if (
                numero(porcentaje.value) <= 0
            ) {

                estado.className =
                    "badge bg-secondary js-anticipo-estado";


                estado.textContent =
                    "Pendiente de configurar";

            }

            else if (recibido <= 0) {

                estado.className =
                    "badge bg-info text-dark js-anticipo-estado";


                estado.textContent =
                    "Anticipo solicitado";

            }

            else if (
                recibido < requerido
            ) {

                estado.className =
                    "badge bg-warning text-dark js-anticipo-estado";


                estado.textContent =
                    "Pago parcial";

            }

            else if (
                recibido >= total
                &&
                total > 0
            ) {

                estado.className =
                    "badge bg-success js-anticipo-estado";


                estado.textContent =
                    "Pago completo recibido";

            }

            else {

                estado.className =
                    "badge bg-success js-anticipo-estado";


                estado.textContent =
                    "Anticipo recibido";

            }

        }


        porcentaje.addEventListener(
            "input",
            actualizar
        );


        montoRecibido.addEventListener(
            "input",
            actualizar
        );


        noRequiere.addEventListener(
            "change",
            actualizar
        );


        formaPago.addEventListener(
            "change",
            actualizar
        );


        botonAnticipoCompleto.addEventListener(
            "click",
            function () {

                const requerido =
                    calcularMontoRequerido();


                montoRecibido.value =
                    requerido.toFixed(2);


                actualizar();


                formaPago.focus();

            }
        );


        botonPagoTotal.addEventListener(
            "click",
            function () {

                montoRecibido.value =
                    total.toFixed(2);


                actualizar();


                formaPago.focus();

            }
        );


        actualizar();

    });

});