# -*- coding: utf-8 -*-
"""
ENERJİ DİYAGRAMI GÖRÜNÜMÜ (16.12.2026) — küre → ana düğümler → sayaçlar + sağda ayrıntı ve 7 günlük trend
================================================================================================

Kullanıcının verdiği tasarım; kalemler bizim (enerji_diyagrami.topoloji), örnek veri yoktur.

  hazirla(...) : hesaplanmış değerleri düğümlere dizer (Streamlit yok, test edilebilir). Toplamlar
                 app_portal'dan HAZIR gelir; burada yeni kural yazılmaz, yalnız oran ve metin üretilir.
  html(veri)   : tek parça HTML. Betik seçim / arama / sıralama yapar ve trend eğrisini çizer; gösterilen
                 ölçümler Python'dan metin olarak gelir (tarayıcı yalnız trendin eksen bölmelerini yazar).
  arac_html(n) : üst başlıktaki arama + sıralama kutusu (ayrı çerçeve; diyagramla edAra / edArac ile konuşur).

İki yüz (16.12.2026): küredeki şimşek kartı elektriği (kWh), arkasından gelen küçük kart m³ sayaçlarını (su,
doğalgaz) gösterir. m³ sayacı Lokasyon Donanımı'na eklenince m³ yüzünde kendiliğinden çıkar, elektrik yüzünde yer
almaz. Su ve doğalgaz birbirine toplanmaz. GRUP yazılmamış sayaç Su / Doğalgaz kartına girer; GRUP yazılan (ör. KOJEN
DOĞALGAZ) kendi kartında çizilir. Küredeki Su ve Doğalgaz her zaman o türün bütün sayaçlarının toplamıdır.

Lokasyonda internet yok: dışarıdan hiçbir dosya (CDN, yazı tipi, simge) çağrılmaz.
"""
import html as _html
import json
import re

import enerji_diyagrami as _yer

try:
    import synapse_ikonlar as IK
except Exception:              # simge modülü yoksa diyagram yine açılsın
    IK = None

MOR, YESIL, MAVI, SARI, KIRMIZI = "#6d28d9", "#059669", "#0284c7", "#d97706", "#d03b3b"
_SIMGE_RENK = {"mcc": SARI, "sogutma": MAVI, "su": "#0ea5e9", "dogalgaz": "#eb6834", "kazan": KIRMIZI}


def _ikon(ad, boyut, renk=None):
    return IK.ikon(ad, boyut, renk) if IK else ""


def sayi(v) -> str:
    """Türkçe binlik ayraç (1.234); değer yoksa —."""
    try:
        return f"{float(v):,.0f}".replace(",", ".")
    except (TypeError, ValueError):
        return "—"


def yuzde(v, toplam) -> str:
    return f"%{v / toplam * 100:.1f}".replace(".", ",") if v is not None and (toplam or 0) > 0 else ""


def _ana_deger(uyeler, deger, birimler):
    """Grubun gösterilen değeri ve yan birimleri: [(değer, birim)]; ilki ana değer (elektrik varsa kWh)."""
    oz = _yer.grup_ozeti([(deger(s), birimler.get(s, "kWh"), s not in birimler) for _, s in uyeler])
    return ([(oz["elektrik"], "kWh")] if oz["elektrik"] is not None else []) + [(v, b) for b, v in oz["diger"]]


# m³ yüzünün hazır kartları: (kimlik, ad, simge, ana türler, yan türler, sayaç yokken yazılan). Toplam ana türlerden
# (data_bridge'deki Su_Tuketimi_m3 / doğalgaz sütunlarıyla aynı kural); ana sayaç yoksa yan sayaçlardan.
_M3_EKLE = "Lokasyon Donanımı'ndan ekleyince burada kendiliğinden görünür."
M3_DUGUM = (("su", "Su Tüketimi", "su", ("su_ana",), ("su_alt",), "Henüz su sayacı yok. " + _M3_EKLE),
            ("gaz", "Doğalgaz Tüketimi", "dogalgaz", ("gaz_kazan", "gaz_kojen"), ("gaz_alt",),
             "Henüz doğalgaz sayacı yok. " + _M3_EKLE))
_M3_ANA = {t for d in M3_DUGUM for t in d[3]}
# Bu adlar hazır kartlardır (boş GRUP'un varsayılan adları dahil); başka her ad ayrı kart olur
_M3_HAZIR = {_yer._katla(x) for x in ("su", "su tüketimi", "doğalgaz", "doğalgaz tüketimi")
             + tuple(v for k, v in _yer.VARSAYILAN_GRUP.items() if k.startswith(("su_", "gaz_")) or k == "kontrol")}


def _m3_cins(tur):
    """Sayaç türü → "su" | "gaz" | "m3diger"."""
    return next((d[0] for d in M3_DUGUM if tur in d[3] + d[4]), "m3diger")


def _m3_ayir(topo, birimler, turler):
    """(m³ sayaçları çıkarılmış topoloji, m³ kartları).

    Kart: {"id", "ad" (GRUP) | None (hazır kart), "cins", "uye": [(etiket, sütun, tür)]}. Sıra: su, doğalgaz, diğer."""
    kartlar = {}

    def koy(ad, sutun, tur, grup):
        cins = _m3_cins(tur)
        k = _yer._katla(grup)
        if not k or k in _M3_HAZIR:
            kartlar.setdefault(cins, {"id": cins, "ad": None, "cins": cins, "uye": []})["uye"].append((ad, sutun, tur))
            return
        kart = kartlar.setdefault("g:" + k, {"id": "", "ad": grup, "cins": cins, "uye": []})
        kart["uye"].append((ad, sutun, tur))
        if kart["cins"] != cins:
            kart["cins"] = "m3diger"                 # su + doğalgaz aynı grupta: toplanmaz

    kumeler = []
    for ad, simge, taraf, uyeler in topo["kumeler"]:
        kalan = []
        for a, s in uyeler:
            if birimler.get(s) == "m³":
                koy(a, s, turler.get(s), ad)
            else:
                kalan.append((a, s))
        if kalan:
            kumeler.append((ad, simge, taraf, kalan))
    yersiz = []
    for x in topo["yersiz"]:
        if birimler.get(x["sutun"]) == "m³":
            koy(str(x.get("ad") or x["sutun"]), x["sutun"], x.get("tur"), x.get("grup"))
        else:
            yersiz.append(x)
    sira = {"su": 0, "gaz": 1, "m3diger": 2}
    liste = sorted(kartlar.values(), key=lambda k: (sira[k["cins"]], k["ad"] is None and k["cins"] == "m3diger"))
    for i, k in enumerate(x for x in liste if x["ad"]):
        k["id"] = "m3g%d" % i
    return dict(topo, kumeler=kumeler, yersiz=yersiz), liste


def _m3_toplam(uyeler, deger):
    """Sayaçların m³ toplamı. Ana sayaç varsa yalnız onlar (alt sayaç iki kez sayılmaz); su ile doğalgaz toplanmaz.
    Toplanan sayaçlardan biri okunmadıysa None: eksik toplam düşük tüketim gibi görünmesin."""
    if len({_m3_cins(u[2]) for u in uyeler}) != 1:
        return None
    v = [deger(u[1]) for u in ([u for u in uyeler if u[2] in _M3_ANA] or uyeler)]
    return None if any(x is None for x in v) else sum(v)


