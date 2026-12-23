# -*- coding: utf-8 -*-
"""Aylık Birleşik Tasarruf Raporu (23.12.2026): chiller yükü kaydı ve bölümü, yük kuralları, eşit gün kıyası,
HVAC özetinin analiz geçmişinden gelmesi, veri notları, Türkçe sayı biçimi."""
import logging
import os
import sys
import tempfile
from datetime import date, datetime, timedelta

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
logging.disable(logging.CRITICAL)
import pandas as pd                                              # noqa: E402
import chiller_yuk as CY                                         # noqa: E402
from kural_tanimlari import TASARRUF                             # noqa: E402
from monthly_report import birlesik as B                         # noqa: E402
from monthly_report import savings_engine as SE                  # noqa: E402
from monthly_report.data_merger import UnifiedDataMerger         # noqa: E402
from monthly_report.hvac_history import HVACHistoryManager       # noqa: E402
from monthly_report.pdf_generator import MonthlyReportPDFGenerator  # noqa: E402
from monthly_report.yoy_analyzer import YearOverYearAnalyzer     # noqa: E402
from tuketim_tahmin import portal_ozet as PO                     # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, " ", str(ek)[:400])


d = tempfile.mkdtemp(prefix="birlesik_")
yuk_klasor = os.path.join(d, "yuk")
_eski_yol, _eski_adet = CY.yollar.yol, CY.kurulu_adet
CY.yollar.yol = lambda g, b=None: yuk_klasor if g == CY.KLASOR else _eski_yol(g, b)
CY.kurulu_adet = lambda: 5
UST = TASARRUF["CHILLER_YUK_YUKSEK"]["sinir"]
ALT = TASARRUF["CHILLER_YUK_DUSUK"]["sinir"]
try:
    # ── 1) Kayıt ──
    esleme = {"CH-1 DURUM BILGISI": "_ch_dur_1", "CH-1 CALISMA YUZDELIK": "_ch_yuz_1", "CH-2 DURUM BILGISI": "_ch_dur_2",
              "CH-2 CALISMA YUZDELIK": "_ch_yuz_2", "CH-3 CALISMA YUZDELIK": "_ch_yuz_3", "Dis Hava": "Dis_Hava_Sicakligi_C"}
    canli = {"CH-1 DURUM BILGISI": 1.0, "CH-1 CALISMA YUZDELIK": 62.04, "CH-2 DURUM BILGISI": 0.0,
             "CH-2 CALISMA YUZDELIK": 40.0, "CH-3 CALISMA YUZDELIK": 0.0}
    c("kayıt: yalnız çalışan chiller, yükü 0 olan yok", CY.okumadan(canli, esleme) == {1: 62.0}, CY.okumadan(canli, esleme))
    c("kayıt: canlı okuma yoksa yazılmaz (sabah dosyası tekrarlanmaz)", CY.kaydet(None, esleme=esleme) == 0
      and not os.path.exists(yuk_klasor))
    c("kayıt: chiller noktası olmayan lokasyonda sessiz", CY.kaydet({"X": 1.0}, esleme={"X": "Y"}) == 0)
    bas = datetime(2026, 12, 5)
    for i in range(24 * 6):                                       # 05.12: 10 dakikada bir, 2 chiller
        t = bas + timedelta(minutes=10 * i)
        y = 90.0 if t.hour in (13, 14, 15) else 5.0 if (t.hour, t.minute) == (6, 0) else 60.0
        CY.kaydet({"CH-1 CALISMA YUZDELIK": y, "CH-2 CALISMA YUZDELIK": y}, t, esleme=esleme)
    for s in range(3):                                            # 06.12: yalnız 3 saat kayıt → sabah okuması geçerli
        CY.kaydet({"CH-1 CALISMA YUZDELIK": 99.0}, datetime(2026, 12, 6, s), esleme=esleme)
    satir = open(os.path.join(yuk_klasor, "2026-12.csv"), encoding="utf-8").read().splitlines()
    c("kayıt: ayın dosyası, tek başlık", satir[0] == "Zaman,Chiller,Yuk" and len(satir) == 1 + 288 + 3, len(satir))
    df = pd.DataFrame({"Tarih": ["2026-12-05", "2026-12-06", "2026-12-07", "2026-12-08"],
                       "Chiller_Load_Percent": [55.0, 35.0, None, 0.0], "Chiller_Adet": [2, 2, 2, 0]})
    g = CY.gunluk(df)
    c("yeterli kaydı olan gün gün boyu okumadan, diğeri sabah okumasından",
      [(x["tarih"].day, x["kaynak"]) for x in g] == [(5, "surekli"), (6, "sabah")], g)
    c("min / max saatlik ortalamadan: kalkıştaki %5 günün en düşüğü sayılmaz",
      g[0]["max"] == 90.0 and 50 < g[0]["min"] < 60 and g[0]["adet"] == 2, g[0])
    o = CY.ozet(g)
    c("özet: en düşük / en yüksek ve tarihleri", (o["min"], o["min_tarih"].day, o["max"], o["max_tarih"].day,
                                                  o["surekli_gun"]) == (35.0, 6, 90.0, 5, 1), o)
    c("COP programdaki eğriden", CY.cop(50) == 7.98 and abs(CY.cop(85) - 6.05) < 1e-9)
    c("son aylar: yükü olmayan ay atlanır", [(a["yil"], a["ay"]) for a in CY.aylar(df, 2026, 12)] == [(2026, 12)])
    c("yük sütunu olmayan lokasyon", CY.gunluk(pd.DataFrame({"Tarih": ["2026-01-05"]})) == []
      and B.chiller_bolumu(pd.DataFrame({"Tarih": ["2026-01-05"]}), 2026, 1) is None)

    # ── 2) Yük kuralları ──
    motor = SE.SavingsRecommendationEngine(training_data_path=os.path.join(d, "egitim.json"))

    def kural(yuk, adet, kod):
        x = pd.DataFrame({"Tarih": ["2026-03-%02d" % (i + 1) for i in range(len(yuk))], "Chiller_Load_Percent": yuk,
                          "Chiller_Adet": adet})
        return next((r for r in motor.gunluk_oneriler(x) if r["rule_id"] == kod), None)

    ust, alt = UST["YUK_UST"], ALT["YUK_ALT"]
    n = int(ALT["CHILLER_ADET"])
    y = kural([ust, ust + 5, 60], [2, 2, 2], "CHILLER_YUK_YUKSEK")
    c("yüksek yük: sınırın kendisi sayılmaz, bir chiller daha önerilir",
      y and " 1 gün" in y["message"] and "02.03.2026" in y["message"] and "bir chiller daha" in y["message"]
      and "3 chiller" in y["message"], y)
    c("yüksek yük: bütün chiller'lar çalışıyorsa 'bir tane daha' denmez",
      "hepsi çalışıyordu" in kural([ust + 5], [5], "CHILLER_YUK_YUKSEK")["message"])
    c("yüksek yük: sınır altında öneri yok", kural([ust, 60], [2, 2], "CHILLER_YUK_YUKSEK") is None)
    z = kural([alt, alt - 5, alt - 20], [n, n, n - 1], "CHILLER_YUK_DUSUK")
    c("düşük yük: yalnız yeterli sayıda chiller çalışırken", z and " 1 gün" in z["message"] and "kapatmayı" in z["message"], z)
    c("düşük yük: tek chiller düşük yükteyse öneri yok", kural([alt - 20], [n - 1], "CHILLER_YUK_DUSUK") is None)
    c("sürekli kayıt: SURE_SAAT dolmadan sayılmaz",
      len(CY.sinir_disi(g, lambda a, b: a > 80, 3)) == 1 and not CY.sinir_disi(g, lambda a, b: a > 80, 4))
    p = CY.paylasim(85, 2, 3)
    c("paylaşım: 2×%85 → 3×%57, COP 6,05 → 7,67", round(p["yeni_yuk"]) == 57 and "6,05 yerine 7,67" in CY.paylasim_metni(p), p)
    c("paylaşım: kazanç yoksa öyle yazar", "kazanç beklenmez" in CY.paylasim_metni(CY.paylasim(39, 2, 1)))

    # ── 3) HVAC özeti analiz geçmişinden; mod vanadan ──
    h = HVACHistoryManager.__new__(HVACHistoryManager)
    oz = h._calculate_summary(date(2026, 3, 1), [
        {"Type": "AHU", "Mode": "", "Cool Valve (%)": 40, "Heat Valve (%)": 0, "Severity": "CRITICAL"},
        {"Type": "AHU", "Mode": "AUTO", "Cool Valve (%)": 0, "Heat Valve (%)": 60, "Severity": "WARNING"},
        {"Type": "AHU", "Mode": "HEATING", "Cool Valve (%)": 40, "Heat Valve (%)": 0, "Severity": "OPTIMAL"},
        {"Type": "AHU", "Mode": "", "Cool Valve (%)": 0, "Heat Valve (%)": 0, "Severity": "OPTIMAL"}], "")
    c("mod: BMS vermiyorsa açık vanadan, veriyorsa kendisi", (oz["Sogutma_Modu_Adet"], oz["Isitma_Modu_Adet"]) == (1, 2), oz)
    gec = pd.DataFrame({"Tarih": ["2026-03-01", "2026-03-02"], "Toplam_AHU": [50, 54], "Ort_Delta_T": [2.0, 2.0],
                        "Kritik_Sorun_Adet": [5, 8], "Uyari_Adet": [9, 9], "SAT_Sorun_Adet": [6, 8],
                        "Sogutma_Modu_Yuzde": [0.0, 0.0], "Isitma_Modu_Yuzde": [0.0, 0.0],
                        "AHU_Sogutma_Kapasite": [None, None]})
    h.load_history = lambda: gec
    csv = os.path.join(d, "enerji.csv")
    gunler = pd.date_range("2025-01-01", "2026-03-10")
    en = pd.DataFrame({"Tarih": gunler.strftime("%Y-%m-%d"), "Toplam_Hastane_Tuketim_kWh": 1000.0,
                       "Sebeke_Tuketim_kWh": 400.0, "Kojen_Uretim_kWh": 600.0, "Kojen_Dogalgaz_m3": 150.0,
                       "Su_Tuketimi_m3": 10.0, "Toplam_Sogutma_Tuketim_kWh": 100.0, "Dis_Hava_Sicakligi_C": 15.0})
    en.loc[len(en)] = {"Tarih": "2026-03-11", "Dis_Hava_Sicakligi_C": 12.0}       # bugün: tüketim henüz girilmedi
    en.to_csv(csv, index=False)
    m = UnifiedDataMerger(energy_csv_path=csv)
    m.hvac_history = h
    s = m.merge_monthly_data(2026, 3)["summary"]
    c("HVAC özeti: günlük ortalama (aynı sorun her gün yeniden sayılmaz)",
      (s["total_ahu_analyzed"], s["total_critical_issues"], s["total_warning_issues"], s["sat_issues_daily"])
      == (52, 6.5, 9.0, 7.0), s)
    c("mod bilinmiyorsa %0 değil boş", s["cooling_mode_percentage"] is None)
    c("santralin hava ΔT'si su ΔT'si sayılmaz", s["avg_delta_t"] is None and s["hvac_avg_delta_t"] == 2.0)
    c("kWh/°C verimlilik indeksi kalktı", "efficiency_index" not in s)

    # ── 4) Yarım ay ve eşit gün ──
    k = YearOverYearAnalyzer(m).compare_month(2026, 3)
    c("yarım ay geçen yılın aynı günleriyle", k["kismi_gun"] == 10
      and k["comparisons"]["total_hospital_consumption"]["change_percent"] == 0, k["comparisons"]["total_hospital_consumption"])
    c("biten ay tam ayla", YearOverYearAnalyzer(m).compare_month(2026, 2)["kismi_gun"] is None)
    t = PO.tasarruf(en, 2026, 3)
    c("yıl kıyası aynı günlerle: eşit tüketimde tasarruf 0", t["ortak_gun"] == 69 and t["savings_total_kwh"] == 0
      and t["son_gun"] == "10.03", t)
    c("yıl kıyası: rapor ayından sonrası girmez", PO.tasarruf(en, 2026, 2)["ortak_gun"] == 59)
    c("yıl kıyası: önceki yıl yoksa boş", PO.tasarruf(en, 2025, 3) == {})

    # ── 5) Akış, notlar, metin ──
    tahmin = {"monthly_forecast": [{"month": 3, "deviation_total_pct": 12.5, "forecast_total": 1e6, "actual_total": 1.125e6}],
              "yearly_summary": []}
    r = B.hazirla(2026, 3, en, tahmin, merger=m, motor=motor)
    ids = [x["rule_id"] for x in r["oneriler"]]
    c("beklenenin üstünde tüketim modelden, sayılar Türkçe", "EFFICIENCY_INDEX_DROP" in ids and "1.125.000 kWh" in
      next(x["message"] for x in r["oneriler"] if x["rule_id"] == "EFFICIENCY_INDEX_DROP"), ids)
    c("üfleme sorunu kuralı artık veriyi alıyor", ("SAT_OPTIMIZATION" in ids)
      == (7.0 > TASARRUF["SAT_OPTIMIZATION"]["sinir"]["SORUN_ADET"]), ids)
    c("hava ΔT'siyle 'su ΔT düşük' denmez", "LOW_DELTA_T" not in ids)
    c("öneriler önem sırasında", [x["severity"] for x in r["oneriler"]]
      == sorted((x["severity"] for x in r["oneriler"]), key=["CRITICAL", "WARNING", "INFO"].index))
    c("temiz kayıtta yalnız yarım ay notu", len(r["notlar"]) == 1 and "ilk 10 gün" in r["notlar"][0], r["notlar"])
    boz = en[en["Tarih"].str.startswith("2026-03")].copy()
    boz["Kojen_Dogalgaz_m3"] = [0.0] * 3 + [110.0] * 8
    boz["Su_Tuketimi_m3"] = 0.0
    nt = " ".join(B.veri_notlari(boz, {}))
    c("not: gaz 0 günler, inandırıcı olmayan kWh/m³, su girilmemiş",
      "3 gününde 0 ya da boş" in nt and "5,45 kWh" in nt and "10 günün 10 gününde" in nt, nt)
    kz = {"previous_summary": {"total_boiler_gas": 39871.0}}
    c("not: kazan gazı hiç kaydedilmemişse azalma tasarruf sayılmaz",
      any("geçen yıl 39.871 m³" in x for x in B.veri_notlari(en[en["Tarih"].str.startswith("2026-03")], kz)))
    c("not: iki yılda da kazan çalışmadıysa not yok", not any("Kazan" in x for x in B.veri_notlari(
        en[en["Tarih"].str.startswith("2026-03")], {"previous_summary": {"total_boiler_gas": 0}})))
    c("metin: 1234.5 → 1.234,5; metindeki noktaya dokunmaz",
      SE.metin_yaz("v1.2 {a:,.1f} {b} {c:.0f}", {"a": 1234.5, "b": "x.y", "c": 7}) == "v1.2 1.234,5 x.y 7")
    alis = {"bulgular": [{"kod": "SET_DIS_HAVA", "kanit": "K.", "baslik": "b", "oneri": "o"}]}
    tek = B.set_onerisini_birlestir([{"rule_id": "CHILLER_SET_DIS_HAVA", "message": "M"}, {"rule_id": "X"}], alis)
    c("chiller seti tek madde: aylık değer bulguya eklenir", [x["rule_id"] for x in tek] == ["X"]
      and alis["bulgular"][0]["kanit"] == "K. Rapor ayı: M")
    c("bulgu yoksa aylık öneri kalır", len(B.set_onerisini_birlestir([{"rule_id": "CHILLER_SET_DIS_HAVA", "message": "M"}], None)) == 1)
    b = B.chiller_bolumu(df, 2026, 12)
    c("rapor bölümü: sınır dışı günler", (b["ust_gun"], b["alt_gun"]) == (1, 1), b)
    c("kaynak cümlesi okumanın türünü söyler", "1 gününde gün boyu" in B.chiller_kaynak_metni(b["ozet"])
      and "ölçüm değildir" in B.chiller_kaynak_metni(b["ozet"]))
    ur = MonthlyReportPDFGenerator()
    pdf = ur.generate(2026, 3, r["veri"], r["kiyas"], r["oneriler"], forecast_data=r["tahmin"], chiller=b,
                      veri_notlari=r["notlar"])
    c("PDF üretilir, bölüm numaraları ardışık", pdf[:4] == b"%PDF" and ur.bolum_no == 4, ur.bolum_no)
finally:
    CY.yollar.yol, CY.kurulu_adet = _eski_yol, _eski_adet

print(f"{gecti}/{gecti + basarisiz} PASS")
sys.exit(1 if basarisiz else 0)
