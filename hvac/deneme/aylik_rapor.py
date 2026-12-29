# -*- coding: utf-8 -*-
"""
AYLIK BİRLEŞİK RAPOR — OTOMATİK ÜRETİM VE SYNAPSE'E GÖNDERİM (23.12.2026)
=========================================================================

Her ayın 1'inde saat 09:00'da ÖNCEKİ ayın birleşik raporu arka planda üretilir. Bilgisayar o saatte
kapalıysa açılınca üretilir. Ayın son gününün enerji kaydı 09:00'da yoksa 12:00'ye kadar beklenir.

    veri/aylik_birlesik_raporlar/YYYY-AA.pdf    Enerji portalındaki raporla aynı PDF
    veri/aylik_birlesik_raporlar/YYYY-AA.json   rapordaki sayılar ve bulgular
    durum/aylik_birlesik_rapor.json             son dönem, deneme ve gönderim durumu

İkisi aylik_raporlar tablosuna (016) yazılır. Synapse'teki aylık rapor agent'ı
(merkez/aylik_rapor_agent.py) yalnız JSON'daki sayılara bakar, PDF'i okumaz.

Üretim ayrı bir süreçtedir: hesap dakikalar sürebilir, heartbeat ve komut döngüsü beklemez.
Bulgu defterinin KOPYASI kullanılır: otomatik üretim kullanıcının kararlarını ve durumlarını değiştirmez.

    python aylik_rapor.py 2026 11      → o ayı üret (gönderimi cloud_sync yapar)
"""
import base64
import json
import logging
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta

import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))
logger = logging.getLogger("aylik_rapor")

SEMA = 1
TABLO = "aylik_raporlar"
URETIM_SAATI = 9
SON_GUN_BEKLEME_SAATI = 12      # ayın son gününün kaydı bu saate kadar beklenir
DENEME_ARASI_DK = 60
EN_FAZLA_DENEME = 5
ZAMAN_ASIMI_SN = 15 * 60
MIN_GUN = 20                    # bundan az günü olan ayda "sorun düzeldi" denmez

KLASOR = "veri/aylik_birlesik_raporlar"
DURUM = "durum/aylik_birlesik_rapor.json"

# Aynı konuyu anlatan iki kural tek takip konusudur (raporda da tek maddede birleşir)
KONU = {"CHILLER_SET_DIS_HAVA": "SET_DIS_HAVA"}
ONEM = {"CRITICAL": "yuksek", "WARNING": "orta", "INFO": "dusuk"}
_ONEM_SIRA = {"yuksek": 0, "orta": 1, "dusuk": 2}

GOSTERGELER = ("total_hospital_consumption", "total_grid_consumption",
               "total_cooling_consumption", "total_mcc_consumption", "total_vrf_consumption", "total_gas",
               "total_water_consumption", "avg_outdoor_temp", "avg_chiller_set_temp")

# kural → (sonuçtaki alan, birim, ne ölçüyor, büyük değer kötü mü)
DEGER = {
    "CHILLER_SET_LOW": ("difference", "°C", "geçen yıla göre düşüş", True),
    "MCC_SPIKE": ("change_pct", "%", "geçen yıla göre artış", True),
    "SIMUL_HEAT_COOL": (("cooling_pct", "heating_pct"), "%", "iki modun birlikte görüldüğü pay", True),
    "LOW_DELTA_T": ("avg_delta_t", "°C", "ortalama su ΔT", False),
    "HIGH_CRITICAL_COUNT": ("critical_count", "adet", "gün boyu ortalama kritik sorun", True),
    "TOTAL_CONSUMPTION_INCREASE": ("change_pct", "%", "geçen yıla göre artış", True),
    "CHILLER_HIGH_DELTA_LOW": ("chiller_change", "%", "soğutma tüketimi artışı", True),
    "CHILLER_SET_VS_CONSUMPTION": ("consumption_change", "%", "soğutma tüketimi artışı", True),
    "SIMUL_HEAT_COOL_HIGH_CONSUMPTION": ("consumption_change", "%", "tüketim artışı", True),
    "SAT_OPTIMIZATION": ("sat_issues", "adet", "gün boyu ortalama üfleme sorunu", True),
    "VRF_BYPASS_DETECTED": ("vrf_change", "%", "VRF/Split tüketimi artışı", True),
    "FREE_COOLING_POTENTIAL": ("cooling_pct", "%", "soğutma modunda geçen pay", True),
    "EFFICIENCY_INDEX_DROP": ("index_change", "%", "beklenenden fazla tüketim", True),
    "MAS_IMBALANCE": ("temp_diff", "°C", "hatlar arası fark", True),
    "WATER_CONSUMPTION_ANOMALY": ("water_change", "%", "geçen yıla göre su artışı", True),
    "MEVSIMSEL_CHILLER": ("gun", "gün", "sınırın dışında geçen gün", True),
    "CHILLER_SET_DIS_HAVA": ("fark", "°C", "önerilen setten fark", True),
    "CHILLER_YUK_YUKSEK": ("gun", "gün", "üst sınırın üstünde geçen gün", True),
    "CHILLER_YUK_DUSUK": ("gun", "gün", "alt sınırın altında geçen gün", True),
}

