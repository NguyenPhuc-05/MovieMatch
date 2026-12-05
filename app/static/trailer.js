(() => {
    const dialog = document.querySelector("[data-trailer-dialog]");
    if (!dialog || typeof dialog.showModal !== "function") return;

    const frame = dialog.querySelector("[data-trailer-frame]");
    const heading = dialog.querySelector("[data-trailer-heading]");
    const fallback = dialog.querySelector("[data-trailer-link]");
    let opener = null;

    document.addEventListener("click", event => {
        const button = event.target.closest("[data-trailer-id]");
        if (!button || event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
        const key = button.dataset.trailerId;
        if (!/^[A-Za-z0-9_-]{11}$/.test(key)) return;
        event.preventDefault();

        opener = button;
        heading.textContent = button.dataset.trailerTitle;
        fallback.href = button.href;
        const video = document.createElement("iframe");
        video.title = "Trailer " + heading.textContent;
        video.src = "https://www.youtube-nocookie.com/embed/" + key;
        video.referrerPolicy = "strict-origin-when-cross-origin";
        video.allow = "encrypted-media; picture-in-picture; fullscreen";
        video.allowFullscreen = true;
        frame.replaceChildren(video);
        dialog.showModal();
    });

    dialog.addEventListener("close", () => {
        frame.replaceChildren();
        opener?.focus();
        opener = null;
    });
})();