def _egilim(topo, birimler, gunler, m3=None) -> dict:
    """Son günlerin eğrisi: {"gun": [...], "seri": {düğüm/sayaç: {"v": [sayı|None], "t": [metin], "d": değişim,
    "r": rozet rengi}}}. Tüketimde azalış "iyi" (yeşil), artış "kotu" (kırmızı); kojen üretiminde tersi.

    gunler: eskiden yeniye [{"gun": "08.12", "deger": f(sütun) | None, "toplam": {...} | None}]. Okunmayan gün
    None kalır (eğride boşluk); 0 sayılmaz."""
    seri = {}
    uretim = {"kojen"} | {s for _, s in topo["uretim"]}

    def ekle(kimlik, hesap):
        v = []
        for g in gunler:
            x = hesap(g) if g.get("deger") else None
            v.append(None if x is None or x != x else float(x))
        dolu = [x for x in v if x is not None]
        d = r = ""
        if len(dolu) > 1 and v[-1] is not None and dolu[0] > 0:
            p = (v[-1] - dolu[0]) / dolu[0] * 100
            d = ("%s %%%.1f" % ("▲" if p > 0 else "▼", abs(p))).replace(".", ",") if abs(p) >= 0.05 else "= %0,0"
            r = "" if abs(p) < 0.05 else "iyi" if (p > 0) == (kimlik in uretim) else "kotu"
        seri[kimlik] = {"v": v, "t": ["veri yok" if x is None else sayi(x) for x in v], "d": d, "r": r}

    for taraf in (_yer.GENEL, _yer.MEKANIK):
        for _, s in topo[taraf]:
            ekle(s, lambda g, s=s: g["deger"](s))
    for _, s in topo["uretim"]:
        ekle(s, lambda g, s=s: g["deger"](s))
    for i, (_, _, _, uyeler) in enumerate(topo["kumeler"]):
        for _, s in uyeler:
            ekle(s, lambda g, s=s: g["deger"](s))
        ekle("grup%d" % i, lambda g, u=uyeler: (_ana_deger(u, g["deger"], birimler)[0][0]
                                                if any(g["deger"](s) is not None for _, s in u) else None))
    for x in topo["yersiz"]:
        ekle(x["sutun"], lambda g, s=x["sutun"]: g["deger"](s))
    for kimlik, anahtar in (("toplam", "hastane"), ("sebeke", "sebeke"), ("sebeke_olcum", "sebeke"),
                            ("kojen", "kojen"), ("genel", "genel"), ("mekanik", "mekanik"), ("trafo", "trafo"),
                            ("fark", "fark")):
        ekle(kimlik, lambda g, a=anahtar: (g.get("toplam") or {}).get(a))
    for kart in m3 or []:
        for u in kart["uye"]:
            ekle(u[1], lambda g, s=u[1]: g["deger"](s))
        if kart["id"] != "m3diger":
            ekle(kart["id"], lambda g, u=kart["uye"]: _m3_toplam(u, g["deger"]))
    return {"gun": [g["gun"] for g in gunler], "seri": seri}


def hazirla(topo, deger, birimler, toplamlar, tarih, hava="", sebeke_etiket="Şebeke", sebeke_not="",
            mekanik_not="", fark=None, tur_etiket=None, gunler=None, turler=None) -> dict:
    """Diyagramın verisi.

    deger(sütun) → float | None · birimler: elektrik olmayan sütun → birim
    toplamlar: {"hastane", "sebeke", "kojen", "genel", "mekanik"} (app_portal hesaplar)
    fark: enerji_diyagrami.trafo_farki sonucu ya da None
    gunler: 7 günlük trend için son günler (_egilim açıklaması); verilmezse trend boş çizilir
    turler: sütun → sayaç türü (m³ sayacının Su / Doğalgaz düğümünü seçer)
    """
    topo, m3 = _m3_ayir(topo, birimler, turler or {})
    top = toplamlar["hastane"]
    GENEL, MEKANIK = _yer.GENEL, _yer.MEKANIK

    def oge(kimlik, ad, alt, v, birim="kWh"):
        return {"id": kimlik, "ad": ad, "alt": alt if v is not None else "veri alınamadı",
                "deger": "veri yok" if v is None else sayi(v), "birim": "" if v is None else birim,
                "pct": yuzde(v, top) if birim == "kWh" else "", "ham": float(v or 0), "git": "",
                "durum": "yok" if v is None else ("sifir" if v == 0 else "iyi")}

    def sayac(ad, sutun, alt):
        return oge(sutun, ad, alt, deger(sutun), birimler.get(sutun, "kWh"))

    trafolar = {t: [sayac(a, s, "%s trafosu" % _yer.TARAF_ETIKET[t]) for a, s in topo[t]] for t in (GENEL, MEKANIK)}

    # ── Alt sayaç grupları (her GRUP bir düğüm; yeni grup yazılınca kendiliğinden eklenir) ──
    gruplar = []
    for i, (ad, simge, taraf, uyeler) in enumerate(topo["kumeler"]):
        cocuk = [sayac(a, s, ad) for a, s in uyeler]
        bos = sum(1 for x in cocuk if x["durum"] == "yok")
        parca = _ana_deger(uyeler, deger, birimler)
        ana, birim = parca[0]
        gruplar.append({
            "id": "grup%d" % i, "ad": ad, "simge": simge, "renk": _SIMGE_RENK.get(simge, SARI), "taraf": taraf,
            "alt": "%s · %d sayaç%s" % (_yer.TARAF_ETIKET[taraf], len(uyeler), " · %d veri yok" % bos if bos else ""),
            "deger": sayi(ana), "birim": birim, "ham": float(ana or 0), "pct": yuzde(ana, top) if birim == "kWh" else "",
            "not": " · ".join("%s %s" % (sayi(v), b) for v, b in parca[1:]), "cocuk": cocuk, "bos": ""})

    def grup_ogesi(g):
        tumu_bos = all(x["durum"] == "yok" for x in g["cocuk"])
        return dict({k: g[k] for k in ("ad", "alt", "deger", "birim", "pct", "ham")}, id="git_" + g["id"], git=g["id"],
                    durum="yok" if tumu_bos else ("iyi" if g["ham"] else "sifir"))

    kojenler = [sayac(a, s, "Kojen ünitesi") for a, s in topo["uretim"]]
    sebeke_v = None if sebeke_not else toplamlar["sebeke"]

    def dugum(kimlik, ad, alt, v, simge, renk, cocuk, not_="", bos=""):
        return {"id": kimlik, "ad": ad, "alt": alt, "deger": sayi(v), "birim": "" if v is None else "kWh",
                "pct": yuzde(v, top), "ham": float(v or 0), "simge": simge, "renk": renk, "cocuk": cocuk,
                "not": not_, "bos": bos}

    def taraf_grup(t):
        return [grup_ogesi(g) for g in gruplar if g["taraf"] == t]

    trafo_yok = "Bu tarafta henüz trafo yok — Lokasyon Donanımı'ndan trafo ekleyip DİYAGRAM sütununda yerini seçin."
    dugumler = [
        dugum("toplam", "Hastane Genel Toplam", "Şebeke + Kojen", top, "enerji", YESIL,
              trafolar[GENEL] + trafolar[MEKANIK] + [grup_ogesi(g) for g in gruplar],
              sebeke_not or "Şebeke (%s) + Kojen (%s)" % (sayi(toplamlar["sebeke"]), sayi(toplamlar["kojen"])),
              "Henüz sayaç yok."),
        dugum("sebeke", sebeke_etiket, "Ana şebeke beslemesi", sebeke_v, "sebeke", MOR,
              [oge("sebeke_olcum", sebeke_etiket, "Günlük net değer", sebeke_v)], sebeke_not),
        dugum("kojen", "Kojen Üretim", "%d ünite" % len(kojenler) if kojenler else "Üretim",
              toplamlar["kojen"], "kojen", YESIL, kojenler, "", "Tanımlı kojen sayacı yok."),
        dugum("genel", "Bina Genel Tüketim", " · ".join(a for a, _ in topo[GENEL]), toplamlar["genel"], "trdp", MAVI,
              trafolar[GENEL] + taraf_grup(GENEL), "" if topo[GENEL] else trafo_yok, trafo_yok),
        dugum("mekanik", "Bina Mekanik Tüketim", mekanik_not, toplamlar["mekanik"], "mcc", SARI,
              trafolar[MEKANIK] + taraf_grup(MEKANIK), "" if topo[MEKANIK] else trafo_yok, trafo_yok),
    ] + gruplar

    # ── Diyagramda yeri olmayan sayaçlar (panelden eklenen; ör. kontrol sayacı) ──
    diger = [oge(s["sutun"], str(s.get("ad") or s["sutun"]),
                 str((tur_etiket or {}).get(s.get("tur"), s.get("tur") or "")), deger(s["sutun"]),
                 birimler.get(s["sutun"], "kWh")) for s in topo["yersiz"]]
    if diger:
        dugumler.append({"id": "diger", "ad": "Diğer sayaçlar", "alt": "diyagramda yeri seçilmemiş",
                         "deger": str(len(diger)), "birim": "sayaç", "pct": "", "ham": 0.0, "simge": "ayar",
                         "renk": "#475569", "cocuk": diger, "bos": "",
                         "not": "Lokasyon Donanımı'nda GRUP yazın ya da DİYAGRAM sütunundan yer seçin."})
    # ── m³ yüzü: hazır Su / Doğalgaz kartları + GRUP yazılan her sayaç grubu kendi kartında ──
    m3_dugum, m3_cins = [], {}
    adlar = {d[0]: d for d in M3_DUGUM}
    for cins, d in adlar.items():                    # küre ve küçük kartlar: türün bütün sayaçları
        uye = [u for k in m3 for u in k["uye"] if _m3_cins(u[2]) == cins]
        v = _m3_toplam(uye, deger)
        m3_cins[cins] = {"deger": "—" if v is None else sayi(v), "durum": "iyi" if v is not None else "yok" if uye else "bos"}
        if not uye:                                  # sayacı olmayan türün yeri ve yönlendirmesi durur
            m3 = m3 + [{"id": cins, "ad": None, "cins": cins, "uye": []}]
    m3 = sorted(m3, key=lambda k: {"su": 0, "gaz": 1}.get(k["cins"], 2))
    bolunmus = {k["cins"] for k in m3 if k["ad"]}
    for k in m3:
        uye, cins = k["uye"], k["cins"]
        cocuk = [oge(s, a, k["ad"] or str((tur_etiket or {}).get(t, t or "")), deger(s), "m³") for a, s, t in uye]
        eksik = sum(1 for x in cocuk if x["durum"] == "yok")
        alt = ("%d sayaç%s" % (len(uye), " · %d veri yok" % eksik if eksik else "")) if uye else "sayaç eklenmemiş"
        v = None if k["id"] == "m3diger" else _m3_toplam(uye, deger) if uye else None
        hazir = adlar.get(cins)
        ad = k["ad"] or (hazir[1] if hazir else "Diğer m³ sayaçları")
        if not k["ad"] and hazir and cins in bolunmus:
            ad = "Diğer " + hazir[1].split()[0]      # kalanlar: "Doğalgaz Tüketimi" toplam sanılmasın
        simge = hazir[2] if hazir else "ayar"
        x = dugum(k["id"], ad, alt, v, simge, _SIMGE_RENK.get(simge, "#475569"), cocuk,
                  "ana sayaç toplamı" if v is not None and any(u[2] in _M3_ANA for u in uye) else "", hazir[5] if hazir else "")
        x.update(birim="" if v is None else "m³", pct="")
        if uye and (k["id"] == "m3diger" or len({_m3_cins(u[2]) for u in uye}) > 1):   # toplanamaz: sayaç adedi
            x.update({"deger": str(len(uye)), "birim": "sayaç", "not": "birbirine toplanmaz"})
        m3_dugum.append(x)
    ozet = ["%s: %s" % (d[1].split()[0], {"iyi": m3_cins[c]["deger"] + " m³", "yok": "veri yok", "bos": "sayaç yok"}[
        m3_cins[c]["durum"]]) for c, d in adlar.items()]
    m3_tum = [x for d in m3_dugum for x in d["cocuk"]]
    m3_bos = [x["ad"] for x in m3_tum if x["durum"] == "yok"]
    m3_ilk = next((d["id"] for d in m3_dugum if d["cocuk"]), "su")
    m3_dugum.insert(0, {"id": "m3", "ad": "Su ve Doğalgaz", "alt": "m³ sayaçları", "deger": str(len(m3_tum)),
                        "birim": "sayaç", "pct": "", "ham": 0.0, "simge": "su", "renk": "#0ea5e9", "cocuk": m3_tum,
                        "not": " · ".join(ozet), "bos": "Henüz m³ sayacı yok. " + _M3_EKLE})

    for d in dugumler + m3_dugum:
        d["simge_html"] = _ikon(d["simge"], 18, d["renk"])

    trafo_hepsi = trafolar[GENEL] + trafolar[MEKANIK]
    tum = trafo_hepsi + kojenler + [x for g in gruplar for x in g["cocuk"]] + diger
    bos = [x["ad"] for x in tum if x["durum"] == "yok"]
    trafo_top = toplamlar["genel"] + toplamlar["mekanik"]
    # Açılışta ilk pano grubu seçili gelir (yoksa Bina Genel); küreye basınca Hastane Genel Toplam
    ilk = next((g["id"] for g in gruplar if g["simge"] == "mcc"), "genel")

    return {
        "tarih": tarih, "hava": hava, "toplam": sayi(top), "dugumler": dugumler, "ilk": ilk,
        "fark": {"deger": sayi(fark[0]), "pct": yuzde(fark[0], top), "trafo": sayi(trafo_top)} if fark else {},
        "aktif": len(tum) - len(bos), "bos": bos, "sifir": [x["ad"] for x in tum if x["durum"] == "sifir"],
        "sayac": len(tum) + len(m3_tum),
        "m3": {"dugumler": m3_dugum, "cins": m3_cins, "ilk": m3_ilk, "aktif": len(m3_tum) - len(m3_bos), "bos": m3_bos},
        "trafo": {"deger": sayi(trafo_top) if trafo_hepsi else "—",
                                     "pct": yuzde(trafo_top, top) if trafo_hepsi else ""},
        "egilim": _egilim(topo, birimler, gunler or [], m3),
    }


