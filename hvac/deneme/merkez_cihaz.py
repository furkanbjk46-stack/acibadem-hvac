# -*- coding: utf-8 -*-
"""
CHILLER VE KAZAN OKUMALARI — cihaz cihaz sürekli kayıt (28.12.2026)
====================================================================

Her otomatik analizde canlı BACnet'ten okunan değerler ayın dosyasına eklenir (yılda ~12 MB, silinmez):
  veri/merkez_okuma_gecmis/YYYY-AA.csv   Zaman, Cihaz, Durum, Yuk, Giris, Cikis, Set
Boş hücre = nokta yok ya da okunamadı. Cihazlar ayar/bacnet_esleme.json'dan bilinir (_ch_dur_N, _ch_yuz_N,
_ch_ic_N, _kaz_dur_N, varsa _kaz_yuz_N); giriş/çıkış suyu aynı ön ekli INLET / OUTLET noktalarıdır
("CH-1 DURUM BILGISI" → "CH-1 INLET ...").

Mekanik Zeka → Grafik Tablosu okur (santral_grafik.py).
"""
import csv
import json
import os
import re
from datetime import datetime

import kural_tanimlari
import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))
KLASOR = "veri/merkez_okuma_gecmis"
BASLIK = ["Zaman", "Cihaz", "Durum", "Yuk", "Giris", "Cikis", "Set"]
_HEDEF = re.compile(r"^_(ch|kaz)_(dur|yuz|ic)_(\d+)$")
TUR_AD = {"ch": "CH-%d", "kaz": "Kazan-%d"}          # analiz satırlarındaki adlarla aynı


def cihazlar(base: str = None, esleme: dict = None) -> dict:
    """{"CH-1": {"tur": "ch", "dur": nokta, "yuz": nokta, "ic": nokta}} — tür ve numara sırasıyla."""
    if esleme is None:
        import bacnet_esleme
        esleme = bacnet_esleme.noktalar(base or BURASI)
    d = {}
    for nokta, hedef in esleme.items():
        m = _HEDEF.match(str(hedef))
        if m:
            d.setdefault((m.group(1), int(m.group(3))), {})[m.group(2)] = nokta.strip().upper()
    return {TUR_AD[t] % n: dict(v, tur=t) for (t, n), v in sorted(d.items())}


def _sayi(v):
    try:
        f = float(v)
        return None if f != f else round(f, 2)
    except (TypeError, ValueError):
        return None


def okumadan(enerji_verileri: dict, esleme: dict = None) -> dict:
    """Canlı okumadan {cihaz: [durum, yük, giriş, çıkış, set]}; hiçbir değeri okunamayan cihaz yoktur."""
    if not enerji_verileri:
        return {}
    oku = {str(k).strip().upper(): _sayi(v) for k, v in enerji_verileri.items()}
    sonuc = {}
    for ad, c in cihazlar(esleme=esleme).items():
        on_ek = (c.get("dur") or c.get("yuz") or c.get("ic")).split(" ")[0]
        su = [next((v for k, v in oku.items() if k.startswith("%s %s" % (on_ek, yon))), None) for yon in ("INLET", "OUTLET")]
        deger = [oku.get(c.get("dur")), oku.get(c.get("yuz")), su[0], su[1], oku.get(c.get("ic"))]
        if any(v is not None for v in deger):
            sonuc[ad] = deger
    return sonuc


def kaydet(enerji_verileri: dict, zaman: datetime = None, klasor: str = None, esleme: dict = None) -> int:
    """Okumayı ayın dosyasına ekler; yazılan cihaz sayısını döner. Canlı okuma yoksa hiçbir şey yazmaz."""
    degerler = okumadan(enerji_verileri, esleme)
    if not degerler:
        return 0
    zaman = zaman or datetime.now()
    klasor = klasor or yollar.yol(KLASOR, BURASI)
    os.makedirs(klasor, exist_ok=True)
    dosya = os.path.join(klasor, zaman.strftime("%Y-%m") + ".csv")
    yeni = not os.path.exists(dosya) or os.path.getsize(dosya) == 0
    with open(dosya, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(BASLIK)
        for ad, d in degerler.items():
            w.writerow([zaman.strftime("%Y-%m-%d %H:%M"), ad] + ["" if v is None else v for v in d])
    return len(degerler)


def dosya_oku(yol: str) -> dict:
    """{zaman metni: {cihaz: [durum, yük, giriş, çıkış, set]}}"""
    d = {}
    with open(yol, newline="", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            d.setdefault(r.get("Zaman") or "", {})[r.get("Cihaz") or ""] = [_sayi(r.get(k)) for k in BASLIK[2:]]
    return d


# 14.49–14.57 (23.12.2026'dan beri) kazan ve ısıtma kollektörünün ΔT'sini ters işaretle, kollektörün hedefini de
# 10 yerine 15 °C yazdı: sağlıklı cihaz "ΔT Hedef Altında" uyarısı aldı. Ham kayıt değiştirilmez, okurken düzeltilir.
TERS_KAYIT = ("20261223", "20270115")               # son gün, düzeltme yaması gecikirse diye geniş
TERS_HEDEF = {"COLLECTOR": "TARGET_DT_COLLECTOR", "HEAT EXCHANGER": "TARGET_DT_HEAT_EXCHANGER"}


def _esikler(base: str = None) -> dict:
    d = dict(kural_tanimlari.ESIKLER)
    try:
        with open(yollar.yol("configs/hvac_settings.json", base or BURASI), encoding="utf-8") as f:
            d.update({k: float(v) for k, v in json.load(f).items() if k in d and isinstance(v, (int, float))})
    except (OSError, ValueError):
        pass
    return d


def ters_mi(gun: str, dt) -> bool:
    """O dönemde yazılmış eksi kazan / kollektör ΔT'si mi? gun: YYYYMMDD"""
    return dt is not None and dt < 0 and TERS_KAYIT[0] <= gun <= TERS_KAYIT[1]


def kayit_duzelt(r: dict, gun: str, base: str = None) -> dict:
    """Analiz kaydının satırı; ters yazılmış kazan / kollektör satırı doğru ΔT ve sonuçla döner."""
    hedef_ad, dt = TERS_HEDEF.get(str(r.get("Tip") or "").upper()), _sayi(r.get("Delta_T_C"))
    if not hedef_ad or not ters_mi(gun, dt):
        return r
    e = _esikler(base)
    dt, hedef, tol = -dt, e[hedef_ad], e["TOLERANCE_NORMAL"]
    if dt < hedef - tol:
        durum, kural, aksiyon = "LOW", "BAND_LOW", "ΔT Hedef Altında - Akış Azalt"
    elif dt > hedef + tol:
        durum, kural = "HIGH", "BAND_HIGH"
        aksiyon = ("ΔT Hedef Üstünde - Akış Artır" if hedef_ad == "TARGET_DT_COLLECTOR"
                   else "Yüksek ΔT - Akış Azalt / Pompa Hızını Kontrol Et")
    else:
        durum = kural = "IN_BAND"
        aksiyon = "Normal"
    y = dict(r, Delta_T_C=dt, Hedef_C=hedef, Sapma=round(dt - hedef, 2), Durum=durum, Kural=kural, Aksiyon=aksiyon)
    for k in r:
        if k and k.startswith("Sid"):               # sütun adında Kiril harf var
            y[k] = "OPTIMAL" if kural == "IN_BAND" else "WARNING"
    return y