# kural → bu ay değerlendirilebilmesi için dolu olması gereken girdiler.
#   k:X = geçen yılla karşılaştırması olan kalem, s:X = ayın özetindeki değer, g:X = günlük sütun
GIRDI = {
    "CHILLER_SET_LOW": ("k:avg_chiller_set_temp",),
    "MCC_SPIKE": ("k:total_mcc_consumption",),
    "SIMUL_HEAT_COOL": ("s:cooling_mode_percentage", "s:heating_mode_percentage"),
    "LOW_DELTA_T": ("s:avg_delta_t",),
    "HIGH_CRITICAL_COUNT": ("s:total_critical_issues",),
    "TOTAL_CONSUMPTION_INCREASE": ("k:total_hospital_consumption",),
    "CHILLER_HIGH_DELTA_LOW": ("s:avg_delta_t", "k:total_cooling_consumption"),
    "CHILLER_SET_VS_CONSUMPTION": ("k:avg_chiller_set_temp", "k:total_cooling_consumption"),
    "SIMUL_HEAT_COOL_HIGH_CONSUMPTION": ("s:cooling_mode_percentage", "k:total_hospital_consumption"),
    "SAT_OPTIMIZATION": ("s:sat_issues_daily",),
    "CHILLER_SET_DYNAMIC": ("s:avg_outdoor_temp", "s:avg_chiller_set_temp"),
    "VRF_BYPASS_DETECTED": ("s:total_vrf_consumption", "k:total_vrf_consumption"),
    "FREE_COOLING_POTENTIAL": ("s:avg_outdoor_temp", "s:cooling_mode_percentage"),
    "EFFICIENCY_INDEX_DROP": ("s:model_sapma_pct",),
    "MAS_IMBALANCE": ("s:hat_ortalamalari",),
    "WATER_CONSUMPTION_ANOMALY": ("s:total_water_consumption", "k:total_water_consumption"),
    "MEVSIMSEL_CHILLER": ("g:Dis_Hava_Sicakligi_C", "g:Chiller_Load_Percent"),
    "CHILLER_SET_DIS_HAVA": ("g:Dis_Hava_Sicakligi_C", "g:Chiller_Set_Temp_C"),
    "CHILLER_YUK_YUKSEK": ("chiller",),
    "CHILLER_YUK_DUSUK": ("chiller",),
}


# Alışkanlık bulguları 12 aylık pencereye bakar; sayacı o ay boşsa "düzeldi" denmesin
ALISKANLIK_GIRDI = {"SU_ARTISI_HAFTA_ICI": "Su_Tuketimi_m3", "SU_ARTISI_PAZAR": "Su_Tuketimi_m3",
                    "HAFTA_SONU_ISITMA_PAZAR": "Kazan_Dogalgaz_m3",
                    "HAFTA_SONU_ISITMA_CUMARTESI": "Kazan_Dogalgaz_m3",
                    "ES_ZAMANLI_ISITMA_SOGUTMA": "Kazan_Dogalgaz_m3"}
_ONERI_AYRAC = re.compile(r"\n\s*(?:ÖNERİ|🔍 OLASI SEBEPLER VE ÖNERİLER)\s*:\s*")
_SIMGE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F]\\s?")


# ── sayılar ve bulgular ──────────────────────────────────────────────────
def _sayi(x, hane=2):
    try:
        x = float(x)
    except (TypeError, ValueError):
        return None
    return round(x, hane) if math.isfinite(x) else None


