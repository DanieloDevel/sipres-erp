(() => {
    const form = document.getElementById("seguimientoFilters");

    if (!form) {
        return;
    }

    const search = form.querySelector('input[name="q"]');
    const selects = form.querySelectorAll("select");

    let timer = null;

    if (search) {
        search.addEventListener("input", () => {
            window.clearTimeout(timer);

            timer = window.setTimeout(() => {
                form.submit();
            }, 450);
        });
    }

    selects.forEach((select) => {
        select.addEventListener("change", () => {
            form.submit();
        });
    });
})();