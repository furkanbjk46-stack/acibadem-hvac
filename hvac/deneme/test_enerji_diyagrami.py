# -*- coding: utf-8 -*-
"""Enerji Diyagramı yerleşimi (enerji_diyagrami.py): her lokasyonda aynı iskelet, sayaç listesinden oluşur."""
import json
import os
import shutil
import sys
import tempfile

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import logging  # noqa: E402
logging.disable(logging.CRITICAL)
import enerji_diyagrami as ED  # noqa: E402
import donanim as D  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, " ", str(ek)[:400])


MASLAK = json.load(open(os.path.join(BURASI, "ornek_ayar", "maslak", "sayaclar.json"), encoding="utf-8-sig"))["sayaclar"]

# 30.11.2026'ya kadar app_portal'da elle yazılı Maslak yerleşimi (ENERJI_TOPOLOJI["maslak"])
ESKI = {
    "genel":   [("TRDP-1", "TRDP1_kWh"), ("TRDP-3", "TRDP3_kWh")],
    "mekanik": [("TRDP-2", "TRDP2_kWh"), ("TRDP-4", "TRDP4_kWh")],
    "sol": [
        ("MCC PANOLARI (SIEMENS)", "mcc", [
            ("2BK-D01", "MCC_2BK_D01_kWh"), ("2BK-D02", "MCC_2BK_D02_kWh"),
            ("4BK-E01", "MCC_4BK_E01_kWh"), ("4BK-E02", "MCC_4BK_E02_kWh"),
            ("4BK-F01", "MCC_4BK_F01_kWh"),
            ("CK-D01", "MCC_CK_D01_kWh"), ("CK-E01", "MCC_CK_E01_kWh"), ("CK-F01", "MCC_CK_F01_kWh")]),
        ("SOĞUTMA KULELERİ", "sogutma", [
            ("KULE-01", "Kule1_kWh"), ("KULE-02", "Kule2_kWh"), ("KULE-03", "Kule3_kWh")]),
    ],
    "sag": [
        ("MCC PANOLARI (JANITZA)", "mcc", [
            ("MCC-1", "MCC1_kWh"), ("MCC-2", "MCC2_kWh"), ("MCC-3", "MCC3_kWh"),
            ("MCC-4", "MCC4_kWh"), ("MCC-5", "MCC5_kWh"), ("MCC-6", "MCC6_kWh"), ("MCC-7", "MCC7_kWh")]),
        ("CHILLER", "sogutma", [
            ("CH-1", "Chiller1_kWh"), ("CH-2", "Chiller2_kWh"), ("CH-3", "Chiller3_kWh"),
            ("CH-4", "Chiller4_kWh"), ("CH-5", "Chiller5_kWh")]),
    ],
}

t = ED.topoloji(MASLAK)
sol = [(g, s, ch) for g, s, tr, ch in t["kumeler"] if tr == ED.GENEL]
sag = [(g, s, ch) for g, s, tr, ch in t["kumeler"] if tr == ED.MEKANIK]
c("Maslak: trafo kartları eski diyagramla aynı (Bina Genel TRDP-1/3, Bina Mekanik TRDP-2/4)",
  t["genel"] == ESKI["genel"] and t["mekanik"] == ESKI["mekanik"], (t["genel"], t["mekanik"]))
c("Maslak: sol gruplar aynı ad, simge, sıra ve çiplerle (Siemens MCC, kuleler)", sol == ESKI["sol"], sol)
c("Maslak: sağ gruplar aynı (Janitza MCC, chiller)", sag == ESKI["sag"], sag)
c("Maslak: kojen kırılımı K1..K4", t["uretim"] == [("K%d" % i, "Kojen%d_kWh" % i) for i in range(1, 5)], t["uretim"])
c("Maslak: 'Diğer sayaçlar' boş (şebeke ve kojen üst kartta)", t["yersiz"] == [], [s["ad"] for s in t["yersiz"]])

# ── Panelden eklenen yeni sayaçlar ──
ek = MASLAK + [{"ad": "TRDP-5", "tur": "trafo", "sutun": "S_TRDP_5_kWh"}]
c("yeni trafo (yer seçilmemiş) → Bina Genel'e kart olarak girer",
  ED.topoloji(ek)["genel"][-1] == ("TRDP-5", "S_TRDP_5_kWh"))
