// app/static/js/chat.js — Module 29: chat BUNTED.
// Mode Agent -> POST /chat (non-streaming, badge tool + sumber dari JSON).
// Mode Chat RAG -> POST /chat/stream (streaming, sumber dari header X-Sources).
// Semua teks dari server/LLM di-escape (escapeHtml / textContent) sebelum masuk DOM.
(() => {
    const { escapeHtml, toast, storageGet, storageSet } = window.BUNTED;
    const $ = (id) => document.getElementById(id);

    const USER_ID = document.body.dataset.userId;
    const ROLE = document.body.dataset.role;
    const CAN_READ_DATA = ROLE === "staff_finance" || ROLE === "supervisor";
    const CHAT_KEY = `bunted-chat:${USER_ID}`;
    const PREF_KEY = "bunted-chat-prefs";
    const HISTORY_WINDOW = 10; // sama dengan server (main.py)

    const scroller = $("chatScroll");
    const historyEl = $("history");
    const welcome = $("welcome");
    const form = $("chat-form");
    const input = $("message");
    const sendBtn = $("sendBtn");
    const scrollDownBtn = $("scrollDown");

    let conversation = []; // {role: "user"|"assistant", content} — dikirim ke server
    let saved = [];        // yang ditampilkan & disimpan di sessionStorage
    let busy = false;
    let controller = null;

    // ---------------- Ikon & elemen kecil ----------------
    function icon(name) {
        const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
        svg.setAttribute("class", "icon");
        const use = document.createElementNS("http://www.w3.org/2000/svg", "use");
        use.setAttribute("href", `#i-${name}`);
        svg.appendChild(use);
        return svg;
    }

    function el(tag, className, text) {
        const node = document.createElement(tag);
        if (className) node.className = className;
        if (text != null) node.textContent = text;
        return node;
    }

    function pill(cls, iconName, text, title) {
        const p = el("span", `pill ${cls}`);
        if (iconName) p.appendChild(icon(iconName));
        p.appendChild(document.createTextNode(text));
        if (title) p.title = title;
        return p;
    }

    // ---------------- Markdown ringan (aman) ----------------
    // Teks di-escape DULU, baru pola markdown diubah jadi tag -> tidak ada HTML dari LLM yang lolos.
    function inline(s) {
        return s
            .replace(/`([^`]+)`/g, "<code>$1</code>")
            .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
            .replace(/(^|[^*\w])\*([^*\s][^*]*?)\*(?!\*)/g, "$1<em>$2</em>");
    }

    function renderMarkdown(text) {
        const lines = escapeHtml(text).split("\n");
        let html = "";
        let para = [];
        let list = null;
        let inCode = false;
        let code = [];
        const flushPara = () => {
            if (para.length) html += `<p>${para.map(inline).join("<br>")}</p>`;
            para = [];
        };
        const closeList = () => {
            if (list) html += `</${list}>`;
            list = null;
        };
        for (const line of lines) {
            if (/^\s*```/.test(line)) {
                if (inCode) {
                    html += `<pre><code>${code.join("\n")}</code></pre>`;
                    code = [];
                    inCode = false;
                } else {
                    flushPara();
                    closeList();
                    inCode = true;
                }
                continue;
            }
            if (inCode) { code.push(line); continue; }

            const heading = line.match(/^\s*#{1,6}\s+(.*)$/);
            const ul = line.match(/^\s*[-*•]\s+(.*)$/);
            const ol = line.match(/^\s*(\d+)[.)]\s+(.*)$/);
            if (/^\s*([-*_])\1{2,}\s*$/.test(line)) {
                flushPara();
                closeList();
            } else if (heading) {
                flushPara();
                closeList();
                html += `<h4>${inline(heading[1])}</h4>`;
            } else if (ul || ol) {
                flushPara();
                const tag = ul ? "ul" : "ol";
                if (list !== tag) {
                    closeList();
                    html += tag === "ol" ? `<ol start="${parseInt(ol[1], 10)}">` : "<ul>";
                    list = tag;
                }
                html += `<li>${inline(ul ? ul[1] : ol[2])}</li>`;
            } else if (!line.trim()) {
                flushPara();
                closeList();
            } else if (list && /^\s{2,}\S/.test(line)) {
                html = html.replace(/<\/li>$/, `<br>${inline(line.trim())}</li>`);
            } else {
                closeList();
                para.push(line);
            }
        }
        if (inCode) html += `<pre><code>${code.join("\n")}</code></pre>`;
        flushPara();
        closeList();
        return html;
    }

    function withCursor(html) {
        const cursor = '<span class="cursor" aria-hidden="true"></span>';
        const match = html.match(/(<\/(?:p|li|h4|code)>)(<\/(?:ul|ol|pre)>)?$/);
        if (!match) return html + cursor;
        return html.slice(0, match.index) + cursor + html.slice(match.index);
    }

    // ---------------- Scroll ----------------
    const nearBottom = () => scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight < 140;

    function scrollToBottom(force = false) {
        if (force || nearBottom()) scroller.scrollTop = scroller.scrollHeight;
    }

    scroller.addEventListener("scroll", () => { scrollDownBtn.hidden = nearBottom(); });
    scrollDownBtn.addEventListener("click", () => {
        scroller.scrollTo({ top: scroller.scrollHeight, behavior: "smooth" });
    });

    // ---------------- Preferensi mode & retrieval ----------------
    const modeRadios = document.querySelectorAll('input[name="mode"]');
    const methodRadios = document.querySelectorAll('input[name="searchMethod"]');
    const ragToggle = $("useRagToggle");
    const rerankToggle = $("useRerankingToggle");

    const getMode = () => document.querySelector('input[name="mode"]:checked').value;
    const getMethod = () => document.querySelector('input[name="searchMethod"]:checked').value;

    function setMode(mode) {
        const radio = document.querySelector(`input[name="mode"][value="${mode}"]`);
        if (radio) radio.checked = true;
        syncSettings();
    }

    function syncSettings() {
        const agent = getMode() === "agent";
        const group = $("retrievalGroup");
        group.classList.toggle("is-disabled", agent);
        [ragToggle, rerankToggle, ...methodRadios].forEach((c) => { c.disabled = agent; });
        methodRadios.forEach((r) => { r.disabled = agent || !ragToggle.checked; });
        rerankToggle.disabled = agent || !ragToggle.checked;

        $("modeNote").textContent = agent
            ? (CAN_READ_DATA
                ? "Agent memilih sendiri: cari dokumen SOP atau ambil data operasional."
                : "Agent memilih tool sendiri. Data operasional tertutup untuk role Anda.")
            : "Jawaban mengalir token demi token. Selalu dari dokumen, tanpa data nasabah.";

        const chip = $("modeChip");
        chip.replaceChildren();
        if (agent) {
            chip.className = "pill pill-green";
            chip.append(icon("cpu"), document.createTextNode("Mode Agent"));
        } else {
            chip.className = "pill pill-violet";
            const label = ragToggle.checked
                ? `Chat RAG · ${getMethod()}${rerankToggle.checked ? " + rerank" : ""}`
                : "Chat · tanpa dokumen";
            chip.append(icon("activity"), document.createTextNode(label));
        }
        storageSet(localStorage, PREF_KEY, JSON.stringify({
            mode: getMode(), useRag: ragToggle.checked, method: getMethod(), rerank: rerankToggle.checked,
        }));
    }

    (function restorePrefs() {
        try {
            const p = JSON.parse(storageGet(localStorage, PREF_KEY) || "{}");
            if (p.mode) document.querySelector(`input[name="mode"][value="${p.mode}"]`)?.click();
            if (typeof p.useRag === "boolean") ragToggle.checked = p.useRag;
            if (typeof p.rerank === "boolean") rerankToggle.checked = p.rerank;
            if (p.method) document.querySelector(`input[name="searchMethod"][value="${p.method}"]`)?.click();
        } catch (e) { /* preferensi rusak: pakai default */ }
    })();
    [...modeRadios, ...methodRadios, ragToggle, rerankToggle].forEach((c) => c.addEventListener("change", syncSettings));
    syncSettings();

    // ---------------- Saran pertanyaan (per role) ----------------
    const SOP_SUGGESTIONS = [
        { icon: "file", tone: "pill-green", title: "Syarat kredit perorangan", q: "Apa saja syarat pengajuan kredit untuk nasabah perorangan?" },
        { icon: "alert", tone: "pill-red", title: "Sanksi pemalsuan dokumen", q: "Apa sanksi jika memalsukan dokumen saat mengajukan kredit?" },
        { icon: "book", tone: "pill-violet", title: "Syarat KUR", q: "Apa saja syarat mengajukan KUR?" },
        { icon: "clock", tone: "pill-amber", title: "Jam operasional cabang", q: "Jam berapa kantor cabang Surabaya buka?" },
    ];
    const DATA_SUGGESTIONS = [
        { icon: "database", tone: "pill-blue", title: "Pengajuan pending", q: "Berapa banyak pengajuan kredit yang statusnya pending?", data: true },
        { icon: "search", tone: "pill-blue", title: "Alasan penolakan", q: "Kenapa pengajuan kredit N-00305 ditolak?", data: true },
    ];

    function renderSuggestions() {
        const list = CAN_READ_DATA ? [SOP_SUGGESTIONS[0], DATA_SUGGESTIONS[0], SOP_SUGGESTIONS[1], DATA_SUGGESTIONS[1]] : SOP_SUGGESTIONS;
        const box = $("suggestions");
        box.replaceChildren();
        list.forEach((s) => {
            const b = el("button", "suggestion");
            b.type = "button";
            const ic = el("span", `s-icon pill ${s.tone}`);
            ic.appendChild(icon(s.icon));
            const txt = el("span");
            txt.append(el("span", "s-title", s.title), el("span", "s-text", s.q));
            b.append(ic, txt);
            b.addEventListener("click", () => {
                if (s.data && getMode() !== "agent") {
                    setMode("agent");
                    toast("Beralih ke mode Agent — hanya Agent yang bisa membaca data operasional.");
                }
                send(s.q);
            });
            box.appendChild(b);
        });
    }

    // ---------------- Render pesan ----------------
    function updateMeta() {
        const n = conversation.length;
        const sub = $("chatSubtitle");
        if (!n) sub.textContent = "Percakapan baru";
        else sub.textContent = n > HISTORY_WINDOW - 2
            ? `${n} pesan · ${HISTORY_WINDOW} pesan terakhir dipakai sebagai konteks`
            : `${n} pesan`;
        welcome.hidden = saved.length > 0;
    }

    function addUserRow(text) {
        const row = el("div", "msg-row user");
        const body = el("div", "msg-body");
        body.appendChild(el("div", "bubble", text)); // textContent: aman
        row.appendChild(body);
        historyEl.appendChild(row);
        welcome.hidden = true;
        scrollToBottom(true);
    }

    function addBotRow() {
        const row = el("div", "msg-row bot");
        const avatar = el("div", "bot-avatar", "B");
        avatar.setAttribute("aria-hidden", "true");
        const body = el("div", "msg-body");
        const parts = {
            row,
            badges: el("div", "badges"),
            bubble: el("div", "bubble md"),
            sources: el("div"),
            actions: el("div", "msg-actions"),
        };
        body.append(parts.badges, parts.bubble, parts.sources, parts.actions);
        row.append(avatar, body);
        historyEl.appendChild(row);
        scrollToBottom(true);
        return parts;
    }

    function toolPills(tool) {
        if (tool === "rag") return [pill("pill-green", "file", "Dokumen SOP", "Agent memanggil tool cari_dokumen_sop")];
        if (tool === "sql") return [pill("pill-blue", "database", "Data operasional", "Agent memanggil tool query_data_operasional")];
        if (tool === "mixed") return [...toolPills("rag"), ...toolPills("sql")];
        return [];
    }

    function renderBadges(target, meta) {
        target.replaceChildren();
        if (meta.mode === "agent") {
            if (meta.tool_used === "cache") {
                target.appendChild(pill("pill-amber", "zap", "Dari cache", "Jawaban diambil dari Redis tanpa memanggil LLM"));
                target.append(...toolPills(meta.source_tool));
            } else {
                target.append(...toolPills(meta.tool_used));
            }
            if (meta.blocked) {
                target.appendChild(pill("pill-red", "lock", "Akses data ditolak", "RBAC menolak tool query_data_operasional untuk role ini"));
            }
            const base = meta.tool_used === "cache" ? meta.source_tool : meta.tool_used;
            if ((!base || base === "none") && !meta.blocked) {
                target.appendChild(pill("", "cpu", "Tanpa tool", "Dijawab langsung oleh model tanpa mencari dokumen/data — verifikasi sendiri bila berisi fakta"));
            }
        } else {
            if (meta.retrieval === "ok") target.appendChild(pill("pill-violet", "activity", `RAG · ${meta.method}${meta.rerank ? " + rerank" : ""}`));
            else if (meta.retrieval === "empty") target.appendChild(pill("pill-amber", "search", "Tidak ada dokumen relevan"));
            else if (meta.retrieval === "error") target.appendChild(pill("pill-red", "alert", "Knowledge base tidak terjangkau"));
            else if (meta.retrieval === "off") target.appendChild(pill("", "activity", "Tanpa dokumen (RAG mati)"));
        }
        if (meta.stopped) target.appendChild(pill("", "stop", "Dihentikan"));
    }

    function renderSources(target, sources) {
        target.replaceChildren();
        if (!sources || !sources.length) return;
        const box = el("div", "sources");
        box.appendChild(el("span", "sources-title", "Sumber dokumen"));
        sources.forEach((name) => {
            const a = el("a", "source-chip");
            a.href = `/upload?doc=${encodeURIComponent(name)}`;
            a.title = `Lihat ${name} di Knowledge Base`;
            a.appendChild(icon("file"));
            a.appendChild(el("span", "", name)); // textContent: nama file dari upload user -> aman dari XSS
            box.appendChild(a);
        });
        target.appendChild(box);
    }

    function renderActions(parts, text, ms, retryQuestion) {
        const bar = parts.actions;
        bar.replaceChildren();
        if (text) {
            const copy = el("button", "icon-btn");
            copy.type = "button";
            copy.title = "Salin jawaban";
            copy.setAttribute("aria-label", "Salin jawaban");
            copy.appendChild(icon("copy"));
            copy.addEventListener("click", async () => {
                try {
                    await navigator.clipboard.writeText(text);
                    copy.replaceChildren(icon("check"));
                    setTimeout(() => copy.replaceChildren(icon("copy")), 1500);
                } catch (e) {
                    toast("Tidak bisa menyalin otomatis — blok teksnya lalu Ctrl+C.", "error");
                }
            });
            bar.appendChild(copy);
        }
        if (retryQuestion) {
            const retry = el("button", "icon-btn");
            retry.type = "button";
            retry.title = "Kirim ulang pertanyaan";
            retry.setAttribute("aria-label", "Kirim ulang pertanyaan");
            retry.appendChild(icon("refresh"));
            retry.addEventListener("click", () => send(retryQuestion));
            bar.appendChild(retry);
        }
        if (ms != null) {
            const label = ms < 1000 ? `${Math.max(1, Math.round(ms))} ms` : `${(ms / 1000).toLocaleString("id-ID", { maximumFractionDigits: 1 })} dtk`;
            bar.appendChild(el("span", "msg-time", label));
        }
    }

    function showThinking(parts, mode) {
        const steps = mode === "agent"
            ? ["Memahami pertanyaan…", "Menentukan perlu cari dokumen atau data…", "Menyusun jawaban…"]
            : [ragToggle.checked ? "Mencari di knowledge base…" : "Menyiapkan jawaban…", "Menyusun jawaban…"];
        parts.bubble.innerHTML =
            '<span class="thinking"><span class="typing-indicator"><span></span><span></span><span></span></span>' +
            '<span class="thinking-text"></span></span>';
        const label = parts.bubble.querySelector(".thinking-text");
        let i = 0;
        label.textContent = steps[0];
        const timer = setInterval(() => {
            if (i < steps.length - 1) label.textContent = steps[++i];
        }, 2200);
        return () => clearInterval(timer);
    }

    function renderError(parts, message, question) {
        parts.row.classList.add("is-error");
        parts.badges.replaceChildren();
        parts.bubble.replaceChildren(el("span", "", message));
        renderActions(parts, null, null, question);
    }

    // ---------------- Persistensi per tab (sessionStorage) ----------------
    function persist() {
        storageSet(sessionStorage, CHAT_KEY, JSON.stringify(saved));
    }

    function restore() {
        let items = [];
        try { items = JSON.parse(storageGet(sessionStorage, CHAT_KEY) || "[]"); } catch (e) { items = []; }
        items.forEach((m) => {
            if (m.role === "user") {
                addUserRow(m.content);
                conversation.push({ role: "user", content: m.content });
            } else {
                const parts = addBotRow();
                parts.bubble.innerHTML = renderMarkdown(m.content);
                renderBadges(parts.badges, m.meta || {});
                renderSources(parts.sources, m.meta && m.meta.sources);
                renderActions(parts, m.content, m.ms);
                conversation.push({ role: "assistant", content: m.content });
            }
        });
        saved = items;
        updateMeta();
        scrollToBottom(true);
    }

    // ---------------- Kirim ----------------
    function setBusy(state) {
        busy = state;
        sendBtn.classList.toggle("stop", state);
        sendBtn.replaceChildren(icon(state ? "stop" : "send"));
        sendBtn.setAttribute("aria-label", state ? "Hentikan" : "Kirim");
        sendBtn.disabled = false;
        input.disabled = false;
    }

    async function send(text) {
        const message = (text ?? input.value).trim();
        if (!message || busy) return;
        input.value = "";
        autosize();

        const mode = getMode();
        const history = conversation.slice(-HISTORY_WINDOW);
        conversation.push({ role: "user", content: message });
        saved.push({ role: "user", content: message });
        addUserRow(message);
        updateMeta();

        const parts = addBotRow();
        const stopThinking = showThinking(parts, mode);
        const started = performance.now();
        controller = new AbortController();
        setBusy(true);

        let fullReply = "";
        const meta = { mode };
        try {
            if (mode === "agent") {
                const response = await fetch("/chat", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ message, history }),
                    signal: controller.signal,
                });
                if (response.status === 401) { window.location.href = "/login"; return; }
                if (!response.ok) throw await httpError(response);
                const data = await response.json();
                fullReply = data.reply || "";
                Object.assign(meta, {
                    tool_used: data.tool_used,
                    source_tool: data.source_tool,
                    blocked: data.blocked,
                    sources: data.sources || [],
                });
                stopThinking();
                parts.bubble.innerHTML = renderMarkdown(fullReply);
            } else {
                const response = await fetch("/chat/stream", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        messages: conversation.slice(-HISTORY_WINDOW),
                        use_rag: ragToggle.checked,
                        search_method: getMethod(),
                        use_reranking: rerankToggle.checked,
                    }),
                    signal: controller.signal,
                });
                if (response.status === 401) { window.location.href = "/login"; return; }
                if (!response.ok) throw await httpError(response);

                let sources = [];
                try { sources = JSON.parse(decodeURIComponent(response.headers.get("X-Sources") || "%5B%5D")); } catch (e) { sources = []; }
                Object.assign(meta, {
                    retrieval: response.headers.get("X-Retrieval") || "off",
                    method: getMethod(),
                    rerank: rerankToggle.checked,
                    sources,
                });
                renderBadges(parts.badges, meta);

                const reader = response.body.getReader();
                const decoder = new TextDecoder();
                let first = true;
                try {
                    while (true) {
                        const { done, value } = await reader.read();
                        if (done) break;
                        if (first) { stopThinking(); first = false; }
                        // Token pertama otomatis menimpa typing indicator
                        fullReply += decoder.decode(value, { stream: true });
                        parts.bubble.innerHTML = withCursor(renderMarkdown(fullReply));
                        scrollToBottom();
                    }
                } catch (err) {
                    if (err.name !== "AbortError") throw err;
                    meta.stopped = true;
                }
                stopThinking();
                parts.bubble.innerHTML = renderMarkdown(fullReply || "_(tidak ada jawaban)_");
            }

            const ms = performance.now() - started;
            renderBadges(parts.badges, meta);
            renderSources(parts.sources, meta.sources);
            renderActions(parts, fullReply, ms);
            conversation.push({ role: "assistant", content: fullReply });
            saved.push({ role: "assistant", content: fullReply, meta, ms });
            persist();
        } catch (err) {
            stopThinking();
            conversation.pop(); // pertanyaan gagal tidak ikut jadi konteks
            saved.pop();
            if (err.name === "AbortError") {
                renderError(parts, "Dihentikan sebelum jawaban muncul.", message);
            } else {
                renderError(parts, err.message || "Gagal memuat balasan.", message);
            }
            persist();
        } finally {
            controller = null;
            setBusy(false);
            updateMeta();
            scrollToBottom();
            input.focus();
        }
    }

    async function httpError(response) {
        let detail = "";
        try { detail = (await response.json()).detail || ""; } catch (e) { /* bukan JSON */ }
        if (response.status === 429) return new Error(`${detail || "Terlalu banyak permintaan."} (batas 20 pesan per menit)`);
        return new Error(`Gagal memuat balasan (HTTP ${response.status})${detail ? `: ${detail}` : ""}`);
    }

    // ---------------- Composer ----------------
    function autosize() {
        input.style.height = "auto";
        input.style.height = `${Math.min(input.scrollHeight, 200)}px`;
    }

    input.addEventListener("input", autosize);
    input.addEventListener("keydown", (e) => {
        if (e.key === "Enter" && !e.shiftKey && !e.isComposing) {
            e.preventDefault();
            send();
        }
    });
    document.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && busy && controller) controller.abort();
    });
    form.addEventListener("submit", (e) => {
        e.preventDefault();
        if (busy) { if (controller) controller.abort(); return; }
        send();
    });

    $("reset-btn").addEventListener("click", () => {
        if (busy) return;
        if (saved.length && !confirm("Mulai percakapan baru? Riwayat saat ini akan hilang.")) return;
        conversation = [];
        saved = [];
        persist();
        historyEl.replaceChildren();
        updateMeta();
        document.getElementById("app").classList.remove("nav-open");
        input.focus();
    });

    renderSuggestions();
    restore();
    input.focus();
})();