_CSS = """
*{box-sizing:border-box}
html,body{margin:0;background:transparent;overflow:hidden}
body{font-family:Inter,system-ui,-apple-system,'Segoe UI',sans-serif;color:#0f172a;font-feature-settings:"tnum" 1;
 -webkit-font-smoothing:antialiased;font-size:12px}
button{font:inherit;color:inherit;background:none;border:0;padding:0;text-align:left;cursor:pointer}
button:focus-visible,label:focus-within{outline:2px solid #0d9488;outline-offset:2px}
#ed-root{padding:2px 2px 8px;transform-origin:0 0}
.hap{display:inline-flex;align-items:center;gap:7px;background:rgba(255,255,255,.88);border:1px solid rgba(203,213,225,.72);
 border-radius:999px;padding:5px 12px;font-size:12px;font-weight:500;color:#475569;box-shadow:0 2px 8px -2px rgba(15,23,42,.05)}
.hap b{color:#0f172a;font-weight:700}
.hap input{border:0;outline:0;background:none;font:inherit;width:150px;min-width:0;color:#0f172a}
.hap input::placeholder{color:#64748b}
button.hap:hover{border-color:#0d9488;color:#0f172a}
button.hap.acik{background:rgba(16,185,129,.14);border-color:rgba(5,150,105,.45);color:#047857;font-weight:700}
.nk{display:inline-block;width:8px;height:8px;border-radius:50%;flex-shrink:0;background:#10b981}
.nk.sifir{background:#94a3b8}.nk.yok{background:#f43f5e}
.genel{display:grid;grid-template-columns:minmax(0,2fr) minmax(330px,1fr);gap:18px;align-items:stretch;min-height:var(--yuk,600px)}
.sahne{position:relative;display:grid;grid-template-columns:minmax(250px,1fr) minmax(0,1.12fr) minmax(0,1.12fr);gap:28px;align-items:center;
 padding:8px 6px}
#svg{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;overflow:visible}
#svg path{fill:none;stroke:#cbd5e1;stroke-width:1.4}
#svg path.a{stroke:#0d9488;stroke-width:2.2;filter:drop-shadow(0 0 4px rgba(13,148,136,.25))}
#svg path.s{opacity:.55}
.kol{position:relative;z-index:1;min-width:0}
/* Küre */
.kure-kol{display:flex;flex-direction:column;align-items:center}
.kure{width:248px;height:248px;border-radius:50%;background:rgba(255,255,255,.58);border:1px solid rgba(203,213,225,.72);
 box-shadow:0 22px 54px -18px rgba(15,23,42,.14),0 0 0 14px rgba(255,255,255,.25);display:flex;align-items:center;
 justify-content:center;transition:transform .25s}
.kure:hover{transform:translateY(-2px)}
.kure-ic{width:208px;height:208px;border-radius:50%;background:rgba(255,255,255,.92);border:1px solid rgba(203,213,225,.72);
 box-shadow:inset 0 0 28px rgba(16,185,129,.24),0 0 36px rgba(16,185,129,.24);display:flex;flex-direction:column;
 align-items:center;justify-content:center;text-align:center}
.kure{position:relative}.kure-ic{position:relative;pointer-events:none}
.kure-dug{position:absolute;inset:0;border-radius:50%}
.kure:hover .kure-dug{cursor:pointer}
/* İki yüz: öndeki kart seçili birim, arkadaki küçük kart diğeri (tıklayınca arkadan öne gelir) */
#ed-root[data-mod="kwh"] .y-m3,#ed-root[data-mod="m3"] .y-kwh{display:none!important}
#ed-root[data-mod="m3"] .kure-ic{box-shadow:inset 0 0 28px rgba(14,165,233,.24),0 0 36px rgba(14,165,233,.24)}
#ed-root[data-mod="m3"] .k2{color:#0369a1}
.deste{position:relative;display:block;width:54px;height:54px;pointer-events:auto}
.deste .amblem{position:absolute;inset:0;z-index:2}
.deste .amblem.arka{z-index:1;transform:translate(36px,-7px) scale(.64) rotate(9deg);opacity:.92;transition:transform .22s,opacity .22s}
.deste .amblem.arka:hover{transform:translate(43px,-9px) scale(.7) rotate(11deg);opacity:1}
.deste .amblem.arka i{display:none}
.amblem.su{background:linear-gradient(145deg,#075985 0%,#0284c7 55%,#0ea5e9 100%);
 box-shadow:0 10px 24px -6px rgba(2,132,199,.5),0 0 0 5px rgba(14,165,233,.16)}
.amblem.su i{border-color:rgba(14,165,233,.45)}
.amblem.su b{position:absolute;right:6px;bottom:4px;font-size:10px;font-weight:800;color:#fff;line-height:1}
.deste.gecis .amblem:not(.arka){animation:edOne .62s cubic-bezier(.3,.8,.3,1)}
.deste.gecis .amblem.arka{animation:edArkaya .62s cubic-bezier(.3,.8,.3,1)}
@keyframes edOne{0%{transform:translate(36px,-7px) scale(.64) rotate(9deg);z-index:1}
 45%{transform:translate(62px,-12px) scale(.86) rotate(13deg);z-index:1}46%{z-index:3}100%{transform:none;z-index:3}}
@keyframes edArkaya{0%{transform:none;z-index:2}45%{transform:translate(-14px,3px) scale(.88) rotate(-5deg);z-index:2}
 46%{z-index:1}100%{transform:translate(36px,-7px) scale(.64) rotate(9deg);z-index:1}}
.yeni .k2,.yeni .k3,.yeni .m3o,.yeni #ana .dg,.yeni #alt{animation:edGel .45s ease-out both}
.yeni #ana .dg:nth-child(2){animation-delay:.06s}.yeni #ana .dg:nth-child(n+3){animation-delay:.12s}
@keyframes edGel{from{opacity:0;transform:translateY(7px)}}
.m3o{display:block;margin-top:11px}
.m3o span{display:flex;justify-content:center;align-items:baseline;gap:6px;font-size:11px;font-weight:600;color:#64748b;line-height:1.55}
.m3o b{font-size:16px;font-weight:800;color:#0f172a;letter-spacing:-.01em}.m3o em{font-style:normal;color:#94a3b8}
.k1{font-size:10px;font-weight:700;letter-spacing:.14em;color:#475569}
.k2{font-size:9px;font-weight:600;letter-spacing:.12em;color:#047857;margin:2px 0 11px}
.amblem{position:relative;width:54px;height:54px;border-radius:16px;display:flex;align-items:center;justify-content:center;
 background:linear-gradient(145deg,#0f172a 0%,#1e293b 55%,#0f292e 100%);
 box-shadow:0 10px 24px -6px rgba(15,23,42,.45),0 0 0 5px rgba(16,185,129,.16)}
.amblem i{position:absolute;inset:-7px;border-radius:21px;border:1.5px solid rgba(16,185,129,.42);animation:edNabiz 3s ease-in-out infinite}
@keyframes edNabiz{0%,100%{opacity:.4;transform:scale(1)}50%{opacity:.9;transform:scale(1.04)}}
.k3{font-size:23px;font-weight:800;letter-spacing:-.02em;margin-top:12px;line-height:1}
.k3 span,.bd span{font-weight:600;color:#64748b;letter-spacing:0}.k3 span{font-size:12px}
/* Trafo farkı rozeti: Mekanik Zeka'nın Kritik rengi (index.html --danger), nabız gibi atar */
@keyframes edFarkHalka{0%{box-shadow:0 0 0 0 rgba(208,59,59,.45);}70%,100%{box-shadow:0 0 0 9px rgba(208,59,59,0);}}
@keyframes edFarkNabiz{0%,100%{transform:scale(1);}50%{transform:scale(1.08);}}
#ed-root .tfark{display:inline-flex;gap:5px;align-items:baseline;margin-top:8px;padding:3px 10px;border-radius:999px;
 background:rgba(208,59,59,.08);border:1px solid rgba(208,59,59,.45);animation:edFarkHalka 1.8s ease-out infinite;}
#ed-root .tfark .tfl{color:#d03b3b!important;font-size:10px;font-weight:600;}
#ed-root .tfark .tfv{color:#d03b3b!important;font-size:13px;font-weight:800;display:inline-block;animation:edFarkNabiz 1.8s ease-in-out infinite;}
.altyazi{display:flex;align-items:center;gap:7px;margin-top:28px;font-size:11px;font-weight:600;color:#475569}
.kucuk{margin-top:8px;font-size:11px;padding:5px 12px;gap:12px}
.kucuk span{display:inline-flex;align-items:center;gap:5px}.kucuk .nk{width:6px;height:6px}
/* Ana düğümler */
#ana{display:flex;flex-direction:column;gap:8px}
.dg{width:100%;display:flex;align-items:center;gap:11px;background:rgba(255,255,255,.88);border:1.5px solid rgba(203,213,225,.72);
 border-radius:13px;padding:8px 12px;box-shadow:0 4px 14px -6px rgba(15,23,42,.08);transition:border-color .2s,transform .2s,box-shadow .2s}
.dg:hover{border-color:#0d9488;transform:translateX(2px)}
.dg.a{border-color:#0d9488;background:#fff;box-shadow:0 8px 24px -8px rgba(13,148,136,.28),0 0 0 3px rgba(16,185,129,.14)}
.kutu{width:34px;height:34px;border-radius:11px;display:flex;align-items:center;justify-content:center;flex-shrink:0}
.mt{display:block;min-width:0;flex:1}
.bd{font-size:15px;font-weight:800;line-height:1.2}.bd span{font-size:11px}
.ad{font-size:11px;font-weight:500;color:#475569;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.oran{font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;background:rgba(245,158,11,.13);color:#92400e;white-space:nowrap}
.dg:not(.a) .oran{background:none;padding:0 2px;color:#b45309}
.dg.a .oran{background:rgba(16,185,129,.15);color:#047857}
/* Alt düğümler */
.ch{display:flex;justify-content:space-between;gap:8px;padding:0 12px 7px;font-size:11px;font-weight:800;letter-spacing:.06em;color:#475569}
.ch span:last-child{color:#047857;white-space:nowrap;letter-spacing:0}
#alt{display:flex;flex-direction:column;gap:2px;max-height:calc(var(--yuk,600px) - 46px);overflow-y:auto;padding:4px}
.cd{width:100%;flex-shrink:0;display:flex;align-items:center;gap:9px;border:1px solid transparent;border-radius:11px;padding:5px 10px;transition:background .18s,border-color .18s}
.cd:hover{background:rgba(255,255,255,.88);border-color:rgba(203,213,225,.72)}
.cd.a{background:#fff;border-color:rgba(13,148,136,.45);box-shadow:0 8px 20px -8px rgba(13,148,136,.24),0 0 0 3px rgba(16,185,129,.14)}
.cd .t{font-size:12px;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.cd .n{font-size:10px;color:#64748b;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sg{display:block;text-align:right;flex-shrink:0}.sg .d{font-size:12px;font-weight:700;white-space:nowrap}
.sg .p{font-size:10px;font-weight:600;color:#92400e}
.yok-y{color:#be123c!important;font-style:italic}
.bos{padding:16px;text-align:center;color:#64748b;background:#f8fafc;border:1px solid rgba(203,213,225,.72);border-radius:16px;line-height:1.5}
/* Ayrıntı paneli */
.panel{background:#fff;border:1px solid rgba(203,213,225,.72);border-radius:24px;padding:16px;display:flex;flex-direction:column;gap:12px;
 box-shadow:0 10px 30px -12px rgba(15,23,42,.09),0 2px 8px -2px rgba(15,23,42,.04);min-width:0}
.pb{display:flex;justify-content:space-between;gap:10px;align-items:flex-start}
.pe{font-size:11px;font-weight:600;color:#047857}.pt{font-size:18px;font-weight:800;letter-spacing:-.01em;margin:3px 0 2px;line-height:1.2}
.ps{font-size:12px;color:#64748b}
.gv{font-size:10px;font-weight:700;letter-spacing:.05em;padding:3px 10px;border-radius:999px;white-space:nowrap;background:rgba(16,185,129,.14);color:#047857;border:1px solid rgba(16,185,129,.28)}
.sf{display:block;margin:7px 0 0 auto;font-size:11px;font-weight:500;color:#475569;white-space:nowrap}.sf:hover{color:#047857}
.ik{background:#f8fafc;border:1px solid rgba(203,213,225,.72);border-radius:16px;padding:12px 14px;min-width:0}
.sat{display:flex;justify-content:space-between;gap:10px;align-items:center}
.buyuk{font-size:29px;font-weight:800;letter-spacing:-.02em;line-height:1.1;margin-top:6px}.buyuk span{font-size:13px;font-weight:600;color:#64748b;letter-spacing:0}
.not{font-size:11px;color:#64748b;margin-top:3px}
.cubuk{display:flex;align-items:flex-end;gap:4px;height:42px;flex-shrink:0}.cubuk i{width:8px;border-radius:3px 3px 0 0;background:rgba(148,163,184,.5)}.cubuk i.a{background:#10b981}
.uc{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:6px}.uc .ik{border-radius:12px;padding:9px 8px}.uc.y-m3{grid-template-columns:repeat(2,minmax(0,1fr))}
button.ik:hover{border-color:#0d9488}
.q1{display:flex;align-items:center;gap:5px;font-size:12px;font-weight:700;white-space:nowrap}.q2{font-size:10px;color:#64748b;margin-top:3px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
/* 7 günlük trend */
.trend{flex:1;display:flex;flex-direction:column;gap:8px;min-height:260px}
.bl{display:flex;align-items:center;gap:6px;font-size:12px;font-weight:700;min-width:0}
.bl span:last-child{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.trd{font-size:11px;font-weight:700;padding:3px 10px;border-radius:999px;white-space:nowrap;background:rgba(100,116,139,.12);color:#475569;border:1px solid rgba(100,116,139,.28)}
/* Mekanik Zeka'nın Optimal / Kritik renkleri (index.html --success / --danger) */
.trd.iyi{background:rgba(12,163,12,.1);color:#0ca30c;border-color:rgba(12,163,12,.45)}
.trd.kotu{background:rgba(208,59,59,.08);color:#d03b3b;border-color:rgba(208,59,59,.45)}
#grafik{position:relative;flex:1;min-height:200px}#grafik svg{position:absolute;inset:0;width:100%;height:100%;overflow:visible}
#grafik text{font-size:10px;fill:#64748b;font-family:inherit}#grafik line{stroke:#e2e8f0}
#grafik .ni:hover circle:first-child{r:6}#grafik .et{font-weight:700;fill:#0f172a;opacity:0;pointer-events:none}
#grafik .ni:hover .et,#grafik .ni.son .et{opacity:1}#grafik svg:hover .ni.son:not(:hover) .et{opacity:0}
::-webkit-scrollbar{width:5px;height:5px}::-webkit-scrollbar-thumb{background:rgba(148,163,184,.45);border-radius:9px}
/* Kısa pencere (dizüstü, büyütülmüş Windows ölçeği): satırlar sıklaşır, yetmezse yuk() hepsini birlikte küçültür */
.sik .cd{padding:2px 10px;line-height:1.2}.sik #alt{gap:0;padding:2px 4px;max-height:calc(var(--yuk,600px) - 26px)}.sik .ch{padding-bottom:4px}
.sik .sahne{padding:0 6px}.sik #ana{gap:7px}.sik .dg{padding:6px 12px}.sik .altyazi{margin-top:20px}
.sik .panel{padding:12px 14px;gap:8px}.sik .ik{padding:9px 12px}.sik .uc .ik{padding:6px 8px}.sik .buyuk{font-size:25px;margin-top:3px}
.sik .sf{margin-top:4px}.sik .cubuk{height:34px}.sik .trend{min-height:170px;gap:4px}.sik #grafik{min-height:110px}
@media (max-width:1180px){.genel{grid-template-columns:minmax(0,1fr)}}
@media (max-width:860px){.sahne{grid-template-columns:minmax(0,1fr);gap:22px;padding:14px 2px;min-height:0}#svg{display:none}#alt{max-height:none}}
@media (prefers-reduced-motion:reduce){#ed-root .tfark,#ed-root .tfark .tfv,.amblem i,.deste.gecis .amblem,.yeni *{animation:none!important;}}
"""