ek[-1]["diyagram"] = "mekanik"
c("DİYAGRAM = Bina Mekanik seçilen trafo → Bina Mekanik", ED.topoloji(ek)["mekanik"][-1] == ("TRDP-5", "S_TRDP_5_kWh"))
ek[-1]["diyagram"] = "yok"
c("DİYAGRAM = Yok → 'Diğer sayaçlar'", [s["ad"] for s in ED.topoloji(ek)["yersiz"]] == ["TRDP-5"])

ek = MASLAK + [{"ad": "MCC-8", "tur": "alt_sayac", "sutun": "S_MCC_8_kWh", "diyagram": "mekanik",
                "grup": "mcc panoları (janitza)"}]
g = {k[0]: k for k in ED.topoloji(ek)["kumeler"]}
c("var olan gruba yazılan sayaç o grubun sonuna eklenir (yazım farkı önemsiz)",
  g["MCC PANOLARI (JANITZA)"][3][-1] == ("MCC-8", "S_MCC_8_kWh") and len(g) == 4, list(g))
ek = [{"ad": "KULE-A", "tur": "alt_sayac", "sutun": "S_KULE_A_kWh", "diyagram": "genel", "grup": "soğutma kuleleri"},
      {"ad": "P-1", "tur": "alt_sayac", "sutun": "S_P_1_kWh", "diyagram": "genel", "grup": "pompa panoları"},
      {"ad": "CH-A", "tur": "chiller", "sutun": "S_CH_A_kWh"},
      {"ad": "TR-A", "tur": "trafo", "sutun": "S_TR_A_kWh"},
      {"ad": "SU", "tur": "su_ana", "sutun": "S_SU_m3", "kaynak": "bms"},
      {"ad": "EDAS", "tur": "sebeke", "sutun": "Sebeke_Tuketim_kWh"}]
t2 = ED.topoloji(ek)
c("yeni lokasyon: trafo Bina Genel'de, chiller Bina Mekanik / CHILLER'da",
  t2["genel"] == [("TR-A", "S_TR_A_kWh")] and
  ("CHILLER", "sogutma", ED.MEKANIK, [("CH-A", "S_CH_A_kWh")]) in t2["kumeler"], t2)
c("grup adı Türkçe büyük harf, kule grubu soğutma simgesi, diğeri MCC simgesi",
  ("SOĞUTMA KULELERİ", "sogutma", ED.GENEL, [("KULE-A", "S_KULE_A_kWh")]) in t2["kumeler"]
  and ("POMPA PANOLARI", "mcc", ED.GENEL, [("P-1", "S_P_1_kWh")]) in t2["kumeler"], t2["kumeler"])
c("su sayacı diyagrama girmez ('Diğer sayaçlar'), şebeke hiç listelenmez",
  [s["ad"] for s in t2["yersiz"]] == ["SU"], [s["ad"] for s in t2["yersiz"]])
c("yer seçilmemiş alt sayaç 'Diğer sayaçlar'da kalır",
  [s["ad"] for s in ED.topoloji([{"ad": "X", "tur": "alt_sayac", "sutun": "S_X_kWh"}])["yersiz"]] == ["X"])
c("boş lokasyon: iskelet boş, hata yok", ED.topoloji([]) == {"genel": [], "mekanik": [], "kumeler": [],
                                                              "uretim": [], "yersiz": []})

# ── Kayda yazılan alanlar ──
tr5 = {"ad": "TRDP-5", "tur": "trafo", "sutun": "S_TRDP_5_kWh"}
c("otomatik yerle aynı seçim dosyaya yazılmaz", ED.kayit_alanlari(tr5, "Bina Genel", None) == {}
  and ED.kayit_alanlari(dict(MASLAK[1]), "Bina Mekanik", None) == {})
c("farklı seçim yazılır", ED.kayit_alanlari(tr5, "Bina Mekanik", "x") == {"diyagram": "mekanik"})
c("grup Türkçe büyük harfle yazılır",
  ED.kayit_alanlari({"ad": "P", "tur": "alt_sayac", "sutun": "S_P_kWh"}, "Bina Genel", "pompa panoları")
  == {"diyagram": "genel", "grup": "POMPA PANOLARI"})
c("Maslak sayacının paneldeki yeri dolu görünür (CHILLER-1 → Bina Mekanik / CHILLER)",
  ED.panel_alanlari(next(s for s in MASLAK if s["ad"] == "CHILLER-1")) == {"DİYAGRAM": "Bina Mekanik", "GRUP": "CHILLER"})
