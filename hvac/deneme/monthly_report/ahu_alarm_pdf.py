# -*- coding: utf-8 -*-
"""
AHU Alarm Tekrar Raporu (PDF)
================================
ahu_alarm_takip.ay_sonu_raporu() sonucunu kurumsal görünümde (monthly_report/kurumsal_pdf.py)
PDF'e döker (10.12.2026):
  1. Özet                         — takip edilen alarm, muhtemel arıza, etkilenen santral, en uzun tekrar
  2. Saha Kontrolü Önerilenler    — ay içinde TEKRAR_ESIK gün ve üzeri tekrar eden alarmlar
  3. Kurala Göre Dağılım          — hangi kural kaç santralde, toplam kaç gün
  4. Mahal Bazında Tüm Alarmlar   — her mahal için ayrı tablo
Kural kodları Mekanik Zeka talimat rehberindeki adları ve sahanın gördüğü Türkçe kodla yazılır
(ör. "Fan Basınç Üretmiyor (Start Açık) (FAN_CALISMIYOR)").
"""
import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)
import os
import re
from datetime import datetime

import pandas as pd

from monthly_report.ahu_alarm_takip import ay_sonu_raporu, TEKRAR_ESIK, SKOR_ESIK

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # hvac/deneme
OUTPUT_DIR = yollar.yol("monthly_report/ahu_alarm_raporlari", BASE_DIR)

AY_ADLARI = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
             "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]
ARIZA = "MUHTEMEL ARIZA - SAHA KONTROLU ONERILIR"     # ahu_alarm_takip'in yazdığı durum


_KURAL_ADLARI = None


def kural_adlari() -> dict:
    """Kural kodu → başlık (main_portal.INSTRUCTION_GUIDE). main_portal içe aktarılmaz
    (FastAPI uygulamasını başlatır); kaynak dosyadan okunur. Bulunamazsa boş sözlük."""
    global _KURAL_ADLARI
    if _KURAL_ADLARI is None:
        _KURAL_ADLARI = {}
        try:
            with open(os.path.join(BASE_DIR, "main_portal.py"), encoding="utf-8") as f:
                kod = f.read()
            for kodu, baslik in re.findall(r'\n\s*"([A-Z0-9_]+)":\s*\{\s*"severity":\s*"[A-Z]+",\s*'
                                           r'"score":\s*[\d.]+,\s*"title":\s*"([^"]+)"', kod):
                _KURAL_ADLARI.setdefault(kodu, baslik)
        except Exception:
            pass
    return _KURAL_ADLARI


def _kural(kod) -> str:
    """'Başlık (TÜRKÇE_KOD)': sahanın ekranda gördüğü kodla aynı (kural_kodlari.py, 10.12.2026)."""
    from kural_kodlari import gorunen
    kod = str(kod or "").strip()
    ad = kural_adlari().get(kod)
    return f"{ad} ({gorunen(kod)})" if ad else (gorunen(kod) or "—")


def _tarih(v) -> str:
    try:
        t = pd.to_datetime(v, errors="coerce")
        return "—" if pd.isna(t) else t.strftime("%d.%m.%Y")
    except Exception:
        return "—"