_JS = """
(function(){
var V=JSON.parse(document.getElementById('ed-veri').textContent);
var S={m:'kwh',d:V.ilk,c:'',q:'',sira:true,fark:''},HEP=V.dugumler.concat(V.m3.dugumler);
function liste(){return S.m==='m3'?V.m3.dugumler:V.dugumler;}
function ozet(i){return i==='toplam'||i==='m3';}                     // genel özet düğümleri (sayaç sahibi değil)
function $(i){return document.getElementById(i);}
function k(s){return String(s).replace(/[&<>"']/g,function(c){return '&#'+c.charCodeAt(0)+';';});}
function kat(s){return String(s).toLocaleLowerCase('tr').replace(/[^a-z0-9ığüşöç]/g,'');}
function dug(i){return HEP.filter(function(d){return d.id===i;})[0]||V.dugumler[0];}
function birim(b){return b?' <span>'+k(b)+'</span>':'';}
function cocuklar(){
  if(!S.q)return dug(S.d).cocuk.slice();
  var c=[],q=kat(S.q);
  HEP.forEach(function(d){if(!ozet(d.id))d.cocuk.forEach(function(x){
    if(!x.git&&kat(x.ad+x.alt+d.ad).indexOf(q)>=0)c.push(x);});});
  return c;}
function ana(){
  $('ana').innerHTML=liste().filter(function(d){return !ozet(d.id);}).map(function(d){
    return '<button type="button" class="dg'+(d.id===S.d&&!S.q?' a':'')+'" data-d="'+k(d.id)+'">'+
      '<span class="kutu" style="background:'+k(d.renk)+'1f">'+d.simge_html+'</span><span class="mt"><div class="bd">'+k(d.deger)+birim(d.birim)+
      '</div><div class="ad" title="'+k(d.ad)+'">'+k(d.ad)+'</div></span>'+(d.pct?'<span class="oran">'+k(d.pct)+'</span>':'')+'</button>';}).join('');}
function alt(){
  var l=cocuklar();
  if(S.sira)l.sort(function(a,b){return (b.durum==='yok'?-1e15:b.ham)-(a.durum==='yok'?-1e15:a.ham);});
  $('altbas').textContent=S.q?'Arama sonuçları':dug(S.d).ad;
  $('altsay').textContent=l.length+(S.q?' eşleşme':' kalem');
  $('alt').innerHTML=l.length?l.map(function(x){
    return '<button type="button" class="cd'+(x.id===S.c?' a':'')+'" data-c="'+k(x.id)+'" data-g="'+k(x.git)+'"><span class="nk '+k(x.durum)+'"></span>'+
      '<span class="mt"><div class="t" title="'+k(x.ad)+'">'+k(x.ad)+'</div><div class="n">'+k(x.alt)+'</div></span><span class="sg"><div class="d'+(x.durum==='yok'?' yok-y':'')+
      '">'+k(x.deger)+(x.birim?' '+k(x.birim):'')+'</div><div class="p">'+k(x.pct)+'</div></span></button>';}).join('')
    :'<div class="bos">'+k(S.q?'Eşleşen sayaç bulunamadı.':dug(S.d).bos)+'</div>';}
function bul(i){var r=null;HEP.forEach(function(d){d.cocuk.forEach(function(x){if(x.id===i&&!x.git&&!r)r=x;});});return r;}
function sahip(i){var r=null;HEP.forEach(function(d){if(!ozet(d.id))d.cocuk.forEach(function(x){if(x.id===i&&!r)r=d;});});return r;}
function panel(){
  var d=dug(S.d),c=S.c?bul(S.c):null,x=c||d,h=V.tarih+(V.hava?' · '+V.hava:''),s=c?sahip(c.id):null;
  if(S.fark){var tr=S.fark==='trafo';
    $('pe').textContent='Hastane Genel Toplam · Trafolar';$('pt').textContent=tr?'Trafo toplamı':'Trafo farkı';$('ps').textContent=h;
    $('pk').textContent=tr?'Bütün trafolar':'Trafolarda görünmeyen';var pc=tr?V.trafo.pct:V.fark.pct;
    $('po').textContent='Genel oran '+pc;$('po').style.display=pc?'':'none';
    $('pd').innerHTML=k(tr?V.trafo.deger:V.fark.deger)+birim('kWh');
    $('pn').textContent=tr?'Bina Genel ('+dug('genel').deger+') + Bina Mekanik ('+dug('mekanik').deger+')'
      :'Hastane Genel Toplam ('+V.toplam+') − trafo toplamı ('+V.fark.trafo+')';
  }else{
    $('pe').textContent=c?(s?s.ad:d.ad)+' · Sayaç':'Enerji Diyagramı · Günlük';
    $('pt').textContent=x.ad;$('ps').textContent=(x.alt?x.alt+' · ':'')+h;
    $('pk').textContent=c?'Seçili sayaç':'Günlük toplam';
    $('po').textContent=x.pct?'Genel oran '+x.pct:'';$('po').style.display=x.pct?'':'none';
    $('pd').innerHTML=c&&c.durum==='yok'?'<span class="yok-y" style="font-size:22px">veri yok</span>':k(x.deger)+birim(x.birim);
    $('pn').textContent=c?(s&&s.birim===c.birim?s.ad+': '+s.deger+' '+s.birim:''):d.not;}
  $('tad').textContent='Son 7 Günlük Trend · '+$('pt').textContent;
  var ck=(c&&s?s:d).cocuk.slice(0,9),m=Math.max.apply(null,ck.map(function(b){return b.ham;}).concat([1]));
  $('cubuk').innerHTML=ck.map(function(b){return '<i class="'+(b.id===S.c?'a':'')+'" title="'+k(b.ad+': '+b.deger+' '+b.birim)+'" style="height:'+Math.max(8,Math.round(Math.max(0,b.ham)/m*100))+'%"></i>';}).join('');
  trend();}
// Son 7 gün: monoton eğri (ölçülmeyen gün boşluk kalır, değer uydurulmaz)
function trend(){
  var g=$('grafik'),W=g.clientWidth,H=g.clientHeight,s=V.egilim.seri[S.fark||S.c||S.d],G=V.egilim.gun;
  var dolu=s?s.v.filter(function(x){return x!==null;}):[];
  $('trd').textContent=s&&s.d?s.d+' · '+G.length+' gün':'';$('trd').style.display=s&&s.d?'':'none';$('trd').className='trd '+(s?s.r:'');
  if(!dolu.length){g.innerHTML='<div class="bos">'+(S.d==='m3'&&!S.c?'Su ve doğalgaz birbirine toplanmaz; eğri için birini seçin.':'Son 7 gün için ölçüm yok.')+'</div>';return;}
  if(W<60||H<60)return;
  var a=Math.min.apply(null,dolu),b=Math.max.apply(null,dolu),pay=(b-a)*.12||Math.abs(b)*.05||1;
  var ham=(b-a+2*pay)/4,us=Math.pow(10,Math.floor(Math.log(ham)/Math.LN10)),ad=[1,2,2.5,5,10].map(function(x){return x*us;}).filter(function(x){return x>=ham;})[0];
  if(ad<1)ad=1;
  var lo=Math.floor((a-pay)/ad)*ad,hi=Math.ceil((b+pay)/ad)*ad;if(a>=0&&lo<0)lo=0;if(hi<=lo)hi=lo+ad;
  var bic=function(v){return Math.round(v).toLocaleString('tr-TR');};
  var sol=Math.max(bic(lo).length,bic(hi).length)*6+10,ust=16,al=H-22,sag=W-14;
  function X(i){return G.length<2?(sol+sag)/2:sol+12+(sag-sol-18)*i/(G.length-1);}
  function Y(v){return al-(v-lo)/(hi-lo)*(al-ust);}
  var o='<svg><defs><linearGradient id="dg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0d9488" stop-opacity=".28"/><stop offset="1" stop-color="#0d9488" stop-opacity=".02"/></linearGradient></defs>';
  for(var v=lo;v<=hi+ad/1e6;v+=ad)o+='<line x1="'+sol+'" x2="'+sag+'" y1="'+Y(v)+'" y2="'+Y(v)+'"/><text x="'+(sol-6)+'" y="'+(Y(v)+3)+'" text-anchor="end">'+bic(v)+'</text>';
  G.forEach(function(t,i){o+='<text x="'+X(i)+'" y="'+(H-4)+'" text-anchor="middle">'+k(t)+'</text>';});
  var parca=[],p=[];s.v.forEach(function(x,i){if(x===null){if(p.length)parca.push(p);p=[];}else p.push([X(i),Y(x)]);});if(p.length)parca.push(p);
  parca.forEach(function(p){
    if(p.length<2)return;var n=p.length,e=[],t=[],i,yol='M'+p[0][0]+' '+p[0][1];
    for(i=0;i<n-1;i++)e.push((p[i+1][1]-p[i][1])/(p[i+1][0]-p[i][0]));
    for(i=0;i<n;i++)t.push(i===0?e[0]:i===n-1?e[n-2]:e[i-1]*e[i]<=0?0:2*e[i-1]*e[i]/(e[i-1]+e[i]));
    for(i=0;i<n-1;i++){var dx=(p[i+1][0]-p[i][0])/3;yol+='C'+(p[i][0]+dx)+' '+(p[i][1]+t[i]*dx)+' '+(p[i+1][0]-dx)+' '+(p[i+1][1]-t[i+1]*dx)+' '+p[i+1][0]+' '+p[i+1][1];}
    o+='<path d="'+yol+'L'+p[n-1][0]+' '+al+'L'+p[0][0]+' '+al+'Z" fill="url(#dg)"/><path d="'+yol+'" fill="none" stroke="#0d9488" stroke-width="2.2"/>';});
  s.v.forEach(function(x,i){if(x===null)return;var uc=i===0?'start':i===G.length-1?'end':'middle';
    var asagi=i>0&&s.v[i-1]>x&&Y(x)+20<al;          // düşen çizginin üstüne binmesin: değer noktanın altında
    o+='<g class="ni'+(i===G.length-1?' son':'')+'"><circle cx="'+X(i)+'" cy="'+Y(x)+'" r="4" fill="#fff" stroke="#0d9488" stroke-width="2"/><circle cx="'+X(i)+'" cy="'+Y(x)+'" r="16" fill="transparent"/>'+
      '<text class="et" x="'+X(i)+'" y="'+(Y(x)+(asagi?20:-11))+'" text-anchor="'+uc+'">'+k(s.t[i])+'</text></g>';});
  g.innerHTML=o+'</svg>';}
function cizgi(){
  var sv=$('svg'),sh=yer_($('sahne')),y='',son='',ak=null;
  if(getComputedStyle(sv).display==='none'||sh.width<50){sv.innerHTML='';return;}
  function e(x1,y1,x2,y2,f,s){var dx=(x2-x1)*f;return '<path class="'+s+'" d="M'+x1+' '+y1+'C'+(x1+dx)+' '+y1+' '+(x2-dx)+' '+y2+' '+x2+' '+y2+'"/>';}
  var o=yer_($('kure')),ox=o.right-sh.left-8,oy=o.top+o.height/2-sh.top;
  document.querySelectorAll('.dg').forEach(function(n){var r=yer_(n),a=n.classList.contains('a');if(a)ak=r;
    var p=e(ox,oy,r.left-sh.left,r.top+r.height/2-sh.top,.52,a?'a':'s');if(a)son+=p;else y+=p;});
  if(ozet(S.d)&&!S.q)y=y.replace(/class="s"/g,'class="a"');   // genel özet: bütün kollar
  if(ak){var al=yer_($('alt'));document.querySelectorAll('.cd').forEach(function(n){
    var r=yer_(n),cy=r.top+r.height/2,a=n.classList.contains('a');
    if(cy<al.top||cy>al.bottom)return;
    var p=e(ak.right-sh.left,ak.top+ak.height/2-sh.top,r.left-sh.left,cy-sh.top,.55,a?'a':'');if(a)son+=p;else y+=p;});}
  sv.innerHTML=y+son;}
// Geniş ekranda diyagram pencereye sığar (başlığın altından ekran sonuna kadar)
var OL=1;
// Ölçek geri alınmış konum (çizgiler ölçeklenen çerçevenin içinde çizilir)
function yer_(n){var r=n.getBoundingClientRect();return {left:r.left/OL,top:r.top/OL,right:r.right/OL,bottom:r.bottom/OL,width:r.width/OL,height:r.height/OL};}
function yuk(){var f=window.frameElement;if(!f||document.body.clientWidth<50)return;
  var P=window.parent,an=P.document.querySelector('[data-testid="stMain"]'),t=f.getBoundingClientRect().top+(an?an.scrollTop:0);
  // Diyagram pencereye sığar: yer azsa önce sıkışık düzen, 540 pikselin altında orantılı küçülme (en çok %72)
  var yer=P.innerHeight-t-32,genis=window.innerWidth>1180,r=$('ed-root'),sik=genis&&yer<720;
  OL=genis?Math.max(.72,Math.min(1,yer/540)):1;r.classList.toggle('sik',sik);
  r.style.transform=OL<1?'scale('+OL+')':'';r.style.width=OL<1?(100/OL)+'%':'';
  document.documentElement.style.setProperty('--yuk',Math.round(genis?Math.max(540,Math.min(860,yer/OL)):690)+'px');}
function boy(){var f=window.frameElement;if(!f||document.body.clientWidth<50)return;
  var h=Math.ceil($('ed-root').getBoundingClientRect().height)+4;if(Math.abs((parseFloat(f.style.height)||0)-h)>2){f.style.height=h+'px';
  f.parentElement.style.flex='0 0 '+h+'px';f.parentElement.style.height=h+'px';}}   // dış kutu ilk yüksekliğinde kalıp sayfayı uzatmasın
function ciz(){yuk();ana();alt();panel();cizgi();boy();}
// Üst başlıktaki arama / sıralama kutusu (arac_html) ayrı çerçevededir
function arac(){var r=null;try{[].forEach.call(window.parent.document.querySelectorAll('iframe'),function(f){if(f.contentWindow&&f.contentWindow.edArac)r=f.contentWindow.edArac;});}catch(e){}return r;}
window.edAra=function(q,sira){S.q=q;S.sira=sira;if(q){S.c='';S.fark='';}ciz();return $('altsay').textContent;};
// Elektrik (kWh) ↔ m³ yüzü: arkadaki kart öne gelir
function yuz(m){
  if(m===S.m)return;var r=$('ed-root'),ds=$('deste');sifirla();S.m=m;S.d=m==='m3'?V.m3.ilk:V.ilk;r.dataset.mod=m;
  [].forEach.call(ds.querySelectorAll('.amblem'),function(a){var on=a.dataset.y===m;a.classList.toggle('arka',!on);a.title=on?'Genel özet':a.dataset.ad;a.setAttribute('aria-label',a.title);});
  ds.classList.remove('gecis');r.classList.remove('yeni');void ds.offsetWidth;ds.classList.add('gecis');r.classList.add('yeni');
  clearTimeout(yuz.z);yuz.z=setTimeout(function(){ds.classList.remove('gecis');r.classList.remove('yeni');cizgi();},760);}
function sifirla(){if(S.q){var r=arac();if(r)r.temizle();}S.c='';S.q='';S.fark='';}
document.addEventListener('click',function(ev){
  var n=ev.target.closest('button');if(!n)return;var t=n.dataset,ayni=S.c;
  if(t.y&&t.y!==S.m)yuz(t.y);
  else if(t.d){sifirla();S.d=t.d;}
  else if(t.c){S.fark='';if(t.g){sifirla();S.d=t.g;}else S.c=ayni===t.c?'':t.c;}
  else if(t.y||n.id==='kure'||n.id==='sf'){sifirla();S.d=S.m==='m3'?'m3':'toplam';}
  else if(n.id==='qf'&&V.fark.pct){sifirla();S.d='toplam';S.fark='fark';}
  else if(n.id==='qt'&&V.trafo.pct){sifirla();S.d='toplam';S.fark='trafo';}
  else return;
  ciz();});
$('alt').addEventListener('scroll',cizgi);
if(window.ResizeObserver)new ResizeObserver(function(){yuk();cizgi();trend();boy();}).observe(document.body);
window.addEventListener('resize',function(){yuk();cizgi();trend();boy();});
function yenile(){if(window.frameElement){yuk();cizgi();trend();boy();}}
try{window.parent.addEventListener('resize',yenile);
  new ResizeObserver(yenile).observe(window.parent.document.querySelector('[data-testid="stMain"]'));}catch(e){}
var A=arac();if(A){S.q=A.q;S.sira=A.sira;}
ciz();
})();
"""


