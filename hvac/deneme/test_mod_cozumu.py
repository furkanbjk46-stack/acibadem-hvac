# -*- coding: utf-8 -*-
"""Mekanik Zeka — MOD ÇÖZÜMÜ testi (determine_effective_mode).

    python hvac/deneme/test_mod_cozumu.py

Motorun ilk ve en belirleyici kararı: "bu santral şu an ısıtıyor mu soğutuyor mu?"
Bu karar yanlışsa ΔT yönü, hedef, üfleme bandı ve tüm teşhisler yanlış olur
(MAS-1 Ahu-26 vakası: yalnız ısıtma vanası %9 açıkken dış hava sıcaklığından
SOĞUTMA çıkarılıyor, hedef 6.17 hesaplanıyordu).

Karar sırası — üsttekiler alttakileri ezer:
  1) Açık mod bilgisi (COOLING/HEATING/Sogutma/Isitma...)
  2) AUTO + iki vana da ≥%15 → AMBIGUOUS (çelişki, tahmin edilmez)
  3) AUTO + baskın vana ≥%15
  4) AUTO + yalnız bir vana açık (≥%0.5, diğeri ~0)
  5) Üfleme-emiş farkı ±2°C
  6) Dış hava sıcaklığı (≤12 ısıtma, ≥20 soğutma)
  7) Hiçbiri → UNKNOWN (SAT analizi atlanır)
"""
import logging
import os
import sys
import tempfile

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
logging.disable(logging.CRITICAL)

import on_kosul as ok
import main_portal as mp

_tmp = tempfile.mkdtemp(prefix="mod_")
ok.DURUM_FILE = os.path.join(_tmp, "durum.json")
ok.CARDS_FILE = os.path.join(_tmp, "cards.json")
ok.AUDIT_FILE = os.path.join(_tmp, "audit.jsonl")
mp.get_maintenance_card = lambda n, loc=None: {}
az = mp.HVACAnalyzer()

T = []


def c(ad, kosul, detay=""):
    T.append((ad, bool(kosul), detay))


def mod(mode="AUTO", sat=None, ret=None, oat=None, cv=0, hv=0, tip="AHU"):
    t = mp.TemperatureData(sat=sat, supply=None, return_=ret, room=None, setpoint=None,
                           inlet=None, outlet=None, plant_supply=None, plant_return=None, oat=oat)
    p = mp.EquipmentProfile(type=tip, name="M", location="MAS-1", mode=mode, temperatures=t,
                            valves=mp.ValveData(cooling=cv, heating=hv))
    return az.determine_effective_mode(p)


def esit(ad, gelen, beklenen):
    c(ad, gelen == beklenen, f"beklenen={beklenen} gelen={gelen}")


def icerir(ad, gelen, parca):
    c(ad, parca in (gelen or "").upper(), f"'{parca}' bekleniyordu, gelen={gelen}")


# ── 1) Açık mod bilgisi her şeyi ezer ───────────────────────────────────
esit("açık COOLING modu", mod("COOLING", cv=0, hv=100), "COOLING")
esit("açık HEATING modu", mod("HEATING", cv=100, hv=0), "HEATING")
icerir("Türkçe 'Sogutma' modu tanınır", mod("Sogutma"), "COOL")
icerir("Türkçe 'Isitma' modu tanınır", mod("Isitma"), "HEAT")
c("açık mod, vanalara/dış havaya bakmaz (mod bilgisi otoritedir)",
  mod("COOLING", cv=0, hv=100, oat=-5) == "COOLING")

# ── 2) AUTO: iki vana da yüksek → çelişki ───────────────────────────────
esit("AUTO + iki vana da %15 üstü → AMBIGUOUS (tahmin edilmez)",
     mod("AUTO", cv=40, hv=40), "AMBIGUOUS")
esit("AUTO + tam eşikte (ikisi de %15) → AMBIGUOUS", mod("AUTO", cv=15, hv=15), "AMBIGUOUS")

# ── 3) AUTO: baskın vana ────────────────────────────────────────────────
icerir("AUTO + ısıtma %60 / soğutma %14 → ISITMA", mod("AUTO", hv=60, cv=14), "HEAT")
icerir("AUTO + soğutma %60 / ısıtma %14 → SOGUTMA", mod("AUTO", cv=60, hv=14), "COOL")

# ── 4) AUTO: yalnız bir vana açık (Ahu-26 vakası) ───────────────────────
icerir("[Ahu-26] yalnız ısıtma %9.44 açık → ISITMA (dış havaya düşmez)",
       mod("AUTO", hv=9.44, cv=0, oat=21.7), "HEAT")
