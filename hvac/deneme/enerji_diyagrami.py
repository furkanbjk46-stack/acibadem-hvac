# -*- coding: utf-8 -*-
"""
ENERJİ DİYAGRAMI YERLEŞİMİ — her lokasyonda aynı iskelet, sayaç listesinden oluşur (30.11.2026)
==========================================================================================

Kullanıcı kararı (30.11.2026): Enerji Diyagramı lokasyonlarda STANDART olacak; personel Lokasyon
Donanımı'ndan sayaç ekledikçe diyagram kendiliğinden oluşur. Eskiden yerleşim app_portal'da yalnız
Maslak için elle yazılıydı (ENERJI_TOPOLOJI); panelden eklenen sayaç "Diğer sayaçlar"a düşüyordu.

İskelet:
  Hastane Genel Toplam (Şebeke + Kojen üretimi)
  ├─ Bina Genel   : trafo kartları + alt sayaç grupları (ör. MCC panoları, soğutma kuleleri)
  └─ Bina Mekanik : trafo kartları + alt sayaç grupları (ör. MCC panoları, chiller)

Sayacın yeri ayar/sayaclar.json'daki iki alandan gelir (panelde DİYAGRAM / GRUP sütunları):
  "diyagram": "genel" | "mekanik" | "yok"      "grup": "MCC PANOLARI" (trafo dışındakiler için)
Alan yoksa yer OTOMATİK belirlenir (varsayilan_yer):
  1. Maslak'ın eski elle yazılı yerleşimi (sütun adından) — Maslak dosyasına dokunmadan aynı görünüm
  2. trafo → Bina Genel · chiller → Bina Mekanik / CHILLER
  3. diğerleri → diyagramda yer yok ("Diğer sayaçlar"; panelden yer seçilir)
Panel yalnız otomatikten FARKLI seçimi dosyaya yazar.

Bu modül yalnız yerleşimi hesaplar (Streamlit yok, test edilebilir). Toplamlar diyagramda bu
yerleşimden hesaplanır; Şebeke / Hastane toplamı kuralı enerji_hesap.py'dedir ve değişmedi.
"""
import re

GENEL, MEKANIK, YOK = "genel", "mekanik", "yok"
TARAF_ETIKET = {GENEL: "Bina Genel", MEKANIK: "Bina Mekanik", YOK: "Yok"}
ETIKET_TARAF = {v: k for k, v in TARAF_ETIKET.items()}
# Trafo dışındaki türün grubu seçilmemişse
VARSAYILAN_GRUP = {"chiller": "CHILLER", "alt_sayac": "ALT SAYAÇLAR", "kontrol": "KONTROL SAYAÇLARI"}
# Diyagramda yer alabilecek türler (elektrik). Şebeke ve üretim üst kartta gösterilir.
YERLESEBILIR = ("trafo", "chiller", "alt_sayac", "kontrol")

# Maslak'ın 30.11.2026'ya kadarki elle yazılı yerleşimi: sütun → (taraf, grup, kısa etiket).
# Grup sırası = bu listedeki ilk görünüş (sol: Siemens MCC, kuleler · sağ: Janitza MCC, chiller).
_ESKI = [
    ("TRDP1_kWh", GENEL, None, "TRDP-1"), ("TRDP3_kWh", GENEL, None, "TRDP-3"),
    ("TRDP2_kWh", MEKANIK, None, "TRDP-2"), ("TRDP4_kWh", MEKANIK, None, "TRDP-4"),
] + [("MCC_%s_kWh" % k.replace("-", "_"), GENEL, "MCC PANOLARI (SIEMENS)", k)
     for k in ("2BK-D01", "2BK-D02", "4BK-E01", "4BK-E02", "4BK-F01", "CK-D01", "CK-E01", "CK-F01")] \
  + [("Kule%d_kWh" % i, GENEL, "SOĞUTMA KULELERİ", "KULE-%02d" % i) for i in range(1, 4)] \
  + [("MCC%d_kWh" % i, MEKANIK, "MCC PANOLARI (JANITZA)", "MCC-%d" % i) for i in range(1, 8)] \
  + [("Chiller%d_kWh" % i, MEKANIK, "CHILLER", "CH-%d" % i) for i in range(1, 6)]
_ESKI_YER = {s: (t, g, e) for s, t, g, e in _ESKI}
_ESKI_SIRA = {s: i for i, (s, _, _, _) in enumerate(_ESKI)}
_ESKI_GRUP_SIMGE = {"MCC PANOLARI (SIEMENS)": "mcc", "MCC PANOLARI (JANITZA)": "mcc",
                    "SOĞUTMA KULELERİ": "sogutma", "CHILLER": "sogutma"}
_TR = str.maketrans("ıİğĞüÜşŞöÖçÇ", "iIgGuUsSoOcC")


def _katla(s) -> str:
    return re.sub(r"[^a-z0-9]", "", str(s or "").translate(_TR).lower())


def _grup_adi(grup) -> str:
    """Grup adı Türkçe büyük harfle (kuleleri → KULELERİ); karşılaştırma _katla ile."""
    return re.sub(r"\s+", " ", str(grup or "")).strip().translate({ord("i"): "İ", ord("ı"): "I"}).upper()


def varsayilan_yer(s: dict) -> tuple:
    """Kayıtta alan yokken sayacın yeri: (taraf, grup). Trafoda grup None."""
    eski = _ESKI_YER.get(s.get("sutun"))
    if eski:
        return eski[0], eski[1]
    tur = s.get("tur")
    if tur == "trafo":
        return GENEL, None
    if tur == "chiller":
        return MEKANIK, VARSAYILAN_GRUP["chiller"]
    return YOK, None


