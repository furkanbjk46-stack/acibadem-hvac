# -*- coding: utf-8 -*-
"""Chiller yük yüzdesi: sürekli kayıt + aylık min / max / ortalama + hesaplanan COP.

İki kaynak vardır, gün gün seçilir:
  sürekli : her otomatik analizde canlı BACnet'ten okunan chiller yükleri
            (veri/chiller_yuk_gecmis/YYYY-AA.csv, satır = okuma + chiller). Günün en az
            SUREKLI_EN_AZ_SAAT saati kayıtlıysa o gün buradan gelir; min / max saatlik ortalamadan
            alınır (chiller kalkışındaki birkaç dakikalık düşük yük günün en düşüğü sayılmaz).
  sabah   : energy_data.csv → Chiller_Load_Percent (07:05'teki tek okuma, çalışan chiller'ların ortalaması).

COP ölçüm değildir: 2000 kW chiller performans eğrisinden, yük yüzdesine göre hesaplanır.
"""
from __future__ import annotations

import csv
import json
import os
from datetime import datetime
from typing import Dict, List, Optional

import pandas as pd

import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))
KLASOR = "veri/chiller_yuk_gecmis"
BASLIK = ["Zaman", "Chiller", "Yuk"]
SUREKLI_EN_AZ_SAAT = 12


def cop(yuk: float) -> float:
    from monthly_summary_report import _calculate_chiller_cop
    return _calculate_chiller_cop(yuk)


def kurulu_adet() -> Optional[int]:
    """Lokasyondaki chiller sayısı (Sistem Ayarları); okunamazsa None."""
    try:
        with open(yollar.yol("configs/chiller_fcu_ayarlari.json", BURASI), encoding="utf-8") as f:
            return int(json.load(f)["chiller_adedi"]) or None
    except Exception:
        return None


# ── Kayıt ──────────────────────────────────────────────────────────────────
def okumadan(enerji_verileri: Optional[dict], esleme: Optional[dict] = None) -> Dict[int, float]:
    """Canlı BACnet okumasından çalışan chiller'ların yükü: {no: %}. Canlı okuma yoksa boş
    (sabahki dosyaya düşülmez: aynı değer gün boyu tekrar yazılırdı)."""
    if not enerji_verileri:
        return {}
    if esleme is None:
        import bacnet_esleme
        esleme = bacnet_esleme.noktalar(BURASI)
    deger = {hedef: enerji_verileri.get(ad.upper()) for ad, hedef in esleme.items()
             if str(hedef).startswith(("_ch_yuz_", "_ch_dur_"))}
    sonuc = {}
    for hedef, yuk in deger.items():
        if not hedef.startswith("_ch_yuz_") or yuk is None:
            continue
        no = hedef[len("_ch_yuz_"):]
        durum = deger.get("_ch_dur_" + no)
        try:
            if (durum is None or float(durum) >= 1) and 0 < float(yuk) <= 100:
                sonuc[int(no)] = round(float(yuk), 1)
        except (TypeError, ValueError):
            continue
    return sonuc


def kaydet(enerji_verileri: Optional[dict], zaman: Optional[datetime] = None, klasor: Optional[str] = None,
           esleme: Optional[dict] = None) -> int:
    """Okumayı ayın dosyasına ekler; yazılan chiller sayısını döner. Çalışan chiller yoksa yazılmaz."""
    yukler = okumadan(enerji_verileri, esleme)
    if not yukler:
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
        for no, yuk in sorted(yukler.items()):
            w.writerow([zaman.strftime("%Y-%m-%d %H:%M"), no, yuk])
    return len(yukler)


# ── Okuma ──────────────────────────────────────────────────────────────────
def _surekli(aylar, klasor: Optional[str]) -> Dict:
    """{gün: [(saatlik ortalama yük, ortalama çalışan chiller), ...]} — yeterli saati olan günler."""
    klasor = klasor or yollar.yol(KLASOR, BURASI)
    parcalar = []
    for a in aylar:
        p = os.path.join(klasor, a + ".csv")
        if os.path.exists(p):
            try:
                parcalar.append(pd.read_csv(p))
            except Exception:
                continue
    if not parcalar:
        return {}
    d = pd.concat(parcalar, ignore_index=True)
    d["Zaman"] = pd.to_datetime(d["Zaman"], errors="coerce")
    d["Yuk"] = pd.to_numeric(d["Yuk"], errors="coerce")
    d = d.dropna(subset=["Zaman", "Yuk"])
    if d.empty:
        return {}
    okuma = d.groupby("Zaman")["Yuk"].agg(["mean", "count"])
    saat = okuma.groupby(okuma.index.floor("h")).mean()
    sonuc = {}
    for gun, g in saat.groupby(saat.index.date):
        if len(g) >= SUREKLI_EN_AZ_SAAT:
            sonuc[gun] = [(float(m), float(n)) for m, n in zip(g["mean"], g["count"])]
    return sonuc


