# -*- coding: utf-8 -*-
"""Grafik Tablosu sekmesi (28.12.2026): kayıtlı okumalar 7 güne ve 15 dakikalık dilimlere doğru dağılır;
chiller ve kazan kendi kaydından, kayıt başlamadan önce analiz satırından gelir;
okunamayan değer 0 sayılmaz, aksayan okuma boş kalır, sınıflar ekrandakiyle aynıdır."""
import csv
import json
import os
import re
import sys
import tempfile
from datetime import datetime

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import merkez_cihaz as M  # noqa: E402
import santral_grafik as S  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, " ", ek)


KOK = tempfile.mkdtemp(prefix="santral_grafik_")
OKUMA, ANALIZ = os.path.join(KOK, "veri", "ahu_okuma_gecmis"), os.path.join(KOK, "veri", "ahu_analiz_gecmis")
os.makedirs(OKUMA)
os.makedirs(ANALIZ)
NOKTALAR = ("Cool Valve (%)", "Heat Valve (%)", "SAT (°C)", "Return (°C)", "Set (°C)", "Start/Stop")


def yaz(damga, okuma, analiz=()):
    with open(os.path.join(OKUMA, "ahu_bacnet_%s.csv" % damga), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Timestamp", "AHU_Adi", "Lokasyon", "Nokta_Tipi", "Deger", "Durum"])
        for (lok, ad), degerler in okuma.items():
            for n, v in zip(NOKTALAR, degerler):
                w.writerow([damga, ad, lok, n, "" if v is None else v, "Basarili" if v is not None else "Zaman Asimi"])
            w.writerow([damga, ad, lok, "Basınç (Pa)", 250, "Basarili"])
    with open(os.path.join(ANALIZ, "hvac_analysis_%s.csv" % damga), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["Mahal", "Tip", "Ekipman", "Aksiyon", "Durum", "Sidd\u0435\u0442", "Kural"])   # Kiril е, т
        w.writerows(analiz)


A2, A10, B1 = ("Blok A", "Santral-2"), ("Blok A", "Santral-10"), ("Blok B", "Santral-1")
yaz("20261221_1000", {A2: (99, 0, 10, 20, 22, 1)})                                     # 7 günden eski
yaz("20261222_0000", {A2: (40, 0, 16.04, 23, 22, 1), A10: (10, 0, 18, 23, 22, 0), B1: (0, 5, 20, 21, 22, None)},
    [["Blok A", "AHU", "Santral-2", "KRİTİK: Soğutmuyor", "HIGH", "CRITICAL", "NOT_COOLING"],
     ["Blok A", "AHU", "Santral-10", "STOP", "ANALIZ_DISI", "OPTIMAL", "SKIP_KAPALI"],
     ["Blok B", "AHU", "Santral-1", "Normal", "IN_BAND", "OPTIMAL", "IN_BAND"],
     ["Blok B", "CHILLER", "CH-1", "Normal", "IN_BAND", "OPTIMAL", "IN_BAND"]])
yaz("20261222_0010", {A2: (60, None, 18, 23, 22, 0)}, [["Blok A", "AHU", "Santral-2", "Düşük ΔT", "LOW", "WARNING", "LOW_DT"]])
yaz("20261222_0045", {A2: ("0,5", 0, 17, 23, 22, 1), A10: (20, 0, 18, 23, 22, 1)})
yaz("20261228_0930", {A2: (70, 0, 17, 23, 22, 1)})
yaz("20261228_1200", {A2: (77, 0, 17, 23, 22, 1)})                                     # "şimdi"den sonra
open(os.path.join(OKUMA, "ahu_bacnet_20261223_0100.csv"), "wb").write(b"\xff\x00bozuk")   # bozuk dosya

SIMDI = datetime(2026, 12, 28, 9, 50)
r = S.hazirla(KOK, SIMDI, 15)
s = {(x["l"], x["a"]): x for x in [x for x in r["cihazlar"] if x["tur"] == "ahu"]}
a2, a10, b1 = s[A2], s[A10], s[B1]
c("pencere bugünle birlikte 7 gün", r["baslangic"] == "2026-12-22" and r["gun"] == 7)
c("7 günden eski ve ileri tarihli kayıt katılmaz", 99 not in a2["c"] and 77 not in a2["c"] and r["son_okuma"] == "28.12.2026 09:30", r["son_okuma"])
c("sıra: lokasyon, sonra numara (2, 10)", [x["a"] for x in [x for x in r["cihazlar"] if x["tur"] == "ahu"]] == ["Santral-2", "Santral-10", "Santral-1"])
c("yalnız santraller (chiller yok)", len([x for x in r["cihazlar"] if x["tur"] == "ahu"]) == 3)
c("dilimde iki okuma: ortalama", a2["c"][0] == 50 and a2["u"][0] == 17.0, (a2["c"][0], a2["u"][0]))
c("dilimde çalışma ve sonuç: sonuncusu", a2["o"][0] == 0 and r["sonuclar"][a2["d"][0]] == ["u", "Düşük ΔT"])
c("okunamayan değer ortalamaya 0 girmez", a2["h"][0] == 0 and b1["o"][0] is None)
c("virgüllü sayı okunur", a2["c"][3] == 0 and a2["o"][3] == 1)
c("15 dk'lık analizde küçük gecikme önceki okumayla dolar", a2["c"][1:3] == [60, 60], a2["c"][:6])
c("son okumadan sonrası uydurulmaz", a2["c"][5] is None and r["dolu"] == 6 * 96 + 40, r["dolu"])
c("bütün diziler aynı uzunlukta", all(len(x[k]) == r["dolu"] for x in [x for x in r["cihazlar"] if x["tur"] == "ahu"] for k in "cheusod"))
c("sınıflar: kritik/uyarı önce, atlanan analiz dışı", (S.sinif("CRITICAL", "SKIP_X", ""), S.sinif("WARNING", "", ""),
  S.sinif("OPTIMAL", "SKIP_KAPALI", ""), S.sinif("OPTIMAL", "IN_BAND", "IN_BAND")) == ("k", "u", "d", "n"))
c("sonuç metninde önem öneki yok", "Soğutmuyor" not in str(r["sonuclar"]) and r["sonuclar"][a10["d"][0]] == ["d", "STOP"], r["sonuclar"])

r60 = S.hazirla(KOK, SIMDI, 60)
x = r60["cihazlar"][0]
c("saatte bir analizde ara dilimler dolar", x["c"][1:3] == [60, 60] and x["c"][3] == 0, x["c"][:10])
c("... ama 1,5 katından sonra boş kalır", x["c"][8] == 0 and x["c"][9] is None, x["c"][:11])

# Önbellek: aynı dosya ikinci kez okunmaz, değişen dosya yeniden okunur, silinen düşer
sayac, eski = [0], S._okuma_dosyasi


def _say(yol):
    sayac[0] += 1
    return eski(yol)


S._okuma_dosyasi = _say
S.hazirla(KOK, SIMDI, 15)
ilk = sayac[0]
yaz("20261228_0930", {A2: (71.4, 0, 17.25, 23, 22, 1), A10: (5, 0, 18, 23, 22, 1)})
yeni = S.hazirla(KOK, SIMDI, 15)["cihazlar"][0]
c("değişmeyen dosya yeniden okunmaz", ilk == 0, ilk)
c("değişen dosya yeniden okunur", sayac[0] == 1 and yeni["c"][-2:] == [71, None] or yeni["c"][-1] == 71, (sayac[0], yeni["c"][-3:]))
S._okuma_dosyasi = eski
bos = S.hazirla(tempfile.mkdtemp(prefix="santral_bos_"), SIMDI, 15)
c("kayıt yoksa boş sonuç, hata yok", bos["cihazlar"] == [] and bos["dolu"] == 0 and bos["son_okuma"] == "" and bos["success"])
c("kullanılmayan dosya önbellekten düşer", not S._ONBELLEK)

# ── Chiller ve kazan ────────────────────────────────────────────────────────
ESLEME = {"CH-1 DURUM BILGISI": "_ch_dur_1", "CH-1 CALISMA YUZDELIK": "_ch_yuz_1", "CH-1 IC SET": "_ch_ic_1",
          "CH-10 DURUM BILGISI": "_ch_dur_10", "CH-2 DURUM BILGISI": "_ch_dur_2", "CH-2 CALISMA YUZDELIK": "_ch_yuz_2",
          "KAZAN-1 DURUM BILGISI": "_kaz_dur_1", "KOJEN-1 DURUM BILGISI": "_kojen_dur_1", "DIS HAVA": "Dis_Hava_Sicakligi_C"}
c("cihazlar eşlemeden, tür ve numara sırasıyla (kojen yok)", list(M.cihazlar(esleme=ESLEME)) == ["CH-1", "CH-2", "CH-10", "Kazan-1"])
OKUNAN = {"CH-1 DURUM BILGISI": 1.0, "CH-1 CALISMA YUZDELIK": 66.5, "CH-1 IC SET": 7.5, "CH-1 INLET SICAKLIK": 10.62,
          "CH-1 OUTLET CIKIS SICAKLIK": 7.52, "CH-10 INLET SICAKLIK": 14.0, "CH-10 DURUM BILGISI": 0.0,
          "CH-2 DURUM BILGISI": None, "KAZAN-1 DURUM BILGISI": 1.0, "KAZAN-1 INLET": 60.0, "KAZAN-1 OUTLET": 66.4,
          "MAS-1 KAZAN SICAKLIK": 72.0}
o = M.okumadan(OKUNAN, ESLEME)
c("okuma: durum, yük, giriş, çıkış, set", o["CH-1"] == [1.0, 66.5, 10.62, 7.52, 7.5], o.get("CH-1"))
c("CH-1 ile CH-10 karışmaz", o["CH-10"] == [0.0, None, 14.0, None, None], o.get("CH-10"))
c("kazanda yük noktası yoksa boş", o["Kazan-1"] == [1.0, None, 60.0, 66.4, None], o.get("Kazan-1"))
c("hiç okunamayan cihaz yazılmaz, canlı okuma yoksa kayıt yok", "CH-2" not in o and M.kaydet(None) == 0 and M.kaydet({}) == 0)

os.makedirs(os.path.join(KOK, "ayar"), exist_ok=True)
json.dump({"noktalar": ESLEME}, open(os.path.join(KOK, "ayar", "bacnet_esleme.json"), "w", encoding="utf-8"))
MK = os.path.join(KOK, "veri", "merkez_okuma_gecmis")
YK = os.path.join(KOK, "veri", "chiller_yuk_gecmis")
os.makedirs(YK, exist_ok=True)
open(os.path.join(YK, "2026-12.csv"), "w", encoding="utf-8").write(
    "Zaman,Chiller,Yuk\n2026-12-22 00:44,1,71.2\n2026-12-28 09:28,1,40\n")
yaz("20261222_0045", {A2: (0, 0, 17, 23, 22, 1)}, [["Blok A", "Chiller", "CH-1", "KRİTİK: Chiller Bypass / Arıza", "IN_BAND", "CRITICAL", "CHILLER_BYPASS"]])
with open(os.path.join(ANALIZ, "hvac_analysis_20261222_0100.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["Mahal", "Tip", "Ekipman", "Aksiyon", "Durum", "Sidd\u0435\u0442", "Kural", "Delta_T_C", "Set_C"])
    w.writerow(["Blok A", "Chiller", "CH-1", "Normal", "IN_BAND", "OPTIMAL", "IN_BAND", "2.75", "7.5"])
    w.writerow(["Blok A", "Heat Exchanger", "Kazan-1", "Normal", "IN_BAND", "OPTIMAL", "IN_BAND", "6.24", ""])
yaz_okuma = os.path.join(OKUMA, "ahu_bacnet_20261222_0100.csv")
open(yaz_okuma, "w", encoding="utf-8-sig").write("Timestamp,AHU_Adi,Lokasyon,Nokta_Tipi,Deger,Durum\nx,Santral-2,Blok A,SAT (°C),17,Basarili\n")
M.kaydet(OKUNAN, datetime(2026, 12, 28, 9, 28), MK, ESLEME)
M.kaydet(dict(OKUNAN, **{"CH-1 DURUM BILGISI": 0.0, "CH-1 CALISMA YUZDELIK": 0.2}), datetime(2026, 12, 28, 9, 45), MK, ESLEME)
r = S.hazirla(KOK, SIMDI, 15)
m = {x["a"]: x for x in r["cihazlar"] if x["tur"] != "ahu"}
ch, kz, son = m["CH-1"], m["Kazan-1"], 6 * 96 + 38
c("chiller ve kazan listede, türleri ayrı", [(x["a"], x["tur"]) for x in r["cihazlar"] if x["tur"] != "ahu"]
  == [("CH-1", "ch"), ("CH-2", "ch"), ("CH-10", "ch"), ("Kazan-1", "kaz")])
c("kendi kaydından önce: çalışma, ΔT ve set analizden", (ch["o"][4], ch["f"][4], ch["s"][4], ch["g"][4]) == (1, 2.8, 7.5, None),
  (ch["o"][4], ch["f"][4], ch["s"][4]))
c("kendi kaydından önce: yük chiller yük kaydından", ch["y"][3] == 71 and ch["o"][3] == 1, ch["y"][:6])
c("analizde olmayan chiller duruyor sayılır", m["CH-10"]["o"][4] == 0 and kz["o"][4] == 1 and kz["f"][4] == 6.2)
c("kendi kaydı: yük, su sıcaklıkları, ΔT (chiller giriş − çıkış)",
  (ch["y"][son], ch["g"][son], ch["k"][son], ch["f"][son]) == (66, 10.6, 7.5, 3.1), [ch[a][son - 1:son + 2] for a in "ygkf"])
c("kazan ΔT'si çıkış − giriş", kz["f"][son] == 6.4, kz["f"][son - 1:son + 2])
c("duran chiller'ın yükü ve ΔT'si yok, suyu var", (ch["o"][-1], ch["y"][-1], ch["f"][-1], ch["g"][-1]) == (0, None, None, 10.6),
  [ch[a][-1] for a in "oyfg"])
M.kaydet(dict(OKUNAN, **{"KAZAN-1 DURUM BILGISI": 0.0}), datetime(2026, 12, 28, 9, 36), MK, ESLEME)
x = [y for y in S.hazirla(KOK, SIMDI, 15)["cihazlar"] if y["a"] == "Kazan-1"][0]
c("dilim içinde duran cihaz: durdu, ΔT ve sonuç boş", (x["o"][son], x["f"][son], x["d"][son]) == (0, None, None),
  [x[a][son] for a in "ofd"])
c("okunamayan cihaz bilinmiyor kalır", m["CH-2"]["o"][-1] is None)
c("analiz yapılamasa da cihaz okuması görünür", r["son_okuma"] == "28.12.2026 09:45" and r["merkez_ilk"] == "28.12.2026 09:30",
  (r["son_okuma"], r["merkez_ilk"]))
c("chiller sonucu da gelir", ["k", "Chiller Bypass / Arıza"] in r["sonuclar"], r["sonuclar"])
c("bütün diziler aynı uzunlukta (merkez)", all(len(x[k]) == r["dolu"] for x in m.values() for k in "oygksfd"))
topla = open(os.path.join(BURASI, "ahu_collector.py"), encoding="utf-8").read()
c("analiz her turda merkez cihazları kaydeder", "merkez_cihaz.kaydet(enerji_verileri)" in topla)

# 14.49–14.57'nin ters yazdığı kazan / kollektör satırları okurken düzelir (ham dosya değişmez)
SID = "Sidd\u0435\u0442"
ters = lambda tip, dt, gun="20261225": M.kayit_duzelt({"Tip": tip, "Delta_T_C": dt, "Hedef_C": "15.00", "Kural": "BAND_LOW",
                                                       "Aksiyon": "ΔT Hedef Altında - Akış Azalt", SID: "WARNING"}, gun)
esik = M._esikler()
hk, hq, tol = esik["TARGET_DT_COLLECTOR"], esik["TARGET_DT_HEAT_EXCHANGER"], esik["TOLERANCE_NORMAL"]
x = ters("Collector", str(-hk))
c("ters kollektör: ΔT artı, hedef kendi ayarı, normal", (x["Delta_T_C"], x["Hedef_C"], x["Aksiyon"], x["Kural"], x[SID])
  == (hk, hk, "Normal", "IN_BAND", "OPTIMAL"), x)
x = ters("Heat Exchanger", str(-(hq + tol + 1)))
c("ters kazan: yüksek ΔT uyarısı kalır", (x["Kural"], x[SID]) == ("BAND_HIGH", "WARNING") and x["Aksiyon"].startswith("Yüksek ΔT"), x)
c("ters kazan: düşük ΔT uyarısı kalır", ters("Heat Exchanger", "-1.0")["Kural"] == "BAND_LOW" and ters("Heat Exchanger", "-1.0")["Delta_T_C"] == 1.0)
c("chiller, artı ΔT, boş ΔT ve dönem dışı kayda dokunulmaz", all(ters(*a)["Hedef_C"] == "15.00" for a in (
  ("Chiller", "-3"), ("Heat Exchanger", "6"), ("Collector", ""), ("Collector", "-10", "20261222"), ("Collector", "-10", "20270116"))))
with open(os.path.join(ANALIZ, "hvac_analysis_20261225_1000.csv"), "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["Mahal", "Tip", "Ekipman", "Aksiyon", "Durum", SID, "Kural", "Delta_T_C", "Set_C"])
    w.writerow(["Blok A", "Heat Exchanger", "Kazan-1", "ΔT Hedef Altında - Akış Azalt", "LOW", "WARNING", "BAND_LOW", str(-hq), ""])
x = S._analiz_dosyasi(os.path.join(ANALIZ, "hvac_analysis_20261225_1000.csv"))[1]["Kazan-1"]
c("grafik ve rapor düzeltilmiş satırı görür", x == (("n", "Normal"), hq, None), x)

# ── Ameliyathane salonları (AML sekmesi) ────────────────────────────
import ameliyathane as A  # noqa: E402
KS = tempfile.mkdtemp(prefix="santral_aml_")
os.makedirs(os.path.join(KS, "ayar"))
os.makedirs(os.path.join(KS, "veri", "ahu_okuma_gecmis"))
SALON = ("Blok A", "Salon-2"), ("Blok A", "Salon-10"), ("Blok B", "Salon-1")
json.dump([{"lokasyon": b, "ahu_adi": s_, "nokta_tipi": t} for b, s_ in SALON for t in A.NOKTA_TIPLERI
           if (s_, t) != ("Salon-1", A.BASINC_SET)], open(os.path.join(KS, "ayar", "bacnet_noktalari.json"), "w", encoding="utf-8"))
json.dump([{"bina": "Blok A", "salon": "Salon-2", "santral": "S-1", "ufleme_min": 2000, "ufleme_max": 2500},
           {"bina": "Blok A", "salon": "Salon-10", "santral": "S-1"}, {"bina": "Blok B", "salon": "Salon-1", "santral": "S-2"}],
          open(os.path.join(KS, "ayar", "ameliyathaneler.json"), "w", encoding="utf-8"))
json.dump({"AML_BASINC_MAX": 14}, open(os.path.join(KS, "ayar", "hvac_settings.json"), "w", encoding="utf-8"))


def sal(uf=3200, em=2000, p=10, ps=10, dolu=1, t=20.44, st=20, nem=45.4):
    return dict(zip(A.NOKTA_TIPLERI, (st, t, nem, uf, em, p, ps, dolu)))


def oku_yaz(saat, **k):
    A.okuma_kaydet({(s_, b): v for (b, s_), v in zip(SALON, (k.get("a"), k.get("b"), k.get("c"))) if v},
                   KS, datetime(2026, 12, 28, *saat))


def satir(k, i, r):
    x = {(y["l"], y["a"]): y for y in r["cihazlar"] if y["tur"] == "aml"}[k]
    return {a: x[a][i] for a in ("t", "s", "n", "vu", "ve", "p", "b", "o", "m", "x")}


G = 6 * 96
os.makedirs(os.path.join(KS, "veri", "ahu_analiz_gecmis"))
with open(os.path.join(KS, "veri", "ahu_okuma_gecmis", "ahu_bacnet_20261228_0014.csv"), "w", encoding="utf-8-sig") as f:
    f.write("Timestamp,AHU_Adi,Lokasyon,Nokta_Tipi,Deger,Durum\nx,S-1,Blok A,SAT (°C),17,Basarili\n")
oku_yaz((0, 16), a=sal(uf=2200), b=sal(uf=2900), c=sal(ps=None))                                # santraller 00:14'te okundu
oku_yaz((1, 0), a=sal(uf=2600, em=1400, p=4.9), b=sal(p=14.4), c=sal(p=-1, ps=None))
oku_yaz((2, 0), a=sal(uf=900, em=300, p=1, dolu=0), b=sal(uf=2000, em=3300, p=-9, ps=-10), c=sal(uf=3276.7 * 10, ps=None))
oku_yaz((3, 0), a=sal(dolu=None, uf=None, em=None, p=None), b=sal(p=-3, ps=-10), c=sal(p=-20, ps=None))
oku_yaz((3, 5), a=sal(uf=2100), b=sal(ps=None))
oku_yaz((4, 0), a=sal(uf=2400, dolu=0, p=2))
oku_yaz((4, 6), a=sal(uf=2300, p=8))
oku_yaz((4, 8), a=sal(uf=2500, p=9))
open(os.path.join(KS, "veri", "ahu_okuma_gecmis", "ameliyathane_20261227.csv"), "wb").write(b"\xff\x00bozuk\n1,2")
r = S.hazirla(KS, SIMDI, 15)
aml = [x for x in r["cihazlar"] if x["tur"] == "aml"]
c("salonlar ayrı türde, bina ve numara sırasıyla", [(x["l"], x["a"]) for x in aml] == list(SALON), [x["a"] for x in aml])
c("salonun kendi sınırı, yoksa Ayarlar'daki", aml[0]["sinir"] == {"vu": [2000, 2500], "ve": [1500, 2500], "p": [5, 14]}
  and aml[1]["sinir"]["vu"] == [3000, 3500] == r["salon_sinir"]["vu"], aml[0]["sinir"])
x = satir(SALON[0], G, r)
c("salon okuması santralin dilimine düşer, değerler yuvarlanır", (x["t"], x["n"], x["vu"], x["x"], x["o"], x["m"]) == (20.4, 45, 2200, 0, 1, 1), x)
c("öbür salon aynı debide aralık altında", satir(SALON[1], G, r)["x"] == 1)
c("üfleme üstünde, emiş ve basınç altında", satir(SALON[0], G + 4, r)["x"] == 2 + 4 + 16, satir(SALON[0], G + 4, r))
c("basınç üst sınırı Ayarlar'dan", satir(SALON[1], G + 4, r)["x"] == 32)
c("basınç seti noktası hiç yoksa salon pozitif sayılır", satir(SALON[2], G + 4, r)["x"] == 16 and satir(SALON[2], G + 4, r)["m"] == 1)
x = satir(SALON[0], G + 8, r)
c("salon boşken aralık aranmaz, değer görünür", (x["o"], x["x"], x["vu"]) == (0, None, 900), x)
x = satir(SALON[1], G + 8, r)
c("negatif basınçta sabit debi aranmaz", (x["m"], x["x"]) == (-1, 0), x)
c("olamayacak değer aralık dışı değil, değerlendirme dışıdır", satir(SALON[2], G + 8, r)["x"] == 0, satir(SALON[2], G + 8, r))
c("dilimde set okunamadıysa yön bilinmez", (satir(SALON[1], G + 12, r)["m"], satir(SALON[1], G + 12, r)["x"]) == (None, None), satir(SALON[1], G + 12, r))
x = satir(SALON[0], G + 12, r)
c("kullanım okunamazsa salon dolu sayılır, okunamayan 0 olmaz", (x["o"], x["vu"], x["x"]) == (1, 2100, 0), x)
x = satir(SALON[0], G + 16, r)
c("dilim içinde dolan salon: yalnız dolu okumaların ortalaması", (x["o"], x["vu"], x["p"], x["x"]) == (1, 2400, 8.5, 0), x)
c("negatif set, basınç zayıf", A.grafik([(SIMDI, {SALON[1]: sal(p=-3, ps=-10)})], [[0]], KS, S.merkez_cihaz._esikler(KS), S.kural_tanimlari.SABIT)[0]["x"] == [16])
c("ilk ve son salon okuması bildirilir", (r["salon_ilk"], r["salon_son"]) == ("28.12.2026 00:16", "28.12.2026 04:08"), (r["salon_ilk"], r["salon_son"]))
c("bütün cihazların dizileri aynı uzunlukta (santral + salon)", {len(x["o"]) for x in r["cihazlar"]} == {r["dolu"]}
  and all(len(x[k]) == r["dolu"] for x in aml for k in ("t", "s", "n", "vu", "ve", "p", "b", "m", "x", "d")), r["dolu"])
c("salon girilmemiş lokasyonda AML yok", not [x for x in S.hazirla(KOK, SIMDI, 15)["cihazlar"] if x["tur"] == "aml"])
json.dumps(r, allow_nan=False)

# Ekran ↔ sunucu
html = open(os.path.join(BURASI, "static", "index.html"), encoding="utf-8").read()
js = open(os.path.join(BURASI, "static", "santral_grafik.js"), encoding="utf-8").read()
portal = open(os.path.join(BURASI, "main_portal.py"), encoding="utf-8").read()
c("üçüncü sekme ve bölümü sayfada", "mzGorunum('grafik')" in html and 'id="mzSantral"' in html and "/static/santral_grafik.js" in html)
c("ekranın çağırdığı uç sunucuda var", "/api/santral_grafik" in js and '@app.get("/api/santral_grafik")' in portal)
c("index.html'in çağırdığı işlevler betikte", all("window.%s =" % f in js for f in set(re.findall(r"\b(mzSantral\w+)\(\)", html))))
c("ekranın okuduğu salon alanları sunucudan gelir", all('"%s"' % a in open(os.path.join(BURASI, "santral_grafik.py"), encoding="utf-8").read()
  for a in set(re.findall(r"\bV\.(salon_\w+)", js))) and "V.salon_sinir" in js)
c("dış adres yok (internetsiz lokasyon)", not re.search(r"https?://", js))
c("lokasyon adı koda yazılmamış", not re.search(r"MAS-\d|maslak", js + open(os.path.join(BURASI, "santral_grafik.py"), encoding="utf-8").read(), re.I))

print("%d/%d geçti" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
