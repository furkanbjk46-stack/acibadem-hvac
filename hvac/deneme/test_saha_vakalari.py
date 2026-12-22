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
mp.CONFIG.update({"TOLERANCE_NORMAL": 6.0, "TOLERANCE_CRITICAL": 2.0,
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


# 1) Düşük ΔT sorunu kuralı kaldırıldı (17.12.2026): vana tam açıkken de genel kurallar geçerli
r = tek("A1", 14.9, 22.8, 22.0, 100, 0)
c("vana tam açık, ΔT 7,9 (hedefte) → düşük ΔT sorunu yok", r["Rule"] == "NORMAL", (r["Rule"], r["Reason"]))
r = tek("A2", 26.5, 24.0, 25.0, 0, 100)
c("vana tam açık, ΔT 2,5 (hedef − tolerans içinde) → kaldırılan kural çıkmaz", r["Rule"] != "LOW_DT_SYNDROME", r["Rule"])

# Talep sınırları kural Excel'inden (22.12.2026: mahal–set 0,5 → 3 °C, üfleme farkı 2 → 5 °C kullanıcı
# kararı). Sahadaki ilk okumalar (mahal 19,8 / set 22; 25 / 23; 23,4 / 25) bu sınırlarla artık uyarı
# vermez; vakalar aynı durumu Excel'deki sınırların hemen ötesinde kurar.
_TM, _TU = mp.SABIT["TALEP_MAHAL_FARK"], mp.SABIT["TALEP_UFLEME_FARK"]

# 2) Yaklaşım işareti ve üfleme önerisi
r = tek("B1", 17.9, 25.0 - _TM - 0.4, 25.0, 0, 63)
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
_e1 = 24.0 - _TM - 0.2
r = tek("E1", _e1 - _TU - 1, _e1, 24.0, 100, 0)
c("mahal setin %g altında iken soğutma %%100 → gereksiz soğutma" % (24.0 - _e1), r["Rule"] == "TALEP_DISI", r["Rule"])
_e2 = 23.0 + _TM + 0.2
r = tek("E2", _e2 + _TU + 1, _e2, 23.0, 0, 60)
c("mahal setin %g üstünde iken ısıtma %%60 → gereksiz ısıtma" % (_e2 - 23.0), r["Rule"] == "TALEP_DISI", r["Rule"])

# 6) Isıtma isterken soğuk üfleme; mahal setteyse taze hava ılıtma = normal
r = tek("F1", 17.4, 25.0 - _TM - 0.2, 25.0, 0, 78)
c("ısıtma isterken 17 °C üfleniyor → söylenir", r["Rule"] == "SAT_WARNING" and "Soğuk" in r["Action"], r["Action"])
r = tek("F2", 19.4, 24.1, 24.0, 0, 41)
c("mahal setteyken taze hava ılıtma → normal", r["Rule"] == "NORMAL", (r["Rule"], r["Action"]))

# 7) Okunamayan veri gizlenmez
r = tek("G1", None, 23.0, 22.0, 0, 50)
c("üfleme okunamadı → analiz dışı, nedeni yazar",
  r["Rule"] == "SKIP_VERI_YOK" and "Üfleme" in r["Action"], (r["Rule"], r["Action"]))
r = tek("G2", 15.0, 22.2, 22.0, None, 0)
c("soğutma vanası okunamıyor, ΔT 7 → 'talep yok' denmez",
  r["Rule"] == "MISSING_DATA" and r["Severity"] == "WARNING" and "Soğutma Vanası" in r["Action"], (r["Rule"], r["Action"]))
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
s = analiz(satir("I1", 14.9, 22.8, 22.0, 100, 0), satir("I2", _e1 - _TU - 1, _e1, 24.0, 100, 0),
           satir("I3", 24.3, 24.0, 22.0, 100, 0))
c("liste önem sırasında", [x["Severity"] for x in s] == ["CRITICAL", "WARNING", "OPTIMAL"],
  [(x["Name"], x["Severity"], x["Score"]) for x in s])
c("normal satırın skoru 5'in altında", float(s[-1]["Score"]) < 5.0, s[-1]["Score"])

# 10) FCU analizi yapılmaz
s = analiz(satir("J1", 14.9, 22.8, 22.0, 100, 0),
           {"Type": "FCU", "Name": "FCU-1", "Location": "T", "Room (°C)": 27, "Set (°C)": 23, "Cool Valve (%)": 90})
c("FCU satırı sonuca girmez", [x["Name"] for x in s] == ["J1"], [x["Name"] for x in s])
c("hiçbir santralin FCU kuralı yok", not {"BAND_LOW", "BAND_HIGH", "IN_BAND"} & {x["Rule"] for x in s})

# 11) Saha uyarıları kutusu motorla aynı üfleme aralığını kullanır (ayar: soğutma 13–18, ısıtma 28–31, ±3)
def ufleme_uyarisi(r):
    return [x for x in r["Field Experience Issues"] if "Üfleme" in x["issue"]]


r = tek("K1", 13.9, 19.8, 22.0, 100, 0)
c("13,9 °C üfleme ayar aralığında → saha uyarısı yok", not ufleme_uyarisi(r), ufleme_uyarisi(r))
r = tek("K2", 29.0, 22.0, 23.0, 0, 95)
c("ısıtan santral 29 °C üflüyor → soğutma değeriyle karşılaştırılmaz", not ufleme_uyarisi(r), ufleme_uyarisi(r))
r = tek("K3", 24.3, 25.0, 24.0, 100, 0)
c("soğutmada 24,3 °C → uyarı var, önerisi karttaki öneriyle aynı",
  len(ufleme_uyarisi(r)) == 1 and ufleme_uyarisi(r)[0]["recommended"] == oneri(r), (ufleme_uyarisi(r), oneri(r)))
r = tek("K4", 22.4, 23.1, 23.0, 0, 0)
c("vanalar kapalı → saha uyarısı yok", r["Field Experience Issues"] == [], r["Field Experience Issues"])

# 12) Maslak 18:51 analizi (14.40): kısık vanada da söylenir, kapalı vana "talep yok" sayılmaz
r = tek("L1", 15.3, 25.0 - _TM - 0.2, 25.0, 0, 34.07)
c("ısıtma isterken 15 °C üfleniyor, vana %34 → söylenir", "Soğuk" in r["Action"], (r["Rule"], r["Action"]))
r = tek("L2", 16.95, 20.97, 21.0, 0, 7.68)
c("mahal sette, vana %8 → taze hava ılıtma, normal", r["Rule"] == "NORMAL", (r["Rule"], r["Action"]))
r = tek("L3", 26.16, 20.48, 25.0, 0, 0.2)
c("mahal setin 4,5 altında, vanalar kapalı → 'talep yok' denmez, kaçak ihtimali yazar",
  r["Action"] == "UYARI: Isıtma Gerekiyor Ama Vana Kapalı" and "kaçır" in r["Reason"], (r["Action"], r["Reason"]))
r = tek("L4", 15.81, 23.55, 20.0, 0.26, 0)
c("mahal sıcak ama taze hava soğutuyor, vana kapalı → beklemede", r["Rule"] == "STANDBY", (r["Rule"], r["Action"]))
r = tek("L5", 24.0, 24.5, 20.0, 0, 0)
c("mahal sıcak, üfleme de sıcak, soğutma vanası kapalı → uyarı",
  r["Action"] == "UYARI: Soğutma Gerekiyor Ama Vana Kapalı", (r["Rule"], r["Action"]))
r = tek("L6", 18.85, None, 18.0, 0, 100)
c("ΔT yoksa sapma da yok", r["ΔT Dev (°C)"] == "", r["ΔT Dev (°C)"])

# 13) Cevabı kaçan BACnet noktası tur sonunda bir kez daha okunur
_nok = [{"ahu_adi": "M1", "lokasyon": "T", "nokta_tipi": t, "gateway_ip": "x", "dnet": 1, "mac_hex": "1",
         "obj_type": 0, "obj_inst": i} for i, t in enumerate(("SAT (°C)", "Return (°C)", "Cool Valve (%)"))]
_cagri = []


def _sahte(ip, dnet, mac, tip, inst):
    _cagri.append(inst)
    return None if inst == 2 or (inst == 0 and _cagri.count(0) == 1) else 20.0 + inst


ac._bacnet_oku = _sahte
v = ac.ahu_verileri_oku(_nok)[("M1", "T")]
c("kaçan üfleme ikinci denemede okundu", v["SAT (°C)"] == 20.0 and v["Return (°C)"] == 21.0, v)
c("iki denemede de cevapsız nokta boş kalır", v["Cool Valve (%)"] is None, v)
for _ in range(4):
    ac.ahu_verileri_oku(_nok)
_cagri.clear()
ac.ahu_verileri_oku(_nok)
c("sürekli cevapsız nokta turu uzatmaz (tekrar denenmez)", _cagri.count(2) == 1, _cagri)

# 14) Yalnız emiş okunamıyor: üfleme iyi de olsa kötü de olsa uyarıdır, kritik değil
for ad, sat, cv, hv in (("soğutma, üfleme iyi", 17.0, 100, 0), ("soğutma, üfleme kötü", 26.0, 100, 0),
                        ("ısıtma, üfleme iyi", 29.0, 0, 100), ("ısıtma, üfleme kötü", 18.0, 0, 100)):
    r = tek("E" + ad, sat, None, 22.0, cv, hv)
    c("emiş yok (%s) → VERI_HATASI, UYARI" % ad, r["Rule"] == "MISSING_DATA" and r["Severity"] == "WARNING" and float(r["Score"]) < 7.0,
      (r["Rule"], r["Severity"], r["Score"]))
r = tek("E5", 18.0, None, 22.0, 60, 60)
c("emiş yokken de iki vana birden açıksa kritik", r["Rule"] == "SIMUL_HEAT_COOL", (r["Rule"], r["Severity"]))
r = tek("E6", 26.0, None, 22.0, 100, 60)
c("emiş yok + üfleme kötü + iki vana açık → kritik", r["Rule"] == "SIMUL_HEAT_COOL", (r["Rule"], r["Severity"]))

gecen = sum(1 for _, k, _ in T if k)
for ad, k, d in T:
    print(("PASS " if k else "FAIL ") + ad + ("" if k else "   [%s]" % (d,)))
print("\n%d/%d PASS" % (gecen, len(T)))
sys.exit(0 if gecen == len(T) else 1)
