/* MEKANİK ZEKA — "Grafik Tablosu" sekmesi (28.12.2026)
   Santral, chiller ve kazanların cihaz cihaz son 7 günü, 15 dakikalık: çalışma, vana / yük, sıcaklık.
   AML: ameliyathane salonları; sıcaklık, nem, VAV debileri, fark basıncı ve olması gereken aralık.
   Veri: /api/santral_grafik (santral_grafik.py). index.html: mzGorunum('grafik') → mzSantralAc(). */
(function () {
    "use strict";
    var st = document.createElement("style");
    st.textContent = `
#mzSantral { flex: 1; min-height: 0; display: grid; grid-template-columns: 256px minmax(0, 1fr); gap: 10px; }
.sg-liste { padding: 12px 10px; display: flex; flex-direction: column; gap: 8px; min-height: 0; }
.sg-grup { display: flex; gap: 2px; padding: 3px; background: var(--y-ic); border: 1px solid var(--y-cizgi); border-radius: 12px; flex-wrap: wrap; }
.sg-grup button { border: 0; background: none; border-radius: 9px; padding: 6px 12px; font-size: 11.5px; font-weight: 600; color: var(--y-ikinci); white-space: nowrap; }
.sg-liste .sg-grup button { flex: 1; padding: 5px 6px; } .sg-grup button:hover { background: #eef2f6; } .sg-grup button.acik { background: var(--y-yesil-zemin); color: var(--y-yesil-koyu); }
.sg-ara { width: 100%; border: 1px solid var(--y-cizgi); background: var(--y-ic); border-radius: 10px; padding: 7px 10px; font: inherit; color: inherit; }
.sg-ara:focus { outline: none; border-color: #0d9488; box-shadow: 0 0 0 3px var(--y-yesil-zemin); }
#sgListe { flex: 1; min-height: 0; overflow-y: auto; display: flex; flex-direction: column; gap: 2px; }
.sg-oge { flex-shrink: 0; display: grid; grid-template-columns: 1fr auto; gap: 4px 8px; text-align: left; border: 1px solid transparent; background: none; border-radius: 10px; padding: 6px 9px; color: var(--y-yazi); font-size: 12px; }
.sg-oge:hover { background: #f1f5f9; } .sg-oge.sec { background: rgba(16,185,129,.1); border-color: rgba(5,150,105,.4); }
.sg-oge small { color: var(--y-soluk); font-size: 10.5px; margin-left: 5px; } .sg-oge .y { color: var(--y-ikinci); font-size: 11px; font-variant-numeric: tabular-nums; }
.sg-serit { grid-column: 1 / -1; height: 5px; border-radius: 3px; }
.sg-ana { padding: 14px 16px 16px; min-width: 0; min-height: 0; overflow-y: auto; }
#sgAna { display: flex; flex-direction: column; gap: 12px; } #sgAna > * { flex-shrink: 0; }
.sg-bas { display: flex; align-items: center; justify-content: space-between; gap: 8px 14px; flex-wrap: wrap; }
.sg-bas h2 { font-size: 17px; font-weight: 800; letter-spacing: -.01em; margin: 0; color: var(--y-yazi); } .sg-bas h2 span { font-size: 12px; font-weight: 600; color: var(--y-soluk); margin-left: 6px; letter-spacing: 0; }
.sg-kutular { display: grid; grid-template-columns: repeat(auto-fit, minmax(170px, 1fr)); gap: 10px; }
.sg-k { background: var(--y-ic); border: 1px solid var(--y-cizgi); border-radius: 14px; padding: 9px 13px; } .sg-k small { display: flex; align-items: center; gap: 6px; font-size: 11px; color: var(--y-ikinci); font-weight: 600; }
.sg-k b { display: block; font-size: 22px; font-weight: 700; letter-spacing: -.02em; line-height: 1.25; } .sg-k em { font-style: normal; font-size: 11px; color: var(--y-soluk); }
.sg-nk { width: 9px; height: 9px; border-radius: 3px; display: inline-block; flex-shrink: 0; }
.sg-alan { position: relative; } .sg-alan svg { display: block; width: 100%; } .sg-alan svg text { font-family: inherit; } .sg-alan canvas { display: block; cursor: pointer; }
.sg-ikili { display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 6fr); gap: 10px; } .sg-bolum { border: 1px solid var(--y-cizgi); border-radius: 14px; padding: 11px 14px; min-width: 0; }
.sg-bolum h3 { font-size: 12.5px; font-weight: 800; margin: 0 0 2px; } .sg-ac { font-size: 11px; color: var(--y-soluk); margin-bottom: 8px; }
.sg-bant { display: grid; grid-template-columns: 74px 1fr 1fr; gap: 5px 12px; align-items: center; font-size: 11.5px; } .sg-bant.tek { grid-template-columns: 74px 1fr; } .sg-not { font-size: 11px; color: var(--y-soluk); margin: 0 0 12px 46px; } .sg-bant .ad { color: var(--y-ikinci); } .sg-bant .hd { font-weight: 700; display: flex; gap: 6px; align-items: center; }
.sg-cb { display: flex; align-items: center; gap: 7px; height: 18px; } .sg-cb div { height: 12px; border-radius: 0 4px 4px 0; min-width: 2px; } .sg-cb span { font-variant-numeric: tabular-nums; white-space: nowrap; }
.sg-tablo { width: 100%; border-collapse: collapse; font-size: 11.5px; font-variant-numeric: tabular-nums; }
.sg-tablo th { text-align: right; font-weight: 700; color: var(--y-ikinci); font-size: 11px; padding: 5px 8px; border-bottom: 1px solid #cbd5e1; white-space: nowrap; background: #fff; text-transform: none; letter-spacing: 0; }
.sg-tablo td { text-align: right; padding: 5px 8px; border-bottom: 1px solid #eef2f6; white-space: nowrap; } .sg-tablo th:first-child, .sg-tablo td:first-child { text-align: left; }
.sg-gun tbody tr { cursor: pointer; } .sg-gun tbody tr:hover, .sg-gun tr.sec { background: #f0fdf9; }
.sg-kay { overflow: auto; }
.sg-son td, .sg-son th { padding: 6px 10px; } .sg-son small { display: block; font-size: 10.5px; font-weight: 500; color: var(--y-soluk); } .sg-dis { color: #b42318; font-weight: 700; background: rgba(208,59,59,.09); border-radius: 6px; padding: 2px 6px; margin-right: -6px; } .sg-ip div b.dis { color: #b42318; } .sg-hal { margin-left: 6px; padding: 1px 7px; border-radius: 99px; background: #eef2f6; color: var(--y-ikinci); font-size: 10.5px; font-weight: 600; }
.sg-ip { position: absolute; pointer-events: none; background: #fff; border: 1px solid #cbd5e1; border-radius: 12px; box-shadow: 0 14px 34px -12px rgba(15,23,42,.3); padding: 8px 11px; font-size: 11.5px; min-width: 178px; z-index: 5; display: none; }
.sg-ip p { font-weight: 700; margin: 0 0 4px; } .sg-ip div { display: flex; align-items: center; gap: 7px; line-height: 1.55; } .sg-ip div b { min-width: 48px; } .sg-ip div span { color: var(--y-ikinci); } .sg-ip u { width: 12px; height: 0; border-top: 3px solid; border-radius: 2px; flex-shrink: 0; }
.sg-lej { display: flex; gap: 6px 14px; flex-wrap: wrap; align-items: center; font-size: 11px; color: var(--y-ikinci); } .sg-lej span { display: inline-flex; gap: 6px; align-items: center; } .sg-ramp { width: 110px; height: 9px; border-radius: 3px; display: inline-block; }
.sg-bos { padding: 60px 20px; text-align: center; color: var(--y-ikinci); font-size: 13px; } .sg-bos b { display: block; font-size: 15px; color: var(--y-yazi); margin-bottom: 4px; }
@media (max-width: 1100px) { #mzSantral { grid-template-columns: minmax(0, 1fr); } .sg-liste { max-height: 300px; } .sg-ana { overflow: visible; } .sg-ikili { grid-template-columns: minmax(0, 1fr); } }`;
    document.head.appendChild(st);

    var RENK = { c: "#257de0", h: "#f47230", u: "#6a4ce2", e: "#00a888", s: "#475569", y: "#257de0", g: "#00a888", k: "#6a4ce2", f: "#257de0", t: "#f47230", n: "#257de0", vu: "#6a4ce2", ve: "#00a888", p: "#0e7490", sinir: "#d03b3b", acik: "#10b981", kapali: "#cbd5e1" };
    var SINIF = { k: ["Kritik", "#d03b3b"], u: ["Uyarı", "#f59e0b"], n: ["Normal", "#10b981"], d: ["Analiz dışı", "#cbd5e1"] };
    var RAMPA = { c: [[227, 240, 252], [37, 125, 224], [9, 58, 122]], h: [[254, 236, 224], [244, 114, 48], [140, 47, 8]] };
    RAMPA.y = RAMPA.c;
    // Seri: [ad, birim, kutudaki ad]
    var SERI = { c: ["Soğutma vanası", "%"], h: ["Isıtma vanası", "%"], u: ["Üfleme", "°"], e: ["Emiş", "°"], s: ["Set", "°"], y: ["Yük", "%"], g: ["Giriş suyu", "°"], k: ["Çıkış suyu", "°"], f: ["ΔT", "°"],
        t: ["Salon sıcaklığı", "°"], n: ["Salon nemi", "%"], vu: ["VAV üfleme debisi", " m³/h"], ve: ["VAV emiş debisi", " m³/h"], p: ["Salon fark basıncı", " Pa"] };
    var KISA = { t: "Sıcaklık", n: "Nem", vu: "Üfleme", ve: "Emiş", p: "Basınç", s: "Set" };
    // Cihaz türleri. panel: [başlık, yükseklik, seriler, en büyük geçerli °C (0: yüzde), yalnız veri varsa]
    var TUR = {
        ahu: { ad: "Santral", tum: "Tüm santraller", birim: "santral", olcu: ["o", "c", "h", "d"], kutu: ["c", "h"], tablo: ["c", "h", "u", "e", "s"],
            panel: [["Vana açıklığı", 180, ["c", "h"], 0], ["Sıcaklık", 130, ["u", "e", "s"], 60]],
            bant: ["Vana ne kadar açık kaldı", ["c", "h"], [["Kapalı", -1, 5], ["%5–25", 5, 25], ["%25–50", 25, 50], ["%50–75", 50, 75], ["%75–100", 75, 1e9]]] },
        ch: { ad: "Chiller", tum: "Tüm chillerler", birim: "chiller", olcu: ["o", "y", "d"], kutu: ["y", "f"], tablo: ["y", "g", "k", "f", "s"],
            panel: [["Chiller yükü", 140, ["y"], 0], ["ΔT (giriş − çıkış)", 78, ["f"], 40], ["Su sıcaklığı", 110, ["g", "k", "s"], 60]],
            bant: ["Hangi yükte ne kadar çalıştı", ["y"], [["%0–20", -1, 20], ["%20–40", 20, 40], ["%40–60", 40, 60], ["%60–80", 60, 80], ["%80–100", 80, 1e9]]] },
        kaz: { ad: "Kazan", tum: "Tüm kazanlar", birim: "kazan", olcu: ["o", "d"], kutu: ["f", "k"], tablo: ["g", "k", "f"],
            panel: [["Kazan yükü", 110, ["y"], 0, 1], ["ΔT (çıkış − giriş)", 120, ["f"], 60], ["Su sıcaklığı", 150, ["g", "k"], 120]],
            bant: ["Hangi ΔT'de ne kadar çalıştı", ["f"], [["0–3°", -99, 3], ["3–6°", 3, 6], ["6–9°", 6, 9], ["9–12°", 9, 12], ["12° üstü", 12, 1e9]]] },
        aml: { ad: "AML", tum: "Tüm salonlar", birim: "salon", olcu: ["son", "r"], kutu: ["t", "n", "vu", "ve", "p"], tablo: ["s", "t", "n", "vu", "ve", "p"],
            panel: [["Salon sıcaklığı", 100, ["t", "s"], 60], ["Salon nemi", 80, ["n"], 101], ["VAV debisi (m³/h)", 190, ["vu", "ve"], 1e5], ["Salon fark basıncı (Pa)", 120, ["p"], 1e3]] }
    };
    var LOKLU = { ahu: 1, aml: 1 };                                // bina seçimi olan türler
    var OLCU = { o: "Çalışma", c: "Soğutma vanası", h: "Isıtma vanası", y: "Yük", d: "Analiz sonucu", son: "Son değerler", r: "Aralık" };
    var V = null, S = [], GUN = [], TOPLAM = 672, SON = -1;       // SON: verisi olan son dilim
    var tur = "ahu", secili = { aml: "" }, lok = "", en = 0, aralik = -1, olcu = "o", ara = "", alindi = 0, yukleniyor = false;

    var $ = id => document.getElementById(id);
    var esc = t => String(t).replace(/[&<>"']/g, k => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[k]));
    var sy = (x, n) => x == null ? "—" : x.toLocaleString("tr-TR", { minimumFractionDigits: n || 0, maximumFractionDigits: n || 0 });
    var yz = x => x == null ? "—" : "%" + sy(x);
    var iki = x => String(x).padStart(2, "0");
    var saat = i => iki(Math.floor(i % 96 / 4)) + ":" + iki(i % 4 * 15);
    var zaman = i => GUN[Math.floor(i / 96)] + " " + saat(i);
    var pencere = () => aralik < 0 ? [0, TOPLAM] : [aralik * 96, aralik * 96 + 96];
    var ort = l => l.length ? l.reduce((a, b) => a + b, 0) / l.length : null;
    var nk = (r, t) => `<span><i class="sg-nk" style="background:${r}"></i>${t}</span>`;
    var bicim = (k, x) => SERI[k][1] === "%" ? yz(x) : x == null ? "—" : sy(x, SERI[k][1] === " m³/h" ? 0 : 1) + SERI[k][1];
    var kucuk = k => k === "f" ? "ΔT" : SERI[k][0].toLocaleLowerCase("tr").replace("vav", "VAV");
    var turdekiler = () => S.filter(s => s.tur === tur && (!LOKLU[tur] || !lok || s.l === lok));
    var sayi = v => (v === Math.round(v) ? sy(v) : sy(v, 1));
    var kimlik = s => s.l + "|" + s.a;
    // Salonun şeridi çalışmayı değil aralığı gösterir: 1 aralıkta, 0 aralık dışı, 2 salon boş (kurallar susar)
    var dizi = s => s.tur === "aml" ? s.r : s.o;
    var AMLRENK = { 0: RENK.sinir, 1: RENK.acik, 2: RENK.kapali };
    // Aralık dışı değer, alarm kurallarıyla aynı yerden (sunucu, x işareti): -1 altında, 1 üstünde
    var disinda = (s, k, i) => { const y = { vu: 0, ve: 2, p: 4 }[k], q = y == null || !s.x || s.x[i] == null ? 0 : s.x[i] >> y & 3, yon = k === "p" && s.m[i] === -1 ? -1 : 1; return q === 1 ? -yon : q === 2 ? yon : 0; };
    var sinirYazi = (a, b, birim) => (a === b ? sayi(a) : sayi(a) + "–" + sayi(b)) + (birim || "");
    // Bir panelin olması gereken aralıkları: [{k, a, b, ad, y}]
    function sinirlar(s, seriler) {
        const T = s.sinir || {};
        return seriler.filter(k => T[k]).map(k => ({ k: k, a: T[k][0], b: T[k][1], ad: KISA[k], y: sinirYazi(T[k][0], T[k][1], k === "p" ? " Pa" : "") }));
    }
    // Aralığın geçerli olduğu süreler: [{a, b, d: [alt, üst]}]. Salon negatif basınçtayken sabit debi aralığı yoktur,
    // fark basıncı kendi setine göre izlenir.
    function sinirSure(s, q, a, b) {
        const l = parcalar(i => s.m[i] === -1 ? (q.k === "p" && s.b[i] != null ? s.b[i] : "yok") : "artı", a, b);
        if (!l.length) return [{ a: a, b: b, d: [q.a, q.b] }];
        if (l[l.length - 1].v === "artı") l[l.length - 1].b = b;
        return l.filter(p => p.v !== "yok").map(p => ({ a: p.a, b: p.b, d: p.v === "artı" ? [q.a, q.b] : [p.v - V.salon_sapma, p.v + V.salon_sapma] }));
    }
    // Fark basıncı dilimleri salonun kendi aralığından: altı, üç eşit parça, üstü
    function basincDilim(s) {
        const [p, q] = s.sinir.p, u = Math.round(p + (q - p) / 3), v = Math.round(p + 2 * (q - p) / 3), n = [p, u, v, q].filter((x, i, l) => !i || x > l[i - 1]);
        return [[sayi(p) + " Pa altı", -1e9, p], ...n.slice(1).map((x, i) => [sayi(n[i]) + "–" + sayi(x) + " Pa", n[i], x === q ? q + .001 : x]), [sayi(q) + " Pa üstü", q + .001, 1e9]];
    }
    var sonuc = (s, i) => s.d[i] == null ? null : V.sonuclar[s.d[i]];

    // Yalnız cihaz çalışırkenki değerler; Start/Stop hiç okunmuyorsa bütün okumalar
    function degerler(s, k, a, b) {
        const l = [];
        for (let i = a; i < b && i <= SON; i++) if ((!s.oku || s.o[i] === 1) && s[k][i] != null) l.push(s[k][i]);
        return l;
    }
    function ozet(s, a, b) {
        let on = 0, bilinen = 0, kr = 0; const D = dizi(s);
        for (let i = a; i < b && i <= SON; i++) {
            if (D[i] != null && D[i] !== 2) { bilinen++; on += D[i]; }
            const d = sonuc(s, i);
            if (d && d[0] === "k") kr++;
        }
        return { on: on / 4, yuz: bilinen ? 100 * on / bilinen : null, kr: kr / 4 };
    }
    // Aynı değerin sürdüğü aralıklar: [{v, a, b}]
    function parcalar(fn, a, b) {
        const l = []; let p = null;
        for (let i = a; i < b && i <= SON; i++) { const v = fn(i); if (p && p.v === v) p.b = i + 1; else l.push(p = { v: v, a: i, b: i + 1 }); }
        return l;
    }

    // ── Veri ─────────────────────────────────────────────────────────────
    async function yukle() {
        if (yukleniyor) return;
        yukleniyor = true;
        if (!V) iskelet('<div class="sg-bos">Kayıtlar okunuyor…</div>');
        try {
            const r = await fetch("/api/santral_grafik", { cache: "no-store" });
            if (!r.ok) throw new Error("HTTP " + r.status);
            const v = await r.json(), ayni = V && V.son_okuma === v.son_okuma && V.salon_son === v.salon_son && V.baslangic === v.baslangic;
            alindi = Date.now();
            if (ayni) return;                     // yeni okuma yoksa ekran (kaydırma, açık ipucu) bozulmasın
            V = v; S = v.cihazlar; TOPLAM = v.gun * 96; SON = v.dolu - 1;
            const g = v.baslangic.split("-").map(Number), ad = ["Paz", "Pzt", "Sal", "Çar", "Per", "Cum", "Cts"];
            GUN = Array.from({ length: v.gun }, (_, i) => { const t = new Date(g[0], g[1] - 1, g[2] + i); return iki(t.getDate()) + "." + iki(t.getMonth() + 1) + " " + ad[t.getDay()]; });
            S.forEach(s => {
                if (s.tur === "aml") s.r = s.o.map((o, i) => o === 0 ? 2 : s.x[i] == null ? null : +!s.x[i]);
                s.oku = dizi(s).some(x => x != null);
            });
            Object.keys(TUR).forEach(t => { const l = S.filter(s => s.tur === t); if (secili[t] !== "" && !l.some(s => kimlik(s) === secili[t])) secili[t] = l.length ? kimlik(l.find(s => s.oku && s.o.includes(1)) || l[0]) : ""; });
            if (lok && !S.some(s => s.l === lok)) lok = "";
            tamCiz();
        } catch (e) {
            if (!V) iskelet('<div class="sg-bos"><b>Kayıtlar okunamadı</b>Yenile düğmesiyle tekrar deneyin. (' + esc(e.message) + ")</div>");
        } finally { yukleniyor = false; }
    }

    // ── Çizim ────────────────────────────────────────────────────────────
    function iskelet(ic) {
        $("mzSantral").innerHTML = '<aside class="mz-kart sg-liste"><div class="sg-grup" id="sgTur"></div><div class="sg-grup" id="sgLok"></div><input class="sg-ara" id="sgAra" type="search" placeholder="Cihaz ara" aria-label="Cihaz ara"><div id="sgListe"></div></aside><div class="mz-kart sg-ana" id="sgKaydir"><div id="sgAna">' + (ic || "") + "</div></div>";
        $("mzSantral").firstElementChild.hidden = !!ic;       // yükleniyor / kayıt yok: liste gösterilmez
        $("mzSantral").style.gridTemplateColumns = ic ? "minmax(0, 1fr)" : "";
        $("sgAra").value = ara;
        $("sgAra").oninput = () => { ara = $("sgAra").value; listeCiz(); };
    }
    function tamCiz() {
        const yer = q => { const e = document.querySelector(q); return e ? e.scrollTop : 0; }, y1 = yer("#sgListe"), y2 = yer("#sgKaydir"), odak = document.activeElement && document.activeElement.id === "sgAra";
        if (!S.length) return iskelet('<div class="sg-bos"><b>Henüz kayıtlı okuma yok</b>Cihazlar okunup analiz edildikçe son 7 gün burada görünür.</div>');
        iskelet(); listeCiz(); ciz();
        $("sgListe").scrollTop = y1; $("sgKaydir").scrollTop = y2;
        if (odak) $("sgAra").focus();
    }
    function sec_(k) { secili[tur] = k; listeCiz(); ciz(); $("sgKaydir").scrollTop = 0; }
    function secenekler(yer, l, secilen, islev) {
        $(yer).hidden = l.length < 2;
        $(yer).replaceChildren(...l.map(([deger, ad]) => { const b = document.createElement("button"); b.type = "button"; b.textContent = ad; b.className = deger === secilen ? "acik" : ""; b.onclick = () => islev(deger); return b; }));
    }
    function listeCiz() {
        const q = ara.toLocaleLowerCase("tr").trim(), L = $("sgListe"), lokler = [...new Set(S.filter(s => s.tur === tur).map(s => s.l))];
        secenekler("sgTur", Object.keys(TUR).filter(t => S.some(s => s.tur === t)).map(t => [t, TUR[t].ad]), tur, t => { tur = t; if (!TUR[t].olcu.includes(olcu)) olcu = TUR[t].olcu[0]; ara = $("sgAra").value = ""; sec_(secili[t]); $("sgListe").scrollTop = 0; });
        secenekler("sgLok", LOKLU[tur] ? [["", "Tümü"], ...lokler.map(x => [x, x])].filter((x, i, l) => l.length > 2) : [], lok, x => { lok = x; listeCiz(); if (secili[tur] === "") ciz(); });
        $("sgAra").hidden = tur !== "ahu";
        const y = L.scrollTop; L.replaceChildren();
        const ekle = (k, h) => { const b = document.createElement("button"); b.type = "button"; b.className = "sg-oge" + (k === secili[tur] ? " sec" : ""); b.innerHTML = h; b.onclick = () => sec_(k); L.append(b); };
        ekle("", `<span><b>${TUR[tur].tum}</b></span><span class="y">${turdekiler().length}</span>`);
        turdekiler().forEach(s => {
            if (q && !(s.a + " " + s.l).toLocaleLowerCase("tr").includes(q)) return;
            const g = parcalar(i => dizi(s)[i], 0, TOPLAM).map(p => `${p.v === 1 ? RENK.acik : p.v === 0 && s.tur === "aml" ? RENK.sinir : p.v != null ? "#dbe2ea" : "#f1f5f9"} ${(p.a / TOPLAM * 100).toFixed(2)}% ${(p.b / TOPLAM * 100).toFixed(2)}%`).join(",");
            ekle(kimlik(s), `<span><b>${esc(s.a)}</b><small>${esc(s.l)}</small></span><span class="y">${!s.oku ? "bilgi yok" : s.tur === "aml" && !s.o.includes(1) ? "boş" : yz(ozet(s, 0, TOPLAM).yuz)}</span><span class="sg-serit" style="background:linear-gradient(90deg,${g},transparent 0)"></span>`);
        });
        L.scrollTop = y;
    }
    function gunSeridi() { return `<div class="sg-grup" id="sgGunler">${[V.gun + " gün", ...GUN].map((g, i) => `<button type="button" data-g="${i - 1}" class="${aralik === i - 1 ? "acik" : ""}">${g}</button>`).join("")}</div>`; }
    function gunSec(g) { aralik = g; ciz(); }
    function ciz() {
        en = $("mzSantral").clientWidth;
        const s = S.find(x => x.tur === tur && kimlik(x) === secili[tur]);
        if (s) cihaz(s); else tumu();
        document.querySelectorAll("#sgGunler button").forEach(b => { b.onclick = () => gunSec(+b.dataset.g); });
    }
    var altYazi = b => { const z = tur === "aml" ? V.salon_son : V.son_okuma; return `${aralik < 0 ? "son " + V.gun + " gün" : GUN[aralik]} · 15 dakikalık${SON < b - 1 ? " · son okuma " + (SON < TOPLAM - 96 ? z.slice(0, 5) + " " : "") + z.slice(11) : ""}`; };

    function amlAlt(s, k, l, a, b) {
        let dis = 0; for (let i = a; i < b && i <= SON; i++) if (disinda(s, k, i)) dis++;
        const n = k === "t" || k === "p" ? 1 : 0, uc = sy(Math.min(...l), n) + " – " + sy(Math.max(...l), n) + " arası";
        return uc + (dis ? ` · <span style="color:#b42318;font-weight:700">${sy(dis / 4, 1)} saat aralık dışı</span>` : s.sinir[k] ? " · hep aralıkta" : "");
    }
    function cihaz(s) {
        const [a, b] = pencere(), o = ozet(s, a, b), T = TUR[s.tur];
        const kutu = (r, ad, deger, alt) => `<div class="sg-k"><small><i class="sg-nk" style="background:${r}"></i>${ad}</small><b>${deger}</b><em>${alt}</em></div>`;
        const olcum = (k, r) => {
            const l = degerler(s, k, a, b);
            const alt = !l.length ? (s.tur === "aml" ? (s.o.slice(a, b).includes(0) ? "salon boştu" : "kayıt yok") : s.oku && !o.on ? "hiç çalışmadı" : "kayıt yok") : s.tur === "ahu" ? sy(l.filter(x => x >= 75).length / 4, 1) + " saat %75 ve üstü açık" : s.tur === "aml" ? amlAlt(s, k, l, a, b) : `en düşük ${bicim(k, Math.min(...l))} · en yüksek ${bicim(k, Math.max(...l))}`;
            return kutu(r, SERI[k][0].replace(" debisi", "").replace("Salon fark", "Fark") + ", ortalama", bicim(k, ort(l)), alt);
        };
        $("sgAna").innerHTML = `<div class="sg-bas"><h2>${esc(s.a)}<span>${s.l ? esc(s.l) + " · " : ""}${altYazi(b)}</span></h2></div>${gunSeridi()}
<div class="sg-kutular"${s.tur === "aml" ? ' style="grid-template-columns:repeat(auto-fit,minmax(148px,1fr))"' : ""}>${s.tur === "aml" ? kutu(RENK.acik, "Aralıkta geçen süre", yz(o.yuz), sy(o.on, 1) + " saat · debiler ve fark basıncı, salon kullanımdayken") : kutu(RENK.acik, "Çalışma süresi", s.oku ? sy(o.on, 1) + " saat" : "—", s.oku ? "kayıtlı süreye oranı " + yz(o.yuz) : "çalışma bilgisi okunamıyor")}${T.kutu.map(k => olcum(k, RENK[k])).join("")}</div><div id="sgIc"></div>`;
        grafik(s, a, b);
    }
    // Chiller ve kazan kaydı sonradan başladı: öncesinin nereden geldiği yazılır
    function kaynakNotu(s, a, b) {
        if (s.tur === "aml") return V.salon_ilk_dilim > a ? '<div class="sg-not">Salonlar ' + V.salon_ilk + " okumasından beri kaydediliyor, öncesi yok.</div>" : "";
        if (LOKLU[s.tur] || (V.merkez_ilk && V.merkez_ilk_dilim <= a)) return "";
        return '<div class="sg-not">' + (V.merkez_ilk && V.merkez_ilk_dilim < b ? "Su sıcaklıkları " + V.merkez_ilk + " okumasından beri kaydediliyor. Öncesinde" : "Bu aralıkta su sıcaklığı kaydı yok.") + (V.merkez_ilk && V.merkez_ilk_dilim < b ? " çalışma bilgisi analiz sonuçlarından alındı." : " Çalışma bilgisi analiz sonuçlarından alındı.") + "</div>";
    }

    function grafik(s, a, b) {
        const T = TUR[s.tur];
        $("sgIc").innerHTML = `<div class="sg-alan" id="sgCizim"><div class="sg-ip" id="sgIpucu"></div></div><div class="sg-lej" style="margin:4px 0 12px 46px">${s.tur === "aml" ? nk(RENK.acik, "Debiler ve fark basıncı aralıkta") + nk(RENK.sinir, "En az biri aralık dışında") + nk("#eef2f6;border:1px solid #cbd5e1", "Gri: salon boş, aralık aranmaz") + (s.m.slice(a, b).includes(-1) ? "<span>Salon negatif basınçtayken sabit debi aralığı yoktur, basınç setine göre izlenir</span>" : "") : nk(RENK.acik, "Çalışıyor") + nk(RENK.kapali, "Durdu") + nk("#eef2f6;border:1px solid #cbd5e1", "Gri zemin: " + T.birim + " duruyor")}</div>${kaynakNotu(s, a, b)}<div class="sg-ikili"><div class="sg-bolum" id="sgBant"></div><div class="sg-bolum" id="sgGun"></div></div>`;
        const W = Math.max(340, $("sgCizim").clientWidth), L = 46, R = W >= 560 && T.panel.some(p => sinirlar(s, p[2]).length) ? 82 : 14, y1 = 12, gunluk = b - a === 96, x = i => L + (i - a) / (b - a) * (W - L - R);
        const tx = (X, Y, t, o) => `<text x="${X}" y="${Y}" font-size="11" fill="#64748b" ${o || ""}>${t}</text>`;
        // Paneller alt alta: [üst, alt] ve değer → y
        let alt = 14;
        const P = T.panel.filter(p => !p[4] || p[2].some(k => s[k].some(v => v != null))).map(([ad, h, seriler, enB]) => {
            const p = { ad: ad, seriler: seriler, ust: alt + 42, alt: alt + 42 + h, mn: 0, mx: 100, adim: h > 120 ? 25 : 50, dolu: false, sinir: sinirlar(s, seriler) };
            alt = p.alt;
            let mn = 1e9, mx = -1e9;
            // Bozuk okuma (0, 3276 vb.) ölçeği bozmasın; değerin kendisi çizilir, panelden taşan kırpılır
            seriler.forEach(k => { for (let i = a; i < b && i <= SON; i++) { const q = s[k][i]; if (q == null) continue; if (k !== "s") p.dolu = true; if (enB && q < enB && q > (k === "f" ? -20 : k === "p" ? -100 : 1)) { mn = Math.min(mn, q); mx = Math.max(mx, q); } } });
            if (enB) {
                if (mn > mx) { mn = 15; mx = 25; }
                p.sinir.forEach(q => { q.l = sinirSure(s, q, a, b); q.l.forEach(e => { mn = Math.min(mn, e.d[0]); mx = Math.max(mx, e.d[1]); }); });
                if (seriler[0] === "f") mn = Math.min(0, mn); else { mn -= 1; mx += 1; }
                p.adim = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find(q => (Math.ceil(mx / q) - Math.floor(mn / q)) <= Math.max(3, h / 25)) || 100;
                p.mn = Math.floor(mn / p.adim) * p.adim; p.mx = Math.max(p.mn + p.adim, Math.ceil(mx / p.adim) * p.adim);
            }
            p.y = q => p.alt - (q - p.mn) / (p.mx - p.mn) * h;
            const bi = SERI[seriler[0]][1]; p.birim = bi === "%" ? q => "%" + sayi(q) : q => sayi(q) + (bi === "°" ? "°" : "");
            return p;
        });
        let g = "<defs>" + P.map((p, n) => `<clipPath id="sgKirp${n}"><rect x="${L}" y="${p.ust - 1}" width="${W - L - R}" height="${p.alt - p.ust + 2}"/></clipPath>`).join("") + "</defs>";
        parcalar(i => dizi(s)[i], a, b).forEach(q => {
            const X = x(q.a), w = x(q.b) - X;
            if (q.v === (s.tur === "aml" ? 2 : 0)) P.forEach(p => { g += `<rect x="${X}" y="${p.ust}" width="${w}" height="${p.alt - p.ust}" fill="#f1f5f9"/>`; });
            if (q.v != null) g += `<rect x="${X}" y="${y1}" width="${w}" height="13" fill="${s.tur === "aml" ? AMLRENK[q.v] : q.v ? RENK.acik : RENK.kapali}"/>`;
        });
        g += tx(0, y1 + 10, s.tur === "aml" ? "Aralık" : "Çalışma");
        if (!s.oku) g += tx(L + 2, y1 + 10, s.tur === "aml" ? "Debi ve basınç okunamıyor" : "Çalışma bilgisi okunamıyor");
        P.forEach(p => { for (let q = p.mn; q <= p.mx + 1e-9; q += p.adim) g += `<line x1="${L}" x2="${W - R}" y1="${p.y(q)}" y2="${p.y(q)}" stroke="#e2e8f0"/>` + (p.dolu ? tx(L - 7, p.y(q) + 4, p.birim(q), 'text-anchor="end"') : ""); });
        const adim = gunluk ? (W < 560 ? 24 : W < 800 ? 12 : 8) : 96;
        for (let i = a; i <= b; i += adim) {
            g += `<line x1="${x(i)}" x2="${x(i)}" y1="${y1}" y2="${alt}" stroke="#cbd5e1" stroke-opacity="${gunluk ? .45 : .9}"/>`;
            if (i < b) g += tx(x(gunluk ? i : i + 48), alt + 17, gunluk ? saat(i) : W < 560 ? GUN[i / 96].slice(0, 5) : GUN[i / 96], 'text-anchor="middle"');
        }
        // İki okuma arası 45 dakikaya (seyrek analizde iki okumaya) kadar birleştirilir, daha uzun boşluk boş kalır.
        // Yük ve ΔT, cihaz durunca hemen kesilir.
        const ara_ = Math.max(3, Math.ceil(V.periyot_dk / 15 * 2));
        const yol = (k, y) => { const d = [], durunca = k === "y" || k === "f"; let p = null, c = null; for (let i = a; i < b && i <= SON; i++) { const q = s[k][i]; if (q == null) { if (durunca && s.o[i] === 0) p = null; continue; } if (p == null || i - p > ara_) d.push(c = []); c.push([x(i + .5).toFixed(1), y(q).toFixed(1)]); p = i; } return d; };
        const cizgi = (l, r, ek) => `<path d="${l.map(n => "M" + n.map(p => p.join(" ")).join("L") + (n.length < 2 ? "h.1" : "")).join("")}" fill="none" stroke="${r}" ${ek || `stroke-width="${gunluk ? 2 : 1.6}" stroke-linecap="round"`} stroke-linejoin="round"/>`;
        P.forEach((p, n) => {
            g += `<text x="${L}" y="${p.ust - 12}" font-size="12.5" font-weight="700" fill="#0f172a">${p.ad}</text>`;
            if (!p.dolu) { g += tx((L + W - R) / 2, (p.ust + p.alt) / 2 + 4, "Bu aralıkta kayıt yok", 'text-anchor="middle"'); return; }
            let X = W - R;
            if (p.sinir.length) {                    // olması gereken aralık: kırmızı kesik çizgi, adı sağ kenarda
                const ad = "Olması gereken aralık"; X -= ad.length * 6.1; g += tx(X, p.ust - 12, ad, 'style="fill:#475569"'); X -= 20; g += `<line x1="${X}" x2="${X + 14}" y1="${p.ust - 16}" y2="${p.ust - 16}" stroke="${RENK.sinir}" stroke-width="1.6" stroke-dasharray="5 3"/>`; X -= 14;
            }
            if (p.seriler.length > 1) p.seriler.slice().reverse().forEach(k => { const ad = SERI[k][0]; X -= ad.length * 6.1; g += tx(X, p.ust - 12, ad, 'style="fill:#475569"'); X -= 20; g += `<line x1="${X}" x2="${X + 14}" y1="${p.ust - 16}" y2="${p.ust - 16}" stroke="${RENK[k]}" ${k === "s" ? 'stroke-width="1.5" stroke-dasharray="5 3"' : 'stroke-width="3" stroke-linecap="round"'}/>`; X -= 14; });
            g += `<g clip-path="url(#sgKirp${n})">`;
            p.seriler.slice().sort((k, m) => (m === "s") - (k === "s")).forEach(k => {      // set altta kalsın
                const l = yol(k, p.y);
                if (p.mx === 100 && p.mn === 0 && SERI[k][1] === "%") g += `<path d="${l.map(n => `M${n[0][0]} ${p.alt}L` + n.map(q => q.join(" ")).join("L") + `L${n[n.length - 1][0]} ${p.alt}Z`).join("")}" fill="${RENK[k]}" fill-opacity=".12"/>`;
                g += cizgi(l, RENK[k], k === "s" ? 'stroke-width="1.5" stroke-dasharray="6 4"' : "");
            });
            g += "</g>";
            // Aralık yazıları birbirine yakınsa (kendi sınırı olan salon) alt alta açılır, üst üste binmez
            p.sinir.forEach(q => { q.Y = (p.y(q.a) + p.y(q.b)) / 2; });
            p.sinir.slice().sort((k, m) => k.Y - m.Y).forEach((q, i, l) => { if (i) q.Y = Math.max(q.Y, l[i - 1].Y + 32); });
            p.sinir.forEach(q => {
                q.l.forEach(e => e.d.forEach(d => { g += `<line x1="${x(e.a)}" x2="${x(e.b)}" y1="${p.y(d)}" y2="${p.y(d)}" stroke="${RENK.sinir}" stroke-width="1.6" stroke-dasharray="7 5"/>`; }));
                const Y = q.Y;
                if (R > 14) g += tx(W - R + 8, p.sinir.length > 1 ? Y - 2 : Y + 4, p.sinir.length > 1 ? q.ad : q.y, 'style="fill:#b42318;font-weight:600"') + (p.sinir.length > 1 ? tx(W - R + 8, Y + 11, q.y, 'style="fill:#b42318"') : "");
            });
        });
        $("sgCizim").insertAdjacentHTML("afterbegin", `<svg viewBox="0 0 ${W} ${alt + 22}" height="${alt + 22}" role="img" aria-label="${esc(s.a)} ${P.map(p => p.ad).join(", ")} grafiği">${g}<line id="sgImlec" y1="${y1}" y2="${alt}" stroke="#0f172a" stroke-opacity=".55" visibility="hidden"/><rect id="sgYakala" x="${L}" y="0" width="${W - L - R}" height="${alt}" fill="transparent"/></svg>`);
        const ip = $("sgIpucu"), im = $("sgImlec"), yk = $("sgYakala"), gizle = () => { ip.style.display = "none"; im.setAttribute("visibility", "hidden"); };
        yk.onpointerleave = gizle;
        yk.onpointermove = e => {
            const r = yk.getBoundingClientRect(), i = Math.max(a, Math.min(b - 1, a + Math.floor((e.clientX - r.left) / r.width * (b - a))));
            if (i > SON) return gizle();
            const X = x(i + .5);
            im.setAttribute("x1", X); im.setAttribute("x2", X); im.setAttribute("visibility", "visible");
            ip.innerHTML = `<p>${zaman(i)}</p>` + ipucu(s, i);
            ip.style.display = "block";
            ip.style.left = (X + ip.offsetWidth + 18 > W ? X - ip.offsetWidth - 12 : X + 12) + "px"; ip.style.top = "48px";
        };
        bantlar(s, a, b); gunler(s);
    }
    function ipucu(s, i) {
        const A = s.tur === "aml", D = dizi(s)[i], sat = (r, v, t, dis) => `<div><u style="border-color:${r}"></u><b${dis ? ' class="dis"' : ""}>${v}</b><span>${t}</span></div>`, d = sonuc(s, i);
        return sat(A ? AMLRENK[D] || RENK.kapali : D === 1 ? RENK.acik : RENK.kapali, A ? (D == null ? "—" : ["Aralık dışı", "Aralıkta", "Salon boş"][D]) : durum(D), A && s.m[i] === -1 ? "negatif basınç, set " + bicim("p", s.b[i]) : "") + TUR[s.tur].tablo.map(k => sat(RENK[k], bicim(k, s[k][i]), A && k === "s" ? "salon seti" : kucuk(k), disinda(s, k, i))).join("") + (d ? sat(SINIF[d[0]][1], SINIF[d[0]][0], d[1] === SINIF[d[0]][0] ? "" : esc(d[1])) : "");
    }
    var durum = o => o === 1 ? "Çalışıyor" : o === 0 ? "Durdu" : "—";

    function bantlar(s, a, b) {
        const A = s.tur === "aml", [baslik, seri, B] = A ? ["Fark basıncı ne kadar süre nerede kaldı", ["p"], basincDilim(s)] : TUR[s.tur].bant;
        const D = seri.map(k => { let l = degerler(s, k, a, b); if (A) { l = []; for (let i = a; i < b && i <= SON; i++) if (s.o[i] === 1 && s.m[i] === 1 && s.p[i] != null) l.push(s.p[i]); } return B.map(([, p, q]) => l.filter(x => x >= p && x < q).length / 4); });
        if (A) { let n = 0; for (let i = a; i < b && i <= SON; i++) n += s.o[i] === 1 && s.m[i] === -1; if (n) { B.push(["Negatif"]); D[0].push(n / 4); } }
        const mx = Math.max(1, ...D.flat());
        const cubuk = (v, r) => `<div class="sg-cb"><div style="width:calc((100% - 58px)*${(v / mx).toFixed(3)});background:${v ? r : "transparent"}"></div><span>${sy(v, 1)} sa</span></div>`;
        $("sgBant").innerHTML = `<h3>${baslik}</h3><div class="sg-ac">${A ? "Salon kullanımdayken geçen saat, olması gereken " + sinirYazi(...s.sinir.p, " Pa") : s.oku ? TUR[s.tur].ad + " çalışırken geçen saat" : "Çalışma bilgisi okunamadığı için bütün okumalar"}</div><div class="sg-bant ${seri.length < 2 ? "tek" : ""}">${seri.length < 2 ? "" : "<span></span>" + seri.map(k => `<span class="hd"><i class="sg-nk" style="background:${RENK[k]}"></i>${SERI[k][0].split(" ")[0]}</span>`).join("")}${B.map(([t], i) => `<span class="ad">${t}</span>` + D.map((d, n) => cubuk(d[i], RENK[seri[n]])).join("")).join("")}</div>`;
    }
    function gunler(s) {
        const T = TUR[s.tur], A = s.tur === "aml", D = dizi(s), ara_ = LOKLU[s.tur] ? 0 : 1;     // santralde durduğu, chiller / kazanda çalıştığı saatler
        $("sgGun").innerHTML = `<h3>Gün gün</h3><div class="sg-ac">Bir güne tıklayınca grafik o günü saat saat gösterir</div><div class="sg-kay"><table class="sg-tablo sg-gun"><thead><tr><th>Gün</th><th>${A ? "Aralıkta" : "Çalışma"}</th><th>${A ? "Aralık dışı saatler" : ara_ ? "Çalıştığı saatler" : "Durduğu saatler"}</th>${T.kutu.map(k => `<th>${KISA[k] || SERI[k][0].split(" ")[0]} ${SERI[k][1] === " m³/h" ? "m³/h" : "ort."}</th>`).join("")}${A ? "" : "<th>Kritik</th>"}</tr></thead><tbody>${GUN.map((g, n) => {
            const a = n * 96, b = a + 96, o = ozet(s, a, b), p = parcalar(i => D[i], a, b), l = p.filter(q => q.v === ara_), son = q => q === b ? "24:00" : saat(q);
            const t = !s.oku || o.yuz == null ? (A && p.some(q => q.v === 2) ? "salon boştu" : "—") : !p.some(q => q.v === 0) ? (A ? "yok" : "hiç durmadı") : o.on === 0 ? (A ? "bütün gün" : "hiç çalışmadı") : l.slice(0, 2).map(q => saat(q.a) + "–" + son(q.b)).join(", ") + (l.length > 2 ? " +" + (l.length - 2) : "");
            return `<tr data-g="${n}" class="${aralik === n ? "sec" : ""}"><td>${g}</td><td>${o.yuz == null ? "—" : sy(o.on, 1) + " sa"}</td><td>${t}</td>${T.kutu.map(k => { const v = ort(degerler(s, k, a, b)); return `<td>${SERI[k][1] === " m³/h" ? sy(v) : bicim(k, v)}</td>`; }).join("")}${A ? "" : `<td>${sy(o.kr, 1)} sa</td>`}</tr>`;
        }).join("")}</tbody></table></div>`;
        document.querySelectorAll(".sg-gun tbody tr").forEach(r => { r.onclick = () => gunSec(+r.dataset.g); });
    }

    function ton(k, v) { const r = RAMPA[k], t = Math.max(0, Math.min(100, v)) / 50, i = t < 1 ? 0 : 1; return "rgb(" + r[i].map((q, j) => Math.round(q + (r[i + 1][j] - q) * (t - i))) + ")"; }
    // Salonların okunduğu son dilim: santraller önce okunur, o anda salonların yeni değeri henüz gelmemiş olabilir
    function sonDilim(L, b) { let i = Math.min(b - 1, SON); while (i > 0 && !L.some(s => s.o[i] != null)) i--; return i; }
    // Tüm salonlar: seçilen günün (7 günde son günün) son okuması
    function sonDegerler(L, b) {
        const son = sonDilim(L, b), T = TUR.aml, sn = k => V.salon_sinir[k] ? `<small>${sinirYazi(...V.salon_sinir[k])}</small>` : "<small>&nbsp;</small>", bas = { s: "Salon set", t: "Salon sıcaklık", n: "Salon nem", vu: "VAV üfleme debi", ve: "VAV emiş debi", p: "Salon fark basınç" };
        const [a] = pencere();
        return `<div class="sg-kay"><table class="sg-tablo sg-gun sg-son"><thead><tr><th>Salon<small>&nbsp;</small></th><th>Bina<small>&nbsp;</small></th>${T.tablo.map(k => `<th>${bas[k]}${sn(k)}</th>`).join("")}<th>Aralıkta<small>${aralik < 0 ? "son " + V.gun + " gün" : GUN[aralik]}</small></th></tr></thead><tbody>${L.map(s => `<tr data-k="${esc(kimlik(s))}"><td><b>${esc(s.a)}</b>${s.o[son] === 0 ? '<span class="sg-hal">boş</span>' : s.m[son] === -1 ? '<span class="sg-hal">negatif</span>' : ""}</td><td>${esc(s.l)}</td>${T.tablo.map(k => { const y = disinda(s, k, son), x = bicim(k, s[k][son]), e = s.m[son] === -1 ? [s.b[son] - V.salon_sapma, s.b[son] + V.salon_sapma] : s.sinir[k]; return `<td>${y ? `<span class="sg-dis" title="Olması gereken ${sinirYazi(...e, SERI[k][1])}">${y < 0 ? "▼" : "▲"} ${x}</span>` : x}${s.m[son] !== -1 && s.sinir[k] && String(s.sinir[k]) !== String(V.salon_sinir[k]) ? `<small>${sinirYazi(...s.sinir[k])}</small>` : ""}</td>`; }).join("")}<td>${yz(ozet(s, a, b).yuz)}</td></tr>`).join("")}</tbody></table></div>`;
    }
    function tumu() {
        const [a, b] = pencere(), L = turdekiler(), T = TUR[tur], gunluk = b - a === 96, DUR = "#dbe2ea";
        const rampa = k => `<span>%0 <i class="sg-ramp" style="background:linear-gradient(90deg,${[0, 25, 50, 75, 100].map(v => ton(k, v)).join(",")})"></i> %100</span>` + nk(DUR, T.ad + " duruyor");
        const lej = olcu === "son" ? `<span>${zaman(sonDilim(L, b))} okuması</span><span><b class="sg-dis" style="margin:0">▼ ▲</b> olması gereken aralığın altında / üstünde</span>` : olcu === "r" ? nk(RENK.acik, "Debiler ve fark basıncı aralıkta") + nk(RENK.sinir, "En az biri aralık dışında") + nk(DUR, "Salon boş") : olcu === "o" ? nk(RENK.acik, "Çalışıyor") + nk(DUR, "Durdu") : olcu === "d" ? ["n", "u", "k", "d"].map(t => nk(SINIF[t][1], SINIF[t][0])).join("") : rampa(olcu);
        $("sgAna").innerHTML = `<div class="sg-bas"><h2>${T.tum}<span>${LOKLU[tur] && lok ? esc(lok) + " · " : ""}${L.length} ${T.birim} · ${altYazi(b)}</span></h2><div class="sg-grup" id="sgOlcu">${T.olcu.map(k => `<button type="button" data-k="${k}" class="${k === olcu ? "acik" : ""}">${OLCU[k]}</button>`).join("")}</div></div>${gunSeridi()}<div class="sg-lej">${lej}${olcu === "son" ? "" : "<span>Boş: okuma yok</span>"}<span>Bir satıra tıklayınca o ${T.birim} açılır</span></div>${olcu === "son" ? sonDegerler(L, b) : '<div class="sg-alan" id="sgCizim"><canvas id="sgHarita"></canvas><div class="sg-ip" id="sgIpucu"></div></div>'}`;
        document.querySelectorAll("#sgOlcu button").forEach(x => { x.onclick = () => { olcu = x.dataset.k; ciz(); }; });
        if (olcu === "son") { document.querySelectorAll(".sg-son tbody tr").forEach(x => { x.onclick = () => sec_(x.dataset.k); }); return; }
        const cv = $("sgHarita"), c = cv.getContext("2d"), o = window.devicePixelRatio || 1, W = $("sgCizim").clientWidth, SA = L.length < 12 ? 30 : 13, U = 22, yo = (SA - 2) / 2 + 4, H = U + L.length * SA + 4, yazi = getComputedStyle(document.body).fontFamily;
        c.font = "11px " + yazi;
        const adG = Math.ceil(Math.max(...L.map(s => c.measureText(s.a).width))) + 8, M = adG + Math.ceil(Math.max(...L.map(s => c.measureText(s.l).width))) + 10, x = i => M + (i - a) / (b - a) * (W - M - 6);
        cv.width = W * o; cv.height = H * o; cv.style.width = W + "px"; cv.style.height = H + "px"; c.scale(o, o); c.font = "11px " + yazi;
        L.forEach((s, r) => {
            const Y = U + r * SA;
            c.fillStyle = "#334155"; c.fillText(s.a, 0, Y + yo); c.fillStyle = "#64748b"; c.fillText(s.l, adG, Y + yo);
            for (let i = a; i < b && i <= SON; i++) {
                const d = sonuc(s, i), v = s[olcu][i], f = olcu === "o" || olcu === "r" ? (v == null ? null : v === 1 ? RENK.acik : olcu === "r" && v === 0 ? RENK.sinir : DUR) : olcu === "d" ? (d && SINIF[d[0]][1]) : s.oku && s.o[i] === 0 ? DUR : v == null ? null : ton(olcu, v);
                if (f) { const X = Math.round(x(i) * o) / o; c.fillStyle = f; c.fillRect(X, Y, Math.round(x(i + 1) * o) / o - X, SA - 2); }
            }
        });
        c.textAlign = "center";
        for (let i = a; i < b; i += gunluk ? 8 : 96) {
            c.fillStyle = "rgba(255,255,255,.95)"; if (i > a) c.fillRect(x(i) - .75, U - 4, 1.5, H);
            c.fillStyle = "#475569"; c.fillText(gunluk ? saat(i) : GUN[i / 96], gunluk ? x(i) + (i === a ? 14 : 0) : x(i + 48), 12);
        }
        const ip = $("sgIpucu"), bul = e => { const r = cv.getBoundingClientRect(); return [Math.floor((e.clientY - r.top - U) / SA), a + Math.floor((e.clientX - r.left - M) / (W - M - 6) * (b - a)), e.clientX - r.left, e.clientY - r.top]; };
        cv.onpointerleave = () => { ip.style.display = "none"; };
        cv.onclick = e => { const s = L[bul(e)[0]]; if (s) sec_(kimlik(s)); };
        cv.onpointermove = e => {
            const [r, i, X, Y] = bul(e), s = L[r];
            if (!s || i < a || i >= b || i > SON) { ip.style.display = "none"; return; }
            ip.innerHTML = `<p>${esc(s.a)}${s.l ? " · " + esc(s.l) : ""}</p><div><span>${zaman(i)}</span></div>` + ipucu(s, i);
            ip.style.display = "block"; ip.style.left = (X + ip.offsetWidth + 20 > W ? X - ip.offsetWidth - 14 : X + 14) + "px"; ip.style.top = Math.max(0, Math.min(Y + 10, H - ip.offsetHeight)) + "px";
        };
    }

    // ── Dışarıya açılanlar ───────────────────────────────────────────────
    var gorunur = () => !$("mzSantral").hidden;
    window.mzSantralAc = function () { if (!V || Date.now() - alindi > 60000) yukle(); else if (S.length) tamCiz(); };
    window.mzSantralYenile = function () { if (gorunur()) yukle(); };
    setInterval(() => { if (gorunur() && !document.hidden) yukle(); }, 300000);   // yeni analizler ekrana kendiliğinden gelsin
    let zt;
    new ResizeObserver(() => { clearTimeout(zt); zt = setTimeout(() => { const g = $("mzSantral").clientWidth; if (g && g !== en && S.length) ciz(); }, 120); }).observe($("mzSantral"));
})();