def html(veri: dict) -> str:
    """Diyagramın tek parça HTML'i (st.components ile çizilir)."""
    e = _html.escape
    d = {x["id"]: x for x in veri["dugumler"]}
    m3 = veri["m3"]
    fark = veri["fark"]

    def m3_satir(cins, ad):
        x = m3["cins"][cins]
        return "<span>%s %s</span>" % (ad, "<b>%s</b>m³" % e(x["deger"]) if x["durum"] == "iyi" else "<em>%s</em>" % (
            "veri yok" if x["durum"] == "yok" else "sayaç yok"))

    def m3_hizli(cins, ad, simge):
        # türün kartı bölünmemişse o karta, bölünmüşse m³ genel özetine gider
        kart = [x for x in m3["dugumler"] if x["id"] != "m3" and x["simge"] == simge]
        return ("<button type='button' class='ik' data-d='%s'><div class='q1' style='color:%s'>%s%s</div><div class='q2'>%s</div></button>"
                % (kart[0]["id"] if len(kart) == 1 else "m3", _SIMGE_RENK[simge], _ikon(simge, 15, _SIMGE_RENK[simge]),
                   e(m3["cins"][cins]["deger"]), e(ad + " toplamı · m³")))

    def hizli(kimlik, ad, renk):
        x = d[kimlik]
        return ("<button type='button' class='ik' data-d='%s'><div class='q1' style='color:%s'>%s%s</div>"
                "<div class='q2'>%s</div></button>" % (kimlik, renk, _ikon(x["simge"], 15, renk), e(x["deger"]),
                                                       e(ad + (" · " + x["pct"] if x["pct"] else ""))))

    # "<" kaçırılır: sayaç adındaki metin betik bloğunu kapatamaz
    ham = json.dumps(veri, ensure_ascii=False).replace("<", "\\u003c")
    gun = e(veri["tarih"] + (" · " + veri["hava"] if veri["hava"] else ""))
    return "".join([
        "<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'>", IK.CSS if IK else "", "<style>", _CSS,
        "</style></head><body><div id='ed-root' data-mod='kwh'>",
        "<div class='genel'><div class='sahne' id='sahne'><svg id='svg' aria-hidden='true'></svg>",
        # ── Küre ──
        "<div class='kol kure-kol'><div class='kure'><button type='button' class='kure-dug' id='kure' aria-label='Genel özet'></button>"
        "<span class='kure-ic'><span class='k1'>HASTANE GENEL</span><span class='k2 y-kwh'>GÜNLÜK TOPLAM</span>"
        "<span class='k2 y-m3'>SU VE DOĞALGAZ</span><span class='deste' id='deste'>"
        "<button type='button' class='amblem su arka' data-y='m3' data-ad='Su ve doğalgaz (m³)' title='Su ve doğalgaz (m³)' "
        "aria-label='Su ve doğalgaz (m³)'><i></i><svg width='26' height='26' viewBox='0 0 24 24' fill='none' stroke='#fff' "
        "stroke-width='1.9' stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>"
        "<path d='M11 3s6 6.3 6 10.7a6 6 0 0 1-12 0C5 9.3 11 3 11 3Z'/></svg><b>m³</b></button>"
        "<button type='button' class='amblem' data-y='kwh' data-ad='Elektrik (kWh)' title='Genel özet' aria-label='Genel özet'><i></i><svg width='28' height='28' viewBox='0 0 36 36' fill='none' aria-hidden='true'>"
        "<path d='M19.5 4L8.5 20H17.5L16.5 32L27.5 16H18.5L19.5 4Z' stroke='#fff' stroke-width='2.3' stroke-linecap='round' "
        "stroke-linejoin='round'/></svg></button></span><span class='k3 y-kwh'>%s <span>kWh</span></span>" % e(veri["toplam"]),
        "<span class='m3o y-m3'>", m3_satir("su", "Su"), m3_satir("gaz", "Doğalgaz"), "</span>",
        ("<span class='tfark y-kwh' title='Hastane Genel Toplam − trafo toplamı: %s kWh'><span class='tfl'>Trafo farkı</span>"
         "<span class='tfv'>%s</span></span>" % (e(fark["deger"]), e(fark["pct"]))) if fark else "",
        "</span></div><div class='altyazi'><i class='nk'></i>%s</div>" % gun,
        "<div class='hap kucuk y-m3'><span><i class='nk'></i>%d aktif</span><span title='%s'><i class='nk yok'></i>%d veri yok</span>"
        "<span><i class='nk sifir'></i>m³/gün</span></div>" % (m3["aktif"], e(", ".join(m3["bos"])), len(m3["bos"])),
        "<div class='hap kucuk y-kwh'><span><i class='nk'></i>%d aktif</span><span title='%s'><i class='nk yok'></i>%d veri yok</span>"
        "<span><i class='nk sifir'></i>kWh/gün</span></div></div>" % (veri["aktif"], e(", ".join(veri["bos"])), len(veri["bos"])),
        "<div class='kol' id='ana'></div>",
        "<div class='kol'><div class='ch'><span id='altbas'></span><span id='altsay'></span></div><div id='alt'></div></div></div>",
        # ── Ayrıntı paneli ──
        "<aside class='panel'><div class='pb'><div><div class='pe' id='pe'></div><div class='pt' id='pt'></div>"
        "<div class='ps' id='ps'></div></div><div><span class='gv'>GÜNLÜK VERİ</span>"
        "<button type='button' class='sf' id='sf'>↺ Genel özet</button></div></div>",
        "<div class='ik'><div class='sat'><span id='pk' style='color:#475569;font-weight:500'></span>"
        "<span class='oran' id='po'></span></div><div class='sat' style='align-items:flex-end'><div style='min-width:0'>"
        "<div class='buyuk' id='pd'></div><div class='not' id='pn'></div></div><div class='cubuk' id='cubuk' aria-hidden='true'></div></div></div>",
        "<div class='uc y-m3'>", m3_hizli("su", "Su", "su"), m3_hizli("gaz", "Doğalgaz", "dogalgaz"), "</div>",
        "<div class='uc y-kwh'>", hizli("sebeke", "Şebeke", MOR), hizli("kojen", "Kojen", YESIL),
        "<button type='button' class='ik' id='qt'><div class='q1' style='color:%s'>%s%s</div><div class='q2'>Trafo%s</div></button>"
        % (MAVI, _ikon("trdp", 15, MAVI), e(veri["trafo"]["deger"]), e(" · " + veri["trafo"]["pct"] if veri["trafo"]["pct"] else "")),
        "<button type='button' class='ik' id='qf'><div class='q1' style='color:%s'>%s%s</div><div class='q2'>Trafo farkı%s</div></button></div>"
        % (KIRMIZI, _ikon("alarm", 15, KIRMIZI), e(fark.get("deger", "—")), e(" · " + fark["pct"] if fark else "")),
        # ── 7 günlük trend ──
        "<div class='ik trend'><div class='sat'><span class='bl'>%s<span id='tad'></span></span><span class='trd' id='trd'></span></div>"
        "<div id='grafik'></div></div></aside></div></div>" % _ikon("grafik", 15, YESIL),
        "<script type='application/json' id='ed-veri'>", ham, "</script><script>", _JS, "</script></body></html>"])


