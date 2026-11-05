(function () {
    "use strict";
    const drawer = document.getElementById("siteSurveyAssignmentDrawer");
    if (!drawer) return;
    const backdrop = document.querySelector(".site-survey-drawer-backdrop");
    const form = drawer.querySelector(".js-site-survey-assignment-form");
    const select = form.querySelector("[name='cotizador']");
    const comment = form.querySelector("[name='comentario']");
    const message = form.querySelector(".js-assignment-message");
    const submit = form.querySelector(".js-assignment-submit");
    let returnFocus = null;
    function text(selector, value) { const node = drawer.querySelector(selector); if (node) node.textContent = value || "—"; }
    function close() { drawer.classList.remove("is-open"); drawer.setAttribute("aria-hidden", "true"); backdrop.hidden = true; document.body.classList.remove("site-survey-drawer-open"); if (returnFocus) returnFocus.focus(); }
    function open(button) {
        returnFocus = button; form.action = button.dataset.action; select.value = button.dataset.assigneeId || ""; comment.value = button.dataset.comment || ""; text(".js-comment-count", comment.value.length);
        text(".js-assignment-folio", button.dataset.folio); text(".js-assignment-client", button.dataset.client); text(".js-assignment-project", button.dataset.project); text(".js-current-assignee", button.dataset.assignee); text(".js-current-date", button.dataset.assignedAt); text(".js-current-actor", button.dataset.assignedBy);
        drawer.querySelector(".js-current-assignment").hidden = !button.dataset.assigneeId; text("#siteSurveyDrawerTitle", button.dataset.assigneeId ? "Reasignar cotizador" : "Asignar cotizador"); submit.querySelector("span").textContent = button.dataset.assigneeId ? "Guardar reasignación" : "Asignar";
        message.className = "alert d-none js-assignment-message"; message.textContent = ""; drawer.classList.add("is-open"); drawer.setAttribute("aria-hidden", "false"); backdrop.hidden = false; document.body.classList.add("site-survey-drawer-open"); window.setTimeout(() => select.focus(), 80);
    }
    document.querySelectorAll(".js-open-site-survey-assignment").forEach((button) => button.addEventListener("click", () => open(button)));
    document.querySelectorAll(".js-site-survey-drawer-close").forEach((button) => button.addEventListener("click", close));
    document.addEventListener("keydown", (event) => { if (event.key === "Escape" && drawer.classList.contains("is-open")) close(); });
    comment.addEventListener("input", () => text(".js-comment-count", comment.value.length));
    form.addEventListener("submit", async function (event) {
        event.preventDefault(); submit.disabled = true; message.className = "alert d-none js-assignment-message";
        try {
            const response = await fetch(form.action, {method: "POST", body: new FormData(form), credentials: "same-origin", headers: {"X-Requested-With": "XMLHttpRequest"}});
            const data = await response.json().catch(() => ({ok: false, message: "El servidor devolvió una respuesta inesperada."}));
            if (!response.ok || !data.ok) throw new Error([data.message, data.errors ? Object.values(data.errors).flat().join(" ") : ""].filter(Boolean).join(" "));
            message.className = "alert alert-success js-assignment-message"; message.textContent = data.message; window.setTimeout(() => window.location.reload(), 350);
        } catch (error) { message.className = "alert alert-danger js-assignment-message"; message.textContent = error.message || "No fue posible guardar la asignación."; submit.disabled = false; }
    });
}());
