# -*- coding: utf-8 -*-
"""Sahadan gelen yanlış teşhisler (Maslak, 16.12.2026 17:47 analizi) bir daha dönmemeli.

    python hvac/deneme/test_saha_vakalari.py

Girdiler sahadaki gerçek okumalardır. Eşikler lokasyona göre değiştiği için testin
kendi ayar takımı kurulur; ayar dosyaları okunmaz / yazılmaz.
"""
import asyncio
import logging
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
logging.disable(logging.CRITICAL)

import ahu_collector as ac
import main_portal as mp
import monthly_report.hvac_history as hh
import on_kosul as ok

_tmp = tempfile.mkdtemp(prefix="saha_")
ok.DURUM_FILE = os.path.join(_tmp, "durum.json")
ok.CARDS_FILE = os.path.join(_tmp, "cards.json")
ok.AUDIT_FILE = os.path.join(_tmp, "audit.jsonl")
mp.OUTPUT_DIR = _tmp
hh.HVACHistoryManager.save_analysis_summary = lambda *a, **k: None
mp.get_maintenance_card = lambda n, loc=None: {}
mp._ahu_sat_limit = lambda *a: None
mp._nokta_var = lambda *a: {"basinc": True, "sat": True, "return": True, "start": True,
                            "sogutma": True, "isitma": True}
mp.CONFIG.update({"TOLERANCE_NORMAL": 6.0, "TOLERANCE_CRITICAL": 2.0, "LOW_DT_THRESHOLD": 8.0,
                  "VALVE_THRESHOLD": 40.0, "HIGH_VALVE_THRESHOLD": 90, "SAT_TOLERANS": 3.0,
                  "SAT_COOLING_MIN": 13.0, "SAT_COOLING_MAX": 18.0, "SAT_HEATING_MIN": 28.0,
                  "SAT_HEATING_MAX": 31.0, "OAT_BIAS_MAX": 1.0, "TARGET_AIR_DT_AHU_COOL": 8.0,
                  "TARGET_AIR_DT_AHU_HEAT": 8.0, "COMFORT_DEPARTURE": 5.0,
                  "COMFORT_CRITICAL_DEPARTURE": 10.0, "DEBOUNCE_OKUMA": 3})
T = []


def c(ad, kosul, detay=""):
    T.append((ad, bool(kosul), detay))


def satir(ad, sat, ret, setp, cv, hv, pa=300, start=1):
    """Otomatik analizin gönderdiği satırın aynısı (kollektör suyu dahil)."""
    return ac._ahu_row_olustur(ad, "T", {
        "SAT (°C)": sat, "Return (°C)": ret, "Set (°C)": setp, "Cool Valve (%)": cv,
        "Heat Valve (%)": hv, "Basınç (Pa)": pa, "Start/Stop": start},
        outlet=9.85, inlet=11.32, outlet_heat=78.7, inlet_heat=67.42)


def analiz(*satirlar):
    n = mp.HVACAnalyzer()
    s = asyncio.run(mp.analyze_data(rows=[n.normalize_row(dict(q)) for q in satirlar], oat="5.25",
                                    engine="v2", tol_crit=None, tol_norm=None))["recs_table"]["rows"]
    return s


def tek(*a, **k):
    return analiz(satir(*a, **k))[0]


def oneri(r):
    v = r.get("Recommended SAT (°C)")
    return float(v) if v not in (None, "") else None


# 1) Düşük ΔT sorunu yalnız ΔT hedefin altındayken
r = tek("A1", 14.9, 22.8, 22.0, 100, 0)
c("vana tam açık, ΔT 7,9 (hedefte) → düşük ΔT sorunu yok", r["Rule"] == "NORMAL", (r["Rule"], r["Reason"]))
r = tek("A2", 26.5, 24.0, 25.0, 0, 100)
c("vana tam açık, ΔT 2,5 → düşük ΔT sorunu", r["Rule"] == "LOW_DT_SYNDROME", r["Rule"])

# 2) Yaklaşım işareti ve üfleme önerisi
r = tek("B1", 17.9, 23.4, 25.0, 0, 63)
c("ısıtan santralde yaklaşım pozitif (giren su − üfleme)", float(r["Approach_Supply (°C)"]) > 50,
  r["Approach_Supply (°C)"])
c("mahal üşürken öneri mahalden ve setten sıcak", oneri(r) is not None and oneri(r) > 25.0, oneri(r))
r = tek("B2", 29.0, 24.0, 20.0, 0, 60)
c("mahal setin üstündeyken üfleme yükseltilmez", oneri(r) is None, oneri(r))

# 3) ΔT toleransı ayardan (istek boş gelince 3.0 yazılıyordu)
r = tek("C1", 12.0 + 3.0, 27.5, 26.0, 60, 0)
c("ΔT 12,5 / hedef 8 / tolerans 6 → normal", r["Rule"] == "NORMAL", (r["Rule"], r["Band"]))
import inspect
c("/api/recommend varsayılan tolerans dayatmaz",
  all(getattr(p.default, "default", 1) is None for ad, p in inspect.signature(mp.recommend).parameters.items()
      if ad.startswith("tol_ahu")))

