# -*- coding: utf-8 -*-
"""
AYLIK RAPOR AGENT'I — lokasyonların birleşik raporunu yorumlar ve takip eder (23.12.2026)
=======================================================================================

Lokasyon her ayın 1'inde birleşik raporunu gönderir (hvac/deneme/aylik_rapor.py → aylik_raporlar).
Bu agent rapordaki SAYILARI okur (PDF'i değil), sorunlu noktaları önceki aylarla karşılaştırır ve
lokasyonun aylık özetini aylik_ozetler tablosuna yazar. Kural tabanlıdır: aynı rapordan her zaman aynı
özet çıkar. İş emri AÇMAZ — bunlar yazılım hatası değil, işletme konularıdır.

TAKİP (konu başına)
  ilk        lokasyonun ilk raporu; karşılaştırılacak önceki ay yok
  yeni       bu ay ilk kez çıktı
  tekrar     düzelmişti, yeniden çıktı
  devam      önceki aydan sürüyor (kaç aydır, arttı mı azaldı mı)
  olculemedi önceki aydan açık ama bu ay verisi yok; düzelmiş SAYILMAZ, takipte kalır
  duzeldi    önceki ay vardı, bu ay verisi var ve sorun yok
  karar      kullanıcı Enerji portalında bulguyu reddetti; izlenmiyor

Takip her seferinde lokasyonun bütün raporlarından baştan hesaplanır: geç gelen ya da yeniden üretilen
rapor sonraki ayların özetini de düzeltir.

agent_servisi.py içinde 10 dk'da bir çalışır; yeni ya da değişen rapor yoksa yalnız tur satırını yazar.
Bağımlılık: yalnızca stdlib. Diske yazmaz.
"""
import hashlib
import logging
import time
from datetime import datetime, timedelta, timezone

SURUM = "1.0"
AGENT = "aylik_rapor"
TUR_SN = 600
IST = timezone(timedelta(hours=3))
GELME_SAATI = 14                # ayın 1'i bu saatten sonra gelmeyen rapor "gecikti" sayılır
SON_AY_SAYISI = 24              # bu kadar aylık rapor okunur
DEGISIM_PAYI = 0.10             # değer %10'dan az oynadıysa "aynı"
BEKLENEN_PAYI = 3.0             # tahmin modeline göre ±%3 "beklenen düzeyde"
UZUN_AY = 3                     # bu kadar aydır süren sorun özette ayrıca söylenir
AYLAR = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül", "Ekim",
         "Kasım", "Aralık"]
ONEM_SIRA = {"yuksek": 0, "orta": 1, "dusuk": 2}
ACIK = ("ilk", "yeni", "tekrar", "devam", "olculemedi")
logger = logging.getLogger("aylik_rapor_agent")


# ── biçim ────────────────────────────────────────────────────────────────
def sayi(x, hane=0):
    return ("{:,.%df}" % hane).format(x).replace(",", "_").replace(".", ",").replace("_", ".")


def deger_metni(d):
    v = d["deger"]
    hane = 0 if float(v).is_integer() or abs(v) >= 100 else 1
    return "%" + sayi(v, hane) if d["birim"] == "%" else "%s %s" % (sayi(v, hane), d["birim"])


def ay_adi(donem):
    y, a = int(str(donem)[:4]), int(str(donem)[5:7])
    return "%s %d" % (AYLAR[a], y)


def _ay_no(donem):
    return int(str(donem)[:4]) * 12 + int(str(donem)[5:7]) - 1


# ── takip (saf işlev) ────────────────────────────────────────────────────
def _yon(simdi, onceki):
    """arttı / azaldı / aynı + kötüleşti mi; karşılaştırılamıyorsa (None, None)."""
    if not simdi or not onceki or simdi.get("etiket") != onceki.get("etiket"):
        return None, None
    a, b = float(simdi["deger"]), float(onceki["deger"])
    if abs(a - b) <= DEGISIM_PAYI * max(abs(b), 1e-9):
        return "ayni", None
    return ("artti", bool(simdi.get("buyuk_kotu", True))) if a > b else ("azaldi", not simdi.get("buyuk_kotu", True))


