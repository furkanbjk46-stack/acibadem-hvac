"""Kurumsal PDF görünümü (monthly_report/kurumsal_pdf + Aylık Birleşik Tasarruf Raporu) testleri.
python test_kurumsal_pdf.py"""
import os
import sys
import tempfile

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)

from monthly_report import kurumsal_pdf as K                       # noqa: E402
from monthly_report import pdf_generator as G                      # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ayrinti=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        kaldi += 1
        print("FAIL", ad, ayrinti)


# Sayı biçimi (Türkçe)
c("binlik nokta, ondalık virgül", K.tr_sayi(1851847) == "1.851.847" and K.tr_sayi(1793137, 1) == "1.793.137,0")
c("yüzde işaretli", K.tr_yuzde(3.27) == "+%3,3" and K.tr_yuzde(-26.77) == "-%26,8" and K.tr_yuzde(None) == "—")
c("Türkçe büyük harf", K.tr_buyuk("Acıbadem Hastanesi · Öneri") == "ACIBADEM HASTANESİ · ÖNERİ")
c("emoji temizlenir, Türkçe/simge kalır", K.temizle("⚠️ Verimlilik → %12 °C ≥ ş") == "Verimlilik → %12 °C ≥ ş")

# Kural mesajı ayrıştırma
govde, aks = G._oneri_parcala(
    "⚠️ Verimlilik Kaybı Tespit Edildi!\n\n📊 Karşılaştırma: Aynı dış hava koşullarında %12 daha fazla!\n"
    "(Bu yıl: 1 | Geçen yıl: 2)\n\n🔍 OLASI SEBEPLER VE ÖNERİLER:\n🔧 Pompa basınçlarını kontrol edin.\n"
    "🌡️ Gidiş suyu setini optimize edin")
c("mesaj: başlık satırı atılır, gövde ve aksiyon ayrılır",
  govde.startswith("Aynı dış hava") and "OLASI" not in govde and aks.startswith("Pompa") and aks.endswith("edin."),
  (govde, aks))
govde, aks = G._oneri_parcala("Chiller set düşürülmüş.\nGeçen yıl: 7 → Bu yıl: 6\nÖNERİ: Seti 7'ye yükseltin.")
c("mesaj: 'ÖNERİ:' satırı aksiyon olur", aks == "Seti 7'ye yükseltin." and "Geçen yıl" in govde, (govde, aks))
c("tasarruf aralığı", G._tasarruf_araligi("5-10%") == "%5–10" and G._tasarruf_araligi("3%") == "%3")
c("madde başı kalın kısım", G._kalin_bas("Aynı gün yüksek: 88 gün")[0] == "Aynı gün yüksek:"
  and G._kalin_bas("Pazar tüketimi -%10.")[0] is None)

# Yazı tipi: Windows fontu yoksa programla gelen DejaVu'ya düşer (lokasyon PC'si)
eski = os.environ.get("WINDIR")
os.environ["WINDIR"] = os.path.join(tempfile.mkdtemp(), "yok")
try:
    p = K.KurumsalPDF("deneme")
    c("Segoe UI / Georgia yoksa DejaVu kullanılır", p.G == "dejavu" and p.B == "dejavu", (p.G, p.B))
finally:
    if eski is None:
        os.environ.pop("WINDIR", None)
    else:
        os.environ["WINDIR"] = eski

# Tam rapor: boş veriyle ve dolu veriyle üretilir
gen = G.MonthlyReportPDFGenerator()
pdf = gen.generate(2026, 10, {"summary": {}}, {}, [])
c("boş veriyle PDF üretilir", isinstance(pdf, bytes) and pdf[:4] == b"%PDF" and len(pdf) > 1000)

fc = {"yearly_summary": [{"year": 2025, "days": 365, "total_kwh": 2.3e7, "grid_kwh": 9e6, "chiller_kwh": 1.7e6,
                          "kwh_per_m2": 217.9},
                         {"year": 2026, "days": 300, "total_kwh": 2.1e7, "grid_kwh": 1.3e7, "chiller_kwh": 1.6e6,
                          "kwh_per_m2": 200.0}],
      "monthly_forecast": [{"month": a, "month_name": "x", "forecast_total": 1.8e6 + a * 1e4,
                            "actual_total": 1.8e6 if a <= 11 else 4e5, "is_partial": a == 12,
                            "deviation_total_pct": 1.2} for a in range(1, 13)],
      "savings": {"year": 2026, "expected_total": 2.3e7, "curr_total": 2.1e7, "savings_total_kwh": 2e6,
                  "savings_total_pct": 8.7, "savings_grid_kwh": -1e6, "savings_grid_pct": -10.0},
      "building_area": 106000, "yontem_notu": "Tahmin: günlük model."}
