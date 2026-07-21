document.addEventListener("DOMContentLoaded", function () {
    const form = document.querySelector(".js-ventas-catalogo-filtros");
    const inputs = document.querySelectorAll(".js-ventas-catalogo-auto-submit");

    if (form && inputs.length) {
        let timer = null;

        inputs.forEach(function (input) {
            input.addEventListener("input", function () {
                clearTimeout(timer);

                timer = setTimeout(function () {
                    form.submit();
                }, 450);
            });

            input.addEventListener("change", function () {
                form.submit();
            });
        });
    }

    const copyButtons = document.querySelectorAll(".js-copy-to-clipboard");

    copyButtons.forEach(function (button) {
        button.addEventListener("click", function () {
            const text = button.dataset.copyText || "";

            if (!text) {
                return;
            }

            navigator.clipboard.writeText(text).then(function () {
                const originalHtml = button.innerHTML;

                button.innerHTML = '<i class="bi bi-check2"></i>';
                button.classList.remove("btn-outline-secondary");
                button.classList.add("btn-success");

                setTimeout(function () {
                    button.innerHTML = originalHtml;
                    button.classList.remove("btn-success");
                    button.classList.add("btn-outline-secondary");
                }, 1200);
            });
        });
    });
});