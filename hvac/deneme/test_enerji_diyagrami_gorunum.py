# -*- coding: utf-8 -*-
"""Enerji Diyagramı görünümü (15.12.2026): değerler Python'dan hazır gelir, dışarıya bağlantı yok.

    python test_enerji_diyagrami_gorunum.py
"""
import os
import re
import sys

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import enerji_diyagrami as ED           # noqa: E402
import enerji_diyagrami_gorunum as G    # noqa: E402
import portal_ekran as PE               # noqa: E402
import portal_tasarim as PT             # noqa: E402

T = []


def c(ad, kosul, detay=""):
    T.append((ad, bool(kosul), detay))


def s(ad, tur, sutun, **e):
    return dict({"ad": ad, "tur": tur, "sutun": sutun}, **e)


SAYAC = ([s("TRDP-%d" % i, "trafo", "TRDP%d_kWh" % i) for i in (1, 2, 3, 4)]
         + [s("KOJEN-%d" % i, "uretim", "Kojen%d_kWh" % i) for i in (3, 4)]
         + [s("CHILLER-1", "chiller", "Chiller1_kWh"), s("CHILLER-2", "chiller", "Chiller2_kWh"),
            s("MCC-1", "alt_sayac", "MCC1_kWh"), s("MCC-2", "alt_sayac", "MCC2_kWh"),
            s("Pompa </script><b>", "alt_sayac", "S_P_kWh", diyagram="mekanik", grup="POMPA PANOLARI"),
            s("Su ana", "su_ana", "S_SU_m3", diyagram="genel", grup="SU SAYAÇLARI"),
            s("Kontrol", "kontrol", "S_K_kWh")])
SATIR = {"TRDP1_kWh": 19023, "TRDP2_kWh": 13022, "TRDP3_kWh": 7158, "TRDP4_kWh": 11614, "Kojen3_kWh": 20000,
         "Kojen4_kWh": 10000, "Chiller1_kWh": 2000, "Chiller2_kWh": 0, "MCC1_kWh": 900, "S_P_kWh": 742,
         "S_SU_m3": 318, "S_K_kWh": 5}
TOPO = ED.topoloji(SAYAC)
TOPLAM = {"hastane": 56311, "sebeke": 26311, "kojen": 30000, "genel": 26181, "mekanik": 24636}
FARK = ED.trafo_farki(56311, [19023, 7158, 13022, 11614])
V = G.hazirla(TOPO, SATIR.get, {"S_SU_m3": "m³"}, TOPLAM, "13.12.2026", "4.2°C", "Şebeke (sayaç)", "",
              "ölçülen TRDP-2/4", FARK, {"kontrol": "kontrol sayacı"})
D = {d["id"]: d for d in V["dugumler"]}
AD = {d["ad"]: d for d in V["dugumler"]}

# ── Değerler verilen toplamlarla aynı ──
c("küre ve ana düğüm Hastane Genel Toplam", V["toplam"] == "56.311" and D["toplam"]["deger"] == "56.311"
  and D["toplam"]["pct"] == "%100,0")
c("şebeke / kojen / bina toplamları olduğu gibi", [D[k]["deger"] for k in ("sebeke", "kojen", "genel", "mekanik")]
  == ["26.311", "30.000", "26.181", "24.636"])
c("oranlar Hastane Genel Toplam üzerinden", D["genel"]["pct"] == "%46,5" and D["kojen"]["pct"] == "%53,3",
  (D["genel"]["pct"], D["kojen"]["pct"]))
c("trafo farkı %9,8 · 5.494 kWh", V["fark"] == {"deger": "5.494", "pct": "%9,8", "trafo": "50.817"}, V["fark"])

# ── Kalemler bizim listeden; her grup kendiliğinden düğüm olur ──
c("her GRUP bir düğüm", all(g in AD for g in ("CHILLER", "MCC PANOLARI (JANITZA)", "POMPA PANOLARI", "SU SAYAÇLARI")), list(AD))
c("Bina Mekanik altında trafolar + kendi grupları", [x["ad"] for x in D["mekanik"]["cocuk"]]
  == ["TRDP-2", "TRDP-4", "MCC PANOLARI (JANITZA)", "CHILLER", "POMPA PANOLARI"], [x["ad"] for x in D["mekanik"]["cocuk"]])