c("Bina Mekanik notu: ölçülen TRDP-2/4 ya da eksik ölçüm",
  ED.trafo_notu(["TRDP-2", "TRDP-4"], [5, 6]) == "ölçülen TRDP-2/4"
  and ED.trafo_notu(["TRDP-2", "TRDP-4"], [5, None]) == "eksik trafo ölçümü" and ED.trafo_notu([], []) == "")

# ── Trafo farkı rozeti (15.12.2026) ──
_f = ED.trafo_farki(56311, [19023, 7158, 13022, 11614])          # Maslak 13.12.2026
c("trafo farkı: 5.494 kWh, %9,8", _f and round(_f[0]) == 5494 and round(_f[1], 1) == 9.8, _f)
c("bir trafo okunmamışsa fark gösterilmez", ED.trafo_farki(56311, [19023, None, 13022, 11614]) is None
  and ED.trafo_farki(56311, [19023, 0, 13022, 11614]) is None)
c("trafo ya da hastane toplamı yoksa fark yok", ED.trafo_farki(56311, []) is None and ED.trafo_farki(0, [5]) is None)
c("trafo toplamı büyükse fark eksi", ED.trafo_farki(100, [110]) == (-10, -10.0))
_p = open(os.path.join(BURASI, "enerji_diyagrami_gorunum.py"), encoding="utf-8").read()   # rozet burada çizilir
_mz = open(os.path.join(BURASI, "static", "index.html"), encoding="utf-8").read()
c("rozet rengi Mekanik Zeka'nın Kritik rengi", "--danger: #d03b3b" in _mz and ".tfark .tfv{color:#d03b3b!important" in _p)
c("rozet hareketli; hareket azaltma tercihine uyar", "animation:edFarkNabiz" in _p and "animation:edFarkHalka" in _p
  and "prefers-reduced-motion:reduce){#ed-root .tfark" in _p)

# ── Panel yolu: kaydet → sayaclar.json → mevcut → Excel ──
d = tempfile.mkdtemp(prefix="diyagram_")
os.makedirs(os.path.join(d, "ayar"))
for f in ("sayaclar.json", "bacnet_noktalari.json", "bacnet_okuma_sablonu.xlsx", "bacnet_esleme.json",
          "lokasyon_profili.json"):
    shutil.copy(os.path.join(BURASI, "ornek_ayar", "maslak", f), os.path.join(d, "ayar", f))
m = D.mevcut(d)
c("panel tablosunda DİYAGRAM / GRUP sütunları dolu (Maslak otomatik)",
  next(s for s in m["analizorler"] if s["AD"] == "KULE-1")["DİYAGRAM"] == "Bina Genel"
  and next(s for s in m["analizorler"] if s["AD"] == "KULE-1")["GRUP"] == "SOĞUTMA KULELERİ")
yeni = D.normalize({"analizorler": [dict(s) for s in m["analizorler"]] + [
    {"AD": "TRDP-5", "IP ADRESI": "172.70.131.185", "MARKA": "Siemens", "TÜR": "trafo", "KRİTİK": "Hayır",
     "DİYAGRAM": "bina mekanik"},
    {"AD": "POMPA-1", "IP ADRESI": "172.70.131.186", "MARKA": "Janitza", "TÜR": "alt_sayac", "KRİTİK": "Hayır",
     "DİYAGRAM": "Bina Genel", "GRUP": "Pompa panoları"}]})
c("doğrulama hatasız", not D.dogrula(yeni, d)[0], D.dogrula(yeni, d)[0])
D.kaydet(yeni, d, yeniden_baslat=False)
sj = json.load(open(os.path.join(d, "ayar", "sayaclar.json"), encoding="utf-8"))["sayaclar"]
c("Maslak sayaçlarına alan eklenmez (otomatik yer korunur)",
  all("diyagram" not in s for s in sj if s["ad"] not in ("TRDP-5", "POMPA-1")))
c("seçilen yer sayaclar.json'a yazılır",
  next(s for s in sj if s["ad"] == "TRDP-5").get("diyagram") == "mekanik"
  and {k: next(s for s in sj if s["ad"] == "POMPA-1").get(k) for k in ("diyagram", "grup")}
  == {"diyagram": "genel", "grup": "POMPA PANOLARI"}, sj[-2:])