icerir("yalnız soğutma %3 açık → SOGUTMA", mod("AUTO", cv=3, hv=0, oat=5.0), "COOL")
esit("iki vana da fiilen kapalı (%0.3) → vanadan karar çıkmaz, dış havaya düşer",
     mod("AUTO", cv=0.3, hv=0.3, oat=25.0), "COOLING (OAT-Inferred)")

# ── 5) Üfleme-emiş farkı ────────────────────────────────────────────────
# Sınırlar kural Excel'inden (Sabit Sınırlar: MOD_UFLEME_FARK, MOD_OAT_ISITMA, MOD_OAT_SOGUTMA)
_UF, _OI, _OS = mp.SABIT["MOD_UFLEME_FARK"], mp.SABIT["MOD_OAT_ISITMA"], mp.SABIT["MOD_OAT_SOGUTMA"]
esit("vana yok + üfleme emişten %g°C sıcak → ısıtma (sensörden)" % (_UF + 1),
     mod("AUTO", sat=22.0 + _UF + 1, ret=22.0), "HEATING (Auto-Detected)")
esit("vana yok + üfleme emişten %g°C soğuk → soğutma (sensörden)" % (_UF + 1),
     mod("AUTO", sat=22.0 - _UF - 1, ret=22.0), "COOLING (Auto-Detected)")
esit("sınır: fark tam %g°C (eşiğe eşit) → karar çıkmaz" % _UF, mod("AUTO", sat=22.0 + _UF, ret=22.0), "UNKNOWN")
c("sensör kararı dış havayı ezer (daha güvenilir kaynak)",
  mod("AUTO", sat=22.0 + _UF + 1, ret=22.0, oat=_OS + 5) == "HEATING (Auto-Detected)")

# ── 6) Dış hava son çare ────────────────────────────────────────────────
esit("veri yok + dış hava %g°C → ısıtma varsayılır" % (_OI - 7), mod("AUTO", oat=_OI - 7), "HEATING (OAT-Inferred)")
esit("veri yok + dış hava %g°C → soğutma varsayılır" % (_OS + 5), mod("AUTO", oat=_OS + 5), "COOLING (OAT-Inferred)")
esit("ara mevsim: dış hava %g°C → karar verilmez" % ((_OI + _OS) / 2), mod("AUTO", oat=(_OI + _OS) / 2), "UNKNOWN")
esit("sınır: dış hava tam %g°C → ısıtma" % _OI, mod("AUTO", oat=_OI), "HEATING (OAT-Inferred)")
esit("sınır: dış hava tam %g°C → soğutma" % _OS, mod("AUTO", oat=_OS), "COOLING (OAT-Inferred)")

# ── 7) Hiçbir kaynak yok ────────────────────────────────────────────────
esit("hiç veri yok → UNKNOWN (üfleme analizi atlanır)", mod("AUTO"), "UNKNOWN")
esit("boş mod da AUTO gibi çözümlenir", mod("", cv=60), "COOLING (Auto)")

# ── 8) Modun sonuca etkisi: ΔT yönü ve hedefi ───────────────────────────
def _prof(mode, sat, ret, cv=0, hv=0):
    t = mp.TemperatureData(sat=sat, supply=None, return_=ret, room=None, setpoint=ret,
                           inlet=None, outlet=None, plant_supply=None, plant_return=None, oat=None)
    return mp.EquipmentProfile(type="AHU", name="MD", location="MAS-1", mode=mode,
                               temperatures=t, valves=mp.ValveData(cooling=cv, heating=hv))

p = _prof("AUTO", sat=13.0, ret=23.57, hv=100)          # MAS-1 Ahu-7
dt = az.calculate_air_delta_t(p, az.determine_effective_mode(p))
c("[Ahu-7] mod ISITMA çözülür → ΔT negatif (üfleme emişten soğuk)", dt is not None and dt < 0, dt)
hedef = az.get_target_delta_t(p, None, effective_mode=az.determine_effective_mode(p))
c("[Ahu-7] hedef ısıtma hedefidir (10.0)", hedef == 10.0, hedef)

p = _prof("AUTO", sat=16.0, ret=23.0, cv=80)
dt = az.calculate_air_delta_t(p, az.determine_effective_mode(p))
c("soğutmada ΔT pozitif (emiş − üfleme)", dt is not None and abs(dt - 7.0) < 0.01, dt)

# ── Santral dışı su ekipmanı (22.12.2026, dış test "Ana-Isitma-Kollektor") ──
def _su(tip, mode, inlet, outlet, oat=20.0):
    p = az.extract_equipment_profile({"Location": "L", "Name": "K", "Type": tip, "Mode": mode,
                                      "Inlet (°C)": inlet, "Outlet (°C)": outlet, "OAT (°C)": oat})
    m = az.determine_effective_mode(p)
    return m, az.calculate_delta_t(p, m)[0]