alis = {"pencere": ["01.12.2025", "30.11.2026"], "gun": 365,
        "ritim": [{"Ölçüt": "Kazan doğalgazı (m³/gün)", "Hafta içi": "1.674", "Cumartesi": "1.792",
                   "Pazar": "1.960", "Bayram/tatil": "3.143"}],
        "aliskanliklar": ["Aynı gün ısıtma ve soğutma yüksek: 88 gün."],
        "gun_ici": ["Gün içi santral verisi: 28.10.2026 – 29.11.2026 (11 gün).", "Vana: günde 1,1 saat."],
        "bulgular": [{"durum": "Öneri", "baslik": "Gece çalışma", "kanit": "26 santral", "oneri": "Program tanımlayın",
                      "kayit_durum": "Uygulandı — ölçülemedi"}],
        "sonuclar": [{"Öneri": "Set", "Uygulama": "23.11.2026", "Tahmin edilen": "-", "Sonuç": "Ölçülemez."}],
        "kalite": ["[KIRILMA 2024→2025] Yaz soğutması düştü."], "ogrenme": ["Eşik %17."]}
recs = [{"name": "Enerji Verimlilik İndeksi Düşmüş", "severity": "WARNING", "savings_potential": "5-10%",
         "message": "⚠️ Kayıp!\n📊 Karşılaştırma: %12 fazla.\n🔍 OLASI SEBEPLER VE ÖNERİLER:\nPompayı kontrol edin."}]
gen = G.MonthlyReportPDFGenerator()
pdf = gen.generate(2026, 11, {"summary": {"total_hospital_consumption": 1.85e6, "total_cooling_consumption": 1.1e5}},
                   {"comparisons": {"total_gas": {"current": 1, "previous": 2, "change_percent": -50,
                                                  "status": "positive", "label": "Doğalgaz", "unit": "m³"}}},
                   recs, forecast_data=fc, aliskanlik=alis)
c("dolu veriyle PDF üretilir (4 bölüm)", isinstance(pdf, bytes) and len(pdf) > 5000 and gen.pdf.pages_count >= 2,
  gen.pdf.pages_count)
c("sayfa altı 'Sayfa x / y' ve dönem", "Kasım 2026" in gen.pdf.alt_bilgi)

kod = open(os.path.join(BURASI, "monthly_report", "kurumsal_pdf.py"), encoding="utf-8").read()
c("grafik dış kütüphane kullanmaz (matplotlib / kaleido / plotly yok)",
  all(k not in kod for k in ("import matplotlib", "import kaleido", "import plotly", "from matplotlib",
                             "from plotly")))
c("font dosyası yamayla gönderilmez: Windows fontu ya da programın fonts/ klasörü",
  "segoeui.ttf" in kod and "DejaVuSans.ttf" in kod and "WINDIR" in kod)

# ── Günlük / aylık / PDF Rapor sekmesi (10.12.2026) ──
from datetime import date                                          # noqa: E402
import pandas as pd                                                # noqa: E402
from monthly_report import enerji_donem_pdf as E                   # noqa: E402
import monthly_summary_report as MR                                # noqa: E402
import daily_report as DR                                          # noqa: E402

kk = K.kiyas_karti("Şebeke", 110, 100, "kWh", once_etiket="Kasım 2025")
c("kıyas kartı: artış kırmızı, geçen dönem altta", kk["vurgu"] == "+%10,0" and kk["vurgu_renk"] == K.KIRMIZI
  and kk["alt"] == "Kasım 2025: 100", kk)
c("kıyas kartı: derece farkı, önceki yoksa '—'",
  K.kiyas_karti("Dış", 12.4, 10.4, "°C", 1, "notr", "x", derece=True)["vurgu"] == "+2,0 °C"
  and K.kiyas_karti("Su", 5, None, "m³", once_etiket="x")["alt"] == "x: —")