def rapor_bytes(yil: int, ay: int, df: pd.DataFrame = None) -> bytes:
    from monthly_report.kurumsal_pdf import KurumsalPDF, tr_sayi, KIRMIZI, SOLUK, ARDUVAZ

    df = ay_sonu_raporu(yil, ay) if df is None else df
    df = df.copy()
    if not df.empty:
        df["Mahal"] = df["Mahal"].fillna("").astype(str).str.strip().replace({"nan": ""})
        df["Gun_Sayisi"] = pd.to_numeric(df["Gun_Sayisi"], errors="coerce").fillna(0).astype(int)
        df = df.sort_values(["Gun_Sayisi", "Mahal", "Ekipman"], ascending=[False, True, True])
    donem = f"{AY_ADLARI[ay]} {yil}"
    olusturma = datetime.now().strftime("%d.%m.%Y %H:%M")

    pdf = KurumsalPDF(alt_bilgi=f"Acıbadem Hastanesi · AHU Alarm Tekrar Raporu · {donem}")
    pdf.add_page()
    pdf.kapak("Acıbadem Hastanesi · Mekanik Zeka", "AHU Alarm Tekrar Raporu",
              [("Dönem:", donem), ("Oluşturma:", olusturma)])

    # ── 1. Özet ──
    pdf.bolum("1. Özet")
    ariza = df[df["Gun_Sayisi"] >= TEKRAR_ESIK] if not df.empty else df
    santral = df[["Mahal", "Ekipman"]].drop_duplicates() if not df.empty else df
    en_uzun = df.iloc[0] if not df.empty else None
    pdf.kpi_izgara([
        {"etiket": "Takip Edilen Alarm", "deger": tr_sayi(len(df)), "alt": "santral × kural"},
        {"etiket": "Muhtemel Arıza", "deger": tr_sayi(len(ariza)),
         "alt": f"{TEKRAR_ESIK} gün ve üzeri", "deger_renk": KIRMIZI if len(ariza) else None},
        {"etiket": "Etkilenen Santral", "deger": tr_sayi(len(santral))},
        {"etiket": "En Uzun Tekrar", "deger": f"{int(en_uzun['Gun_Sayisi'])} gün" if en_uzun is not None else "—",
         "alt": (f"{en_uzun['Mahal']} {en_uzun['Ekipman']}".strip() if en_uzun is not None else "")},
    ], sutun=4, yukseklik=22)
    pdf.paragraf(f"Her gün yapılan AHU analizinde skoru {tr_sayi(SKOR_ESIK, 1)} puanın üzerinde olan alarmlar "
                 f"(santral × kural) günlük sayılır. Aynı alarm ay içinde {TEKRAR_ESIK} gün ya da daha fazla "
                 "tekrarlandıysa geçici bir durum değil, muhtemel saha arızası kabul edilir ve kontrol önerilir.",
                 8.5, SOLUK)

    if df.empty:
        pdf.ln(2)
        pdf.not_kutusu([(None, f"{donem} için kayıtlı tekrar eden alarm bulunmuyor.")])
        return bytes(pdf.output())

    # ── 2. Saha kontrolü önerilenler ──
    pdf.bolum("2. Saha Kontrolü Önerilenler")
    if ariza.empty:
        pdf.paragraf(f"Bu ay {TEKRAR_ESIK} gün ve üzeri tekrar eden alarm yok.", 9, SOLUK)
    else:
        pdf.tablo(["Mahal", "Santral", "Kural", "Gün", "İlk görülme", "Son görülme"],
                  [[r["Mahal"] or "—", str(r["Ekipman"]), _kural(r["Kural"]),
                    {"metin": str(r["Gun_Sayisi"]), "renk": KIRMIZI, "kalin": True},
                    _tarih(r["Ilk_Gorulme"]), _tarih(r["Son_Gorulme"])] for _, r in ariza.iterrows()],
                  [14, 16, 52, 8, 17, 17], ["L", "L", "L", "R", "L", "L"])

    # ── 3. Kurala göre dağılım ──
    pdf.bolum("3. Kurala Göre Dağılım")
    g = (df.groupby("Kural").agg(santral=("Ekipman", "count"), gun=("Gun_Sayisi", "sum"),
                                 enuzun=("Gun_Sayisi", "max"))
         .sort_values(["gun", "santral"], ascending=False))
    pdf.tablo(["Kural", "Santral", "Toplam gün", "En uzun"],
              [[_kural(k), str(r["santral"]), str(int(r["gun"])),
                {"metin": f"{int(r['enuzun'])} gün", "renk": KIRMIZI if r["enuzun"] >= TEKRAR_ESIK else None,
                 "kalin": bool(r["enuzun"] >= TEKRAR_ESIK)}] for k, r in g.iterrows()],
              [70, 14, 16, 16], ["L", "R", "R", "R"])

    # ── 4. Mahal bazında tüm alarmlar ──
    pdf.bolum("4. Mahal Bazında Tüm Alarmlar")
    for mahal, grup in df.groupby("Mahal", sort=True):
        pdf.alt_baslik(f"Mahal: {mahal or 'Tanımsız'} · {len(grup)} alarm")
        satirlar = []
        for _, r in grup.iterrows():
            ar = r["Gun_Sayisi"] >= TEKRAR_ESIK
            satirlar.append([str(r["Ekipman"]), _kural(r["Kural"]),
                             {"metin": str(r["Gun_Sayisi"]), "kalin": ar, "renk": KIRMIZI if ar else None},
                             _tarih(r["Ilk_Gorulme"]), _tarih(r["Son_Gorulme"]),
                             {"metin": "Saha kontrolü" if ar else "Takip ediliyor",
                              "renk": KIRMIZI if ar else ARDUVAZ, "kalin": ar}])
        pdf.tablo(["Santral", "Kural", "Gün", "İlk görülme", "Son görülme", "Durum"], satirlar,
                  [15, 48, 8, 17, 17, 28], ["L", "L", "R", "L", "L", "L"], boyut=8.4)

    pdf.ln(2)
    pdf.not_kutusu([(None, f"Bu rapor Mekanik Zeka tarafından {olusturma} tarihinde oluşturulmuştur. "
                           f"Kaynak: günlük AHU analizlerinden tutulan {donem} alarm sayaçları.")])
    return bytes(pdf.output())


def olustur(yil: int, ay: int) -> str:
    """Verilen yıl/ay için PDF raporu üretir, dosya yolunu döndürür."""
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out_path = os.path.join(OUTPUT_DIR, f"ahu_alarm_raporu_{yil:04d}{ay:02d}.pdf")
    with open(out_path, "wb") as f:
        f.write(rapor_bytes(yil, ay))
    return out_path


if __name__ == "__main__":
    now = datetime.now()
    yol = olustur(now.year, now.month)
    print(f"Rapor olusturuldu: {yol}")
