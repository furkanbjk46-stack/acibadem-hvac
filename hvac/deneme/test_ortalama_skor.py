# -*- coding: utf-8 -*-
"""Ortalama risk skoru (22.12.2026): ekran, analiz sonucu ve günlük rapor aynı hesabı kullanır.
Analiz dışı satırlar (atlanan, bekleme, bakım, sensör arızası, fan basmıyor) ortalamaya katılmaz;
ortalama geçmiş dosyasına Ort_Skor olarak yazılır ve günlük rapor onu okur."""
import os
import re
import sys
import tempfile
from datetime import date

import pandas as pd

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
from monthly_report import hvac_history as H  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, " ", ek)


def satir(skor, kural="IN_BAND", durum="OPTIMAL", atlama="", tip="AHU"):
    return {"Name": "S", "Type": tip, "Score": skor, "Rule": kural, "Status": durum,
            "Atlama Nedeni": atlama, "Severity": "OPTIMAL"}


SATIRLAR = [
    satir(8.0, "NOT_COOLING", "CRITICAL"),
    satir(5.0, "LOW_DT", "WARNING"),
    satir(2.0),
    satir(0.0, "SKIP_KAPALI", "ANALIZ_DISI"),
    satir(0.0, "STANDBY", "STANDBY"),
    satir(0.0, "IN_BAND", "MAINTENANCE"),
    satir(0.0, "SENSOR_FAULT", "SENSOR_FAULT"),
    satir(0.0, "FAN_BASMIYOR", "OPTIMAL"),
    satir(0.0, "IN_BAND", "OPTIMAL", atlama="Bakım kartı açık"),
]

# 1) Hesap
c("analiz dışı satırlar ortalamaya katılmaz (8+5+2)/3 = 5", abs(H.ortalama_skor(SATIRLAR) - 5.0) < 1e-9,
  H.ortalama_skor(SATIRLAR))
c("eski hesap (bütün satırlar) farklı çıkardı: 15/9", abs(sum(r["Score"] for r in SATIRLAR) / 9 - 5.0) > 1)
c("hiç analiz edilen satır yoksa ortalama yok", H.ortalama_skor(SATIRLAR[3:]) is None)
c("boş liste → ortalama yok", H.ortalama_skor([]) is None)
c("skoru okunmayan satır atlanır", H.ortalama_skor([satir(4.0), satir(None), satir("—")]) == 4.0)

# 2) Ekrandaki eşiyle aynı liste (index.html mzAnalizDisi)
html = open(os.path.join(BURASI, "static", "index.html"), encoding="utf-8").read()
m = re.search(r"function mzAnalizDisi\(row\) \{(.*?)\n        \}", html, re.S)
govde = m.group(1) if m else ""
for parca in ("'SKIP'", "'FAN_BASMIYOR'", "'SENSOR_FAULT'", "'ANALIZ_DISI'", "'STANDBY'", "'MAINTENANCE'",
              "Atlama Nedeni"):
    c("ekran süzgeci de %s içeriyor" % parca, parca in govde)

# 3) Geçmiş dosyasına yazılır — Ort_Skor sütunu olmayan eski dosyada da
klasor = tempfile.mkdtemp()
dosya = os.path.join(klasor, "hvac_analysis_history.csv")
eski = [c_ for c_ in H.HVACHistoryManager.HISTORY_COLUMNS if c_ != "Ort_Skor"]
pd.DataFrame([{**{k: None for k in eski}, "Tarih": "2026-12-01", "Kritik_Sorun_Adet": 1}]).to_csv(
    dosya, index=False, encoding="utf-8")
m_ = H.HVACHistoryManager(dosya)
c("kayıt başarılı", m_.save_analysis_summary(date(2026, 12, 22), SATIRLAR, "deneme.csv"))
df = pd.read_csv(dosya)
c("eski dosyaya Ort_Skor sütunu açıldı", "Ort_Skor" in df.columns, list(df.columns))
c("yeni günün Ort_Skor'u 5", float(df[df["Tarih"] == "2026-12-22"]["Ort_Skor"].iloc[0]) == 5.0)
c("eski gün korunur (boş)", pd.isna(df[df["Tarih"] == "2026-12-01"]["Ort_Skor"].iloc[0]))

# 4) Günlük rapor okur; eski kayıtta "—"
import daily_report as D  # noqa: E402
g = D.DailyReportGenerator.__new__(D.DailyReportGenerator)
dfh = m_.load_history()
c("günlük rapor yeni günün ortalamasını okur", g._get_hvac_day(dfh, date(2026, 12, 22)).get("avg_score") == 5.0)
c("eski kayıtta ortalama yok (0 değil)", g._get_hvac_day(dfh, date(2026, 12, 1)).get("avg_score") is None)

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
