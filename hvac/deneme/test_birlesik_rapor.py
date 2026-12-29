# -*- coding: utf-8 -*-
"""Aylık Birleşik Tasarruf Raporu (23.12.2026): chiller yükü kaydı ve bölümü, yük kuralları, eşit gün kıyası,
HVAC özetinin analiz geçmişinden gelmesi, veri notları, Türkçe sayı biçimi; sorun sayısının günün bütün
analizlerinden gelmesi, chiller / kazan bölümü (29.12.2026)."""
import csv as csvm
import json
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
import aylik_rapor as AR                                         # noqa: E402
import chiller_yuk as CY                                         # noqa: E402
import merkez_cihaz as MC                                        # noqa: E402
from kural_tanimlari import TASARRUF                             # noqa: E402
from monthly_report import analiz_ozet as AO                     # noqa: E402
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
AO.BURASI = AR.BURASI = kok = os.path.join(d, "kok")              # gerçek kayıtlara dokunulmaz
for _k in ("ayar", "veri/ahu_okuma_gecmis", "veri/ahu_analiz_gecmis", "veri/merkez_okuma_gecmis", AR.KLASOR):
    os.makedirs(os.path.join(kok, _k))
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

    # ── 6) Günün bütün analizleri ──
    def analiz(z, kritik=0, uyari=0, cihaz=(), ufleme=0):
        """Bir analizin iki dosyası; cihaz: [(ad, tip, önem, ΔT)] yalnız çalışanlar (program da öyle yazar)."""
        damga = z.strftime("%Y%m%d_%H%M")
        with open(os.path.join(kok, "veri", "ahu_okuma_gecmis", "ahu_bacnet_%s.csv" % damga), "w", newline="",
                  encoding="utf-8-sig") as f:
            csvm.writer(f).writerows([["Timestamp", "AHU_Adi", "Lokasyon", "Nokta_Tipi", "Deger", "Durum"],
                                      [damga, "S-1", "A", "Start/Stop", 1, "OK"]])
        with open(os.path.join(kok, "veri", "ahu_analiz_gecmis", "hvac_analysis_%s.csv" % damga), "w", newline="",
                  encoding="utf-8-sig") as f:
            w = csvm.writer(f)
            w.writerow(["Mahal", "Tip", "Ekipman", "Aksiyon", "Delta_T_C", "Durum", "Sidd\u0435\u0442", "Kural", "Set_C"])
            onem = ["CRITICAL"] * kritik + ["WARNING"] * uyari + ["OPTIMAL"]
            for i, x in enumerate(onem):
                w.writerow(["A", "AHU", "S-%d" % i, "", "", "", x, "NOT_COOLING" if i < ufleme else "", ""])
            for ad, tip, x, dt in cihaz:
                w.writerow(["A", tip, ad, "", dt, "", x, "", 7])

    with open(os.path.join(kok, "ayar", "bacnet_esleme.json"), "w", encoding="utf-8") as f:
        json.dump({"noktalar": {"CH-1 DURUM": "_ch_dur_1", "CH-2 DURUM": "_ch_dur_2", "KAZAN-1 DURUM": "_kaz_dur_1"}}, f)
    c("deneme cihazları eşlemeden gelir", list(MC.cihazlar(kok)) == ["CH-1", "CH-2", "Kazan-1"], MC.cihazlar(kok))
    c("süre: kesinti sayılmaz, son okuma aralık kadar", AO.sureler([bas + timedelta(minutes=x) for x in (0, 15, 30, 300, 315)])
      == [0.25] * 5 and AO.sureler([bas]) == [AO.TEK_OKUMA_SAAT] and AO.sureler([]) == [])
    CH, KZ = "Chiller", "Heat Exchanger"
    for i in range(96):                                           # 01.03: gündüz 12 saat 8 kritik, gece sorunsuz
        gunduz = 24 <= i < 72
        cih = [("CH-1", CH, "CRITICAL" if i < 36 else "WARNING", 4.0 if gunduz else 2.0)] if i >= 24 else []
        analiz(datetime(2026, 3, 1) + timedelta(minutes=15 * i), 8 if gunduz else 0, 4, cih + [("Kollektör", "Collector", "WARNING", 5)],
               ufleme=2)
    tb = AO.ay(2026, 3, bugun=date(2026, 3, 2))
    so = AO.sorunlar(tb)["2026-03-01"]
    c("günün bütün analizleri: kritik 12 saat 8, 12 saat 0 → 4 (+chiller 3 saat); üfleme sorunu ayrı",
      (so["Kapsam"], so["Kritik"], so["Ufleme"]) == (24.0, 4.12, 2.0) and abs(so["Uyari"] - 5.62) < 0.02, so)
    ci = AO.cihazlar(tb, 2026, 3)
    ch1, ch2 = ci["satirlar"][:2]
    c("chiller: çalışma saati, sorunlu süre, süreye göre ortalama ΔT",
      (ch1["saat"], ch1["kritik"], ch1["uyari"], round(ch1["oran"]), round(ch1["dt"], 2)) == (18.0, 3.0, 15.0, 75, 3.33), ch1)
    c("hiç çalışmayan chiller 0 saat, ΔT'si boş; kollektör cihaz sayılmaz",
      (ch2["saat"], ch2["dt"]) == (0.0, None) and [x["ad"] for x in ci["satirlar"]] == ["CH-1", "CH-2", "Kazan-1"])
    c("biten gün bir kez özetlenir: ham dosya silinse de kalır", [os.remove(os.path.join(kok, "veri", k, a))
      for k in ("ahu_okuma_gecmis", "ahu_analiz_gecmis") for a in os.listdir(os.path.join(kok, "veri", k))]
      and AO.sorunlar(AO.ay(2026, 3, bugun=date(2026, 3, 2))) == {"2026-03-01": so})
    for i in range(3):                                            # 03.03: 6 dakikalık kayıt tam gün sayılmaz
        analiz(datetime(2026, 3, 3, 20, 30) + timedelta(minutes=2 * i), 40)
    analiz(datetime(2026, 3, 11, 9), 40)                          # bugün: gün bitmedi
    c("bugün özetlenmez", set(AO.sorunlar(AO.ay(2026, 3, bugun=date(2026, 3, 11)))) == {"2026-03-01", "2026-03-03"})
    for k in ("ahu_okuma_gecmis/ahu_bacnet", "ahu_analiz_gecmis/hvac_analysis"):
        os.remove(os.path.join(kok, "veri", k + "_20260311_0900.csv"))
    # 14.49–14.57: kazan ΔT'si ters yazılmışken özetlenen gün, düzeltme gelince yeniden özetlenir
    hq = MC._esikler(kok)["TARGET_DT_HEAT_EXCHANGER"]
    for i in range(4):
        analiz(datetime(2026, 12, 24, 10) + timedelta(minutes=15 * i), 0, 0, [("Kazan-1", KZ, "WARNING", -hq)])
    dogru, MC.TERS_KAYIT = MC.TERS_KAYIT, ("9", "0")              # düzeltmeden önceki özet
    eski = AO.cihazlar(AO.ay(2026, 12, bugun=date(2026, 12, 25)), 2026, 12)["satirlar"][-1]
    MC.TERS_KAYIT = dogru
    __import__("santral_grafik")._ONBELLEK.clear()                # yama sonrası portal yeniden başlar
    tb = AO.ay(2026, 12, bugun=date(2026, 12, 25))
    yeni = AO.cihazlar(tb, 2026, 12)["satirlar"][-1]
    c("ters kaydedilmiş kazan günü yeniden özetlenir", (eski["dt"], eski["uyari"]) == (-hq, 1.0) and (yeni["dt"], yeni["uyari"], yeni["saat"])
      == (hq, 0.0, 1.0) and AO.sorunlar(tb)["2026-12-24"]["Uyari"] == 0 and list(tb["Tarih"]).count("2026-12-24") == 4, (eski, yeni))
    for k in ("ahu_okuma_gecmis", "ahu_analiz_gecmis"):
        for a in os.listdir(os.path.join(kok, "veri", k)):
            if "_20261224_" in a:
                os.remove(os.path.join(kok, "veri", k, a))
    c("diğer günlerin özeti korunur", set(AO.sorunlar(AO.ay(2026, 3, bugun=date(2026, 3, 11)))) == {"2026-03-01", "2026-03-03"})
    s = m.merge_monthly_data(2026, 3)["summary"]                  # 02.03 yalnız geçmiş dosyasında (8 kritik)
    c("aylık ortalama analiz saatine göre; ham kaydı olmayan gün son analizden",
      s["total_critical_issues"] == round((24 * 4.12 + 24 * 8 + 0.1 * 40) / 48.1, 1)
      and (s["sorun_yontem"], s["sorun_gun_boyu"], s["sorun_gun"]) == ("karisik", 2, 3), s)
    k = YearOverYearAnalyzer(m).compare_month(2026, 3)
    c("hesabı farklı iki yıl kıyaslanmaz", k["comparisons"]["total_critical_issues"]["previous"] is None
      and k["comparisons"]["total_critical_issues"]["status"] == "no_data")
    nt = [x["kod"] for x in B.veri_notlari_kodlu(pd.DataFrame(), k)[0]]
    c("not: eksik günler söylenir; eski rapor yoksa hesap notu yok", nt == ["AY_EKSIK", "SORUN_KAYNAK"], nt)
    with open(AR.dosyalar(2026, 2)[1], "w", encoding="utf-8") as f:
        json.dump({"santral": {"kritik": 5.0}}, f)
    nt = {x["kod"]: x for x in B.veri_notlari_kodlu(pd.DataFrame(), k)[0]}
    c("not: önceki ayın raporu eski hesaplaysa söylenir, sorun sayılmaz",
      "tek başına sorunların arttığını göstermez" in nt["SORUN_YONTEM"]["metin"] and nt["SORUN_YONTEM"]["onem"] is None, nt)
    with open(AR.dosyalar(2026, 2)[1], "w", encoding="utf-8") as f:
        json.dump({"santral": {"kritik": 5.0, "yontem": "gun_boyu"}}, f)
    c("not: önceki rapor da yeni hesaplaysa kalkar",
      "SORUN_YONTEM" not in [x["kod"] for x in B.veri_notlari_kodlu(pd.DataFrame(), k)[0]])

    # ── 7) Su sıcaklığı ve rapor bölümü ──
    c("su kaydı yokken su sütunu yok", len(AO.tablo_satirlari(ci)[0]) == 6 and "Su sıcaklıkları 0" not in AO.kaynak_metni(ci))
    with open(os.path.join(kok, MC.KLASOR, "2026-03.csv"), "w", newline="", encoding="utf-8") as f:
        w = csvm.writer(f)
        w.writerow(MC.BASLIK)
        for i in range(96):                                       # 05.03: CH-1 ilk 6 saat çalışır; duruyorken su ısınır
            z = datetime(2026, 3, 5) + timedelta(minutes=15 * i)
            analiz(z, 0, 0, [("CH-1", CH, "OPTIMAL", 3.0)] if i < 24 else [])
            w.writerow([z.strftime("%Y-%m-%d %H:%M"), "CH-1", int(i < 24), 60 if i < 24 else 0, 12 if i < 24 else 20,
                        7.5 if i < 24 else 20, 7])
            if i < 48:                                            # kazanın okuması öğlen kesildi
                w.writerow([z.strftime("%Y-%m-%d %H:%M"), "Kazan-1", 1, "", 50, 60, ""])
    ci = AO.cihazlar(AO.ay(2026, 3, bugun=date(2026, 3, 11)), 2026, 3)
    ch1, kz = ci["satirlar"][0], ci["satirlar"][2]
    c("su sıcaklığı yalnız çalışırken ölçülenden", (ch1["giris"], ch1["cikis"], ch1["saat"]) == (12.0, 7.5, 24.0), ch1)
    c("okunamayan saat çalışmaya da durmaya da sayılmaz", (kz["saat"], kz["giris"], kz["cikis"]) == (12.0, 50.0, 60.0)
      and abs(kz["kapsam"] - 36.1) < 0.01 and kz["dt"] == 10.0, kz)
    bs, sat = AO.tablo_satirlari(ci)
    c("tablo: su sütunları gelir, durmuş cihaz '—'", bs[-1] == "Çıkış suyu (°C)" and sat[0][-2:] == ["12,0", "7,5"]
      and sat[1][3:] == ["—"] * 5 and sat[0][:3] == ["CH-1", "24,0", "%50"], sat)
    km = AO.kaynak_metni(ci)
    c("açıklama: eksik saat ve su kaydının başladığı gün", "744 saatinin 48 saatinde" in km and "05.03.2026 tarihinden beri" in km, km)
    r = B.hazirla(2026, 3, en, tahmin, merger=m, motor=motor)
    ur = MonthlyReportPDFGenerator()
    pdf = ur.generate(2026, 3, r["veri"], r["kiyas"], r["oneriler"], forecast_data=r["tahmin"], chiller=b,
                      cihazlar=r["cihazlar"], veri_notlari=r["notlar"])
    c("PDF: chiller ve kazan bölümü eklenir", r["cihazlar"] and pdf[:4] == b"%PDF" and ur.bolum_no == 5, ur.bolum_no)
    c("cihazı olmayan lokasyonda bölüm yok", AO.cihazlar(AO.ay(2025, 3), 2025, 3) is None and B.cihaz_bolumu(2025, 3) is None)
finally:
    CY.yollar.yol, CY.kurulu_adet = _eski_yol, _eski_adet

print(f"{gecti}/{gecti + basarisiz} PASS")
sys.exit(1 if basarisiz else 0)
