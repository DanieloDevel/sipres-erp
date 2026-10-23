(function () {
    "use strict";

    const input = document.getElementById("rolesSearch");
    const form = document.getElementById("rolesSearchForm");
    const loader = document.getElementById("rolesSearchLoader");
    if (!input || !form) return;

    let timer = null;
    input.addEventListener("input", function () {
        window.clearTimeout(timer);
        if (loader) loader.classList.remove("d-none");
        timer = window.setTimeout(function () {
            form.requestSubmit();
        }, 350);
    });
}());