def _girdi_var(ad, r, gunler):
    if ad == "chiller":
        return bool(r.get("chiller"))
    tur, kalem = ad.split(":", 1)
    if tur == "k":
        c = (r["kiyas"].get("comparisons") or {}).get(kalem) or {}
        return _sayi(c.get("current")) is not None and _sayi(c.get("previous")) is not None
    if tur == "g":
        import pandas as pd
        return kalem in gunler.columns and bool(pd.to_numeric(gunler[kalem], errors="coerce").notna().any())
    v = (r["veri"].get("summary") or {}).get(kalem)
    if isinstance(v, (list, tuple, dict)):
        return bool(v)
    v = _sayi(v)
    return v is not None and (v != 0 or kalem not in ("total_vrf_consumption", "total_water_consumption"))


def olculen_konular(r, gunler, aliskanlik, notlar_olculen):
    """Bu ay değerlendirilebilen takip konuları. Listede olmayan konu için "düzeldi" DENMEZ."""
    from kural_tanimlari import TASARRUF
    if (r["veri"].get("days_with_data") or 0) < MIN_GUN:
        return []
    acik = {KONU.get(k, k) for k, g in GIRDI.items()
            if (TASARRUF.get(k) or {}).get("etkin") and all(_girdi_var(x, r, gunler) for x in g)}
    import pandas as pd
    dolu = lambda s: s in gunler.columns and bool((pd.to_numeric(gunler[s], errors="coerce") > 0).any())
    acik |= {k for k in (aliskanlik or {}).get("olculen") or []
             if k not in ALISKANLIK_GIRDI or dolu(ALISKANLIK_GIRDI[k])}
    return sorted(acik | set(notlar_olculen))


def _deger(kural, veri):
    t = DEGER.get(kural)
    if not t or not veri:
        return None
    alan, birim, etiket, buyuk_kotu = t
    v = min((_sayi(veri.get(a)) or 0) for a in alan) if isinstance(alan, tuple) else _sayi(veri.get(alan))
    return None if v is None else {"deger": v, "birim": birim, "etiket": etiket, "buyuk_kotu": buyuk_kotu}


def _madde(kod, onem, baslik, kanit, oneri="", kaynak="kural", deger=None, durum=None):
    if not oneri and kanit:                     # kural metninde öneri "ÖNERİ:" satırından sonra gelir
        parca = _ONERI_AYRAC.split(kanit, maxsplit=1)
        kanit, oneri = parca[0], parca[1] if len(parca) > 1 else ""
    kanit, oneri = _SIMGE.sub("", kanit or ""), _SIMGE.sub("", oneri or "")
    return {"konu": KONU.get(kod, kod), "kod": kod, "onem": onem, "baslik": baslik,
            "kanit": (kanit or "").strip()[:1500], "oneri": (oneri or "").strip()[:800],
            "kaynak": kaynak, "deger": deger, "durum": durum}


def maddeler(oneriler, aliskanlik, notlar):
    """Rapordaki bütün bulgular, takip konusu başına tek madde (önem sırasıyla)."""
    hepsi = [_madde(o["rule_id"], ONEM.get(o["severity"], "orta"), o["name"], o["message"],
                    deger=_deger(o["rule_id"], o.get("data"))) for o in oneriler]
    a = aliskanlik or {}
    for b in (a.get("bulgular") or []) + (a.get("alt_bulgular") or []):
        n = (a.get("ay_gun") or {}).get(b["kod"])
        if n == 0:                               # 12 aylık pencerede var ama bu ay hiç görülmedi
            continue
        hepsi.append(_madde(b["kod"], "orta", b["baslik"], b["kanit"], b.get("oneri"), "aliskanlik",
                            None if n is None else {"deger": n, "birim": "gün", "etiket": "bu ay görülen gün",
                                                    "buyuk_kotu": True}, b.get("kayit_durum")))
    hepsi += [_madde(n["kod"], n["onem"], n["baslik"], n["metin"], n.get("oneri"), "veri", n.get("deger"))
              for n in notlar if n.get("onem")]
    tek = {}
    for m in sorted(hepsi, key=lambda m: _ONEM_SIRA.get(m["onem"], 9)):
        v = tek.get(m["konu"])
        if v is None:
            tek[m["konu"]] = m
            continue
        for alan in ("oneri", "deger", "durum"):
            v[alan] = v[alan] or m[alan]
        if m["kanit"] and m["kanit"] not in v["kanit"]:
            v["kanit"] = (v["kanit"] + "\n" + m["kanit"])[:1500]
    return list(tek.values())


