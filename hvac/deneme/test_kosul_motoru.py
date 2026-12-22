# -*- coding: utf-8 -*-
"""Mekanik Zeka — KOŞUL MOTORU testi (kural Excel'inin "Koşullar" sayfası, kosul_motoru.py).

    python hvac/deneme/test_kosul_motoru.py

Sabitlenen davranış:
  - Karşılaştırma, sınır ifadesi ('set - X'), okunamayan değer ve metin biçimleme kuralları.
  - Gruplar sıra numarasıyla denenir, ilk tutan kazanır; ekipman / mod süzgeci.
  - Excel denetimi: bilinmeyen değer / eşik, çelişen koşul, gölgede kalan kural yakalanır.
  - Programdaki tablo denetimden temiz geçer.
  - Excel'de sınırı değiştirmek, kural eklemek ve sırayı değiştirmek KOD DEĞİŞMEDEN sonucu değiştirir.
"""
import copy
import logging
import os
import sys
import tempfile

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
logging.disable(logging.CRITICAL)

import on_kosul as ok           # noqa: E402
import main_portal as mp        # noqa: E402
import kosul_motoru as km       # noqa: E402
import kural_tanimlari as kt    # noqa: E402

_tmp = tempfile.mkdtemp(prefix="kosul_motoru_")
ok.DURUM_FILE = os.path.join(_tmp, "durum.json")
ok.CARDS_FILE = os.path.join(_tmp, "cards.json")
ok.AUDIT_FILE = os.path.join(_tmp, "audit.jsonl")
mp.get_maintenance_card = lambda n, loc=None: {}
az = mp.HVACAnalyzer()

T = []
_no = [0]


def c(ad, kosul, detay=""):
    T.append((ad, bool(kosul), detay))


def esik(ad):
    if ad in kt.ESIKLER:
        return kt.ESIKLER[ad]
    return kt.SABIT[ad]


# ── 1) Karşılaştırma ve sınır ifadesi ─────────────────────────────────────
D = {"a": 10.0, "b": 4.0, "yok": None}
c("sayı sınırı", km.kosul_saglanir("a", ">", 9, D, esik) and not km.kosul_saglanir("a", ">", 10, D, esik))
c(">= sınırda tutar", km.kosul_saglanir("a", ">=", 10, D, esik))
c("= sınırı", km.kosul_saglanir("a", "=", 10.0, D, esik))
c("ad sınırı (eşik)", km.kosul_saglanir("a", ">", "VALVE_SIMUL_THRESHOLD", D, esik))
c("ad sınırı (değer)", km.kosul_saglanir("a", ">", "b", D, esik))
c("'A - B' ifadesi", km.kosul_saglanir("b", "<=", "a - 6", D, esik) and not km.kosul_saglanir("b", "<", "a - 6", D, esik))
c("'A + B' ifadesi", km.kosul_saglanir("a", "=", "b + 6", D, esik))
c("ondalık virgül", km.sinir_coz("2,5") == (2.5, None, None))
c("okunamayan değer hiçbir karşılaştırmayı sağlamaz",
  not any(km.kosul_saglanir("yok", k, 0, D, esik) for k in ("<", "<=", ">", ">=", "=")))
c("okunamayan sınır hiçbir karşılaştırmayı sağlamaz", not km.kosul_saglanir("a", ">", "yok - 1", D, esik))
c("boş / dolu", km.kosul_saglanir("yok", "boş", "", D, esik) and km.kosul_saglanir("a", "dolu", "", D, esik)
  and not km.kosul_saglanir("a", "boş", "", D, esik))
try:
    km.sinir_coz("a * 2")
    c("bozuk sınır reddedilir", False)
except ValueError:
    c("bozuk sınır reddedilir", True)
c("metin: değer ve eşik yazılır", km.metin("{a:.1f} / %{VALVE_SIMUL_THRESHOLD:g}", D, esik) == "10.0 / %5",
  km.metin("{a:.1f} / %{VALVE_SIMUL_THRESHOLD:g}", D, esik))
c("metin: okunamayan değer '—'", km.metin("x={yok:.1f}", D, esik) == "x=—")
c("metin: bozuk biçim metni bozmaz", km.metin("{a:.1f", D, esik) == "{a:.1f")

# ── 2) Sıra, ekipman, mod ────────────────────────────────────────────────
TB = {"20": {"kural": "B", "ekipman": "AHU", "mod": "Tümü", "eylem": "b", "neden": "", "kosullar": [["a", ">", 1]]},
      "10": {"kural": "A", "ekipman": "AHU", "mod": "Isıtma", "eylem": "a", "neden": "", "kosullar": [["a", ">", 1]]},
      "5": {"kural": "C", "ekipman": "Chiller", "mod": "Tümü", "eylem": "c", "neden": "", "kosullar": [["a", ">", 1]]}}