def _maddeler(ozet):
    """Rapordaki maddeler; ayın eksik günleri de bir veri maddesidir."""
    m = [x for x in ozet.get("maddeler") or [] if x.get("konu")]
    eksik = (ozet.get("ay_gun") or 0) - (ozet.get("gun") or 0)
    if eksik > 0:
        m.append({"konu": "VERI_GUN_EKSIK", "kod": "VERI_GUN_EKSIK", "onem": "orta" if eksik > 3 else "dusuk",
                  "baslik": "Enerji kaydı eksik günler var", "kaynak": "veri", "durum": None,
                  "kanit": "Ayın %d gününün %d gününde enerji kaydı var." % (ozet["ay_gun"], ozet["gun"]),
                  "oneri": "Eksik günleri Enerji portalında tamamlayın; toplamlar olduğundan düşük görünür.",
                  "deger": {"deger": eksik, "birim": "gün", "etiket": "eksik gün", "buyuk_kotu": True}})
    return m


def takip(raporlar):
    """raporlar: [{"donem", "ozet"}] tek lokasyon. Dönüş: {donem: [madde + takip alanları]}."""
    durum, cikti = {}, {}
    for i, r in enumerate(sorted(raporlar, key=lambda r: str(r["donem"]))):
        donem, ozet = str(r["donem"])[:10], r.get("ozet") or {}
        olculen = set(ozet.get("olculen") or []) | {"VERI_GUN_EKSIK"}
        karar = set(ozet.get("karar_verilen") or [])
        satirlar, simdi = [], {}
        for m in _maddeler(ozet):
            simdi[m["konu"]] = m
            d = durum.get(m["konu"])
            t = {"onceki_deger": None, "yon": None, "kotulesti": None}
            if d and d["acik"]:
                t["durum_kod"] = "devam"
                d["ay"] += 1
                t["yon"], t["kotulesti"] = _yon(m.get("deger"), d["deger"])
                t["onceki_deger"] = d["deger"] if t["yon"] else None
            else:
                t["durum_kod"] = "ilk" if i == 0 else ("tekrar" if d else "yeni")
                d = durum[m["konu"]] = {"ilk": donem, "ay": 1}
            d.update(acik=True, deger=m.get("deger") or d.get("deger"), madde=m, son=donem)
            satirlar.append(dict(m, **t, ay=d["ay"], ilk_donem=d["ilk"]))
        for konu, d in durum.items():
            if konu in simdi or not d["acik"]:
                continue
            kod = "karar" if konu in karar else "duzeldi" if konu in olculen else "olculemedi"
            d["acik"] = kod == "olculemedi"
            satirlar.append(dict(d["madde"], durum_kod=kod, ay=d["ay"], ilk_donem=d["ilk"], son_gorulme=d["son"],
                                 onceki_deger=None, yon=None, kotulesti=None))
        satirlar.sort(key=lambda s: (s["durum_kod"] not in ACIK, s["durum_kod"] == "olculemedi",
                                     ONEM_SIRA.get(s.get("onem"), 1), -s["ay"], str(s.get("baslik"))))
        cikti[donem] = satirlar
    return cikti


def durum_metni(s):
    """Takip sütunundaki yazı."""
    k = s["durum_kod"]
    if k == "ilk":
        return "İlk rapor"
    if k == "yeni":
        return "Yeni"
    if k == "tekrar":
        return "Yeniden çıktı"
    if k == "duzeldi":
        return "Düzeldi"
    if k == "karar":
        return "Reddedildi, izlenmiyor"
    if k == "olculemedi":
        return "Bu ay ölçülemedi (son: %s)" % ay_adi(s["son_gorulme"])
    m = "%d aydır sürüyor" % s["ay"]
    if s.get("yon") and s.get("onceki_deger"):
        m += {"ayni": ", değişmedi", "artti": ", arttı", "azaldi": ", azaldı"}[s["yon"]]
        if s["yon"] != "ayni":
            m += " (%s → %s)" % (deger_metni(s["onceki_deger"]), deger_metni(s["deger"]))
    return m


# ── özet metni (saf işlev) ───────────────────────────────────────────────
def _degisim(d):
    if d is None:
        return "geçen yıl kaydı yok"
    if abs(d) < 0.5:
        return "geçen yılın aynı dönemiyle aynı"
    return "geçen yılın aynı dönemine göre %%%s %s" % (sayi(abs(d), 1), "fazla" if d > 0 else "az")