t3 = ED.topoloji(sj)
c("diyagram yeni sayaçlarla oluşur", t3["mekanik"][-1] == ("TRDP-5", "S_TRDP_5_kWh")
  and any(k[0] == "POMPA PANOLARI" for k in t3["kumeler"]), t3["mekanik"])
m2 = D.mevcut(d)
x = D.excel_oku(D.excel_yaz(m2, "Maslak", d))
c("Excel gidiş-dönüşünde DİYAGRAM / GRUP korunur", not D.fark_var(D.fark(m2, {"analizorler": x["analizorler"]})),
  D.fark(m2, {"analizorler": x["analizorler"]}))
c("geçersiz DİYAGRAM yakalanır", D.dogrula(D.normalize({"analizorler": [
    {"AD": "X", "IP ADRESI": "10.0.0.1", "MARKA": "Siemens", "TÜR": "trafo", "DİYAGRAM": "çatı"}]}))[0])
# ── Analizörde birim (kWh / m³) ve yeni grubun kartı (15.12.2026) ──
import sayac_gunluk  # noqa: E402
import sayaclar  # noqa: E402


def an_ekle(*satirlar, **kw):
    """Kayıtlı listeye satır ekleyip (ya da kw['degistir'] ile değiştirip) panel yolundan geçirir."""
    simdi = D.mevcut(d)
    degistir = kw.get("degistir") or {}
    liste = [dict(s, **degistir.get(s["AD"], {})) for s in simdi["analizorler"]] + [dict(s) for s in satirlar]
    v = D.normalize({"analizorler": liste})
    yer = D.diyagrama_yerlestir(v, simdi)
    return v, yer, D.dogrula(v, d)[0], simdi


def gaz(ad, son, **ek):
    return dict({"AD": ad, "IP ADRESI": "172.70.132.%d" % son, "MARKA": "Siemens", "TÜR": "kontrol",
                 "KRİTİK": "Hayır"}, **ek)


def sayac(ad):
    return next((s for s in sayaclar.yukle(d) if s["ad"] == ad), {})


v, yer, h, simdi = an_ekle(
    gaz("KOJEN-1 DOGALGAZ", 1, **{"BİRİM": "m³", "GRUP": "Kojen doğalgaz"}),
    gaz("KOJEN-2 DOGALGAZ", 2, **{"BİRİM": "m3", "GRUP": "KOJEN DOĞALGAZ", "DİYAGRAM": "Yok"}),
    gaz("SU ANA", 3, **{"TÜR": "su_ana", "GRUP": "Su"}),
    gaz("POMPA-2", 4, **{"TÜR": "alt_sayac", "GRUP": "pompa panoları"}))
c("birim + yeni grup: doğrulama hatasız", not h, h)
c("yeni grup Bina Mekanik'e, var olan grup kendi tarafına yerleşir (DİYAGRAM boş ya da Yok iken)",
  yer == [("KOJEN-1 DOGALGAZ", "KOJEN DOĞALGAZ", "Bina Mekanik"), ("KOJEN-2 DOGALGAZ", "KOJEN DOĞALGAZ", "Bina Mekanik"),
          ("SU ANA", "SU", "Bina Mekanik"), ("POMPA-2", "POMPA PANOLARI", "Bina Genel")], yer)
c("m³ için önizleme uyarısı (ilk okumayı karşılaştırın)",
  any("KOJEN-1 DOGALGAZ → m³" in x for x in D.tur_uyarilari(simdi, v)), D.tur_uyarilari(simdi, v))
D.kaydet(v, d, yeniden_baslat=False)
k1 = sayac("KOJEN-1 DOGALGAZ")
c("m³ sayacı: birim ve sütun m³", k1.get("birim") == "m³" and k1.get("sutun") == "S_KOJEN_1_DOGALGAZ_m3", k1)
c("su türü: birim boşken de m³", sayac("SU ANA").get("birim") == "m³" and sayac("SU ANA").get("sutun") == "S_SU_ANA_m3")
c("kWh sayaçlarına birim alanı yazılmaz", all("birim" not in s for s in sayaclar.yukle(d)
                                             if s["ad"] not in ("KOJEN-1 DOGALGAZ", "KOJEN-2 DOGALGAZ", "SU ANA")))
c("m³ sayacı merkeze m³ olarak gider", [x["birim"] for x in sayac_gunluk.satirlar(
    [{"Tarih": "2026-12-15", "S_KOJEN_1_DOGALGAZ_m3": 5.0}], "maslak", d)["2026-12-15"]] == ["m³"])