c("gruba giden kalem doğru düğümü açar", all(D[x["git"]]["ad"] == x["ad"] for x in D["toplam"]["cocuk"] if x["git"]))
c("yeri seçilmemiş sayaç 'Diğer sayaçlar'da", [x["ad"] for x in D["diger"]["cocuk"]] == ["Kontrol"])
c("yeri seçilmemiş sayaç yoksa düğüm de yok",
  "diger" not in {d["id"] for d in G.hazirla(ED.topoloji(SAYAC[:-1]), SATIR.get, {}, TOPLAM, "x")["dugumler"]})

# ── Su / doğalgaz: kendi biriminde, orana katılmaz ──
su = AD["SU SAYAÇLARI"]
c("su m³ ile, yüzdesiz", su["deger"] == "318" and su["birim"] == "m³" and su["pct"] == "" and su["cocuk"][0]["pct"] == "", su)

# ── Okunmayan ve sıfır ayrılır ──
m2 = next(x for x in AD["MCC PANOLARI (JANITZA)"]["cocuk"] if x["durum"] == "yok")
c("okunmayan sayaç 'veri yok'", m2["deger"] == "veri yok" and m2["birim"] == "" and V["bos"] == ["MCC-2"], (m2, V["bos"]))
c("sıfır yük ayrı sayılır", V["sifir"] == ["CH-2"] and V["aktif"] + len(V["bos"]) == V["sayac"], V["sifir"])
c("grup alt yazısında eksik sayısı", "1 veri yok" in AD["MCC PANOLARI (JANITZA)"]["alt"])

# ── Şebeke verisi eksik / boş lokasyon ──
E = G.hazirla(TOPO, SATIR.get, {}, dict(TOPLAM, sebeke=0, hastane=30000), "x", sebeke_not="şebeke verisi eksik — toplam yalnız kojen")
e = {d["id"]: d for d in E["dugumler"]}
c("şebeke yoksa değer '—' ve not", e["sebeke"]["deger"] == "—" and "eksik" in e["toplam"]["not"] and E["fark"] == {})
B = G.hazirla(ED.topoloji([]), lambda k: None, {}, dict.fromkeys(TOPLAM, 0), "x")
c("sayaçsız lokasyonda da çizilir", "Bu tarafta henüz trafo yok" in G.html(B) and len(B["dugumler"]) == 5)
c("eksi şebeke (şebekeye verildi) bozmaz",
  "-1.200" in G.html(G.hazirla(TOPO, SATIR.get, {}, dict(TOPLAM, sebeke=-1200), "x")))

# ── 7 günlük trend: portalın kendi hesabı (app_portal._ed_son_gunler) ──
import ast                               # noqa: E402
import pandas as pd                      # noqa: E402
import enerji_hesap                      # noqa: E402
_src = open(os.path.join(BURASI, "app_portal.py"), encoding="utf-8").read()
_al = {"pd": pd, "_enerji_hesap": enerji_hesap, "_ed_yer": ED}
for _d in ast.parse(_src).body:
    if isinstance(_d, ast.FunctionDef) and _d.name in ("_ed_val", "_ed_toplamlar", "_ed_son_gunler"):
        exec(compile(ast.Module([_d], []), "app_portal", "exec"), _al)
_df = pd.DataFrame([dict(SATIR, Tarih="2026-12-10", Sebeke_Tuketim_kWh=20000, Kojen_Uretim_kWh=30000),
                    dict(SATIR, Tarih="2026-12-12", Kojen_Uretim_kWh=30000, MCC1_kWh=None, S_P_kWh=371),
                    dict(SATIR, Tarih="2026-12-13", Sebeke_Tuketim_kWh=26311, Kojen_Uretim_kWh=30000)])