def _liste(adlar):
    return adlar[0] if len(adlar) == 1 else ", ".join(adlar[:-1]) + " ve " + adlar[-1]


def yorum(ozet, satirlar, onceki_donem, donem):
    """Ayın okunur özeti: [{"baslik", "metin"}]."""
    g = {x["kod"]: x for x in ozet.get("gosterge") or []}
    konular = {s["konu"] for s in satirlar if s["durum_kod"] in ACIK and s["durum_kod"] != "olculemedi"}
    p = []

    top = g.get("total_hospital_consumption")
    if top:
        m = "Hastane %s kWh elektrik tüketti; %s." % (sayi(top["deger"]), _degisim(top.get("degisim")))
        sapma = (ozet.get("beklenen") or {}).get("sapma")
        if sapma is not None:
            m += (" Hava ve takvime göre beklenen düzeyde (%s%%%s)." % ("+" if sapma >= 0 else "−", sayi(abs(sapma), 1))
                  if abs(sapma) <= BEKLENEN_PAYI else
                  " Hava ve takvime göre beklenenden %%%s %s." % (sayi(abs(sapma), 1), "fazla" if sapma > 0 else "az"))
        elif ozet.get("gun") != ozet.get("ay_gun"):
            m += " Ay eksik olduğu için beklenen tüketimle karşılaştırılmadı."
        seb, kj = g.get("total_grid_consumption"), g.get("total_cogen_production")
        if seb and kj and None not in (seb.get("degisim"), kj.get("degisim")) and abs(seb["degisim"]) >= 10 \
                and seb["degisim"] * kj["degisim"] < 0:
            m += " Şebekeden alınan elektrik %%%s %s, kojen üretimi %%%s %s." % (
                sayi(abs(seb["degisim"]), 1), "arttı" if seb["degisim"] > 0 else "azaldı",
                sayi(abs(kj["degisim"]), 1), "arttı" if kj["degisim"] > 0 else "azaldı")
        p.append({"baslik": "Tüketim", "metin": m})

    sog, ch = g.get("total_cooling_consumption"), ozet.get("chiller") or {}
    m = []
    if sog:
        m.append("Soğutma %s kWh; %s." % (sayi(sog["deger"]), _degisim(sog.get("degisim"))))
    if ch.get("ort") is not None:
        c = "Chiller yükü ortalama %%%s (en düşük %%%s, en yüksek %%%s)" % tuple(sayi(ch[k]) for k in ("ort", "min", "max"))
        if ch.get("cop") is not None:
            c += ", hesaplanan COP %s" % sayi(ch["cop"], 2)
        ust, alt = ch.get("ust_gun") or 0, ch.get("alt_gun") or 0
        dis = []
        if ust:
            dis.append("%d gün %%%s sınırının üstüne çıktı" % (ust, sayi(ch["ust_sinir"])))
        if alt:
            dis.append("%d gün %%%s sınırının altında kaldı" % (alt, sayi(ch["alt_sinir"])))
        m.append(c + ("; " + ", ".join(dis) if dis else "; sınırların dışına çıkmadı") + ".")
    if m:
        p.append({"baslik": "Soğutma ve chiller", "metin": " ".join(m)})

    s = ozet.get("santral") or {}
    if s.get("kritik") is not None:
        m = "Günde ortalama %s kritik, %s uyarı sorunu görüldü" % (sayi(s["kritik"], 1), sayi(s.get("uyari") or 0, 1))
        p.append({"baslik": "Santraller", "metin": m + (" (%s santral)." % sayi(s["santral"]) if s.get("santral") else ".")})

    veri = [x for x in satirlar if x.get("kaynak") == "veri" and x["konu"] in konular]
    gaz, su = g.get("total_gas"), g.get("total_water_consumption")
    m = []
    if gaz and konular & {"KOJEN_GAZ_EKSIK", "KOJEN_GAZ_SUPHELI", "KAZAN_GAZ_YOK"}:
        m.append("doğalgaz")
    elif gaz and gaz["deger"]:
        p.append({"baslik": "Doğalgaz", "metin": "%s m³; %s." % (sayi(gaz["deger"]), _degisim(gaz.get("degisim")))})
    if su and "SU_EKSIK" in konular:
        m.append("su")
    elif su and su["deger"]:
        p.append({"baslik": "Su", "metin": "%s m³; %s." % (sayi(su["deger"]), _degisim(su.get("degisim")))})
    if veri:
        t = "%s: %s." % ("Kayıt sorunları", _liste([x["baslik"].lower().replace("i̇", "i") for x in veri]))
        if m:
            t += " %s toplamına bu ay güvenilmemeli; azalma tasarruf sayılmaz." % _liste(m).capitalize()
        p.append({"baslik": "Veri kalitesi", "metin": t})

    say = {k: sum(1 for x in satirlar if x["durum_kod"] == k) for k in ("yeni", "tekrar", "devam", "duzeldi", "olculemedi")}
    if onceki_donem is None:
        t = "Bu lokasyonun ilk raporu; karşılaştırılacak önceki ay yok. %d konu takibe alındı." % len(konular)
    else:
        parca = [ad % say[k] for k, ad in (("devam", "%d sorun sürüyor"), ("yeni", "%d yeni sorun var"),
                                         ("tekrar", "%d sorun yeniden çıktı"), ("duzeldi", "%d sorun düzeldi"),
                                         ("olculemedi", "%d sorun veri olmadığı için ölçülemedi")) if say[k]]
        t = "%s raporuna göre %s." % (ay_adi(onceki_donem), _liste(parca) if parca else "açık sorun yok")
        kotu = [x["baslik"] for x in satirlar if x.get("kotulesti")]
        if kotu:
            t += " Kötüleşen: %s." % _liste(kotu)
        uzun = [x["baslik"] for x in satirlar if x["durum_kod"] == "devam" and x["ay"] >= UZUN_AY]
        if uzun:
            t += " %d ay ya da daha uzun süredir süren: %s." % (UZUN_AY, _liste(uzun))
        bos = _ay_no(donem) - _ay_no(onceki_donem) - 1
        if bos > 0:
            t += " Arada %d ayın raporu yok." % bos
    p.append({"baslik": "Takip", "metin": t})
    return p