def yer(s: dict) -> tuple:
    """Sayacın diyagramdaki yeri: (taraf, grup). Kayıttaki seçim varsa o, yoksa otomatik."""
    if s.get("tur") not in YERLESEBILIR:
        return YOK, None
    taraf = s.get("diyagram")
    if taraf not in (GENEL, MEKANIK, YOK):
        return varsayilan_yer(s)
    if taraf == YOK or s.get("tur") == "trafo":
        return taraf, None
    grup = _grup_adi(s.get("grup"))
    if not grup:
        v_taraf, v_grup = varsayilan_yer(s)
        grup = v_grup if v_grup else VARSAYILAN_GRUP.get(s.get("tur"), "DİĞER")
    return taraf, grup


def etiket(s: dict) -> str:
    eski = _ESKI_YER.get(s.get("sutun"))
    return eski[2] if eski else str(s.get("ad") or s.get("sutun") or "")


def kayit_alanlari(s: dict, taraf_etiketi, grup) -> dict:
    """Panelde seçilen yer → sayaclar.json'a yazılacak alanlar. Otomatik yerle aynıysa {} (dosya sade kalır)."""
    taraf = ETIKET_TARAF.get(taraf_etiketi) if taraf_etiketi else None
    if taraf is None or s.get("tur") not in YERLESEBILIR:
        return {}
    grup = None if (taraf == YOK or s.get("tur") == "trafo") else (_grup_adi(grup) or None)
    secilen = yer(dict(s, diyagram=taraf, grup=grup))
    if secilen == varsayilan_yer(s):
        return {}
    alan = {"diyagram": taraf}
    if secilen[1]:
        alan["grup"] = secilen[1]
    return alan


def panel_alanlari(s: dict) -> dict:
    """sayaclar.json satırı → panel tablosundaki DİYAGRAM / GRUP (otomatik yer de görünür)."""
    if s.get("tur") not in YERLESEBILIR:
        return {"DİYAGRAM": None, "GRUP": None}
    taraf, grup = yer(s)
    return {"DİYAGRAM": TARAF_ETIKET[taraf], "GRUP": grup}


def _simge(grup, uyeler) -> str:
    if grup in _ESKI_GRUP_SIMGE:
        return _ESKI_GRUP_SIMGE[grup]
    k = _katla(grup)
    if any(u.get("tur") == "chiller" for u in uyeler) or any(x in k for x in ("chiller", "kule", "sogutma")):
        return "sogutma"
    return "mcc"


def topoloji(sayaclar: list) -> dict:
    """Sayaç listesinden diyagram yerleşimi.

    {"genel": [(etiket, sütun)], "mekanik": [...],                  # trafo kartları
     "kumeler": [(grup, simge, taraf, [(etiket, sütun)])],           # alt sayaç grupları
     "uretim": [(etiket, sütun)],                                    # kojen kırılımı
     "yersiz": [sayaç satırı]}                                       # "Diğer sayaçlar"
    """
    liste = [s for s in sayaclar or [] if s.get("sutun")]
    sira = {id(s): (_ESKI_SIRA.get(s["sutun"], len(_ESKI) + i)) for i, s in enumerate(liste)}
    sirali = sorted(liste, key=lambda s: sira[id(s)])
    topo = {GENEL: [], MEKANIK: [], "kumeler": [], "uretim": [], "yersiz": []}
    gruplar = {}
    for s in sirali:
        tur = s.get("tur")
        if tur == "uretim":
            topo["uretim"].append((("K%s" % s["sutun"][5]) if re.fullmatch(r"Kojen\d_kWh", s["sutun"])
                                   else str(s.get("ad")), s["sutun"]))
            continue
        if tur == "sebeke":
            continue
        taraf, grup = yer(s)
        if taraf == YOK:
            topo["yersiz"].append(s)
        elif tur == "trafo":
            topo[taraf].append((etiket(s), s["sutun"]))
        else:
            anahtar = (taraf, _katla(grup))
            if anahtar not in gruplar:
                gruplar[anahtar] = [grup, taraf, []]
            gruplar[anahtar][2].append(s)
    for grup, taraf, uyeler in gruplar.values():
        topo["kumeler"].append((grup, _simge(grup, uyeler), taraf, [(etiket(u), u["sutun"]) for u in uyeler]))
    return topo


def trafo_farki(hastane_genel, trafo_degerleri: list):
    """Hastane Genel Toplam − trafo toplamı: (kWh, hastane toplamına oranı %) ya da None (15.12.2026).

    Trafolardan biri okunmamışsa fark ölçüm eksikliğinden doğar; yanıltmasın diye None döner.
    """
    if not trafo_degerleri or not (hastane_genel or 0) > 0 or not all((v or 0) > 0 for v in trafo_degerleri):
        return None
    fark = hastane_genel - sum(trafo_degerleri)
    return fark, fark / hastane_genel * 100


def trafo_notu(adlar: list, degerler: list) -> str:
    """Bina Mekanik başlığındaki kaynak notu: 'ölçülen TRDP-2/4' ya da eksik ölçüm."""
    if not adlar:
        return ""
    if not all((v or 0) > 0 for v in degerler):
        return "eksik trafo ölçümü"
    on = "TRDP-"
    if all(a.startswith(on) for a in adlar):
        return "ölçülen " + on + "/".join(a[len(on):] for a in adlar)
    return "ölçülen " + " + ".join(adlar)
