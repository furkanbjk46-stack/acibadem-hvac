# -*- coding: utf-8 -*-
"""Aylık Birleşik Tasarruf Raporu'nun hesap akışı (ekran ve PDF aynı sonucu kullanır).

hazirla(...) → {"veri", "kiyas", "oneriler", "tahmin", "chiller", "cihazlar", "notlar"}
"""
from __future__ import annotations

from typing import Dict, List, Optional, Tuple

import pandas as pd

from kural_tanimlari import TASARRUF
from .data_merger import UnifiedDataMerger
from .kurumsal_pdf import tr_sayi
from .savings_engine import SavingsRecommendationEngine
from .yoy_analyzer import YearOverYearAnalyzer

# 1 m³ kojen gazından üretilen elektrik (kWh): gaz motorunda olağan aralık. Dışı → sayaç / kayıt şüphesi.
KOJEN_KWH_M3 = (3.0, 4.5)
_ONEM = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}


def ay_gunleri(df: Optional[pd.DataFrame], yil: int, ay: int) -> pd.DataFrame:
    if df is None or df.empty or "Tarih" not in df.columns:
        return pd.DataFrame()
    t = pd.to_datetime(df["Tarih"], errors="coerce")
    return df[(t.dt.year == yil) & (t.dt.month == ay)]


def _onceki_yontem_farkli(yil, ay) -> bool:
    """Bu ayın ya da önceki ayın üretilmiş otomatik raporu sorunları eski hesapla (son analiz) mı saydı?"""
    if not yil or not ay:
        return False
    import json
    import os
    import aylik_rapor
    for y, a in ((yil, ay), (yil, ay - 1) if ay > 1 else (yil - 1, 12)):
        yol = aylik_rapor.dosyalar(y, a)[1]
        if os.path.exists(yol):
            try:
                with open(yol, encoding="utf-8") as f:
                    santral = json.load(f).get("santral") or {}
            except (OSError, ValueError):
                continue
            if santral.get("kritik") is not None and santral.get("yontem", "son_analiz") == "son_analiz":
                return True
    return False