c("sıra numarası sayı gibi sıralanır, ilk tutan kazanır", km.ilk_tutan(TB, "AHU", True, D, esik)["kural"] == "A")
c("mod süzgeci (soğutmada ısıtma kuralı atlanır)", km.ilk_tutan(TB, "AHU", False, D, esik)["kural"] == "B")
c("ekipman süzgeci", km.ilk_tutan(TB, "Chiller", False, D, esik)["kural"] == "C")
c("tutan yoksa None", km.ilk_tutan(TB, "Diğer", False, D, esik) is None)

# ── 3) Excel denetimi ─────────────────────────────────────────────────────
def denetle(g):
    return km.tablo_denetimi({"10": g}, kt.KURALLAR, kt.ESIKLER, kt.SABIT)


IYI = {"kural": "SIMUL_HEAT_COOL", "ekipman": "AHU", "mod": "Tümü", "eylem": "x", "neden": "",
       "kosullar": [["sogutma_vanasi", ">=", "VALVE_SIMUL_THRESHOLD"]]}
c("doğru grup temiz", denetle(IYI) == [], denetle(IYI))
for ad, degis in (("bilinmeyen değer", {"kosullar": [["vana", ">", 5]]}),
                  ("bilinmeyen eşik", {"kosullar": [["sogutma_vanasi", ">", "OLMAYAN_ESIK"]]}),
                  ("bilinmeyen karşılaştırma", {"kosullar": [["sogutma_vanasi", "!=", 5]]}),
                  ("bozuk sınır", {"kosullar": [["sogutma_vanasi", ">", "5 *"]]}),
                  ("Kurallar'da olmayan kural", {"kural": "OLMAYAN"}),
                  ("yanlış ekipman", {"ekipman": "FCU"}),
                  ("yanlış mod", {"mod": "Kış"}),
                  ("koşulsuz grup", {"kosullar": []}),
                  ("boş eylem metni", {"eylem": ""}),
                  ("metinde bilinmeyen ad", {"neden": "{olmayan}"}),
                  ("çelişen koşullar", {"kosullar": [["sogutma_vanasi", ">", 90], ["sogutma_vanasi", "<", 50]]}),
                  ("çelişen koşullar (eşik adıyla)", {"kosullar": [["sogutma_vanasi", ">=", "HIGH_VALVE_THRESHOLD"],
                                                                   ["sogutma_vanasi", "<", "VALVE_THRESHOLD"]]}),
                  ("hem boş hem sayı", {"kosullar": [["emis", "boş", ""], ["emis", ">", 20]]})):
    g = dict(IYI, **degis)
    c("denetim yakalar: " + ad, denetle(g) != [], g)
c("aynı sınırda >= ve <= çelişki değil",
  denetle(dict(IYI, kosullar=[["sogutma_vanasi", ">=", 50], ["sogutma_vanasi", "<=", 50]])) == [])
_golge = {"10": dict(IYI), "20": dict(IYI, kural="COMFORT_OVERRIDE",
                                      kosullar=IYI["kosullar"] + [["isitma_vanasi", ">", 5]])}
c("gölgede kalan kural yakalanır", any("hiç seçilmez" in s for s in
                                       km.tablo_denetimi(_golge, kt.KURALLAR, kt.ESIKLER, kt.SABIT)))
_golge["20"]["mod"], _golge["10"]["mod"] = "Tümü", "Isıtma"
c("öndeki kural yalnız ısıtmadaysa gölge yok", not any("hiç seçilmez" in s for s in
                                                       km.tablo_denetimi(_golge, kt.KURALLAR, kt.ESIKLER, kt.SABIT)))

# ── 4) Programdaki tablo ──────────────────────────────────────────────────
c("programdaki Koşullar tablosu denetimden temiz geçer",
  km.tablo_denetimi(kt.KOSUL_TABLOSU, kt.KURALLAR, kt.ESIKLER, kt.SABIT) == [],
  km.tablo_denetimi(kt.KOSUL_TABLOSU, kt.KURALLAR, kt.ESIKLER, kt.SABIT))
c("Koşullar tablosu boş değil", len(kt.KOSUL_TABLOSU) >= 11)
c("tablodaki her kuralın önemi ve skoru Kurallar sayfasında",
  all(g["kural"] in kt.KURALLAR for g in kt.KOSUL_TABLOSU.values()))


# ── 5) Excel değişince program değişir (kod değişmeden) ──────────────────
def prof(**kw):
    _no[0] += 1
    t = mp.TemperatureData(sat=kw.get("sat"), supply=kw.get("supply"), return_=kw.get("ret"),
                           room=kw.get("room"), setpoint=kw.get("setp"), inlet=None, outlet=None,
                           plant_supply=None, plant_return=None, oat=None)
    return mp.EquipmentProfile(type="AHU", name="K%d" % _no[0], location="MAS-1", mode=kw.get("mode", "COOLING"),
                               temperatures=t, valves=mp.ValveData(cooling=kw.get("cv", 0), heating=kw.get("hv", 0)))


