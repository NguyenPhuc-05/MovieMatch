(() => {
    const room = document.querySelector("[data-screening]");
    const tickets = [...room.querySelectorAll("[data-ticket]")];
    if (!tickets.length) return;

    const storageKey = "moviematch-screening-v1";
    const draw = room.querySelector("[data-draw]");
    const pin = room.querySelector("[data-pin]");
    const announcement = room.querySelector("[data-announcement]");
    const panel = room.querySelector("[data-shortlist]");
    const list = room.querySelector("[data-pins]");
    let selected = 0;
    let remaining = tickets.slice(1);
    let pins = [];

    try {
        const saved = JSON.parse(localStorage.getItem(storageKey));
        if (Array.isArray(saved)) {
            pins = saved.filter(item => item && /^[1-9]\d*$/.test(item.id)
                && typeof item.title === "string").slice(0, 3);
        }
    } catch {
        // The room works in memory if browser storage is unavailable.
    }

    function renderPins() {
        list.replaceChildren();
        for (const item of pins) {
            const row = document.createElement("li");
            const link = document.createElement("a");
            link.href = "/recommendations/" + item.id;
            link.textContent = item.title;
            const description = document.createElement("span");
            description.className = "screening-pin-meta";
            description.textContent = [item.score, item.genres]
                .filter(value => typeof value === "string" && value).join(" · ");
            const remove = document.createElement("button");
            remove.type = "button";
            remove.textContent = "Bỏ ghim";
            remove.setAttribute("aria-label", "Bỏ ghim " + item.title);
            remove.addEventListener("click", () => {
                pins = pins.filter(entry => entry.id !== item.id);
                savePins();
                pin.focus();
                announcement.textContent = "Đã bỏ ghim " + item.title;
            });
            row.append(link, description, remove);
            list.append(row);
        }
        panel.hidden = !pins.length;
        syncPin();
    }

    function syncPin() {
        const isPinned = pins.some(item => item.id === tickets[selected].dataset.movieId);
        pin.setAttribute("aria-pressed", String(isPinned));
        pin.textContent = isPinned ? "Bỏ ghim phim này" : "Ghim phim này";
    }

    function savePins() {
        try {
            localStorage.setItem(storageKey, JSON.stringify(pins));
        } catch {
            // Preserve the current selection for this page.
        }
        renderPins();
    }

    draw.addEventListener("click", () => {
        const previous = tickets[selected];
        if (!remaining.length) remaining = tickets.filter(ticket => ticket !== previous);
        const next = remaining.splice(Math.floor(Math.random() * remaining.length), 1)[0];
        previous.hidden = true;
        previous.classList.remove("is-revealed");
        next.hidden = false;
        next.classList.add("is-revealed");
        selected = tickets.indexOf(next);
        syncPin();
        announcement.textContent = "Vé mới: " + next.querySelector("[data-title]").textContent;
    });

    pin.addEventListener("click", () => {
        const current = tickets[selected];
        const id = current.dataset.movieId;
        const title = current.querySelector("[data-title]").textContent;
        const isPinned = pins.some(item => item.id === id);
        if (!isPinned && pins.length === 3) {
            announcement.textContent = "Bàn đã đủ ba phim. Bỏ ghim một phim để thêm phim mới.";
            return;
        }
        pins = isPinned ? pins.filter(item => item.id !== id) : [...pins, {
            id, title,
            genres: current.querySelector("[data-genres]").textContent,
            score: current.querySelector("[data-score]").textContent,
        }];
        savePins();
        announcement.textContent = (isPinned ? "Đã bỏ ghim " : "Đã ghim ") + title;
    });

    draw.disabled = tickets.length < 2;
    room.querySelector("[data-controls]").hidden = false;
    renderPins();
})();
