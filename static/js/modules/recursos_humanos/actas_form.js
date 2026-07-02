document.addEventListener("DOMContentLoaded", function () {
    const trabajadorSelect = document.querySelector("[data-acta-trabajador]");
    const testigo1Select = document.querySelector("[data-acta-testigo-1]");
    const testigo2Select = document.querySelector("[data-acta-testigo-2]");

    if (!testigo1Select || !testigo2Select) {
        return;
    }

    function actualizarOpcionesTestigos() {
        const trabajadorId = trabajadorSelect ? trabajadorSelect.value : "";
        const testigo1Id = testigo1Select.value;
        const testigo2Id = testigo2Select.value;

        Array.from(testigo1Select.options).forEach(function (option) {
            option.hidden = false;
            option.disabled = false;

            if (option.value && trabajadorId && option.value === trabajadorId) {
                option.hidden = true;
                option.disabled = true;
            }
        });

        Array.from(testigo2Select.options).forEach(function (option) {
            option.hidden = false;
            option.disabled = false;

            if (option.value && trabajadorId && option.value === trabajadorId) {
                option.hidden = true;
                option.disabled = true;
            }

            if (option.value && testigo1Id && option.value === testigo1Id) {
                option.hidden = true;
                option.disabled = true;
            }
        });

        if (testigo1Select.value && trabajadorId && testigo1Select.value === trabajadorId) {
            testigo1Select.value = "";
        }

        if (testigo2Select.value && trabajadorId && testigo2Select.value === trabajadorId) {
            testigo2Select.value = "";
        }

        if (testigo2Select.value && testigo1Id && testigo2Select.value === testigo1Id) {
            testigo2Select.value = "";
        }
    }

    if (trabajadorSelect) {
        trabajadorSelect.addEventListener("change", actualizarOpcionesTestigos);
    }

    testigo1Select.addEventListener("change", actualizarOpcionesTestigos);
    testigo2Select.addEventListener("change", actualizarOpcionesTestigos);

    actualizarOpcionesTestigos();
});