def veri_notlari_kodlu(gunler: pd.DataFrame, kiyas: Dict) -> Tuple[List[Dict], List[str]]:
    """Rapordaki sayıları yanıltabilecek kayıt eksikleri: (notlar, bu ay denetlenebilen kodlar).

    Not: {"kod", "metin", "baslik", "onem", "oneri", "deger"}; onem None ise yalnız bilgidir."""
    notlar, olculen = [], []

    def ekle(kod, metin, baslik=None, onem=None, oneri="", deger=None, etiket=None):
        notlar.append({"kod": kod, "metin": metin, "baslik": baslik, "onem": onem, "oneri": oneri,
                       "deger": None if deger is None else {"deger": deger, "birim": "gün", "etiket": etiket,
                                                            "buyuk_kotu": True}})

    if kiyas.get("kismi_gun"):
        ekle("AY_EKSIK", f"Ay tamamlanmadı: geçen yılın da ilk {kiyas['kismi_gun']} günüyle karşılaştırıldı.")
    ozet = kiyas.get("current_summary") or {}
    if ozet.get("sorun_yontem") == "karisik":
        ekle("SORUN_KAYNAK", f"Santrallerin kritik ve uyarı sayısı {ozet['sorun_gun']} günün {ozet['sorun_gun_boyu']} gününde bütün "
             "analizlerin ortalamasıdır; ham kaydı kalmayan diğer günlerde yalnız günün son analizi sayıldı.")
    if ozet.get("sorun_gun_boyu") and _onceki_yontem_farkli(kiyas.get("current_year"), kiyas.get("current_month")):
        ekle("SORUN_YONTEM", "Santrallerin kritik ve uyarı sayısının hesabı düzeltildi: artık günün bütün analizlerinin ortalamasıdır, "
             "önceki raporlarda yalnız gece yapılan son analiz sayılıyordu. Önceki rapora göre yüksek görünmesi tek "
             "başına sorunların arttığını göstermez.")
    if gunler.empty:
        return notlar, olculen
    n = lambda s: (pd.to_numeric(gunler[s], errors="coerce") if s in gunler.columns
                   else pd.Series(float("nan"), index=gunler.index))
    dolu = n("Toplam_Hastane_Tuketim_kWh") > 0          # tüketimi girilmiş günler
    if not dolu.any():
        return notlar, olculen
    uretim, gaz, su = n("Kojen_Uretim_kWh"), n("Kojen_Dogalgaz_m3"), n("Su_Tuketimi_m3")
    calisan = dolu & (uretim > 0)
    gazsiz = calisan & ~(gaz > 0)
    if calisan.any():
        olculen.append("KOJEN_GAZ_EKSIK")
    if gazsiz.any():
        ekle("KOJEN_GAZ_EKSIK", f"Kojen doğalgazı, kojenin çalıştığı {int(calisan.sum())} günün "
             f"{int(gazsiz.sum())} gününde 0 ya da boş; aylık gaz toplamı eksiktir.",
             "Kojen doğalgazı kaydı eksik", "orta", "Kojen gaz sayacı okumasını ve veri girişini kontrol edin.",
             int(gazsiz.sum()), "gaz kaydı olmayan gün")
    ikisi = calisan & (gaz > 0)
    if ikisi.any():
        olculen.append("KOJEN_GAZ_SUPHELI")
        oran = float(uretim[ikisi].sum() / gaz[ikisi].sum())
        if not KOJEN_KWH_M3[0] <= oran <= KOJEN_KWH_M3[1]:
            ekle("KOJEN_GAZ_SUPHELI", f"Kojen doğalgazı kaydı şüpheli: 1 m³ gazdan {tr_sayi(oran, 2)} kWh elektrik "
                 f"görünüyor, olağan aralık {tr_sayi(KOJEN_KWH_M3[0], 1)}–{tr_sayi(KOJEN_KWH_M3[1], 1)} kWh. Gaz sayacı "
                 "okumasını kontrol edin; gazdaki azalma tasarruf olmayabilir.",
                 "Kojen gaz sayacı şüpheli", "orta", "Kojen gaz sayacını ve çarpanını sahada doğrulayın.")
    gecen = (kiyas.get("previous_summary") or {}).get("total_boiler_gas") or 0
    if gecen > 0:
        olculen.append("KAZAN_GAZ_YOK")
        if not (n("Kazan_Dogalgaz_m3") > 0).any():
            ekle("KAZAN_GAZ_YOK", f"Kazan doğalgazı bütün günlerde 0 ya da boş (geçen yıl {tr_sayi(gecen)} m³); "
                 "sayaç okunmamış olabilir, azalma tasarruf sayılmamalı.",
                 "Kazan doğalgazı kaydı yok", "orta", "Kazan gaz sayacı okumasını ve veri girişini kontrol edin.")
    olculen.append("SU_EKSIK")
    susuz = dolu & ~(su > 0)
    if susuz.any():
        ekle("SU_EKSIK", f"Su tüketimi {int(dolu.sum())} günün {int(susuz.sum())} gününde 0 ya da boş.",
             "Su tüketimi kaydı eksik", "dusuk", "Su sayacı okumasını ve veri girişini kontrol edin.",
             int(susuz.sum()), "su kaydı olmayan gün")
    return notlar, olculen


def veri_notlari(gunler: pd.DataFrame, kiyas: Dict) -> List[str]:
    """Rapordaki sayıları yanıltabilecek kayıt eksikleri (ekran ve PDF metni)."""
    return [n["metin"] for n in veri_notlari_kodlu(gunler, kiyas)[0]]


def chiller_bolumu(df: Optional[pd.DataFrame], yil: int, ay: int) -> Optional[Dict]:
    """Ayın chiller yükü, son 6 ay ve kural sınırları; yük kaydı yoksa None."""
    import chiller_yuk as cy
    gunler = cy.gunluk(ay_gunleri(df, yil, ay))
    if not gunler:
        return None
    ust, alt = TASARRUF["CHILLER_YUK_YUKSEK"]["sinir"], TASARRUF["CHILLER_YUK_DUSUK"]["sinir"]
    return {"ozet": cy.ozet(gunler), "aylar": cy.aylar(df, yil, ay), "kurulu": cy.kurulu_adet(),
            "ust_sinir": ust["YUK_UST"], "alt_sinir": alt["YUK_ALT"], "alt_adet": alt["CHILLER_ADET"],
            "ust_gun": len(cy.sinir_disi(gunler, lambda y, n: y > ust["YUK_UST"], ust["SURE_SAAT"])),
            "alt_gun": len(cy.sinir_disi(gunler, lambda y, n: n is not None and round(n) >= alt["CHILLER_ADET"]
                                         and y < alt["YUK_ALT"], alt["SURE_SAAT"]))}


