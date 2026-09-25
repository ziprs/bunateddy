// app/static/js/upload.js — Module 29: upload drag & drop, progres job RQ (Module 28), daftar dokumen live.
(() => {
    const { toast } = window.BUNTED;
    const $ = (id) => document.getElementById(id);
    const ALLOWED = [".md", ".txt", ".pdf"];
    const POLL_MS = 1000;
    const POLL_LIMIT = 900; // ~15 menit

    const dropzone = $("dropzone");
    const fileInput = $("fileInput");
    const queueEl = $("uploadQueue");
    const grid = $("docGrid");
    const search = $("docSearch");

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        return node;
    }

    const extOf = (name) => (name.includes(".") ? name.slice(name.lastIndexOf(".")).toLowerCase() : "");

    // ---------------- Daftar dokumen ----------------
    function chunkPill(chunks) {
        if (chunks == null) return el("span", "pill", "index offline");
        if (chunks === 0) return el("span", "pill pill-amber", "belum ter-index");
        return el("span", "pill pill-green", `${chunks} chunk`);
    }

    function renderDocs(data, highlight) {
        grid.replaceChildren();
        if (!data.documents.length) {
            grid.appendChild(el("p", "hint", "Belum ada dokumen di knowledge base."));
        }
        data.documents.forEach((doc) => {
            const card = el("div", "card doc-card");
            card.dataset.name = doc.name;
            const meta = el("div", "file-meta");
            meta.append(el("div", "file-name", doc.name), el("div", "file-sub", `${doc.size_kb} KB`));
            card.append(el("span", `file-icon ${doc.ext}`, doc.ext), meta, chunkPill(doc.chunks));
            if (doc.name === highlight) card.classList.add("flash");
            grid.appendChild(card);
        });
        $("statDocs").textContent = data.documents.length;
        $("statChunks").textContent = data.total_chunks;
        const idx = $("statIndex");
        idx.replaceChildren(el("span", data.index_online ? "pill pill-green" : "pill pill-red", data.index_online ? "Online" : "Offline"));
        applySearch();
    }

    async function refreshDocs(highlight) {
        try {
            const response = await fetch("/upload/documents", { headers: { Accept: "application/json" } });
            if (response.ok) renderDocs(await response.json(), highlight);
        } catch (e) { /* biarkan daftar lama */ }
    }

    function applySearch() {
        const q = search.value.trim().toLowerCase();
        grid.querySelectorAll(".doc-card").forEach((card) => {
            card.hidden = q && !card.dataset.name.toLowerCase().includes(q);
        });
    }
    search.addEventListener("input", applySearch);

    // Datang dari chip "Sumber dokumen" di chat: sorot dokumennya
    const wanted = new URLSearchParams(location.search).get("doc");
    if (wanted) {
        const card = [...grid.querySelectorAll(".doc-card")].find((c) => c.dataset.name === wanted);
        if (card) {
            card.classList.add("flash");
            card.scrollIntoView({ block: "center", behavior: "smooth" });
        }
    }

    // ---------------- Antrian upload ----------------
    function addQueueItem(file) {
        const item = el("div", "card upload-item running");
        const ext = extOf(file.name).slice(1) || "?";
        const meta = el("div", "file-meta");
        const status = el("div", "file-sub", "Mengunggah…");
        meta.append(el("div", "file-name", file.name), status);
        const badge = el("span", "pill", "…");
        const progress = el("div", "progress");
        progress.appendChild(el("span"));
        item.append(el("span", `file-icon ${ext}`, ext), meta, badge, progress);
        queueEl.prepend(item);
        return {
            set(state, text, pillClass, pillText) {
                item.classList.remove("running", "done", "failed");
                item.classList.add(state);
                status.textContent = text;
                badge.className = `pill ${pillClass || ""}`;
                badge.textContent = pillText;
            },
        };
    }

    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

    async function pollJob(jobId, ui, filename) {
        for (let i = 0; i < POLL_LIMIT; i++) {
            await sleep(POLL_MS);
            let data;
            try {
                const response = await fetch(`/upload/status/${encodeURIComponent(jobId)}`, { headers: { Accept: "application/json" } });
                if (response.status === 401) { window.location.href = "/login"; return; }
                data = await response.json();
            } catch (e) {
                continue; // jaringan putus sesaat: coba lagi
            }
            if (data.status === "queued" || data.status === "deferred" || data.status === "scheduled") {
                ui.set("running", "Dalam antrean worker…", "pill-amber", "antre");
            } else if (data.status === "started") {
                ui.set("running", "Worker memecah dokumen & membuat embedding…", "pill-blue", "diproses");
            } else if (data.status === "finished") {
                ui.set("done", `Selesai · ${data.chunks ?? "?"} chunk siap dicari · cache jawaban dikosongkan`, "pill-green", "selesai");
                toast(`${filename} siap dipakai BUNTED (${data.chunks ?? "?"} chunk).`);
                refreshDocs(filename);
                return;
            } else if (data.status === "failed") {
                ui.set("failed", `Gagal di-index: ${data.error || "lihat log worker"}`, "pill-red", "gagal");
                return;
            } else {
                ui.set("failed", "Status job tidak diketahui (mungkin sudah kedaluwarsa).", "pill", "?");
                return;
            }
        }
        ui.set("failed", "Terlalu lama — cek `docker compose logs worker`.", "pill-amber", "timeout");
    }

    async function uploadOne(file) {
        const ui = addQueueItem(file);
        if (!ALLOWED.includes(extOf(file.name))) {
            ui.set("failed", "Format tidak didukung. Gunakan .md, .txt, atau .pdf.", "pill-red", "ditolak");
            return;
        }
        const body = new FormData();
        body.append("file", file);
        let response;
        try {
            response = await fetch("/upload", { method: "POST", body, headers: { Accept: "application/json" } });
        } catch (e) {
            ui.set("failed", "Gagal terhubung ke server.", "pill-red", "gagal");
            return;
        }
        if (response.status === 401) { window.location.href = "/login"; return; }
        let data = {};
        try { data = await response.json(); } catch (e) { /* bukan JSON */ }
        if (!response.ok) {
            const msg = response.status === 429 ? "Batas 5 unggahan per menit tercapai — coba lagi sebentar." : (data.detail || `HTTP ${response.status}`);
            ui.set("failed", msg, "pill-red", response.status === 429 ? "tunggu" : "gagal");
            return;
        }
        if (!data.job_id) {
            ui.set("failed", data.message || "Antrian tidak terjangkau.", "pill-amber", "tersimpan");
            refreshDocs(data.filename);
            return;
        }
        ui.set("running", "Dalam antrean worker…", "pill-amber", "antre");
        refreshDocs(data.filename);
        await pollJob(data.job_id, ui, data.filename);
    }

    async function handleFiles(files) {
        for (const file of files) {
            await uploadOne(file); // berurutan: jaga batas 5 unggahan/menit & urutan antrean
        }
    }

    // JS aktif: unggah lewat fetch, bukan submit form (form tetap berfungsi tanpa JS)
    dropzone.addEventListener("submit", (e) => e.preventDefault());
    fileInput.addEventListener("change", () => {
        if (fileInput.files.length) handleFiles([...fileInput.files]);
        fileInput.value = "";
    });
    ["dragenter", "dragover"].forEach((type) =>
        dropzone.addEventListener(type, (e) => { e.preventDefault(); dropzone.classList.add("drag"); }));
    ["dragleave", "drop"].forEach((type) =>
        dropzone.addEventListener(type, (e) => { e.preventDefault(); dropzone.classList.remove("drag"); }));
    dropzone.addEventListener("drop", (e) => {
        if (e.dataTransfer && e.dataTransfer.files.length) handleFiles([...e.dataTransfer.files]);
    });
})();
