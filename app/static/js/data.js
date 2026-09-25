// app/static/js/data.js — Module 29: tab tanpa reload, filter/cari tabel, default form.
(() => {
    const { toast } = window.BUNTED;

    // Tab: tautan ?tab= tetap berfungsi tanpa JS; dengan JS berpindah tanpa reload
    document.querySelectorAll("[data-tab]").forEach((tab) => {
        tab.addEventListener("click", (e) => {
            e.preventDefault();
            const name = tab.dataset.tab;
            document.querySelectorAll("[data-tab]").forEach((t) =>
                t.setAttribute("aria-selected", t === tab ? "true" : "false"));
            document.querySelectorAll('[role="tabpanel"]').forEach((p) => {
                p.hidden = p.id !== `panel-${name}`;
            });
            history.replaceState(null, "", `?tab=${name}`);
        });
    });

    // Cari + filter status per tabel
    function applyFilter(table) {
        const q = (document.querySelector(`[data-search="${table}"]`).value || "").trim().toLowerCase();
        const active = document.querySelector(`[data-filter="${table}"] [aria-pressed="true"]`);
        const status = active ? active.dataset.status : "";
        const rows = document.querySelectorAll(`[data-table="${table}"] tbody tr[data-status]`);
        let shown = 0;
        rows.forEach((row) => {
            const ok = (!status || row.dataset.status === status) && (!q || row.dataset.text.toLowerCase().includes(q));
            row.hidden = !ok;
            if (ok) shown++;
        });
        document.querySelector(`[data-table="${table}"] .empty-row`).hidden = shown > 0;
    }

    document.querySelectorAll("[data-search]").forEach((input) =>
        input.addEventListener("input", () => applyFilter(input.dataset.search)));
    document.querySelectorAll("[data-filter]").forEach((group) => {
        group.addEventListener("click", (e) => {
            const btn = e.target.closest("button[data-status]");
            if (!btn) return;
            group.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", b === btn ? "true" : "false"));
            applyFilter(group.dataset.filter);
        });
    });

    // Tanggal default hari ini (zona waktu lokal browser)
    const now = new Date();
    const today = new Date(now.getTime() - now.getTimezoneOffset() * 60000).toISOString().slice(0, 10);
    document.querySelectorAll("[data-default-today]").forEach((input) => { if (!input.value) input.value = today; });

    // Kolom alasan penolakan hanya relevan untuk status "ditolak"
    document.querySelectorAll("[data-reason-toggle]").forEach((select) => {
        const field = document.getElementById(select.dataset.reasonToggle);
        const input = field.querySelector("input");
        const sync = () => {
            const rejected = select.value === "ditolak";
            field.hidden = !rejected;
            input.required = rejected;
        };
        select.addEventListener("change", sync);
        sync();
    });

    // Pesan sukses dari Post/Redirect/Get juga muncul sebagai toast
    const flash = document.querySelector("[data-flash]");
    if (flash) toast(flash.textContent.trim());
})();