def ozet_hazirla(yil, ay, r, aliskanlik, gunler, surum=""):
    """Rapordaki sayılar ve bulgular (Synapse'e giden JSON)."""
    import calendar
    from monthly_report.birlesik import veri_notlari_kodlu
    s = r["veri"].get("summary") or {}
    notlar, not_olculen = veri_notlari_kodlu(gunler, r["kiyas"])
    ay_gun = calendar.monthrange(yil, ay)[1]
    gun = int(r["veri"].get("days_with_data") or 0)
    gosterge = []
    for k in GOSTERGELER:
        c = (r["kiyas"].get("comparisons") or {}).get(k) or {}
        if _sayi(c.get("current")) is None:
            continue
        gosterge.append({"kod": k, "ad": c.get("label") or k, "birim": c.get("unit") or "",
                         "deger": _sayi(c["current"]), "gecen_yil": _sayi(c.get("previous")),
                         "degisim": _sayi(c.get("change_percent"), 1), "yon": c.get("direction")})
    kojen, gecen = _sayi(s.get("total_cogen_production")), _sayi((r["kiyas"].get("previous_summary") or {})
                                                                 .get("total_cogen_production"))
    if kojen:
        gosterge.append({"kod": "total_cogen_production", "ad": "Kojen Üretimi", "birim": "kWh", "deger": kojen,
                         "gecen_yil": gecen, "degisim": _sayi((kojen - gecen) / gecen * 100, 1) if gecen else None,
                         "yon": "neutral"})
    ch = r.get("chiller") or {}
    chiller = None
    if ch:
        o = ch["ozet"]
        chiller = {k: (_sayi(v) if isinstance(v, (int, float)) else str(v)) for k, v in o.items()
                   if isinstance(v, (int, float, str))}
        chiller.update({k: ch.get(k) for k in ("ust_sinir", "alt_sinir", "ust_gun", "alt_gun", "kurulu")})
    return {
        "sema": SEMA, "yil": yil, "ay": ay, "gun": gun, "ay_gun": ay_gun, "surum": surum,
        "gosterge": gosterge,
        "beklenen": {"sapma": _sayi(s.get("model_sapma_pct"), 1), "beklenen": _sayi(s.get("model_beklenen"), 0),
                     "gerceklesen": _sayi(s.get("model_gerceklesen"), 0)},
        "chiller": chiller,
        "santral": {"kritik": _sayi(s.get("total_critical_issues"), 1), "uyari": _sayi(s.get("total_warning_issues"), 1),
                    "santral": _sayi(s.get("total_ahu_analyzed"), 0), "ufleme": _sayi(s.get("sat_issues_daily"), 1),
                    "yontem": s.get("sorun_yontem")},
        "maddeler": maddeler(r["oneriler"], aliskanlik, notlar),
        "olculen": olculen_konular(r, gunler, aliskanlik, not_olculen),
        "karar_verilen": sorted({KONU.get(k, k) for k in (aliskanlik or {}).get("susturulan") or []}),
        "notlar": [n["metin"] for n in notlar],
    }


# ── üretim (ayrı süreç) ──────────────────────────────────────────────────
def _yaz(yol, icerik):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    gecici = yol + ".tmp"
    with open(gecici, "wb") as f:
        f.write(icerik)
    os.replace(gecici, yol)


def dosyalar(yil, ay, base=None):
    k = yollar.yol(KLASOR, base or BURASI)
    return os.path.join(k, "%d-%02d.pdf" % (yil, ay)), os.path.join(k, "%d-%02d.json" % (yil, ay))


def _surum():
    try:
        with open(os.path.join(BURASI, "yama_surumu.json"), encoding="utf-8") as f:
            return str(json.load(f).get("versiyon") or "")
    except Exception:
        return ""