def ozetler(raporlar):
    """Tek lokasyonun bütün aylık özetleri: {donem: özet JSON}."""
    raporlar = sorted(raporlar, key=lambda r: str(r["donem"]))
    t, cikti, onceki = takip(raporlar), {}, None
    for r in raporlar:
        donem, o = str(r["donem"])[:10], r.get("ozet") or {}
        satirlar = [dict(s, durum_metin=durum_metni(s)) for s in t[donem]]
        acik = [s for s in satirlar if s["durum_kod"] in ACIK]
        cikti[donem] = {
            "surum": SURUM, "donem": donem, "onceki_donem": onceki, "gun": o.get("gun"), "ay_gun": o.get("ay_gun"),
            "yorum": yorum(o, satirlar, onceki, donem), "satirlar": satirlar,
            "gosterge": o.get("gosterge") or [],
            "sayilar": dict({"acik": len(acik), "yuksek": sum(1 for s in acik if s.get("onem") == "yuksek")},
                            **{k: sum(1 for s in satirlar if s["durum_kod"] == k)
                               for k in ("yeni", "tekrar", "devam", "olculemedi", "duzeldi")}),
        }
        onceki = donem
    return cikti


# ── tur ──────────────────────────────────────────────────────────────────
def imzalar(anahtarlar):
    """{donem: imza} — o aya kadarki raporların kimliği; önceki ay değişirse sonraki özet de yenilenir."""
    h, cikti = hashlib.sha256(SURUM.encode()), {}
    for r in sorted(anahtarlar, key=lambda r: str(r["donem"])):
        h.update(("%s=%s;" % (str(r["donem"])[:10], r["uretim"])).encode())
        cikti[str(r["donem"])[:10]] = h.hexdigest()[:24]
    return cikti


def geciken(anahtarlar, an=None):
    """Daha önce rapor göndermiş ama geçen ayın raporu gelmemiş lokasyonlar: {lokasyon: beklenen dönem}."""
    an = (an or datetime.now(timezone.utc)).astimezone(IST)
    if an.day == 1 and an.hour < GELME_SAATI:
        return {}
    beklenen = (an.replace(day=1) - timedelta(days=1)).strftime("%Y-%m-01")
    son = {}
    for r in anahtarlar:
        son[r["lokasyon_id"]] = max(son.get(r["lokasyon_id"], ""), str(r["donem"])[:10])
    return {lok: beklenen for lok, d in sorted(son.items()) if d < beklenen}