def kural(p):
    return az.analyze_equipment(p, None, None, None, 1.0, 5.0)


ASIL = copy.deepcopy(kt.KOSUL_TABLOSU)
ASIL_KURAL = copy.deepcopy(kt.KURALLAR)


def geri():
    kt.KOSUL_TABLOSU.clear()
    kt.KOSUL_TABLOSU.update(copy.deepcopy(ASIL))
    for k in list(kt.KURALLAR):
        if k not in ASIL_KURAL:
            del kt.KURALLAR[k]


# İki vana %8 açık: bugün SIMUL_HEAT_COOL (eşik 5)
_p = dict(cv=8, hv=8, supply=16.0, sat=16.0, ret=24.0, room=24.0, setp=23.0)
c("başlangıç: iki vana %8 → eşzamanlı vana", kural(prof(**_p)).rule == "SIMUL_HEAT_COOL", kural(prof(**_p)).rule)
_sira = next(s for s, g in kt.KOSUL_TABLOSU.items() if g["kural"] == "SIMUL_HEAT_COOL")
kt.KOSUL_TABLOSU[_sira]["kosullar"] = [["sogutma_vanasi", ">=", 10], ["isitma_vanasi", ">=", 10]]
_r = kural(prof(**_p))
c("Excel'de sınır 10 yapılınca aynı santral eşzamanlı vana değil", _r.rule != "SIMUL_HEAT_COOL", _r.rule)
geri()

# Excel'de yeni kural: soğutma vanası %95+ ve mahal set'in 1 °C altında → yeni kod
kt.KURALLAR["DENEME_YENI_KURAL"] = {"severity": "WARNING", "score": 5.5, "title": "Deneme", "description": "d",
                                    "steps": ["s"], "causes": []}
kt.KOSUL_TABLOSU["5"] = {"kural": "DENEME_YENI_KURAL", "ekipman": "AHU", "mod": "Soğutma",
                         "eylem": "UYARI: Deneme {sogutma_vanasi:.0f}", "neden": "mahal {mahal:.1f}",
                         "kosullar": [["sogutma_vanasi", ">=", 95], ["mahal", "<", "set - 1"]]}
c("yeni kural denetimden geçer", km.tablo_denetimi(kt.KOSUL_TABLOSU, kt.KURALLAR, kt.ESIKLER, kt.SABIT) == [],
  km.tablo_denetimi(kt.KOSUL_TABLOSU, kt.KURALLAR, kt.ESIKLER, kt.SABIT))
_r = kural(prof(cv=100, supply=13.0, sat=13.0, ret=21.0, room=21.0, setp=23.0))
c("yeni kural çıkar", _r.rule == "DENEME_YENI_KURAL", _r.rule)
c("yeni kuralın önemi Kurallar sayfasından", _r.severity == "WARNING", _r.severity)
c("yeni kuralın skoru en az Excel'deki", _r.score >= 5.5, _r.score)
c("yeni kuralın metni değerle yazılır", _r.action == "UYARI: Deneme 100" and _r.reason == "mahal 21.0",
  (_r.action, _r.reason))
_r = kural(prof(cv=100, supply=13.0, sat=13.0, ret=23.5, room=23.5, setp=23.0))
c("koşulu tutmayan santralde yeni kural çıkmaz", _r.rule != "DENEME_YENI_KURAL", _r.rule)
geri()

# Sıra değişimi: konfor (önce konforu sağlayın) eşzamanlı vananın önüne alınırsa o kazanır
_p = dict(cv=50, hv=50, supply=18.0, sat=18.0, ret=28.0, room=28.0, setp=23.0)
c("başlangıç: eşzamanlı vana konforun önünde", kural(prof(**_p)).rule == "SIMUL_HEAT_COOL", kural(prof(**_p)).rule)
_s = next(s for s, g in kt.KOSUL_TABLOSU.items() if g["kural"] == "COMFORT_OVERRIDE")
kt.KOSUL_TABLOSU["1"] = kt.KOSUL_TABLOSU.pop(_s)
_r = kural(prof(**_p))
c("Excel'de sıra değişince önce tutan kural kazanır", _r.rule != "SIMUL_HEAT_COOL", _r.rule)
geri()
c("geri alınca tablo eskisi", kt.KOSUL_TABLOSU == ASIL)

# ── Sonuç ─────────────────────────────────────────────────────────────────
gecen = sum(1 for _, ok_, _ in T if ok_)
for ad, ok_, detay in T:
    if not ok_:
        print("FAIL", ad, " ", str(detay)[:300])
print("%d/%d PASS" % (gecen, len(T)))
sys.exit(0 if gecen == len(T) else 1)
