# -*- coding: utf-8 -*-
"""
GÜN BOYU ANALİZ ÖZETİ — birleşik raporun santral sorunları ile chiller / kazan bölümü (28.12.2026)
=================================================================================================

hvac_analysis_history.csv her analizde yeniden yazılır, günden yalnız SON analiz kalır (23:50 dolayı);
gündüzki sorunlar rapora girmiyordu. Burada günün bütün analizleri okunur (Grafik Tablosu sekmesiyle
aynı okumalar: santral_grafik.gun_olaylari). Ham dosyalar 90 gün saklandığı için biten günün özeti
veri/analiz_gun_ozet.csv'ye bir kez yazılır, sonraki raporlar oradan okur.

  Cihaz boş   Kapsam: analizi bulunan saat · Kritik / Uyari / Ufleme: aynı anda ortalama kaç sorun var
  CH-1 …      Kapsam: durumu bilinen saat · Saat: çalıştığı saat · Kritik / Uyari: o sonuçla çalıştığı saat
              DeltaT / Giris / Cikis: çalışırken ortalama °C

Her okuma bir sonrakine kadarki süreyi temsil eder. Okuma aksadıysa aradaki süre sayılmaz, tahminle
doldurulmaz: Kapsam o kadar eksik kalır.
"""
from __future__ import annotations

import logging
import os
import statistics
from calendar import monthrange
from datetime import date, timedelta
from typing import Dict, List, Optional

import pandas as pd

import yollar

BURASI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DOSYA = "veri/analiz_gun_ozet.csv"
SUTUNLAR = ["Tarih", "Cihaz", "Tur", "Kapsam", "Saat", "Kritik", "Uyari", "Ufleme", "DeltaT", "Giris", "Cikis"]
TEK_OKUMA_SAAT = 2.0            # günde tek analiz varsa temsil ettiği süre (en seyrek analiz aralığı)
KESINTI_KATI = 1.5              # bundan uzun ara okuma kesintisidir
logger = logging.getLogger(__name__)


def sureler(zamanlar: List) -> List[float]:
    """Her okumanın temsil ettiği süre (saat)."""
    fark = [(b - a).total_seconds() / 3600 for a, b in zip(zamanlar, zamanlar[1:])]
    if not fark:
        return [TEK_OKUMA_SAAT] * len(zamanlar)
    adim = statistics.median(fark)
    return [f if f <= KESINTI_KATI * adim else adim for f in fark] + [adim]


def _agirlikli(ciftler) -> Optional[float]:
    """[(süre, değer)] → süreye göre ortalama."""
    l = [(s, v) for s, v in ciftler if v is not None]
    t = sum(s for s, _ in l)
    return round(sum(s * v for s, v in l) / t, 2) if t else None


def gun_ozeti(gun: date, base: str = None) -> List[Dict]:
    """Bir günün satırları; o gün hiç analiz yoksa []."""
    import merkez_cihaz
    import santral_grafik as sg
    base = base or BURASI
    olaylar = sg.gun_olaylari(base, gun)
    sure = sureler([o.zaman for o in olaylar])
    analizler = []                                       # [(süre, kritik, uyarı, üfleme)]
    for s, o in zip(sure, olaylar):
        sinif = [x[0] for x in o.sonuc.values()] + [x[0][0] for x in o.merkez_sonuc.values()]
        if sinif:
            analizler.append((s, sinif.count("k"), sinif.count("u"), o.ufleme))
    satirlar = []
    if analizler:
        k, u, f = (_agirlikli([(a[0], a[i]) for a in analizler]) for i in (1, 2, 3))
        satirlar.append({"Cihaz": "", "Tur": "", "Kapsam": sum(a[0] for a in analizler), "Kritik": k, "Uyari": u,
                         "Ufleme": f})
    for ad, c in merkez_cihaz.cihazlar(base).items():
        kapsam, calisan = 0.0, []
        for s, o in zip(sure, olaylar):
            v = sg.merkez_deger(o, ad, c["tur"])
            if v is None or v[5] is None:
                continue
            kapsam += s
            if v[5]:
                sonuc = (o.merkez_sonuc.get(ad) or (("",),))[0][0]
                calisan.append((s, sonuc, v))
        if not kapsam:
            continue
        saat = lambda sinif: sum(s for s, x, _ in calisan if x == sinif)
        satirlar.append({"Cihaz": ad, "Tur": c["tur"], "Kapsam": kapsam, "Saat": sum(s for s, _, _ in calisan),
                         "Kritik": saat("k"), "Uyari": saat("u"),
                         "DeltaT": _agirlikli([(s, v[4]) for s, _, v in calisan]),
                         "Giris": _agirlikli([(s, v[1]) for s, _, v in calisan]),
                         "Cikis": _agirlikli([(s, v[2]) for s, _, v in calisan])})
    for r in satirlar:
        r["Tarih"] = gun.isoformat()
        for a in ("Kapsam", "Saat", "Kritik", "Uyari"):
            if r.get(a) is not None:
                r[a] = round(r[a], 2)
    return satirlar