def uret(yil, ay):
    """PDF ve JSON'u yazar. Dönüş: özet; ayda hiç enerji kaydı yoksa None."""
    import pandas as pd
    from monthly_report import MonthlyReportPDFGenerator, birlesik
    from tasarruf.bulgular import BulguDefteri, varsayilan_yol
    from tasarruf.rapor import aylik_bolum
    from tuketim_tahmin import portal_ozet

    df = pd.read_csv(yollar.yol("energy_data.csv", BURASI))
    gunler = birlesik.ay_gunleri(df, yil, ay)
    if gunler.empty:
        return None
    try:
        with open(yollar.yol("configs/hvac_settings.json", BURASI), encoding="utf-8") as f:
            alan = float(json.load(f).get("BUILDING_AREA_M2", 0) or 0)
    except Exception:
        alan = 0.0
    try:
        tahmin = portal_ozet.rapor_verisi(df, yil, alan)
    except Exception as e:                       # model kurulamıyorsa rapor tahminsiz çıkar (ekrandaki gibi)
        print("Tahmin verisi hazırlanamadı: %s" % e)
        tahmin = {}
    r = birlesik.hazirla(yil, ay, df, tahmin)

    aliskanlik = None
    gecici = tempfile.mkdtemp(prefix="aylik_rapor_")
    try:
        try:
            from tasarruf.gun_ici import ozetleri_guncelle
            gun_ici = ozetleri_guncelle()
        except Exception as e:
            print("Santral okumaları özetlenemedi: %s" % e)
            gun_ici = None
        defter = os.path.join(gecici, "defter.json")
        if os.path.exists(varsayilan_yol()):
            shutil.copyfile(varsayilan_yol(), defter)
        aliskanlik = aylik_bolum(df, yil, ay, defter=BulguDefteri(defter), gun_ici=gun_ici)
    except Exception as e:
        print("Alışkanlık bölümü hazırlanamadı: %s" % e)
    finally:
        shutil.rmtree(gecici, ignore_errors=True)

    # Özet, iki set maddesi birleştirilmeden önceki listeden çıkar: değer ve önem kaybolmaz
    ozet = ozet_hazirla(yil, ay, r, aliskanlik, gunler, _surum())
    oneriler = birlesik.set_onerisini_birlestir(r["oneriler"], aliskanlik)
    pdf = MonthlyReportPDFGenerator().generate(
        yil, ay, r["veri"], r["kiyas"], oneriler, forecast_data=r["tahmin"], aliskanlik=aliskanlik,
        chiller=r["chiller"], cihazlar=r["cihazlar"], veri_notlari=r["notlar"])
    ozet["uretim"] = datetime.now().astimezone().isoformat(timespec="seconds")
    pdf_yolu, json_yolu = dosyalar(yil, ay)
    _yaz(pdf_yolu, bytes(pdf))
    _yaz(json_yolu, json.dumps(ozet, ensure_ascii=False, allow_nan=False).encode("utf-8"))   # en son: hazır işareti
    return ozet


# ── zamanlama ve gönderim (cloud_sync döngüsü) ───────────────────────────
def durum_oku(base=None):
    try:
        with open(yollar.yol(DURUM, base or BURASI), encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def durum_yaz(d, base=None):
    _yaz(yollar.yol(DURUM, base or BURASI), json.dumps(d, ensure_ascii=False, indent=1).encode("utf-8"))


def _son_gun_var(yil, ay, base=None):
    import calendar
    son = "%d-%02d-%02d" % (yil, ay, calendar.monthrange(yil, ay)[1])
    try:
        import pandas as pd
        t = pd.read_csv(yollar.yol("energy_data.csv", base or BURASI), usecols=["Tarih"])["Tarih"].astype(str).str[:10]
        return bool((t == son).any())
    except Exception:
        return False


def uretilecek(simdi, durum, son_gun_var):
    """(yıl, ay) ya da None. son_gun_var(yil, ay) → ayın son gününün enerji kaydı var mı."""
    onceki = simdi.replace(day=1) - timedelta(days=1)
    yil, ay = onceki.year, onceki.month
    if simdi.day == 1 and simdi.hour < URETIM_SAATI:
        return None
    if durum.get("donem") == "%d-%02d" % (yil, ay):
        if durum.get("uretildi") or durum.get("veri_yok") or (durum.get("deneme") or 0) >= EN_FAZLA_DENEME:
            return None
        try:
            if simdi - datetime.fromisoformat(durum["son_deneme"]) < timedelta(minutes=DENEME_ARASI_DK):
                return None
        except (KeyError, TypeError, ValueError):
            pass
    if simdi.day == 1 and simdi.hour < SON_GUN_BEKLEME_SAATI and not son_gun_var(yil, ay):
        return None
    return yil, ay


def _surecte_uret(yil, ay):
    """Ayrı süreçte, düşük öncelikle. Dönüş: (kod, son çıktı). 3 = o ayda enerji kaydı yok."""
    bayrak = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)
    p = subprocess.run([sys.executable, os.path.abspath(__file__), str(yil), str(ay)], cwd=BURASI,
                       env=dict(os.environ, PYTHONUTF8="1"), stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                       stderr=subprocess.STDOUT, timeout=ZAMAN_ASIMI_SN, creationflags=bayrak)
    return p.returncode, p.stdout.decode("utf-8", "replace").strip()[-400:]