an_l = {a["name"]: a for a in sayaclar.analizorler(d)}
c("m³ sayacı canlı kW listesinde okunmaz, elektrik sayacı okunur",
  an_l["KOJEN-1 DOGALGAZ"].get("guc") is False and an_l["SU ANA"].get("guc") is False
  and "guc" not in an_l["TRDP-1"] and "birim" not in an_l["TRDP-1"])
c("su sayacı Su Tüketimi'ne girer, elektrik toplamlarına girmez", sayaclar.adlar("su_ana", d) == ["SU ANA"]
  and not {"SU ANA", "KOJEN-1 DOGALGAZ"} & set(sayaclar.adlar(("trafo", "uretim", "chiller", "alt_sayac"), d)))
kart = {k[0]: k for k in ED.topoloji(sayaclar.yukle(d))["kumeler"]}
c("yeni grupların kartı çizilir (doğalgaz ve su simgesi, iki sayaç bir kartta)",
  kart["KOJEN DOĞALGAZ"][1:3] == ("dogalgaz", ED.MEKANIK) and len(kart["KOJEN DOĞALGAZ"][3]) == 2
  and kart["SU"][1] == "su" and len(kart["POMPA PANOLARI"][3]) == 2, kart)
c("kayıttan sonra panelde kaydedilmemiş değişiklik görünmez",
  not D.fark_var(D.fark(D.mevcut(d), D.normalize({"analizorler": D.mevcut(d)["analizorler"]}))))
x = D.excel_oku(D.excel_yaz(D.mevcut(d), "Maslak", d))
c("Excel gidiş-dönüşünde BİRİM korunur", not D.fark_var(D.fark(D.mevcut(d), {"analizorler": x["analizorler"]})))
eski_xl = {"analizorler": [dict(s, **{"BİRİM": None}) for s in x["analizorler"]]}
D.tamamla(eski_xl, D.mevcut(d))
c("BİRİM sütunu olmayan eski Excel m³'ü kWh'e çevirmez",
  not D.fark_var(D.fark(D.mevcut(d), D.normalize(eski_xl))))

v, yer, h, _ = an_ekle(degistir={"KOJEN-2 DOGALGAZ": {"DİYAGRAM": "Yok"}, "POMPA-1": {"TÜR": "kontrol", "BİRİM": "m³"}})
c("kartı olan sayaçta 'Yok' seçilirse karttan çıkar", not h and yer == [] and
  next(s for s in v["analizorler"] if s["AD"] == "KOJEN-2 DOGALGAZ")["GRUP"] is None, (h, yer))
D.kaydet(v, d, yeniden_baslat=False)
kart = {k[0]: k for k in ED.topoloji(sayaclar.yukle(d))["kumeler"]}
c("… diyagramda tek sayaç kalır", [a for a, _ in kart["KOJEN DOĞALGAZ"][3]] == ["KOJEN-1 DOGALGAZ"], kart["KOJEN DOĞALGAZ"])
c("birimi değişen sayaç yeni sütuna geçer (kWh geçmişi m³ ile karışmaz)",
  sayac("POMPA-1").get("sutun") == "S_POMPA_1_m3" and sayac("TRDP-1").get("sutun") == "TRDP1_kWh", sayac("POMPA-1"))

for ad, tur, birim, aranan in (("m³ + alt_sayac", "alt_sayac", "m³", "elektrik toplamına girer"),
                               ("su_ana + kWh", "su_ana", "kWh", "BİRİM'i m³ seçin"),
                               ("tanınmayan birim", "kontrol", "litre", "BİRİM geçersiz")):
    hh = D.dogrula(D.normalize({"analizorler": [gaz("X", 9, **{"TÜR": tur, "BİRİM": birim})]}))[0]
    c("%s kaydedilmez" % ad, len(hh) == 1 and aranan in hh[0], hh)
c("grup başlığı: farklı birimler toplanmaz",
  ED.grup_ozeti([(10, "kWh", True), (None, "kWh", True), (5, "m³", False), (7, "m³", False)])
  == {"elektrik": 10, "diger": [("m³", 12)]}
  and ED.grup_ozeti([(5, "m³", False)]) == {"elektrik": None, "diger": [("m³", 5)]})
shutil.rmtree(d, ignore_errors=True)

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