def _oku(yol: str) -> pd.DataFrame:
    if not os.path.exists(yol):
        return pd.DataFrame(columns=SUTUNLAR)
    return pd.read_csv(yol, dtype={"Tarih": str, "Cihaz": str, "Tur": str}, encoding="utf-8").fillna(
        {"Cihaz": "", "Tur": ""})


def _ters_gunler(tablo: pd.DataFrame) -> set:
    """Kazan ΔT'si ters yazılmışken (14.49–14.57) özetlenmiş günler — merkez_cihaz.TERS_KAYIT."""
    import merkez_cihaz
    d = tablo[tablo["Tur"] == "kaz"]
    return {g for g, dt in zip(d["Tarih"], d["DeltaT"]) if merkez_cihaz.ters_mi(g.replace("-", ""), dt)}


def ay(yil: int, ay_no: int, base: str = None, bugun: date = None) -> pd.DataFrame:
    """Ayın biten günlerinin satırları; özetlenmemiş günler ham dosyalardan hesaplanıp kaydedilir."""
    base, bugun = base or BURASI, bugun or date.today()
    yol = yollar.yol(DOSYA, base)
    tablo = _oku(yol)
    ilk = date(yil, ay_no, 1)
    gunler = [ilk + timedelta(days=i) for i in range(monthrange(yil, ay_no)[1])]
    var, yeni = set(tablo["Tarih"]), []
    klasor = yollar.yol("ahu_analiz_gecmis", base)
    ham = {a[14:22] for a in os.listdir(klasor) if a.startswith("hvac_analysis_")} if os.path.isdir(klasor) else set()
    ters = _ters_gunler(tablo) & {"%s-%s-%s" % (h[:4], h[4:6], h[6:]) for h in ham}
    if ters:                                              # kazan ΔT'si ters kaydedilmiş günler yeniden özetlenir
        tablo, var = tablo[~tablo["Tarih"].isin(ters)], var - ters
    for g in gunler:
        if g < bugun and g.isoformat() not in var and g.strftime("%Y%m%d") in ham:
            yeni += gun_ozeti(g, base)
    if yeni:
        ek = pd.DataFrame(yeni).reindex(columns=SUTUNLAR)
        tablo = pd.concat([tablo, ek], ignore_index=True) if len(tablo) else ek
        tablo = tablo.sort_values(["Tarih"], kind="stable")
        try:
            os.makedirs(os.path.dirname(yol), exist_ok=True)
            tablo.to_csv(yol + ".tmp", index=False, encoding="utf-8")
            os.replace(yol + ".tmp", yol)
        except OSError as e:                              # rapor yine çıkar, günler sonraki raporda yeniden okunur
            logger.warning("Gün boyu analiz özeti yazılamadı: %s", e)
    return tablo[tablo["Tarih"].isin({g.isoformat() for g in gunler})]


def sorunlar(tablo: pd.DataFrame) -> Dict[str, Dict]:
    """{tarih: {"Kapsam", "Kritik", "Uyari", "Ufleme"}} — aynı anda ortalama kaç sorun var."""
    d = tablo[tablo["Cihaz"] == ""]
    return {r["Tarih"]: {a: float(r[a]) for a in ("Kapsam", "Kritik", "Uyari", "Ufleme")} for _, r in d.iterrows()}


