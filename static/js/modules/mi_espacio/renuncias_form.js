document.addEventListener("DOMContentLoaded", function () {
    const testigo1 = document.querySelector("[data-renuncia-testigo-1]");
    const testigo2 = document.querySelector("[data-renuncia-testigo-2]");

    if (!testigo1 || !testigo2) {
        return;
    }

    function actualizarOpciones() {
        const valor1 = testigo1.value;
        const valor2 = testigo2.value;

        Array.from(testigo1.options).forEach(function (option) {
            option.disabled = false;

            if (option.value && option.value === valor2) {
                option.disabled = true;
            }
        });

        Array.from(testigo2.options).forEach(function (option) {
            option.disabled = false;

            if (option.value && option.value === valor1) {
                option.disabled = true;
            }
        });
    }

    testigo1.addEventListener("change", actualizarOpciones);
    testigo2.addEventListener("change", actualizarOpciones);

    actualizarOpciones();
});