_ARAC_JS = """
(function(){
var q=document.getElementById('ara'),b=document.getElementById('sira'),n=document.getElementById('say'),ilk=n.textContent;
var A=window.edArac={q:'',sira:true,temizle:function(){q.value='';A.q='';n.textContent=ilk;}};
function gonder(){A.q=q.value.trim();var r='';
  try{[].forEach.call(window.parent.document.querySelectorAll('iframe'),function(f){if(f.contentWindow&&f.contentWindow.edAra)r=f.contentWindow.edAra(A.q,A.sira);});}catch(e){}
  n.textContent=A.q&&r?r:ilk;}
q.addEventListener('input',gonder);
b.addEventListener('click',function(){A.sira=!A.sira;b.classList.toggle('acik',A.sira);b.setAttribute('aria-pressed',A.sira);gonder();});
})();
"""


def arac_html(sayac: int) -> str:
    """Üst başlığın sağındaki sayaç arama ve sıralama (diyagramın çerçevesine haber verir)."""
    return "".join([
        "<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'><style>", _CSS,
        "#arac{display:flex;gap:8px;justify-content:flex-end;align-items:center;padding:2px}.hap{box-shadow:none;background:#f8fafc;white-space:nowrap;flex-shrink:0}"
        "label.hap{flex:0 1 auto;min-width:0}#ara{min-width:0;flex:1 1 auto}@media(max-width:400px){#say{display:none}}",
        "</style></head><body><div id='arac'>",
        "<label class='hap'><svg width='14' height='14' viewBox='0 0 24 24' fill='none' stroke='#64748b' stroke-width='2' "
        "stroke-linecap='round' aria-hidden='true'><circle cx='11' cy='11' r='7'/><path d='m20 20-3.5-3.5'/></svg>"
        "<input id='ara' type='text' placeholder='Sayaç veya pano ara…' aria-label='Sayaç ara'>"
        "<span id='say'>%d sayaç</span></label>" % sayac,
        "<button type='button' class='hap acik' id='sira' aria-pressed='true'>Değere göre sırala</button></div>",
        "<script>", _ARAC_JS, "</script></body></html>"])


def metinler(belge) -> list:
    """Diyagramın gösterdiği bütün metinler (portal_ekran denetimi: nan / None ekrana çıktı mı)."""
    m = re.search(r"<script type='application/json' id='ed-veri'>(.*?)</script>", str(belge or ""), re.S)
    cikti = []

    def gez(x):
        if isinstance(x, dict):
            for a, v in x.items():
                if a not in ("simge_html", "v"):     # v: eğrinin sayıları (boş gün None'dır, ekranda "veri yok")
                    gez(v)
        elif isinstance(x, list):
            for v in x:
                gez(v)
        elif isinstance(x, str):
            cikti.append(x)
        elif x is None or x != x:
            cikti.append(str(x))
    if m:
        gez(json.loads(m.group(1)))
    return cikti