def cihazlar(tablo: pd.DataFrame, yil: int, ay_no: int) -> Optional[Dict]:
    """Rapordaki chiller / kazan bölümü; kaydı olan cihaz yoksa None."""
    d = tablo[tablo["Cihaz"] != ""]
    if d.empty:
        return None

    def ort(x, sutun):
        x = x[x[sutun].notna() & (x["Saat"] > 0)]
        return float((x[sutun] * x["Saat"]).sum() / x["Saat"].sum()) if len(x) else None

    satirlar = []
    for ad, x in d.groupby("Cihaz", sort=False):
        kapsam, saat = float(x["Kapsam"].sum()), float(x["Saat"].sum())
        satirlar.append({"ad": ad, "tur": x["Tur"].iloc[0], "kapsam": kapsam, "saat": saat,
                         "oran": saat / kapsam * 100, "kritik": float(x["Kritik"].sum()),
                         "uyari": float(x["Uyari"].sum()), "dt": ort(x, "DeltaT"), "giris": ort(x, "Giris"),
                         "cikis": ort(x, "Cikis")})
    satirlar.sort(key=lambda r: (r["tur"] != "ch", int("".join(filter(str.isdigit, r["ad"])) or 0)))
    su = sorted(d.loc[d["Giris"].notna() | d["Cikis"].notna(), "Tarih"])
    gun = sorted(set(d["Tarih"]))
    return {"satirlar": satirlar, "gun": len(gun), "ilk": gun[0], "son": gun[-1], "su_ilk": su[0] if su else None,
            "su_gun": len(set(su)), "kapsam": max(r["kapsam"] for r in satirlar),
            "ay_saat": 24 * monthrange(yil, ay_no)[1]}


def tablo_satirlari(c: Dict) -> tuple:
    """(başlıklar, satırlar) — ekran ve PDF aynı tabloyu yazar. Su sütunları kayıt başladıysa vardır."""
    from .kurumsal_pdf import tr_sayi, tr_yuzde
    derece = lambda v: "—" if v is None else tr_sayi(v, 1)
    bas = ["Cihaz", "Çalışma (saat)", "Çalışma oranı", "Ort. ΔT (°C)", "Kritik (saat)", "Uyarı (saat)"]
    if c["su_ilk"]:
        bas += ["Giriş suyu (°C)", "Çıkış suyu (°C)"]
    satirlar = []
    for r in c["satirlar"]:
        s = [r["ad"], tr_sayi(r["saat"], 1), tr_yuzde(r["oran"], 0, isaret=False), derece(r["dt"])]
        s += [tr_sayi(r[k], 1) if r["saat"] else "—" for k in ("kritik", "uyari")]
        if c["su_ilk"]:
            s += [derece(r["giris"]), derece(r["cikis"])]
        satirlar.append(s)
    return bas, satirlar


def kaynak_metni(c: Dict) -> str:
    """Bölümün altındaki açıklama (ekran ve PDF aynı cümleyi yazar)."""
    from .kurumsal_pdf import tr_sayi
    tr = lambda t: "%s.%s.%s" % (t[8:10], t[5:7], t[:4])
    m = ("Süreler HVAC analizinin gün boyu okumalarından toplanır; her okuma bir sonrakine kadarki süreyi temsil eder. "
         f"Ayın {tr_sayi(c['ay_saat'])} saatinin {tr_sayi(c['kapsam'])} saatinde okuma var")
    m += "." if c["kapsam"] >= c["ay_saat"] - 24 else "; okuma olmayan saatler çalışma süresine eklenmez."
    m += " Kritik ve uyarı süresi, cihazın o sonuçla çalıştığı saattir. ΔT ve su sıcaklıkları çalışırken ölçülenlerin ortalamasıdır."
    if c["su_ilk"] and c["su_gun"] < c["gun"]:
        m += f" Su sıcaklıkları {tr(c['su_ilk'])} tarihinden beri kaydediliyor."
    return m