def _acik_imza(ozet):
    return sorted((s["konu"], s["durum_kod"]) for s in (ozet or {}).get("satirlar") or [])


def tur(db, an=None):
    """db: ust_agent.Db. Dönüş: {"hazirlanan": [...], "geciken": {...}, "hata": [...]}."""
    an, bas = an or datetime.now(timezone.utc), time.monotonic()
    sinir = (an.replace(day=1) - timedelta(days=31 * SON_AY_SAYISI)).strftime("%Y-%m-01")
    anahtarlar = db.oku("aylik_raporlar?select=lokasyon_id,donem,uretim&donem=gte.%s&order=lokasyon_id,donem" % sinir)
    mevcut = {(o["lokasyon_id"], str(o["donem"])[:10]): o
              for o in db.oku("aylik_ozetler?select=lokasyon_id,donem,imza,okundu&donem=gte.%s" % sinir)}
    hazirlanan, hatalar, raporlu = [], [], {}
    for r in anahtarlar:
        raporlu.setdefault(r["lokasyon_id"], []).append(r)
    for lok, liste in sorted(raporlu.items()):
        try:
            imza = imzalar(liste)
            eksik = [d for d, i in imza.items() if (mevcut.get((lok, d)) or {}).get("imza") != i]
            if not eksik:
                continue
            yeni = ozetler(db.oku("aylik_raporlar?select=donem,ozet&lokasyon_id=eq.%s&donem=gte.%s&order=donem"
                                  % (lok, sinir)))
            for d in eksik:
                if d not in yeni:
                    continue
                satir = {"lokasyon_id": lok, "donem": d, "imza": imza[d], "ozet": yeni[d], "hazirlama": an.isoformat()}
                if (mevcut.get((lok, d)) or {}).get("okundu"):      # okunmuş özet değiştiyse yeniden göster
                    eski = db.oku("aylik_ozetler?select=ozet&lokasyon_id=eq.%s&donem=eq.%s" % (lok, d))
                    if not eski or _acik_imza(eski[0].get("ozet")) != _acik_imza(yeni[d]):
                        satir["okundu"] = None
                _yaz(db, "aylik_ozetler?on_conflict=lokasyon_id,donem", satir)
                hazirlanan.append("%s %s" % (lok, d[:7]))
        except Exception as e:                       # bir lokasyonun bozuk raporu ötekileri durdurmasın
            hatalar.append("%s: %s: %s" % (lok, type(e).__name__, str(e)[:160]))
    gec = geciken(anahtarlar, an)
    kontroller = [
        {"kod": "aylik_rapor_geldi", "ad": "Aylık raporlar geldi mi", "durum": "sorun" if gec else "gecti",
         "mesaj": ", ".join("%s: %s raporu gelmedi" % (lok, ay_adi(d)) for lok, d in gec.items())},
        {"kod": "aylik_ozet", "ad": "Özetler hazırlandı mı", "durum": "hata" if hatalar else "gecti",
         "mesaj": "; ".join(hatalar)[:400]}]
    son = max((str(r["donem"])[:10] for r in anahtarlar), default=None)
    _yaz(db, "agent_turlar?on_conflict=lokasyon_id,agent",
         {"lokasyon_id": "merkez", "agent": AGENT, "tur_zamani": an.isoformat(),
          "sure_sn": round(time.monotonic() - bas, 2), "surum": SURUM, "kontroller": kontroller,
          "ozet": {"rapor": len(anahtarlar), "lokasyon": len(raporlu), "son_donem": son, "geciken": gec,
                   "hata": len(hatalar)}})
    return {"hazirlanan": hazirlanan, "geciken": gec, "hata": hatalar}


def _yaz(db, yol, satir):
    kod, veri = db.http(db.taban + yol, "POST", satir, {"Prefer": "resolution=merge-duplicates,return=minimal"})
    if kod not in (200, 201, 204):
        raise RuntimeError("yazma %s: %s %s" % (yol.split("?")[0], kod, str(veri)[:160]))