_df["Tarih"] = pd.to_datetime(_df["Tarih"])
_son = pd.Timestamp("2026-12-13").date()
GUN = _al["_ed_son_gunler"](_df, _son, TOPO)
_t = _al["_ed_toplamlar"](_df.iloc[-1], _son, TOPO)
VT = G.hazirla(TOPO, SATIR.get, {"S_SU_m3": "m³"}, _t, "13.12.2026", fark=_t["fark"], gunler=GUN)
E7, SR = VT["egilim"], VT["egilim"]["seri"]
c("trend yedi takvim günü, seçilen gün sonda", E7["gun"] == ["07.12", "08.12", "09.12", "10.12", "11.12", "12.12", "13.12"], E7["gun"])
c("kaydı olmayan gün boş kalır, sıfır sayılmaz", SR["toplam"]["v"][:3] == [None] * 3 and SR["toplam"]["t"][0] == "veri yok")
c("şebekesi okunmamış günün toplamı çizilmez", SR["toplam"]["v"][5] is None and SR["kojen"]["v"][5] == 30000, SR["toplam"])
c("trendin son günü küredeki değer", SR["toplam"]["t"][-1] == VT["toplam"] == "56.311", (SR["toplam"], VT["toplam"]))
c("değişim ilk dolu güne göre", SR["toplam"]["d"] == "▲ %12,6", SR["toplam"]["d"])
c("sayaç ve grup kendi serisinde", SR["MCC1_kWh"]["v"][5] is None and SR["S_P_kWh"]["v"][5] == 371
  and SR[next(d["id"] for d in VT["dugumler"] if d["ad"] == "POMPA PANOLARI")]["v"][-1] == 742)
c("açılışta ilk MCC grubu seçili; yoksa Bina Genel", V["ilk"] == AD["MCC PANOLARI (JANITZA)"]["id"] and B["ilk"] == "genel", (V["ilk"], B["ilk"]))
c("boş gün agent denetiminde None sayılmaz", not PE.denetle("k", "a", metinler=G.metinler(G.html(VT))))
c("trafo küçük kartı", V["trafo"]["deger"] == "50.817", V["trafo"])

# ── Belge: internetsiz, kaçışlı, rozet rengi ve hareketi ──
h = G.html(V)
c("dışarıdan dosya çağrılmaz", not re.search(r"(?:src|href)\s*=|@import|url\(\s*['\"]?https?:|cdn|googleapis", h), "dış bağlantı")
c("sayaç adı betiği kapatamaz", h.count("</script>") == 2, h.count("</script>"))
c("rozet Mekanik Zeka'nın Kritik rengi", ".tfark .tfv{color:#d03b3b!important" in h
  and "--danger: #d03b3b" in open(os.path.join(BURASI, "static", "index.html"), encoding="utf-8").read())
c("rozet hareketli; hareket azaltma tercihine uyar", "animation:edFarkNabiz" in h and "animation:edFarkHalka" in h
  and "prefers-reduced-motion:reduce){#ed-root .tfark" in h)
c("diyagram pencereye sığar (sıkışık düzen + orantılı küçülme, dış kutu da kısalır)", "scale('+OL+')" in h
  and "toggle('sik',sik)" in h and "parentElement.style.height" in h and "getBoundingClientRect(),oy" not in h)
c("fark yoksa rozet yok", "class='tfark'" not in G.html(E) and "class='tfark'" in h)

a = G.arac_html(31)
c("arama çubuğu: sayaç sayısı, dış bağlantı yok", "31 sayaç" in a and "Değere göre sırala" in a
  and not re.search(r"(?:src|href)\s*=|@import|url\(\s*['\"]?https?:|cdn|googleapis", a))

# ── Agent denetimi çerçevenin içini de görür ──
m = G.metinler(h)
c("agent diyagram metinlerini okur", "56.311" in m and not PE.denetle("k", "a", metinler=m))
bozuk = G.html(dict(V, ozet="toplam nan kWh"))
c("agent diyagramda nan yakalar", PE.denetle("k", "a", metinler=G.metinler(bozuk)))
c("başka çerçevede metin yok", G.metinler("<html></html>") == [] and G.metinler(None) == [])

# ── Alt menü yalnız ana sekmeler ──
c("alt menü kuralı panel içindeki alt sekmelere uygulanmaz",
  not re.search(r'enerji_sekmeler \[role="tablist"\](?!:not)[^{]*\{ position:fixed', PT.TEMA) and "position:fixed" in PT.TEMA)
c("tema dışarıdan dosya almaz", "http" not in PT.TEMA and "@import" not in PT.TEMA)

for ad, ok, detay in T:
    print(("PASS " if ok else "FAIL ") + ad + ("" if ok else "   " + str(detay)[:300]))
_g = sum(1 for _, ok, _ in T if ok)
print("\n%d/%d PASS" % (_g, len(T)))
raise SystemExit(1 if _g != len(T) else 0)