# 4) İnandırıcı olmayan emiş: kritik konfor / ters ΔT değil, sensör uyarısı
for ad, sat, ret, st, cv, hv in (("D1", 18.0, 7.92, 20.0, 0, 100), ("D2", 18.0, 7.38, 20.0, 60, 0),
                                 ("D3", 18.0, 38.12, 25.0, 0, 100)):
    r = tek(ad, sat, ret, st, cv, hv)
    c("emiş %.1f °C → sensör uyarısı, kritik değil" % ret,
      r["Rule"] == "SENSOR_FAULT" and r["Severity"] == "WARNING" and "Emiş" in r["Action"], (r["Rule"], r["Action"]))
r = tek("D4", 16.0, 30.0, 23.0, 95, 0)
c("emiş 30 °C (sıcak ama mümkün) sensör sayılmaz", r["Rule"] != "SENSOR_FAULT", r["Rule"])

# 5) Gereksiz soğutma / ısıtma
r = tek("E1", 13.9, 19.8, 22.0, 100, 0)
c("mahal 19,8 / set 22 iken soğutma %100 → gereksiz soğutma", r["Rule"] == "TALEP_DISI", r["Rule"])
r = tek("E2", 30.0, 25.0, 23.0, 0, 60)
c("mahal 25 / set 23 iken ısıtma %60 → gereksiz ısıtma", r["Rule"] == "TALEP_DISI", r["Rule"])

# 6) Isıtma isterken soğuk üfleme; mahal setteyse taze hava ılıtma = normal
r = tek("F1", 17.4, 23.4, 25.0, 0, 78)
c("ısıtma isterken 17 °C üfleniyor → söylenir", r["Rule"] == "SAT_WARNING" and "Soğuk" in r["Action"], r["Action"])
r = tek("F2", 19.4, 24.1, 24.0, 0, 41)
c("mahal setteyken taze hava ılıtma → normal", r["Rule"] == "NORMAL", (r["Rule"], r["Action"]))

# 7) Okunamayan veri gizlenmez
r = tek("G1", None, 23.0, 22.0, 0, 50)
c("üfleme okunamadı → analiz dışı, nedeni yazar",
  r["Rule"] == "SKIP_VERI_YOK" and "Üfleme" in r["Action"], (r["Rule"], r["Action"]))
r = tek("G2", 15.0, 22.2, 22.0, None, 0)
c("soğutma vanası okunamıyor, ΔT 7 → 'talep yok' denmez",
  r["Rule"] == "VERI_EKSIK" and "Soğutma Vanası" in r["Action"], (r["Rule"], r["Action"]))
r = tek("G3", 23.0, 22.2, 22.0, None, 0)
c("beklemede satırı okunamayan vanaya %0 yazmaz", r["Rule"] == "STANDBY" and "okunamıyor" in r["Reason"], r["Reason"])

# 8) Kesinleşmemiş arıza okumasında kritik teşhis konmaz
tek("H1", 15.0, 24.0, 23.0, 100, 0)
r = tek("H1", 24.4, 24.2, 23.0, 100, 0, pa=0)
c("basınç 0 Pa'ya düştü (ilk okuma) → teşhis yok, teyit bekleniyor",
  r["Severity"] != "CRITICAL" and r["Action"] == "Teyit Bekleniyor", (r["Rule"], r["Action"]))
tek("H1", 24.4, 24.2, 23.0, 100, 0, pa=0)
r = tek("H1", 24.4, 24.2, 23.0, 100, 0, pa=0)
c("3 okumada kesinleşir; 'fan durmuş da olabilir' yazar",
  r["Rule"] == "SKIP_BASINC_SENSOR_ARIZA" and "fan durmuş" in r["Reason"], (r["Rule"], r["Reason"]))

# 9) Sıralama: önce kritik, sonra uyarı, sonra normal
s = analiz(satir("I1", 14.9, 22.8, 22.0, 100, 0), satir("I2", 13.9, 19.8, 22.0, 100, 0),
           satir("I3", 24.3, 24.0, 22.0, 100, 0))
c("liste önem sırasında", [x["Severity"] for x in s] == ["CRITICAL", "WARNING", "OPTIMAL"],
  [(x["Name"], x["Severity"], x["Score"]) for x in s])
c("normal satırın skoru 5'in altında", float(s[-1]["Score"]) < 5.0, s[-1]["Score"])

# 10) FCU analizi yapılmaz
s = analiz(satir("J1", 14.9, 22.8, 22.0, 100, 0),
           {"Type": "FCU", "Name": "FCU-1", "Location": "T", "Room (°C)": 27, "Set (°C)": 23, "Cool Valve (%)": 90})
c("FCU satırı sonuca girmez", [x["Name"] for x in s] == ["J1"], [x["Name"] for x in s])
c("hiçbir santralin FCU kuralı yok", not {"BAND_LOW", "BAND_HIGH", "IN_BAND"} & {x["Rule"] for x in s})

gecen = sum(1 for _, k, _ in T if k)
for ad, k, d in T:
    print(("PASS " if k else "FAIL ") + ad + ("" if k else "   [%s]" % (d,)))
print("\n%d/%d PASS" % (gecen, len(T)))
sys.exit(0 if gecen == len(T) else 1)