gunler = pd.date_range("2025-11-01", "2026-11-30").date
veri = pd.DataFrame({"Tarih": gunler, "Toplam_Hastane_Tuketim_kWh": 60000.0, "Sebeke_Tuketim_kWh": 20000.0,
                     "Kojen_Uretim_kWh": 40000.0, "Toplam_Sogutma_Tuketim_kWh": 4000.0, "MCC_Tuketim_kWh": 10000.0,
                     "Kojen_Dogalgaz_m3": 8000.0, "Kazan_Dogalgaz_m3": 300.0, "Su_Tuketimi_m3": 400.0,
                     "Dis_Hava_Sicakligi_C": 12.0})
b = E.donem_raporu_pdf(veri, date(2026, 11, 1), date(2026, 12, 1), alan=1000.0)
c("aylık rapor üretilir (veri, HVAC'sız)", b[:4] == b"%PDF" and len(b) > 5000)
c("boş veriyle aylık rapor çökmez", E.donem_raporu_pdf(pd.DataFrame(), date(2026, 11, 1), date(2026, 12, 1))[:4] == b"%PDF")
c("özel aralık (3 ay) aylık gruplu grafikle üretilir",
  E.donem_raporu_pdf(veri, date(2026, 5, 15), date(2026, 8, 20))[:4] == b"%PDF")

# Otomatik aylık rapor ile PDF Rapor sekmesi aynı üreticiyi aynı girdilerle çağırır
_eski = (MR.load_energy_data, MR.load_hvac_history, MR.load_building_area)
MR.load_energy_data, MR.load_hvac_history, MR.load_building_area = (lambda: veri), (lambda: pd.DataFrame()), (lambda: 1000.0)
otomatik = MR.rapor_bytes(2026, 11)
sekme = MR.donem_bytes(date(2026, 11, 1), date(2026, 12, 1))
MR.load_energy_data, MR.load_hvac_history, MR.load_building_area = _eski
c("otomatik aylık rapor = PDF Rapor sekmesi (oluşturma saati hariç)", len(otomatik) == len(sekme))
portal = open(os.path.join(BURASI, "app_portal.py"), encoding="utf-8").read()
c("PDF Rapor sekmesi ortak üreticiyi çağırır, eski üretici kalktı",
  "donem_bytes" in portal and "def generate_pdf_report" not in portal)

g = DR.DailyReportGenerator.__new__(DR.DailyReportGenerator)
gb = g.rapor_bytes(date(2026, 11, 30), df=veri, hvac_df=pd.DataFrame(), building_area=1000.0, bakim_notu=None)
c("günlük rapor üretilir", gb[:4] == b"%PDF" and len(gb) > 5000)
c("günlük rapor veri yokken çökmez",
  g.rapor_bytes(date(2020, 1, 1), df=pd.DataFrame(), hvac_df=pd.DataFrame(), building_area=0, bakim_notu=None)[:4] == b"%PDF")
for ad in ("daily_report.py", "monthly_summary_report.py", os.path.join("monthly_report", "enerji_donem_pdf.py")):
    kd = open(os.path.join(BURASI, ad), encoding="utf-8").read()
    c(f"{ad}: matplotlib / plotly kullanmaz",
      all(k not in kd for k in ("import matplotlib", "import plotly", "from matplotlib", "from plotly")))

# ── AHU alarm tekrar raporu (10.12.2026) ──
from monthly_report import ahu_alarm_pdf as AP                     # noqa: E402
c("kural kodları talimat rehberinden adlandırılır",
  len(AP.kural_adlari()) > 20 and AP._kural("FAN_BASMIYOR").endswith("(FAN_CALISMIYOR)")
  and AP._kural("YOK_BOYLE") == "YOK_BOYLE", AP._kural("FAN_BASMIYOR"))
_al = pd.DataFrame([{"Mahal": "MAS-1", "Ekipman": "Ahu-1", "Kural": "FAN_BASMIYOR", "Gun_Sayisi": 9,
                     "Ilk_Gorulme": "2026-11-02", "Son_Gorulme": "2026-11-20", "Durum": AP.ARIZA},
                    {"Mahal": None, "Ekipman": "Ahu-2", "Kural": "NOT_HEATING", "Gun_Sayisi": 1,
                     "Ilk_Gorulme": "2026-11-05", "Son_Gorulme": "2026-11-05", "Durum": "Takip ediliyor"}])
c("alarm raporu dolu veriyle üretilir", AP.rapor_bytes(2026, 11, _al)[:4] == b"%PDF")
c("alarm raporu boş ayda üretilir", AP.rapor_bytes(2026, 11, _al.iloc[0:0])[:4] == b"%PDF")

print("\n%d/%d PASS" % (gecti, gecti + kaldi))
sys.exit(1 if kaldi else 0)
