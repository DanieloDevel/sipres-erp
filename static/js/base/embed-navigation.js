document.addEventListener("click", function (event) {
    const link = event.target.closest("[data-open-tab='true']");

    if (!link || window.parent === window) {
        return;
    }

    const url = link.dataset.tabUrl || link.getAttribute("href") || "";
    if (!url) {
        return;
    }

    event.preventDefault();

    window.parent.postMessage(
        {
            type: "sipres:open-workspace-tab",
            tab: {
                id: link.dataset.tabId || link.dataset.tabTitle || "sipres",
                title: link.dataset.tabTitle || link.textContent.trim() || "SiPREs",
                url,
                icon: link.dataset.tabIcon || "bi-circle",
                reload: link.dataset.tabReload !== "false"
            }
        },
        window.location.origin
    );
});
