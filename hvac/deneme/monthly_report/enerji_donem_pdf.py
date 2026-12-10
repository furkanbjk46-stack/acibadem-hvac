# enerji_donem_pdf.py
# Aylık / dönem enerji raporu (kurumsal görünüm, 10.12.2026).
#
# TEK ÜRETİCİ: her ayın 1'inde otomatik üretilen aylık rapor (monthly_summary_report.py) ile
# Enerji portalının "PDF Rapor" sekmesinden elle üretilen rapor bu fonksiyonu çağırır.
# Aynı ay için iki yoldan çıkan rapor içerik olarak aynıdır (yalnız oluşturma saati farklı).
#
# Karşılaştırma: dönemin geçen yıldaki aynı tarih aralığı (ay seçildiyse geçen yılın aynı ayı).
# Grafik ve tablolar dış kütüphane (matplotlib / kaleido) gerektirmez.

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

import pandas as pd

from monthly_report.kurumsal_pdf import (
    KurumsalPDF, kiyas_karti, tr_sayi, tr_yuzde,
    ARDUVAZ, KIRMIZI, YESIL, SOLUK, METIN,
)

KURUM = "Acıbadem Hastanesi"
SISTEM = "Enerji Yönetim Sistemi"
GAZ_KWH = 10.64            # 1 m³ doğalgaz ≈ 10,64 kWh
AYLAR = ["Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
         "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]

# (anahtar, sütun) — toplanan kalemler
_TOPLAM = {
    "hastane": "Toplam_Hastane_Tuketim_kWh",
    "sebeke": "Sebeke_Tuketim_kWh",
    "kojen": "Kojen_Uretim_kWh",
    "sogutma": "Toplam_Sogutma_Tuketim_kWh",
    "chiller": "Chiller_Tuketim_kWh",
    "mcc": "MCC_Tuketim_kWh",
    "vrf": "VRF_Split_Tuketim_kWh",
    "diger": "Diger_Yuk_kWh",
    "kojen_gaz": "Kojen_Dogalgaz_m3",
    "kazan_gaz": "Kazan_Dogalgaz_m3",
    "su": "Su_Tuketimi_m3",
}


def _tarih(v) -> Optional[date]:
    try:
        t = pd.to_datetime(v, errors="coerce")
        return None if pd.isna(t) else t.date()
    except Exception:
        return None


def _hazirla(df: Optional[pd.DataFrame]) -> pd.DataFrame:
    if df is None or df.empty or "Tarih" not in df.columns:
        return pd.DataFrame(columns=["Tarih"])
    d = df.copy()
    d["Tarih"] = d["Tarih"].map(_tarih)
    d = d.dropna(subset=["Tarih"]).sort_values("Tarih")
    return d


def _aralik(df: pd.DataFrame, bas: date, bit_haric: date) -> pd.DataFrame:
    if df.empty:
        return df
    return df[(df["Tarih"] >= bas) & (df["Tarih"] < bit_haric)]


def _sayisal(df: pd.DataFrame, sutun: str) -> pd.Series:
    if df.empty or sutun not in df.columns:
        return pd.Series(dtype=float)
    return pd.to_numeric(df[sutun], errors="coerce")


def _ozet(df: pd.DataFrame) -> Dict:
    o = {k: float(_sayisal(df, s).fillna(0).sum()) for k, s in _TOPLAM.items()}
    o["gun"] = int(len(df))
    hava = _sayisal(df, "Dis_Hava_Sicakligi_C").dropna()
    o["dis_hava"] = float(hava.mean()) if len(hava) else None
    yuk = _sayisal(df, "Chiller_Load_Percent").dropna()
    yuk = yuk[yuk > 0]
    o["chiller_yuk"] = float(yuk.mean()) if len(yuk) else None
    return o


def _gecen_yil(t: date) -> date:
    try:
        return t.replace(year=t.year - 1)
    except ValueError:                       # 29 Şubat
        return t.replace(year=t.year - 1, day=28)


def _tam_ay_mi(bas: date, bit_haric: date) -> bool:
    return bas.day == 1 and bit_haric == (bas.replace(day=28) + timedelta(days=4)).replace(day=1)


def _hvac_ozet(hvac_df: Optional[pd.DataFrame], bas: date, bit_haric: date) -> Dict:
    h = _aralik(_hazirla(hvac_df), bas, bit_haric)
    if h.empty:
        return {}
    def top(s):
        return int(_sayisal(h, s).fillna(0).sum())
    kritik, uyari = top("Kritik_Sorun_Adet"), top("Uyari_Adet")
    gun = int(len(h))
    ceza = ((kritik * 15) + (uyari * 5)) / gun if gun else 0
    return {"kritik": kritik, "uyari": uyari, "optimal": top("Optimal_Adet"), "gun": gun,
            "saglik": max(0, int(100 - ceza))}


def donem_raporu_pdf(df: pd.DataFrame, bas: date, bit_haric: date,
                     hvac_df: Optional[pd.DataFrame] = None, alan: float = 0.0,
                     bakim_notu: Optional[str] = None) -> bytes:
    """[bas, bit_haric) dönemi için kurumsal enerji raporu (PDF bytes)."""
    tum = _hazirla(df)
    simdi_df = _aralik(tum, bas, bit_haric)
    g_bas, g_bit = _gecen_yil(bas), _gecen_yil(bit_haric)
    once_df = _aralik(tum, g_bas, g_bit)
    s, o = _ozet(simdi_df), _ozet(once_df)
    hvac = _hvac_ozet(hvac_df, bas, bit_haric)

    bit_dahil = bit_haric - timedelta(days=1)
    tam_ay = _tam_ay_mi(bas, bit_haric)
    if tam_ay:
        donem = f"{AYLAR[bas.month - 1]} {bas.year}"
        once_ad = f"{AYLAR[g_bas.month - 1]} {g_bas.year}"
        baslik = "Aylık Enerji Raporu"
        takvim_gun = calendar.monthrange(bas.year, bas.month)[1]
    else:
        donem = f"{bas:%d.%m.%Y} – {bit_dahil:%d.%m.%Y}"
        once_ad = "Geçen yıl"
        baslik = "Dönem Enerji Raporu"
        takvim_gun = (bit_haric - bas).days
    olusturma = datetime.now().strftime("%d.%m.%Y %H:%M")

    pdf = KurumsalPDF(alt_bilgi=f"{KURUM} · {baslik} · {donem}")
    pdf.add_page()
    pdf.kapak(f"{KURUM} · {SISTEM}", baslik, [("Dönem:", donem), ("Oluşturma:", olusturma)])

    # ── 1. Özet göstergeler ──
    pdf.bolum("1. Özet Göstergeler")
    k = lambda et, an, bir, yon="dusuk_iyi": kiyas_karti(et, s[an], o[an] if o["gun"] else None, bir,
                                                          yon=yon, once_etiket=once_ad)
    kutular = [
        k("Hastane Toplam", "hastane", "kWh"),
        k("Şebeke", "sebeke", "kWh"),
        k("Kojen Üretimi", "kojen", "kWh", "notr"),
        k("Soğutma", "sogutma", "kWh"),
        k("MCC", "mcc", "kWh"),
    ]
    if s["vrf"] > 0 or o["vrf"] > 0:
        kutular.append(k("VRF / Split", "vrf", "kWh"))
    kutular += [
        k("Kojen Doğalgazı", "kojen_gaz", "m³", "notr"),
        k("Kazan Doğalgazı", "kazan_gaz", "m³"),
        k("Su", "su", "m³"),
        kiyas_karti("Ort. Dış Hava", s["dis_hava"], o["dis_hava"] if o["gun"] else None, "°C", 1,
                    "notr", once_ad, derece=True),
        {"etiket": "Veri Girilen Gün", "deger": f"{s['gun']} / {takvim_gun}",
         "alt": f"{once_ad}: {o['gun']} gün"},
    ]
    pdf.kpi_izgara(kutular, sutun=4, yukseklik=24)
    not_ = (f"Kartların altında {once_ad.lower() if not tam_ay else once_ad} değeri ve değişim yazar; "
            "yeşil iyileşme, kırmızı kötüleşme demektir. Kojen kalemleri tek başına iyi/kötü sayılmaz.")
    if o["gun"] and o["gun"] != s["gun"]:
        not_ += (f" Dikkat: karşılaştırılan dönemlerde veri girilen gün sayısı farklı "
                 f"({s['gun']} / {o['gun']}); toplamlar doğrudan kıyaslanamayabilir.")
    pdf.paragraf(not_, 8, SOLUK)

    # Günlük dağılım (ortalama / en yüksek / en düşük)
    if s["gun"]:
        pdf.alt_baslik("Günlük Dağılım")
        satirlar = []
        for ad, sut in (("Hastane toplam (kWh)", "Toplam_Hastane_Tuketim_kWh"),
                        ("Şebeke (kWh)", "Sebeke_Tuketim_kWh"),
                        ("Soğutma (kWh)", "Toplam_Sogutma_Tuketim_kWh")):
            v = _sayisal(simdi_df, sut)
            if v.dropna().empty:
                continue
            imax, imin = v.idxmax(), v.idxmin()
            satirlar.append([ad, tr_sayi(v.mean()),
                             f"{tr_sayi(v.max())} ({simdi_df.loc[imax, 'Tarih']:%d.%m})",
                             f"{tr_sayi(v.min())} ({simdi_df.loc[imin, 'Tarih']:%d.%m})"])
        if satirlar:
            pdf.tablo(["Kalem", "Günlük ortalama", "En yüksek gün", "En düşük gün"], satirlar,
                      [34, 22, 22, 22], ["L", "R", "R", "R"])

    if alan and alan > 0 and s["gun"]:
        pdf.alt_baslik(f"Metrekare Başına Tüketim ({tr_sayi(alan)} m²)")
        m2 = lambda v: tr_sayi(v / alan, 3)
        pdf.kpi_izgara([
            {"etiket": "Toplam kWh/m²", "deger": m2(s["hastane"]),
             "alt": f"{once_ad}: {m2(o['hastane'])}" if o["gun"] else ""},
            {"etiket": "Soğutma kWh/m²", "deger": m2(s["sogutma"]),
             "alt": f"{once_ad}: {m2(o['sogutma'])}" if o["gun"] else ""},
            {"etiket": "Isıtma kWh/m² (kazan gazı)", "deger": m2(s["kazan_gaz"] * GAZ_KWH),
             "alt": f"{once_ad}: {m2(o['kazan_gaz'] * GAZ_KWH)}" if o["gun"] else ""},
        ], sutun=3, yukseklik=20.5)

    # ── 2. Tüketim dağılımı ──
    pdf.bolum("2. Tüketim Dağılımı")
    def pay(v):
        return tr_yuzde(v / s["hastane"] * 100, 1, isaret=False) if s["hastane"] > 0 else "—"
    def degisim(an, yon="dusuk_iyi"):
        if not o["gun"] or o[an] <= 0:
            return "—"
        f = (s[an] - o[an]) / o[an] * 100
        renk = ARDUVAZ if yon == "notr" else (YESIL if f < 0 else KIRMIZI)
        return {"metin": tr_yuzde(f), "renk": renk, "kalin": True}
    satirlar = []
    for ad, an, yon in (("Şebeke", "sebeke", "dusuk_iyi"), ("Kojen üretimi", "kojen", "notr")):
        satirlar.append([ad, "Elektrik kaynağı", tr_sayi(s[an]), pay(s[an]),
                         tr_sayi(o[an]) if o["gun"] else "—", degisim(an, yon)])
    for ad, an in (("Soğutma", "sogutma"), ("MCC", "mcc"), ("VRF / Split", "vrf"), ("Diğer yük", "diger")):
        if s[an] <= 0 and o[an] <= 0:
            continue
        satirlar.append([ad, "Tüketim kalemi", tr_sayi(s[an]), pay(s[an]),
                         tr_sayi(o[an]) if o["gun"] else "—", degisim(an)])
    satirlar.append([{"metin": "Hastane toplam", "kalin": True}, "", {"metin": tr_sayi(s["hastane"]), "kalin": True},
                     "%100" if s["hastane"] > 0 else "—", tr_sayi(o["hastane"]) if o["gun"] else "—",
                     degisim("hastane")])
    pdf.tablo(["Kalem", "Tür", "kWh", "Pay", once_ad, "Değişim"], satirlar,
              [26, 22, 20, 13, 20, 15], ["L", "L", "R", "R", "R", "R"])

    # ── 3. Günlük tüketim grafiği ──
    if s["gun"] >= 2:
        pdf.bolum("3. Günlük Tüketim")
        gunler = [bas + timedelta(days=i) for i in range((bit_haric - bas).days)]
        h_s = dict(zip(simdi_df["Tarih"], _sayisal(simdi_df, "Toplam_Hastane_Tuketim_kWh")))
        h_o = dict(zip(once_df["Tarih"], _sayisal(once_df, "Toplam_Hastane_Tuketim_kWh")))
        def _d(v):
            return None if v is None or v != v else float(v)
        if len(gunler) <= 31:
            kat = [f"{g.day}" for g in gunler]
            seri_b = [_d(h_s.get(g)) for g in gunler]
            seri_a = [_d(h_o.get(_gecen_yil(g))) for g in gunler]
            aciklama = "Hastane toplam tüketimi, gün gün (kWh)."
        else:                                  # uzun aralık: aylık toplam
            aylar = sorted({(g.year, g.month) for g in gunler})
            kat = [f"{AYLAR[m - 1][:3]} {str(y)[2:]}" for y, m in aylar]
            def ay_top(dd, y, m):
                x = dd[[t.year == y and t.month == m for t in dd["Tarih"]]] if not dd.empty else dd
                return float(_sayisal(x, "Toplam_Hastane_Tuketim_kWh").fillna(0).sum()) if len(x) else None
            seri_b = [ay_top(simdi_df, y, m) for y, m in aylar]
            seri_a = [ay_top(once_df, y - 1, m) for y, m in aylar]
            aciklama = "Hastane toplam tüketimi, ay ay (kWh)."
        pdf.paragraf(aciklama, 8.5, SOLUK)
        pdf.cubuk_grafik(kat, seri_a, seri_b, once_ad if tam_ay else "Geçen yıl", donem if tam_ay else "Bu dönem",
                         yukseklik=58)

    # ── 4. HVAC performansı ──
    pdf.bolum("4. HVAC Performansı")
    if hvac:
        sag = hvac["saglik"]
        pdf.kpi_izgara([
            {"etiket": "Toplam Kritik", "deger": tr_sayi(hvac["kritik"]),
             "deger_renk": KIRMIZI if hvac["kritik"] else None},
            {"etiket": "Toplam Uyarı", "deger": tr_sayi(hvac["uyari"])},
            {"etiket": "Toplam Optimal", "deger": tr_sayi(hvac["optimal"])},
            {"etiket": "Analiz Günü", "deger": str(hvac["gun"])},
            {"etiket": "Ort. Sağlık", "deger": f"%{sag}",
             "vurgu": "İyi" if sag >= 80 else "Dikkat" if sag >= 50 else "Kritik",
             "vurgu_renk": YESIL if sag >= 80 else ARDUVAZ if sag >= 50 else KIRMIZI},
        ], sutun=5, yukseklik=20.5)
        pdf.paragraf("Sağlık = 100 − (kritik × 15 + uyarı × 5) / analiz günü.", 8, SOLUK)
    else:
        pdf.paragraf("Bu dönem için HVAC analiz kaydı bulunamadı.", 9, SOLUK)

    # ── 5. Değerlendirme ──
    pdf.bolum("5. Değerlendirme")
    kiyas_txt = once_ad if tam_ay else f"{g_bas:%d.%m.%Y} – {g_bit - timedelta(days=1):%d.%m.%Y}"
    for bas_, metin in _degerlendirme(s, o, hvac, alan, kiyas_txt):
        pdf.madde(metin, bas_)

    # ── 6. Günlük detay ──
    if s["gun"]:
        pdf.bolum("6. Günlük Detay")
        kol = [("Tarih", None), ("Hastane", "Toplam_Hastane_Tuketim_kWh"), ("Şebeke", "Sebeke_Tuketim_kWh"),
               ("Kojen ür.", "Kojen_Uretim_kWh"), ("Soğutma", "Toplam_Sogutma_Tuketim_kWh"),
               ("MCC", "MCC_Tuketim_kWh"), ("Kojen gaz", "Kojen_Dogalgaz_m3"),
               ("Kazan gaz", "Kazan_Dogalgaz_m3"), ("Su", "Su_Tuketimi_m3"), ("Dış hava", "Dis_Hava_Sicakligi_C")]
        satirlar = []
        for _, r in simdi_df.iterrows():
            satir = [f"{r['Tarih']:%d.%m}" if bas.year == bit_dahil.year else f"{r['Tarih']:%d.%m.%y}"]
            for ad, sut in kol[1:]:
                v = pd.to_numeric(r.get(sut), errors="coerce") if sut in simdi_df.columns else None
                satir.append("—" if v is None or pd.isna(v) else tr_sayi(v, 1 if ad == "Dış hava" else 0))
            satirlar.append(satir)
        top = [{"metin": "Toplam", "kalin": True}]
        for ad, sut in kol[1:]:
            if ad == "Dış hava":
                top.append({"metin": tr_sayi(s["dis_hava"], 1) if s["dis_hava"] is not None else "—", "kalin": True})
            else:
                top.append({"metin": tr_sayi(_sayisal(simdi_df, sut).fillna(0).sum()), "kalin": True})
        satirlar.append(top)
        pdf.tablo([a for a, _ in kol], satirlar, [12, 15, 14, 15, 13, 12, 13, 13, 11, 11],
                  ["L"] + ["R"] * 9, ilk_kalin=False, boyut=7.6, dolgu=1.8)
        pdf.paragraf("Elektrik kWh, doğalgaz ve su m³, dış hava °C. Dış hava toplam satırında ortalamadır.",
                     8, SOLUK)

    notlar = []
    if bakim_notu:
        notlar.append(("Aylık bakım:", bakim_notu))
    notlar.append((None, f"Bu rapor {SISTEM} tarafından {olusturma} tarihinde oluşturulmuştur. "
                         f"Karşılaştırma dönemi: {g_bas:%d.%m.%Y} – {g_bit - timedelta(days=1):%d.%m.%Y}."))
    pdf.ln(2)
    pdf.not_kutusu(notlar)

    out = pdf.output()
    return bytes(out)


def _degerlendirme(s: Dict, o: Dict, hvac: Dict, alan: float, once_ad: str) -> List:
    m = []
    if o["gun"] and o["hastane"] > 0:
        f = (s["hastane"] - o["hastane"]) / o["hastane"] * 100
        if f < -5:
            m.append(("Tüketim azaldı:", f"Hastane toplam tüketimi karşılaştırma dönemine ({once_ad}) göre {tr_yuzde(f)} değişti."))
        elif f > 5:
            m.append(("Tüketim arttı:", f"Hastane toplam tüketimi karşılaştırma dönemine ({once_ad}) göre {tr_yuzde(f)} değişti; "
                                         "nedeninin incelenmesi önerilir."))
        else:
            m.append(("Tüketim benzer:", f"Hastane toplam tüketimi karşılaştırma dönemiyle ({once_ad}) benzer: {tr_yuzde(f)}."))
    else:
        m.append(("Karşılaştırma:", "Geçen yılın aynı dönemi için veri bulunmadığından karşılaştırma yapılamadı."))
    if s["gun"]:
        m.append(("Günlük ortalama:", f"{s['gun']} gün veri girildi; günlük ortalama {tr_sayi(s['hastane'] / s['gun'])} kWh."))
    if s["hastane"] > 0:
        m.append(("Soğutma payı:", f"Soğutmanın hastane toplamındaki payı {tr_yuzde(s['sogutma'] / s['hastane'] * 100, 1, False)}."))
        if s["kojen"] > 0:
            m.append(("Kojen katkısı:", f"Kojen üretiminin hastane toplamındaki payı {tr_yuzde(s['kojen'] / s['hastane'] * 100, 1, False)}."))
    if s.get("chiller_yuk"):
        from monthly_summary_report import _calculate_chiller_cop
        m.append(("Chiller COP:", f"Ortalama yük %{tr_sayi(s['chiller_yuk'], 1)} için hesaplanan COP "
                                  f"{tr_sayi(_calculate_chiller_cop(s['chiller_yuk']), 2)}."))
    if alan and alan > 0 and s["hastane"] > 0:
        m.append(("Metrekare:", f"Dönemde metrekare başına {tr_sayi(s['hastane'] / alan, 3)} kWh tüketildi."))
    if hvac:
        if hvac["kritik"] or hvac["uyari"]:
            m.append(("HVAC:", f"Dönem boyunca {hvac['kritik']} kritik sorun ve {hvac['uyari']} uyarı kaydedildi."))
        else:
            m.append(("HVAC:", "Dönem boyunca kritik sorun ya da uyarı kaydedilmedi."))
    return m
