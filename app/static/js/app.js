// app/static/js/app.js — perilaku bersama semua halaman (Module 29): tema, drawer mobile, toast.
(() => {
    const root = document.documentElement;
    const app = document.getElementById("app");

    function escapeHtml(text) {
        const div = document.createElement("div");
        div.textContent = text == null ? "" : String(text);
        return div.innerHTML;
    }

    function storageGet(store, key) {
        try { return store.getItem(key); } catch (e) { return null; }
    }

    function storageSet(store, key, value) {
        try { store.setItem(key, value); } catch (e) { /* private mode / penuh: abaikan */ }
    }

    function toast(message, type = "success", ms = 3800) {
        const stack = document.getElementById("toasts");
        if (!stack) return;
        const el = document.createElement("div");
        el.className = `toast ${type}`;
        el.setAttribute("role", type === "error" ? "alert" : "status");
        el.textContent = message;
        stack.appendChild(el);
        setTimeout(() => el.remove(), ms);
    }

    // Tema: default gelap; pilihan disimpan per browser
    const themeBtn = document.getElementById("themeToggle");
    if (themeBtn) {
        themeBtn.addEventListener("click", () => {
            const next = root.dataset.theme === "light" ? "dark" : "light";
            root.dataset.theme = next;
            storageSet(localStorage, "bunted-theme", next);
        });
    }

    // Drawer sidebar di layar sempit
    document.querySelectorAll("[data-open-nav]").forEach((b) =>
        b.addEventListener("click", () => app && app.classList.add("nav-open")));
    document.querySelectorAll("[data-close-nav]").forEach((b) =>
        b.addEventListener("click", () => app && app.classList.remove("nav-open")));
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && app && app.classList.contains("nav-open")) app.classList.remove("nav-open");
    });

    // Logout: buang riwayat chat yang tersimpan di tab ini (bisa berisi data nasabah)
    document.querySelectorAll("[data-logout]").forEach((a) =>
        a.addEventListener("click", () => {
            try {
                Object.keys(sessionStorage)
                    .filter((k) => k.startsWith("bunted-chat:"))
                    .forEach((k) => sessionStorage.removeItem(k));
            } catch (e) { /* abaikan */ }
        }));

    window.BUNTED = { escapeHtml, toast, storageGet, storageSet };
})();