def satir(lokasyon_id, yil, ay, base=None):
    pdf_yolu, json_yolu = dosyalar(yil, ay, base)
    with open(json_yolu, encoding="utf-8") as f:
        ozet = json.load(f)
    with open(pdf_yolu, "rb") as f:
        pdf = base64.b64encode(f.read()).decode("ascii")
    return {"lokasyon_id": lokasyon_id, "donem": "%d-%02d-01" % (yil, ay), "uretim": ozet["uretim"],
            "surum": ozet.get("surum") or None, "ozet": ozet, "pdf_b64": pdf}


def tur(client, lokasyon_id, simdi=None, uretici=None, base=None):
    """Zamanı geldiyse üretir, gönderilmemiş raporu gönderir. Dönüş: yapılanlar."""
    simdi, uretici, yapilan = simdi or datetime.now(), uretici or _surecte_uret, []
    d = durum_oku(base)
    is_ = uretilecek(simdi, d, lambda y, a: _son_gun_var(y, a, base))
    if is_:
        yil, ay = is_
        donem = "%d-%02d" % (yil, ay)
        if d.get("donem") != donem:
            d = {"donem": donem, "deneme": 0}
        d.update(deneme=(d.get("deneme") or 0) + 1, son_deneme=simdi.isoformat(timespec="seconds"))
        durum_yaz(d, base)                          # önce yaz: yarıda kalırsa hemen tekrar denenmesin
        try:
            kod, cikti = uretici(yil, ay)
        except Exception as e:
            kod, cikti = -1, "%s: %s" % (type(e).__name__, str(e)[:200])
        if kod == 0:
            d.update(uretildi=simdi.isoformat(timespec="seconds"), gonderildi=None, hata=None)
            logger.info("Aylık birleşik rapor üretildi: %s", donem)
            yapilan.append("uretildi")
        elif kod == 3:
            d.update(veri_yok=True, hata=None)
            logger.info("Aylık birleşik rapor üretilmedi: %s ayında enerji kaydı yok", donem)
        else:
            d["hata"] = cikti
            logger.warning("Aylık birleşik rapor üretilemedi (%d. deneme): %s", d["deneme"], cikti)
        durum_yaz(d, base)
    if client and d.get("uretildi") and not d.get("gonderildi"):
        yil, ay = (int(x) for x in d["donem"].split("-"))
        try:
            client.table(TABLO).upsert(satir(lokasyon_id, yil, ay, base), on_conflict="lokasyon_id,donem",
                                       returning="minimal").execute()
            d.update(gonderildi=simdi.isoformat(timespec="seconds"), gonderim_hatasi=None)
            logger.info("Aylık birleşik rapor Synapse'e gönderildi: %s", d["donem"])
            yapilan.append("gonderildi")
        except Exception as e:
            hata = "%s: %s" % (type(e).__name__, str(e)[:200])
            if d.get("gonderim_hatasi") != hata:    # aynı hata her turda yazılmasın
                logger.warning("Aylık birleşik rapor gönderilemedi, sonra yeniden denenecek: %s", hata)
            d["gonderim_hatasi"] = hata
        durum_yaz(d, base)
    return yapilan


if __name__ == "__main__":
    if uret(int(sys.argv[1]), int(sys.argv[2])) is None:
        print("Bu ayda enerji kaydı yok")
        sys.exit(3)
    print("tamam")