def gunluk(df: Optional[pd.DataFrame], klasor: Optional[str] = None) -> List[Dict]:
    """Günlük enerji kayıtlarındaki günler için yük: [{tarih, min, max, ort, adet, kaynak, saatler}].
    Yükü bilinmeyen gün listede yoktur."""
    if df is None or df.empty or "Tarih" not in df.columns:
        return []
    t = pd.to_datetime(df["Tarih"], errors="coerce")
    bos = pd.Series(float("nan"), index=df.index)
    yuk = pd.to_numeric(df["Chiller_Load_Percent"], errors="coerce") if "Chiller_Load_Percent" in df else bos
    adet = pd.to_numeric(df["Chiller_Adet"], errors="coerce") if "Chiller_Adet" in df else bos
    surekli = _surekli(sorted(set(t.dropna().dt.strftime("%Y-%m"))), klasor)
    sonuc = []
    for gun, y, n in sorted(zip(t, yuk, adet), key=lambda x: (pd.isna(x[0]), x[0])):
        if pd.isna(gun):
            continue
        gun = gun.date()
        if gun in surekli:
            s, kaynak = surekli[gun], "surekli"
        elif pd.notna(y) and y > 0:
            s, kaynak = [(float(y), None if pd.isna(n) else float(n))], "sabah"
        else:
            continue
        v = [x[0] for x in s]
        n_ = [x[1] for x in s if x[1] is not None]
        sonuc.append({"tarih": gun, "min": min(v), "max": max(v), "ort": sum(v) / len(v),
                      "adet": sum(n_) / len(n_) if n_ else None, "kaynak": kaynak, "saatler": s})
    return sonuc


def ozet(gunler: List[Dict]) -> Optional[Dict]:
    """Dönemin en düşük / en yüksek / ortalama yükü ve ortalama hesaplanan COP'u."""
    if not gunler:
        return None
    alt, ust = min(gunler, key=lambda g: g["min"]), max(gunler, key=lambda g: g["max"])
    adet = [g["adet"] for g in gunler if g["adet"] is not None]
    coplar = [cop(y) for g in gunler for y, _ in g["saatler"]]
    return {"gun": len(gunler), "min": alt["min"], "min_tarih": alt["tarih"], "max": ust["max"],
            "max_tarih": ust["tarih"], "ort": sum(g["ort"] for g in gunler) / len(gunler),
            "cop": sum(coplar) / len(coplar), "adet": sum(adet) / len(adet) if adet else None,
            "surekli_gun": sum(1 for g in gunler if g["kaynak"] == "surekli")}


def aylar(df: Optional[pd.DataFrame], yil: int, ay: int, adet: int = 6, klasor: Optional[str] = None) -> List[Dict]:
    """Rapor ayı ve öncesi (en çok `adet` ay), eskiden yeniye: [{yil, ay, **ozet}]. Yükü olmayan ay atlanır."""
    if df is None or df.empty or "Tarih" not in df.columns:
        return []
    t = pd.to_datetime(df["Tarih"], errors="coerce")
    sonuc = []
    for geri in range(adet - 1, -1, -1):
        s = yil * 12 + ay - 1 - geri
        y, a = s // 12, s % 12 + 1
        o = ozet(gunluk(df[(t.dt.year == y) & (t.dt.month == a)], klasor))
        if o:
            sonuc.append(dict(o, yil=y, ay=a))
    return sonuc


# ── Kuralların ortak hesabı ────────────────────────────────────────────────
def sinir_disi(gunler: List[Dict], disinda, sure_saat: float) -> List[Dict]:
    """disinda(yük, adet) koşulunu tutan günler. Sürekli kayıtta en az `sure_saat` saat tutmalı,
    tek sabah okumasında okumanın kendisi yeterlidir."""
    return [g for g in gunler
            if sum(1 for y, n in g["saatler"] if disinda(y, n)) >= (sure_saat if g["kaynak"] == "surekli" else 1)]


def paylasim(yuk: float, adet: float, yeni_adet: int) -> Dict:
    """Aynı soğutma `yeni_adet` chiller'la yapılsa yük ve hesaplanan COP ne olur (eşit kapasite varsayımı)."""
    adet = int(round(adet))
    yeni = yuk * adet / yeni_adet
    c0, c1 = cop(yuk), cop(yeni)
    return {"adet": adet, "yeni_adet": yeni_adet, "yuk": yuk, "yeni_yuk": yeni, "cop": c0,
            "yeni_cop": c1, "kazanc_pct": (1 - c0 / c1) * 100}


def paylasim_metni(p: Dict) -> str:
    c = lambda v: f"{v:.2f}".replace(".", ",")
    sonuc = (f"chiller elektriğinde yaklaşık %{p['kazanc_pct']:.0f} azalma" if p["kazanc_pct"] >= 0.5
             else "chiller elektriğinde kazanç beklenmez")
    return (f"Örnek: {p['adet']} chiller %{p['yuk']:.0f} yerine {p['yeni_adet']} chiller %{p['yeni_yuk']:.0f} yükte "
            f"çalışırsa hesaplanan COP {c(p['cop'])} yerine {c(p['yeni_cop'])} olur ({sonuc}; pompalar hariç).")