def cihaz_bolumu(yil: int, ay: int) -> Optional[Dict]:
    """Chiller ve kazanların aylık çalışma, ΔT ve sorun süreleri; kaydı yoksa None."""
    from . import analiz_ozet
    return analiz_ozet.cihazlar(analiz_ozet.ay(yil, ay), yil, ay)


def chiller_kaynak_metni(o: Dict) -> str:
    """Yük değerlerinin nereden geldiği (ekran ve PDF aynı cümleyi yazar)."""
    s, n = o["surekli_gun"], o["gun"]
    if s == n:
        kaynak = "Yük, gün boyu yapılan okumaların saatlik ortalamasıdır."
    elif s:
        kaynak = (f"{n} günün {s} gününde gün boyu okuma, diğerlerinde yalnız sabah 07:05 okuması vardır; "
                  "gün içindeki en düşük ve en yüksek yük o günlerde görünmez.")
    else:
        kaynak = ("Yük, her gün sabah 07:05'te yapılan tek okumadır (çalışan chiller'ların ortalaması); "
                  "gün içindeki en düşük ve en yüksek yük görünmez.")
    return kaynak + " COP ölçüm değildir, 2000 kW chiller performans eğrisinden yüke göre hesaplanır."


def set_onerisini_birlestir(oneriler: List[Dict], aliskanlik: Optional[Dict]) -> List[Dict]:
    """Chiller seti hem aylık kuralda hem alışkanlık bulgusunda varsa tek madde kalır:
    kararı ve sonucu izlenen bulgu, aylık kuralın değerini de taşır."""
    bulgu = next((b for b in (aliskanlik or {}).get("bulgular") or [] if b.get("kod") == "SET_DIS_HAVA"), None)
    oneri = next((r for r in oneriler if r.get("rule_id") == "CHILLER_SET_DIS_HAVA"), None)
    if not bulgu or not oneri:
        return oneriler
    if oneri["message"] not in bulgu["kanit"]:
        bulgu["kanit"] = f"{bulgu['kanit']} Rapor ayı: {oneri['message']}"
    return [r for r in oneriler if r is not oneri]


def hazirla(yil: int, ay: int, df: Optional[pd.DataFrame], tahmin: Optional[Dict] = None,
            merger: UnifiedDataMerger = None, motor: SavingsRecommendationEngine = None) -> Dict:
    """df: günlük enerji kayıtları (bütün yıllar), tahmin: tuketim_tahmin.portal_ozet.rapor_verisi çıktısı."""
    merger = merger or UnifiedDataMerger()
    motor = motor or SavingsRecommendationEngine()
    veri = merger.merge_monthly_data(yil, ay)
    kiyas = YearOverYearAnalyzer(merger).compare_month(yil, ay)
    gunler = ay_gunleri(df, yil, ay)

    tahmin = dict(tahmin or {})
    m = next((a for a in tahmin.get("monthly_forecast") or [] if a.get("month") == ay), None)
    if m and m.get("deviation_total_pct") is not None:
        veri["summary"].update(model_sapma_pct=m["deviation_total_pct"], model_beklenen=m["forecast_total"],
                               model_gerceklesen=m["actual_total"])
    if tahmin and df is not None:
        from tuketim_tahmin.portal_ozet import tasarruf
        tahmin["savings"] = tasarruf(df, yil, ay)      # rapor ayının sonuna kadar, aynı günlerle

    oneriler = motor.generate_recommendations(veri, kiyas) + motor.gunluk_oneriler(gunler)
    oneriler.sort(key=lambda r: _ONEM.get(r["severity"], 3))
    try:
        chiller = chiller_bolumu(df, yil, ay)
    except Exception as e:                      # yük bölümü raporun geri kalanını durdurmasın
        print(f"Chiller yükü bölümü hazırlanamadı: {e}")
        chiller = None
    try:
        cihazlar = cihaz_bolumu(yil, ay)
    except Exception as e:
        print(f"Chiller ve kazan bölümü hazırlanamadı: {e}")
        cihazlar = None
    return {"veri": veri, "kiyas": kiyas, "oneriler": oneriler, "tahmin": tahmin,
            "chiller": chiller, "cihazlar": cihazlar, "notlar": veri_notlari(gunler, kiyas)}