m, dt = _su("Collector", "HEATING", 60.0, 50.0)
c("kollektörde yazılan HEATING korunur, ΔT pozitif", "HEAT" in m and dt == 10.0, (m, dt))
m, dt = _su("Collector", "", 60.0, 50.0, oat=24.0)
c("modsuz sıcak su kollektörü ısıtma sayılır (dış hava 24 °C olsa da)", "HEAT" in m and dt == 10.0, (m, dt))
m, dt = _su("Collector", "", 7.0, 12.0, oat=5.0)
c("modsuz soğuk su kollektörü soğutma sayılır (dış hava 5 °C olsa da)", "COOL" in m and dt == 5.0, (m, dt))
m, dt = _su("Collector", "COOLING", 7.0, 12.0, oat=5.0)
c("kollektörde yazılan COOLING korunur", "COOL" in m and dt == 5.0, (m, dt))
m, dt = _su("Collector", "", 22.0, 26.0, oat=5.0)
c("ılık suda (20–30 °C) dış havaya bakılır", "OAT" in m, (m, dt))
m, dt = _su("Chiller", "", 12.0, 7.0)
c("chiller ΔT yönü moddan bağımsız (giren − çıkan)", dt == 5.0, (m, dt))
p = az.extract_equipment_profile({"Location": "L", "Name": "A", "Type": "AHU", "Mode": "COOLING",
                                  "SAT (°C)": 16.0, "Return (°C)": 24.0, "Cool Valve (%)": 0, "Heat Valve (%)": 0})
c("vanaları kapalı santral eskisi gibi AUTO sayılır", p.mode == "AUTO", p.mode)

# ── Otomatik okumanın kazan ve kollektör satırı (29.12.2026): giriş = dönüş suyu, çıkış = gidiş ──
import ahu_collector as _ac


def _merkezi(oku, kol_gidis=None, kol_donus=None):
    kapali = {**{f"CH-{n} DURUM BILGISI": 0 for n in range(1, 6)}, **{f"KAZAN-{n} DURUM BILGISI": 0 for n in (1, 2, 3)}}
    satir = _ac.ek_ekipman_satirlari_olustur(None, None, kol_gidis, kol_donus, enerji_verileri={**kapali, **oku})
    return {r["Name"]: az.analyze_equipment(az.extract_equipment_profile(dict(r)), None, None, None, 2.0, 3.0) for r in satir}


_kz = lambda g, k: {"KAZAN-1 DURUM BILGISI": 1, "KAZAN-1 INLET": g, "KAZAN-1 OUTLET": k}
r = _merkezi(_kz(62.0, 71.0), 60.0, 50.0)
k1, kol = r["Kazan-1"], r["Isitma Kollektoru"]
c("otomatik okuma: kazan 62 → 71 °C ΔT +9, hedef kazan ayarı, normal",
  (k1.delta_t, k1.target_delta_t, k1.rule) == (9.0, az.config["TARGET_DT_HEAT_EXCHANGER"], "IN_BAND"), (k1.delta_t, k1.target_delta_t, k1.rule))
c("otomatik okuma: kollektör gidiş 60 / dönüş 50 ΔT +10, hedef kollektör ayarı, normal",
  (kol.delta_t, kol.target_delta_t, kol.rule) == (10.0, az.config["TARGET_DT_COLLECTOR"], "IN_BAND"), (kol.delta_t, kol.target_delta_t, kol.rule))
k1 = _merkezi(_kz(62.0, 63.0))["Kazan-1"]
c("gerçekten düşük kazan ΔT'si yine uyarır", (k1.delta_t, k1.rule) == (1.0, "BAND_LOW"), (k1.delta_t, k1.rule))
k1 = _merkezi(_kz(71.0, 62.0))["Kazan-1"]
c("noktaları ters bağlı kazan eksi ΔT ile görünür", (k1.delta_t, k1.rule) == (-9.0, "BAND_LOW"), (k1.delta_t, k1.rule))
m, dt = _su("Kazan", "HEATING", 62.0, 71.0)
c("elle yüklenen kazanda mod yazılsa da ΔT = çıkış − giriş", dt == 9.0, (m, dt))

gecen = sum(1 for _, k, _ in T if k)
for ad, k, d in T:
    print(("PASS " if k else "FAIL ") + ad + ("" if k else "   [%s]" % (d,)))
print("\n%d/%d PASS" % (gecen, len(T)))
sys.exit(0 if gecen == len(T) else 1)
