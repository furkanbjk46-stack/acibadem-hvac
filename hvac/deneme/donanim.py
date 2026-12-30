# -*- coding: utf-8 -*-
"""
LOKASYON DONANIMI — ayar panelinin çekirdeği (14.11.2026, yayın sonrası ilk iş)
==============================================================================

Saha ekibi analizör ve BMS (BACnet) listelerini EXCEL olarak verir ya da panelden tek tek girer.
İki yol da aynı tablolardan geçer: oku → doğrula → önizleme (fark) → onay → yedek + yaz.

Tablolar (sütun adları standart şablonla aynı: belgeler/lokasyon_donanim_sablonu/):
  analizorler : AD, IP ADRESI, BİNA, MARKA, TÜR, KRİTİK, NOT          → ayar/sayaclar.json
  bms         : Gateway IP … Point Name, Durum                        → ayar/bacnet_okuma_sablonu.xlsx
  ahu         : Bina, Santral, Nokta Tipi, Gateway IP … Obj. Instance → ayar/bacnet_noktalari.json
  salon       : Bina, Salon, Santral, salona özel sınırlar            → ayar/ameliyathaneler.json (30.12.2026)
  salon_nokta : Bina, Salon, Nokta Tipi, Gateway IP … Obj. Instance   → ayar/bacnet_noktalari.json (nokta tipi ayırır)

IP'si olmayan analizör (sayaç henüz bağlı değil) ile "okunacak" / "yazılabilir değer" BMS noktaları
programın okuduğu dosyalara GİRMEZ; ayar/donanim_bekleyen.json'da saklanır (liste kaybolmasın).
Yazılabilir noktalar oto-set'in kendi ayarındadır (korunan alan): panel yalnız listeler.

BMS "Nokta Türü" (26.11.2026): sayaç · ölçüm · durum · set · diğer. "sayaç" seçilen nokta (su, gaz, ısı ya da
BMS'ten gelen elektrik sayacı) "Sayaç Türü" ve "Çarpan" ile ayar/sayaclar.json'a kaynak=bms olarak yazılır:
23:59'da analizörlerle birlikte okunur, günlük farkı alınır, türüne göre toplamlara ve ortak sütunlara
(su_ana → Su_Tuketimi_m3 …) girer. Diğer türler bilgi ve doğrulama içindir: noktanın programdaki anlamını
yine STANDART NOKTA ADLARI belirler (hangi chiller'ın durumu vb.); seçilen tür adla uyuşmazsa uyarı verilir.

Kayıt: önce yedek (durum/donanim_yedek/<zaman>/), sonra atomik yazım, sonra _restart.flag
(portal_watchdog programı yeniden başlatır; analizör listesi açılışta okunur). Değişiklik ayar/
altında olduğu için ayar_kaydi ile merkeze de gider (K1).
"""
import hashlib
import hmac
import io
import ipaddress
import json
import os
import re
import shutil
import tempfile
from datetime import datetime

import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))

AN_SUTUN = ["AD", "IP ADRESI", "BİNA", "MARKA", "TÜR", "BİRİM", "KRİTİK", "DİYAGRAM", "GRUP", "NOT"]
BMS_ADRES = ["Gateway IP", "Network (DNET)", "MAC (DADR)", "Device Instance ID", "Object Type",
             "Object Instance", "Point Name"]                  # okuma şablonuna yazılan sütunlar
BMS_SUTUN = BMS_ADRES + ["Durum", "Nokta Türü", "Sayaç Türü", "Çarpan"]
AHU_SUTUN = ["Bina", "Santral", "Nokta Tipi", "Gateway IP", "Network (DNET)", "MAC (DADR)",
             "Object Type", "Object Instance"]
SALON_SINIR = {"Üfleme En Az": "ufleme_min", "Üfleme En Çok": "ufleme_max", "Emiş En Az": "emis_min",
               "Emiş En Çok": "emis_max", "Fark Basınç En Az": "basinc_min"}      # boş = genel sınır (Ayarlar)
SALON_SUTUN = ["Bina", "Salon", "Santral"] + list(SALON_SINIR) + ["Not"]
SALON_NOKTA_SUTUN = ["Bina", "Salon"] + AHU_SUTUN[2:]
SUTUNLAR = {"analizorler": AN_SUTUN, "bms": BMS_SUTUN, "ahu": AHU_SUTUN, "salon": SALON_SUTUN,
            "salon_nokta": SALON_NOKTA_SUTUN}
TABLO_ADI = {"analizorler": "Analizörler", "bms": "BMS okuma noktaları", "ahu": "AHU noktaları",
             "salon": "Ameliyathaneler", "salon_nokta": "Ameliyathane noktaları"}

MARKALAR = ("Siemens", "Janitza")
import sayaclar as _sayaclar  # noqa: E402
TURLER = _sayaclar.TURLER              # analizör (Modbus): elektrik + su / gaz / ısı (15.12.2026)
BIRIMLER = _sayaclar.BIRIMLER          # kWh / m³; boş = türün birimi
import enerji_diyagrami as _ed  # noqa: E402
# Enerji Diyagramı'ndaki yer (30.11.2026): boş = otomatik (enerji_diyagrami.varsayilan_yer)
DIYAGRAM_YERLERI = tuple(_ed.TARAF_ETIKET[t] for t in (_ed.GENEL, _ed.MEKANIK, _ed.YOK))
SAYAC_TURLERI = _sayaclar.TURLER                                               # BMS sayacı: elektrik + su/gaz/ısı
SAYAC, OLCUM, DURUM_NOKTA, SET_NOKTA, DIGER = "sayaç", "ölçüm", "durum", "set", "diğer"
NOKTA_TURLERI = (SAYAC, OLCUM, DURUM_NOKTA, SET_NOKTA, DIGER)
EVET_HAYIR = ("Evet", "Hayır")
OKUNAN, YAZILABILIR, OKUNACAK = "okunan değer", "yazılabilir değer", "okunacak"
DURUMLAR = (OKUNAN, YAZILABILIR, OKUNACAK)
NOKTA_TIPLERI = ("SAT (°C)", "Return (°C)", "Set (°C)", "Heat Valve (%)", "Cool Valve (%)",
                 "Start/Stop", "Basınç (Pa)")
import ameliyathane as _aml  # noqa: E402
SALON_NOKTA_TIPLERI = _aml.NOKTA_TIPLERI
TAMSAYI = ("Network (DNET)", "Device Instance ID", "Object Type", "Object Instance")

SAYAC_DOSYA = "ayar/sayaclar.json"
SABLON_DOSYA = "configs/hedefli_okuma_sablonu_2.xlsx"     # yollar: ayar/bacnet_okuma_sablonu.xlsx
NOKTA_DOSYA = "configs/ahu_nokta_konfig.json"              # yollar: ayar/bacnet_noktalari.json
BEKLEYEN_DOSYA = "ayar/donanim_bekleyen.json"
SIFRE_DOSYA = "ayar/panel_sifresi.json"                    # merkeze gitmez (ayar_kaydi.GIZLI)
YEDEK_KLASOR = "durum/donanim_yedek"
GUNLUK_DOSYA = "durum/donanim_paneli_gunluk.jsonl"
SABLON_SAYFA = "Sheet1"


# ═══════════════════════════ yardımcılar ═══════════════════════════
_TR = str.maketrans("ıİğĞüÜşŞöÖçÇ", "iIgGuUsSoOcC")


def _katla(s) -> str:
    """Karşılaştırma için: Türkçe harf / büyük-küçük / boşluk farkı yok sayılır."""
    return re.sub(r"[^a-z0-9]", "", str(s or "").translate(_TR).lower())


def _bos(v) -> bool:
    if v is None or type(v).__name__ in ("NAType", "NaTType"):     # pandas pd.NA / NaT (panel tablosu)
        return True
    try:
        if v != v:            # NaN
            return True
    except Exception:
        pass
    return isinstance(v, str) and not v.strip()


def _metin(v):
    if _bos(v):
        return None
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return str(v).strip()


def _tamsayi(v):
    if _bos(v):
        return None
    if isinstance(v, bool):
        raise ValueError
    if isinstance(v, (int,)):
        return int(v)
    if isinstance(v, float):
        if not v.is_integer():
            raise ValueError
        return int(v)
    s = str(v).strip()
    return int(float(s)) if re.fullmatch(r"-?\d+(\.0+)?", s) else int(s)


def _secim(v, secenekler):
    """Serbest yazımı seçeneğe oturt (büyük-küçük / Türkçe harf farkı); bulunamazsa olduğu gibi."""
    if _bos(v):
        return None
    k = _katla(v)
    for s in secenekler:
        if _katla(s) == k:
            return s
    return str(v).strip()


def _durum(v):
    if _bos(v):
        return OKUNAN
    k = _katla(v)
    if "yaz" in k:
        return YAZILABILIR
    if "okunacak" in k or "eklenecek" in k:
        return OKUNACAK
    if "okun" in k:
        return OKUNAN
    return str(v).strip()


def _evet(v):
    if isinstance(v, bool):
        return "Evet" if v else "Hayır"
    if _bos(v):
        return None
    k = _katla(v)
    if k in ("evet", "e", "1", "true", "kritik", "var"):
        return "Evet"
    if k in ("hayir", "h", "0", "false", "yok"):
        return "Hayır"
    return str(v).strip()


def _ip_gecerli(s) -> bool:
    try:
        return isinstance(ipaddress.ip_address(str(s).strip()), ipaddress.IPv4Address)
    except ValueError:
        return False


def _mac(v):
    """'0x011C' biçimi (BMS listesindeki gibi); sayı girilmişse onaltılıya çevrilir."""
    if _bos(v):
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return "0x%04X" % int(v)
    s = str(v).strip()
    if re.fullmatch(r"0[xX][0-9A-Fa-f]+", s):
        return "0x" + s[2:].upper()
    return s


def _mac_gecerli(s) -> bool:
    return bool(re.fullmatch(r"0x[0-9A-F]+", str(s or "")))


def _atomik_yaz(yol, veri: bytes):
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    fd, gecici = tempfile.mkstemp(prefix=".donanim_", dir=os.path.dirname(yol))
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(veri)
        os.replace(gecici, yol)
    except BaseException:
        try:
            os.remove(gecici)
        except OSError:
            pass
        raise


def _json_oku(yol, varsayilan):
    try:
        with open(yol, encoding="utf-8-sig") as f:
            return json.load(f)
    except (OSError, ValueError):
        return varsayilan


def _birim(v, tur=None):
    """Panel / Excel birimi → "kWh" | "m³" (m3, sm³ de okunur). Boşsa türün birimi; tür de yoksa None.
    Tanınmayan yazım olduğu gibi kalır, doğrulamada yakalanır."""
    v = _metin(v)
    if not v:
        return _sayaclar.BIRIM.get(tur)
    k = v.lower().replace("³", "3").replace(" ", "")
    return {"kwh": "kWh", "m3": "m³", "sm3": "m³"}.get(k, v)


# ═══════════════════════════ mevcut durum ═══════════════════════════
def _yollar(base):
    return {"sayac": yollar.yol(SAYAC_DOSYA, base), "sablon": yollar.yol(SABLON_DOSYA, base),
            "nokta": yollar.yol(NOKTA_DOSYA, base), "bekleyen": yollar.yol(BEKLEYEN_DOSYA, base),
            "salon": yollar.yol(_aml.SALON_DOSYA, base)}


def mevcut(base: str = None) -> dict:
    """Programın şu an kullandığı donanım listesi, panel tablosu biçiminde."""
    base = base or BURASI
    y = _yollar(base)
    bekleyen = _json_oku(y["bekleyen"], {})
    veri = {t: [] for t in SUTUNLAR}

    sj = _json_oku(y["sayac"], {})
    bms_sayac = {}
    for s in (sj.get("sayaclar") if isinstance(sj, dict) else sj) or []:
        if _sayaclar.bms_mi(s):
            bms_sayac[_katla(s.get("nokta") or s.get("ad"))] = s
            continue
        veri["analizorler"].append({
            "AD": s.get("ad"), "IP ADRESI": s.get("ip") or None, "BİNA": s.get("bina"),
            "MARKA": _secim(s.get("marka"), MARKALAR), "TÜR": s.get("tur"),
            "BİRİM": _sayaclar.birim(s),
            "KRİTİK": "Evet" if s.get("kritik") else "Hayır", **_ed.panel_alanlari(s), "NOT": s.get("not")})
    for s in bekleyen.get("analizorler") or []:
        veri["analizorler"].append(dict({k: s.get(k) for k in AN_SUTUN}, **{"BİRİM": _birim(s.get("BİRİM"), s.get("TÜR"))}))

    if os.path.exists(y["sablon"]):
        import openpyxl
        wb = openpyxl.load_workbook(y["sablon"], read_only=True, data_only=True)
        ws = wb.worksheets[0]
        satirlar = list(ws.iter_rows(values_only=True))
        wb.close()
        if satirlar:
            bas = [_katla(c) for c in satirlar[0]]
            for r in satirlar[1:]:
                if all(_bos(c) for c in r):
                    continue
                d = {}
                for ad in BMS_ADRES:
                    i = bas.index(_katla(ad)) if _katla(ad) in bas else None
                    d[ad] = r[i] if i is not None and i < len(r) else None
                d["Durum"] = OKUNAN
                sy = bms_sayac.get(_katla(d.get("Point Name")))
                if sy:
                    d.update({"Nokta Türü": SAYAC, "Sayaç Türü": sy.get("tur"), "Çarpan": sy.get("carpan", 1)})
                veri["bms"].append(_bms_satir(d))
    for s in bekleyen.get("bms") or []:
        veri["bms"].append(_bms_satir(s))
    es = _esleme(base)
    for s in veri["bms"]:
        if not s.get("Nokta Türü"):
            s["Nokta Türü"] = nokta_turu_tahmin(s.get("Point Name"), es)

    for n in _json_oku(y["nokta"], []) or []:
        salon = _aml.salon_noktasi_mi(n)
        veri["salon_nokta" if salon else "ahu"].append({
            "Bina": n.get("lokasyon"), "Salon" if salon else "Santral": n.get("ahu_adi"), "Nokta Tipi": n.get("nokta_tipi"),
            "Gateway IP": n.get("gateway_ip"), "Network (DNET)": n.get("dnet"), "MAC (DADR)": n.get("mac_hex"),
            "Object Type": n.get("obj_type"), "Object Instance": n.get("obj_inst")})
    for s in _aml.salonlar(base):
        veri["salon"].append(dict({"Bina": s.get("bina"), "Salon": s.get("salon"), "Santral": s.get("santral")},
                                  **{a: s.get(k) for a, k in SALON_SINIR.items()}, Not=s.get("not")))
    return veri


def _ondalik(v):
    if _bos(v):
        return None
    if isinstance(v, bool):
        return str(v)
    if isinstance(v, (int, float)):
        return float(v)
    t = str(v).strip().replace(" ", "")
    if "," in t:                                   # Türkçe yazım: 1.000,5 → 1000.5
        t = t.replace(".", "").replace(",", ".")
    try:
        return float(t)
    except ValueError:
        return str(v).strip()


def _esleme(base) -> dict:
    """{Point Name: programdaki karşılığı} (ayar/bacnet_esleme.json)."""
    try:
        import bacnet_esleme
        return dict(bacnet_esleme.yukle(base or BURASI).get("noktalar") or {})
    except Exception:
        return {}


def nokta_turu_tahmin(point_name, es: dict) -> str:
    """Standart adın karşılığından nokta türü: _ch_dur_/_kaz_dur_/_kojen_dur_/_abs_dur → durum,
    _ch_ic_ → set, diğer standart adlar → ölçüm; listede olmayan ad → diğer."""
    k = es.get(point_name)
    if k is None:
        kk = {_katla(a): v for a, v in es.items()}
        k = kk.get(_katla(point_name))
    if not k:
        return DIGER
    if re.match(r"_(ch_dur|kaz_dur|kojen_dur|abs_dur)", k):
        return DURUM_NOKTA
    if k.startswith("_ch_ic_"):
        return SET_NOKTA
    return OLCUM


def _bms_satir(d):
    s = {}
    for ad in BMS_SUTUN:
        v = d.get(ad)
        if ad == "Nokta Türü":
            v = _secim(v, NOKTA_TURLERI)
        elif ad == "Sayaç Türü":
            v = _secim(v, SAYAC_TURLERI)
        elif ad == "Çarpan":
            v = _ondalik(v)
        elif ad in TAMSAYI:
            try:
                v = _tamsayi(v)
            except (TypeError, ValueError):
                v = _metin(v)
        elif ad == "MAC (DADR)":
            v = _mac(v)
        elif ad == "Durum":
            v = _durum(v)
        else:
            v = _metin(v)
        s[ad] = v
    return s


def _dogal(s):
    return [int(p) if p.isdigit() else p.lower() for p in re.split(r"(\d+)", str(s or ""))]


def ahu_sirala(liste: list) -> list:
    """Santral santral: Bina, santral no (Ahu-3 < Ahu-10), nokta tipi standart sırada — her santralin
    noktaları alt alta (dosyada Start/Basınç sonradan eklendiği için en sonda duruyordu). Salonlarda da aynı."""
    sira = {t: i for i, t in enumerate(NOKTA_TIPLERI + SALON_NOKTA_TIPLERI)}
    return sorted(liste, key=lambda s: (_dogal(s.get("Bina")), _dogal(s.get("Salon") or s.get("Santral")),
                                        sira.get(s.get("Nokta Tipi"), 99)))


def ahu_eksikler(liste: list, kim: str = "Santral", tipler_hepsi=NOKTA_TIPLERI) -> dict:
    """{nokta tipi: [santral, ...]} — bir santralde (ya da salonda) hiç olmayan nokta tipleri (panelde uyarı)."""
    santral = {}
    for s in liste:
        if s.get("Bina") and s.get(kim):
            santral.setdefault((s["Bina"], s[kim]), set()).add(s.get("Nokta Tipi"))
    eksik = {}
    for (bina, ad), tipler in sorted(santral.items(), key=lambda x: (_dogal(x[0][0]), _dogal(x[0][1]))):
        for t in tipler_hepsi:
            if t not in tipler:
                eksik.setdefault(t, []).append("%s %s" % (bina, ad))
    return eksik


def sistem_karsiligi(base: str = None) -> dict:
    """{Point Name: programdaki karşılığı} — panelde bilgi sütunu (bacnet_esleme'den)."""
    try:
        import bacnet_esleme
        es = bacnet_esleme.yukle(base or BURASI)
    except Exception:
        return {}
    hat = {}
    for h in es.get("isitma_hatlari") or []:
        for alan, ad in (("isitma", "ısıtma"), ("kazan", "kazan"), ("sogutma", "soğutma")):
            if h.get(alan):
                hat[h[alan]] = "%s %s" % (h.get("ad"), ad)
    cikti = {n: (k + (" (" + hat[k] + ")" if k in hat else "")) for n, k in (es.get("noktalar") or {}).items()}
    for s in _sayaclar.bms_sayaclar(base or BURASI):
        cikti[s.get("nokta") or s["ad"]] = sayac_karsiligi(s.get("tur"), s.get("sutun"))
    return cikti


def sayac_karsiligi(tur, sutun=None) -> str:
    """Panelde 'Sistem karşılığı': BMS sayacının günlük değerinin gittiği sütun(lar)."""
    m = "sayaç (%s, %s): günlük fark → %s" % (tur, _sayaclar.BIRIM.get(tur, "?"), sutun or "yeni sütun")
    if tur in _sayaclar.TOPLAM_SUTUN:
        m += " + " + _sayaclar.TOPLAM_SUTUN[tur]
    return m


# ═══════════════════════════ Excel ═══════════════════════════
_BASLIK_ESI = {   # katlanmış başlık → standart sütun (kullanıcının ilk Maslak dosyaları da okunur)
    "ad": "AD", "analizorler": "AD", "analizor": "AD", "sayac": "AD", "sayacadi": "AD",
    "ipadresi": "IP ADRESI", "ipadresileri": "IP ADRESI", "ip": "IP ADRESI",
    "bina": "BİNA", "marka": "MARKA", "tur": "TÜR", "birim": "BİRİM", "kritik": "KRİTİK", "not": "NOT", "aciklama": "NOT",
    "diyagram": "DİYAGRAM", "diyagramyeri": "DİYAGRAM", "grup": "GRUP", "diyagramgrubu": "GRUP",
}


def _sayfa_turu(baslik_katli, sayfa_adi):
    ad = _katla(sayfa_adi)
    if "desigo" in ad or "roture" in baslik_katli:
        return None
    if "santral" in baslik_katli and "noktatipi" in baslik_katli:
        return "ahu"
    if "salon" in baslik_katli and "bina" in baslik_katli and ("noktatipi" in baslik_katli or "santral" in baslik_katli):
        return "salon_nokta" if "noktatipi" in baslik_katli else "salon"
    if "pointname" in baslik_katli and "gatewayip" in baslik_katli:
        return "bms"
    if ("ipadresi" in baslik_katli or "ipadresileri" in baslik_katli) and \
            any(k in baslik_katli for k in ("ad", "analizorler", "analizor", "sayac", "sayacadi")):
        return "analizorler"
    return None


def excel_oku(icerik) -> dict:
    """Excel (bytes ya da dosya yolu) → {"analizorler"?, "bms"?, "ahu"?, "_uyari": [...]}.
    Yalnız dosyada bulunan tablolar döner; panel yalnız onları değiştirir."""
    import openpyxl
    kaynak = io.BytesIO(icerik) if isinstance(icerik, (bytes, bytearray)) else icerik
    wb = openpyxl.load_workbook(kaynak, data_only=True, read_only=True)
    sonuc = {"_uyari": []}
    for ws in wb.worksheets:
        satirlar = [r for r in ws.iter_rows(values_only=True)]
        satirlar = [r for r in satirlar if r and any(not _bos(c) for c in r)]
        if not satirlar:
            continue
        bas = [_katla(c) for c in satirlar[0]]
        tur = _sayfa_turu(bas, ws.title)
        if not tur or tur in sonuc:
            continue
        if tur == "analizorler":
            eslem = {}
            for i, b in enumerate(bas):
                std = _BASLIK_ESI.get(b)
                if std and std not in eslem.values():
                    eslem[i] = std
        else:
            hedef = {_katla(a): a for a in SUTUNLAR[tur]}
            eslem = {}
            for i, b in enumerate(bas):
                if b in hedef and hedef[b] not in eslem.values():
                    eslem[i] = hedef[b]
        tablo, son_bina = [], None
        for r in satirlar[1:]:
            d = {a: None for a in SUTUNLAR[tur]}
            for i, std in eslem.items():
                d[std] = r[i] if i < len(r) else None
            if all(_bos(v) for v in d.values()):
                continue
            if tur == "analizorler":
                if _bos(d["AD"]):
                    continue                      # ör. not satırı
                if _bos(d["BİNA"]):
                    d["BİNA"] = son_bina          # ilk Maslak listesi: bina grubun ilk satırında
                son_bina = d["BİNA"]
                d = {"AD": _metin(d["AD"]), "IP ADRESI": _metin(d["IP ADRESI"]), "BİNA": _metin(d["BİNA"]),
                     "MARKA": _secim(d["MARKA"], MARKALAR), "TÜR": _secim(d["TÜR"], TURLER),
                     "BİRİM": _birim(d["BİRİM"]),
                     "KRİTİK": _evet(d["KRİTİK"]), "DİYAGRAM": _secim(d["DİYAGRAM"], DIYAGRAM_YERLERI),
                     "GRUP": _metin(d["GRUP"]), "NOT": _metin(d["NOT"])}
                if d["IP ADRESI"] in ("None",):
                    d["IP ADRESI"] = None
            elif tur == "bms":
                if _bos(d["Point Name"]) and _bos(d["Gateway IP"]):
                    continue
                d = _bms_satir(d)
            else:
                d = _satir_cevir(tur, d)
            tablo.append(d)
        sonuc[tur] = tablo
        sonuc["_uyari"].append("'%s' sayfası → %s (%d satır)" % (ws.title, TABLO_ADI[tur], len(tablo)))
    wb.close()
    if len(sonuc) == 1:
        sonuc["_uyari"].append("Dosyada tanınan sayfa yok: ilk satırda standart sütun adları olmalı "
                               "(boş şablonu panelden indirip onu doldurun).")
    return sonuc


def _salon_satir(d):
    return {ad: _ondalik(d.get(ad)) if ad in SALON_SINIR else _metin(d.get(ad)) for ad in SALON_SUTUN}


def _ahu_satir(d, sutunlar=None, tipler=NOKTA_TIPLERI):
    s = {}
    for ad in sutunlar or AHU_SUTUN:
        v = d.get(ad)
        if ad in TAMSAYI:
            try:
                v = _tamsayi(v)
            except (TypeError, ValueError):
                v = _metin(v)
        elif ad == "MAC (DADR)":
            v = _mac(v)
        elif ad == "Nokta Tipi":
            v = _secim(v, tipler)
        else:
            v = _metin(v)
        s[ad] = v
    return s


def _satir_cevir(tur, d):
    if tur == "bms":
        return _bms_satir(d)
    if tur == "salon":
        return _salon_satir(d)
    return _ahu_satir(d) if tur == "ahu" else _ahu_satir(d, SALON_NOKTA_SUTUN, SALON_NOKTA_TIPLERI)


def normalize(veri: dict) -> dict:
    """Panel tablosundan (DataFrame satırları) gelen değerleri Excel ile aynı biçime getirir."""
    cikti = {}
    for tur, satirlar in veri.items():
        if tur not in SUTUNLAR:
            continue
        liste = []
        for r in satirlar:
            if all(_bos(r.get(a)) for a in SUTUNLAR[tur]):
                continue                           # panelde eklenip boş bırakılan satır
            if tur == "analizorler":
                liste.append({"AD": _metin(r.get("AD")), "IP ADRESI": _metin(r.get("IP ADRESI")),
                              "BİNA": _metin(r.get("BİNA")), "MARKA": _secim(r.get("MARKA"), MARKALAR),
                              "TÜR": _secim(r.get("TÜR"), TURLER),
                              "BİRİM": _birim(r.get("BİRİM"), _secim(r.get("TÜR"), TURLER)),
                              "KRİTİK": _evet(r.get("KRİTİK")),
                              "DİYAGRAM": _secim(r.get("DİYAGRAM"), DIYAGRAM_YERLERI),
                              "GRUP": _metin(r.get("GRUP")), "NOT": _metin(r.get("NOT"))})
            else:
                liste.append(_satir_cevir(tur, r))
        cikti[tur] = liste
    return cikti


def diyagrama_yerlestir(yeni: dict, eski: dict) -> list:
    """GRUP yazılmış ama DİYAGRAM'ı seçilmemiş analizörlere yer verir (enerji_diyagrami.grup_yerlestir)."""
    return _ed.grup_yerlestir(yeni.get("analizorler"), eski.get("analizorler"))


def tamamla(yeni: dict, eski: dict) -> list:
    """Eski biçimli Excel'de (MARKA / TÜR / KRİTİK sütunu yok) eksik alanları mevcut kayıttan doldurur:
    satır IP'den (yoksa addan) eşleşir. yeni yerinde değişir; dönüş: açıklama satırları."""
    notlar = []
    bms = yeni.get("bms")
    if bms:
        e_bms = {_katla(s.get("Point Name")): s for s in eski.get("bms") or [] if s.get("Point Name")}
        dolan = 0
        for s in bms:
            e = e_bms.get(_katla(s.get("Point Name")))
            if e and _bos(s.get("Nokta Türü")) and e.get("Nokta Türü"):
                for a in ("Nokta Türü", "Sayaç Türü", "Çarpan"):
                    if _bos(s.get(a)):
                        s[a] = e.get(a)
                dolan += 1
        if dolan:
            notlar.append("%d BMS noktasının boş Nokta Türü / Sayaç Türü / Çarpan alanı programdaki kayıttan "
                          "tamamlandı." % dolan)
    an = yeni.get("analizorler")
    if not an:
        return notlar
    ip_e = {s["IP ADRESI"]: s for s in eski.get("analizorler") or [] if s.get("IP ADRESI")}
    ad_e = {_katla(s["AD"]): s for s in eski.get("analizorler") or [] if s.get("AD")}
    doldurulan, ad_degisen = 0, []
    for s in an:
        e = ip_e.get(s.get("IP ADRESI")) or ad_e.get(_katla(s.get("AD")))
        if not e:
            continue
        dolan = False
        for a in ("MARKA", "TÜR", "KRİTİK", "BİNA", "DİYAGRAM", "GRUP"):
            if _bos(s.get(a)) and not _bos(e.get(a)):
                s[a] = e[a]
                dolan = True
        if _bos(s.get("BİRİM")) and s.get("TÜR") == e.get("TÜR"):      # eski Excel'de BİRİM sütunu yok
            s["BİRİM"] = e.get("BİRİM")
        doldurulan += dolan
        if e.get("AD") and s.get("AD") and _katla(e["AD"]) != _katla(s["AD"]):
            ad_degisen.append("%s → %s" % (e["AD"], s["AD"]))
    if doldurulan:
        notlar.append("%d analizörün boş MARKA / TÜR / KRİTİK alanı programdaki kayıttan tamamlandı." % doldurulan)
    if ad_degisen:
        notlar.append("DİKKAT — aynı IP'de farklı ad (%d): %s. Kaydederseniz sayaç yeni adla görünür; geçmiş "
                      "günlük veri eski adla kalır. Programdaki adı korumak için Excel'deki adı düzeltin."
                      % (len(ad_degisen), ", ".join(ad_degisen)))
    return notlar


# ═══════════════════════════ doğrulama ═══════════════════════════
def dogrula(veri: dict, base: str = None) -> tuple:
    """(hatalar, uyarilar). Hata varsa kayıt yapılmaz. Satır numarası = tablodaki sıra (1'den)."""
    hatalar, uyarilar = [], []

    an = veri.get("analizorler")
    if an is not None:
        gor_ad, gor_ip = {}, {}
        for i, s in enumerate(an, 1):
            yer = "Analizör %d (%s)" % (i, s.get("AD") or "adsız")
            if not s.get("AD"):
                hatalar.append("%s: AD boş." % yer)
            else:
                k = _katla(s["AD"])
                if k in gor_ad:
                    hatalar.append("%s: AD %d. satırla aynı — her analizörün adı tekil olmalı." % (yer, gor_ad[k]))
                gor_ad.setdefault(k, i)
            ip = s.get("IP ADRESI")
            if ip:
                if not _ip_gecerli(ip):
                    hatalar.append("%s: IP adresi geçersiz: %s" % (yer, ip))
                elif ip in gor_ip:
                    hatalar.append("%s: IP %d. satırla aynı (%s)." % (yer, gor_ip[ip], ip))
                gor_ip.setdefault(ip, i)
                if s.get("MARKA") not in MARKALAR:
                    hatalar.append("%s: MARKA seçilmeli (Siemens / Janitza)." % yer)
                if s.get("TÜR") not in TURLER:
                    hatalar.append("%s: TÜR seçilmeli (%s)." % (yer, " / ".join(TURLER)))
            else:
                if s.get("MARKA") and s["MARKA"] not in MARKALAR:
                    hatalar.append("%s: MARKA geçersiz: %s" % (yer, s["MARKA"]))
                if s.get("TÜR") and s["TÜR"] not in TURLER:
                    hatalar.append("%s: TÜR geçersiz: %s" % (yer, s["TÜR"]))
            if s.get("BİRİM") and s["BİRİM"] not in BIRIMLER:
                hatalar.append("%s: BİRİM geçersiz: %s (%s)." % (yer, s["BİRİM"], " / ".join(BIRIMLER)))
            elif s.get("BİRİM") and s.get("TÜR") in TURLER and s["BİRİM"] not in _sayaclar.gecerli_birimler(s["TÜR"]):
                if s["BİRİM"] == "m³":
                    hatalar.append("%s: BİRİM m³ iken TÜR '%s' olamaz — elektrik toplamına girer. TÜR'ü su_ana / su_alt / "
                                   "gaz_kazan / gaz_kojen / gaz_alt ya da kontrol seçin." % (yer, s["TÜR"]))
                else:
                    hatalar.append("%s: TÜR '%s' m³ ölçer — BİRİM'i m³ seçin." % (yer, s["TÜR"]))
            if s.get("KRİTİK") and s["KRİTİK"] not in EVET_HAYIR:
                hatalar.append("%s: KRİTİK Evet ya da Hayır olmalı." % yer)
            if s.get("DİYAGRAM") and s["DİYAGRAM"] not in DIYAGRAM_YERLERI:
                hatalar.append("%s: DİYAGRAM geçersiz: %s (%s)." % (yer, s["DİYAGRAM"], " / ".join(DIYAGRAM_YERLERI)))
            elif (s.get("DİYAGRAM") or s.get("GRUP")) and s.get("TÜR") in ("sebeke", "uretim"):
                uyarilar.append("%s: %s sayacı diyagramın üst kartında gösterilir — DİYAGRAM / GRUP yok sayıldı."
                                % (yer, s["TÜR"]))
            elif s.get("GRUP") and s.get("TÜR") == "trafo":
                uyarilar.append("%s: trafo diyagramda kart olarak görünür — GRUP yok sayıldı." % yer)
        if an and not any(s.get("IP ADRESI") for s in an):
            uyarilar.append("Hiçbir analizörün IP adresi yok — program enerji sayacı okumayacak.")

    bms = veri.get("bms")
    if bms is not None:
        gor_ad, gor_adres = {}, {}
        for i, s in enumerate(bms, 1):
            yer = "BMS noktası %d (%s)" % (i, s.get("Point Name") or "adsız")
            if not s.get("Point Name"):
                hatalar.append("%s: Point Name boş." % yer)
            if s.get("Durum") not in DURUMLAR:
                hatalar.append("%s: Durum geçersiz: %s (okunan değer / yazılabilir değer / okunacak)."
                               % (yer, s.get("Durum")))
                continue
            nt = s.get("Nokta Türü")
            if nt and nt not in NOKTA_TURLERI:
                hatalar.append("%s: Nokta Türü geçersiz: %s (%s)." % (yer, nt, " / ".join(NOKTA_TURLERI)))
            if nt == SAYAC:
                if s.get("Sayaç Türü") not in SAYAC_TURLERI:
                    hatalar.append("%s: Sayaç Türü seçilmeli (%s)." % (yer, " / ".join(SAYAC_TURLERI)))
                c = s.get("Çarpan")
                if c is not None and (not isinstance(c, float) or c <= 0):
                    hatalar.append("%s: Çarpan sıfırdan büyük sayı olmalı: %s" % (yer, c))
                if s["Durum"] == YAZILABILIR:
                    hatalar.append("%s: sayaç noktası 'yazılabilir değer' olamaz." % yer)
            elif s.get("Sayaç Türü"):
                uyarilar.append("%s: Sayaç Türü yalnız Nokta Türü 'sayaç' iken kullanılır — yok sayıldı." % yer)
            if s["Durum"] == OKUNACAK:
                continue
            hatalar.extend(_adres_hatalari(yer, s, ("Device Instance ID",)))
            if s["Durum"] == OKUNAN and s.get("Point Name"):
                k = _katla(s["Point Name"])
                if k in gor_ad:
                    hatalar.append("%s: Point Name %d. satırla aynı — okunan noktaların adı tekil olmalı."
                                   % (yer, gor_ad[k]))
                gor_ad.setdefault(k, i)
            adres = tuple(s.get(a) for a in ("Gateway IP", "Network (DNET)", "MAC (DADR)", "Object Type",
                                             "Object Instance"))
            if all(v is not None for v in adres):
                if adres in gor_adres:
                    uyarilar.append("%s: adresi %d. satırla aynı." % (yer, gor_adres[adres]))
                gor_adres.setdefault(adres, i)
        es_n = _esleme(base)
        for i, s in enumerate(bms, 1):
            nt, pn = s.get("Nokta Türü"), s.get("Point Name")
            if not pn or not nt:
                continue
            tahmin = nokta_turu_tahmin(pn, es_n)
            if nt == SAYAC and tahmin != DIGER:
                uyarilar.append("BMS noktası %d (%s): standart bir nokta adı — sayaç olarak da okunursa iki "
                                "yerde kullanılır. Sayaç için ayrı bir ad verin." % (i, pn))
            elif nt not in (SAYAC, DIGER) and tahmin != nt:
                uyarilar.append("BMS noktası %d (%s): Nokta Türü '%s' seçili ama %s. Programdaki anlamını nokta adı "
                                "belirler; tür bilgi içindir." % (
                                    i, pn, nt, ("ad standart listede yok — değer okunur, hesaba girmez"
                                                if tahmin == DIGER else "standart adın türü '%s'" % tahmin)))
        # Sayaç adı (Point Name) analizör adlarıyla çakışmamalı: günlük değer ve merkez kaydı adla tutulur
        an_kaynak = veri.get("analizorler")
        if an_kaynak is None:
            an_kaynak = mevcut(base).get("analizorler") or []
        an_adlar = {_katla(a.get("AD")) for a in an_kaynak if a.get("AD")}
        el_bms = []
        for i, s in enumerate(bms, 1):
            if s.get("Nokta Türü") == SAYAC and s.get("Point Name"):
                if _katla(s["Point Name"]) in an_adlar:
                    hatalar.append("BMS noktası %d (%s): aynı adda bir analizör var — sayaç adları tekil olmalı."
                                   % (i, s["Point Name"]))
                if s.get("Sayaç Türü") in _sayaclar.ELEKTRIK_TURLERI and s.get("Durum") == OKUNAN:
                    el_bms.append("%s (%s)" % (s["Point Name"], s["Sayaç Türü"]))
        if el_bms:
            uyarilar.append("BMS'ten okunan elektrik sayacı: %s — aynı cihaz Analizörler listesinde de varsa toplama "
                            "iki kez girer (çift sayım). Yalnız birinde tutun." % ", ".join(el_bms))
        es = sistem_karsiligi(base)
        if es:
            yok = [s["Point Name"] for s in bms if s.get("Durum") == OKUNAN and s.get("Point Name")
                   and s["Point Name"] not in es and s.get("Nokta Türü") != SAYAC]
            if yok:
                uyarilar.append("Bilgi: %d okunan noktanın programda hesap karşılığı yok (%s…) — değer okunur ve "
                                "kaydedilir, hesaba girmez. Hesaba girmesi için STANDART NOKTA ADLARI'ndaki adı "
                                "kullanın." % (len(yok), ", ".join(yok[:5])))

    ahu = veri.get("ahu")
    if ahu is not None:
        gor = {}
        for i, s in enumerate(ahu, 1):
            yer = "AHU noktası %d (%s %s %s)" % (i, s.get("Bina") or "?", s.get("Santral") or "?",
                                                 s.get("Nokta Tipi") or "?")
            for a in ("Bina", "Santral", "Nokta Tipi"):
                if not s.get(a):
                    hatalar.append("%s: %s boş." % (yer, a))
            if s.get("Nokta Tipi") and s["Nokta Tipi"] not in NOKTA_TIPLERI:
                hatalar.append("%s: Nokta Tipi listede yok: %s" % (yer, s["Nokta Tipi"]))
            hatalar.extend(_adres_hatalari(yer, s, ()))
            k = (_katla(s.get("Bina")), _katla(s.get("Santral")), s.get("Nokta Tipi"))
            if all(k):
                if k in gor:
                    hatalar.append("%s: aynı santral + nokta tipi %d. satırda da var." % (yer, gor[k]))
                gor.setdefault(k, i)
    if "salon" in veri or "salon_nokta" in veri:
        _salon_dogrula(veri, base, hatalar, uyarilar)
    return hatalar, uyarilar


def _salon_dogrula(veri, base, hatalar, uyarilar):
    """Ameliyathaneler + noktaları birlikte denetlenir; yüklenmeyen tablo kayıttakinden alınır."""
    kayit = mevcut(base)
    al = lambda t: veri[t] if veri.get(t) is not None else kayit[t]
    salon, nokta = al("salon"), al("salon_nokta")
    santraller = {(_katla(s.get("Bina")), _katla(s.get("Santral"))) for s in al("ahu")}
    kim = lambda s: (_katla(s.get("Bina")), _katla(s.get("Salon")))
    gor = {}
    for i, s in enumerate(salon, 1):
        yer = "Ameliyathane %d (%s %s)" % (i, s.get("Bina") or "?", s.get("Salon") or "?")
        for a in ("Bina", "Salon", "Santral"):
            if not s.get(a):
                hatalar.append("%s: %s boş." % (yer, a))
        for a in SALON_SINIR:
            if s.get(a) is not None and (not isinstance(s[a], (int, float)) or s[a] < 0):
                hatalar.append("%s: %s sıfırdan küçük olmayan sayı olmalı: %s" % (yer, a, s[a]))
        for alt, ust in (("Üfleme En Az", "Üfleme En Çok"), ("Emiş En Az", "Emiş En Çok")):
            a, u = s.get(alt), s.get(ust)
            if isinstance(a, (int, float)) and isinstance(u, (int, float)) and a >= u:
                hatalar.append("%s: %s, %s değerinden küçük olmalı." % (yer, alt, ust))
        if s.get("Bina") and s.get("Salon"):
            if kim(s) in gor:
                hatalar.append("%s: aynı salon %d. satırda da var." % (yer, gor[kim(s)]))
            gor.setdefault(kim(s), i)
        if s.get("Bina") and s.get("Santral") and (_katla(s["Bina"]), _katla(s["Santral"])) not in santraller:
            uyarilar.append("%s: %s santrali bu binanın AHU noktalarında yok — adı AHU noktaları listesindeki gibi yazılmalı; "
                            "yoksa sorunun santralden gelip gelmediği anlaşılamaz." % (yer, s["Santral"]))
    var, gor_t, gor_adres = set(), {}, {}
    for i, s in enumerate(nokta, 1):
        yer = "Ameliyathane noktası %d (%s %s %s)" % (i, s.get("Bina") or "?", s.get("Salon") or "?",
                                                      s.get("Nokta Tipi") or "?")
        for a in ("Bina", "Salon", "Nokta Tipi"):
            if not s.get(a):
                hatalar.append("%s: %s boş." % (yer, a))
        if s.get("Nokta Tipi") and s["Nokta Tipi"] not in SALON_NOKTA_TIPLERI:
            hatalar.append("%s: Nokta Tipi listede yok: %s" % (yer, s["Nokta Tipi"]))
        hatalar.extend(_adres_hatalari(yer, s, ()))
        if s.get("Bina") and s.get("Salon"):
            var.add(kim(s))
            if kim(s) not in gor:
                hatalar.append("%s: bu salon Ameliyathaneler tablosunda yok." % yer)
            k = kim(s) + (s.get("Nokta Tipi"),)
            if k in gor_t:
                hatalar.append("%s: aynı salon + nokta tipi %d. satırda da var." % (yer, gor_t[k]))
            gor_t.setdefault(k, i)
        adres = tuple(s.get(a) for a in ("Gateway IP", "Network (DNET)", "MAC (DADR)", "Object Type", "Object Instance"))
        if all(v is not None for v in adres):
            if adres in gor_adres:
                uyarilar.append("%s: adresi %d. satırla aynı." % (yer, gor_adres[adres]))
            gor_adres.setdefault(adres, i)
    bos = ["%s %s" % (s["Bina"], s["Salon"]) for s in salon if s.get("Bina") and s.get("Salon") and kim(s) not in var]
    if bos:
        uyarilar.append("Noktası girilmemiş salon okunmaz: %s." % ", ".join(bos))
    for t, kimler in ahu_eksikler(nokta, "Salon", SALON_NOKTA_TIPLERI).items():
        uyarilar.append("%s noktası olmayan salon: %s. %s" % (
            t, ", ".join(kimler), {
                _aml.BASINC_SET: "Bu salon pozitif basınçlı sayılır; negatife geçebiliyorsa yanlış alarm verir.",
                _aml.KULLANIM: "Bu salon hep kullanımda sayılır, boşken de alarm verir."}.get(
                    t, "Bu değeri kullanan kurallar çalışmaz.")))


def _adres_hatalari(yer, s, ek):
    h = []
    if not _ip_gecerli(s.get("Gateway IP")):
        h.append("%s: Gateway IP geçersiz: %s" % (yer, s.get("Gateway IP")))
    if not _mac_gecerli(s.get("MAC (DADR)")):
        h.append("%s: MAC (DADR) 0x ile başlayan onaltılı olmalı (ör. 0x011C): %s" % (yer, s.get("MAC (DADR)")))
    for a in ("Network (DNET)", "Object Type", "Object Instance") + tuple(ek):
        if not isinstance(s.get(a), int) or s[a] < 0:
            h.append("%s: %s tamsayı olmalı: %s" % (yer, a, s.get(a)))
    return h


# ═══════════════════════════ önizleme ═══════════════════════════
def _anahtar(tur, s):
    if tur == "analizorler":
        return _katla(s.get("AD"))
    if tur == "bms":
        return (_katla(s.get("Point Name")), s.get("Durum") == OKUNAN)   # adres değişimi = "değişen"
    if tur == "salon":
        return (_katla(s.get("Bina")), _katla(s.get("Salon")))
    return (_katla(s.get("Bina")), _katla(s.get("Santral" if tur == "ahu" else "Salon")), s.get("Nokta Tipi"))


def _etiket(tur, s):
    if tur == "analizorler":
        return "%s (%s)" % (s.get("AD"), s.get("IP ADRESI") or "IP yok")
    if tur == "bms":
        return "%s — %s" % (s.get("Point Name"), s.get("Durum"))
    if tur == "salon":
        return "%s %s (%s)" % (s.get("Bina"), s.get("Salon"), s.get("Santral"))
    return "%s %s · %s" % (s.get("Bina"), s.get("Santral" if tur == "ahu" else "Salon"), s.get("Nokta Tipi"))


def fark(eski: dict, yeni: dict) -> dict:
    """{tur: {"eklenen": [...], "silinen": [...], "degisen": [(etiket, [(alan, eski, yeni)])]}}"""
    sonuc = {}
    for tur in SUTUNLAR:
        if tur not in yeni:
            continue
        e = {_anahtar(tur, s): s for s in eski.get(tur) or []}
        y = {_anahtar(tur, s): s for s in yeni[tur]}
        d = {"eklenen": [_etiket(tur, y[k]) for k in y if k not in e],
             "silinen": [_etiket(tur, e[k]) for k in e if k not in y], "degisen": []}
        for k in y:
            if k in e:
                alanlar = [(a, e[k].get(a), y[k].get(a)) for a in SUTUNLAR[tur]
                           if (e[k].get(a) or None) != (y[k].get(a) or None)]
                if alanlar:
                    d["degisen"].append((_etiket(tur, y[k]), alanlar))
        sonuc[tur] = d
    return sonuc


def fark_var(f: dict) -> bool:
    return any(d["eklenen"] or d["silinen"] or d["degisen"] for d in f.values())


def sutun_uret(ad: str, kullanilan=(), birim: str = "kWh") -> str:
    """Yeni sayacın energy_data sütunu: 'STEP-UP/3' → 'S_STEP_UP_3_kWh'. 'S_' öneki hesaplanan
    sütunlarla (Sebeke_kWh vb.) çakışmayı önler. Günlük değer bu sütundan sayac_gunluk'a gider."""
    govde = re.sub(r"_+", "_", re.sub(r"[^A-Za-z0-9]", "_", str(ad).translate(_TR).upper())).strip("_") or "SAYAC"
    son = "m3" if birim == "m³" else "kWh"
    aday, n = "S_%s_%s" % (govde, son), 2
    while aday in set(kullanilan):
        aday, n = "S_%s_%d_%s" % (govde, n, son), n + 1
    return aday


_TUR_ETKI = {
    "trafo": "Şebeke toplamına (trafoların toplamı) eklenir. Şebekeden çekilmeyen enerjiyi ölçüyorsa "
             "(ör. kojen step-up trafosu) trafo SEÇMEYİN — çift sayım olur.",
    "sebeke": "Net şebeke giriş sayacı: Şebeke değeri bu sayaçtan hesaplanır. Lokasyonda tek olmalı.",
    "uretim": "Kojen / jeneratör üretim toplamına girer. Başka üretim sayaçlarının toplamını ölçüyorsa "
              "(ör. iki kojenin ortak step-up trafosu) 'kontrol' seçin — yoksa üretim iki kez sayılır.",
    "chiller": "Chiller tüketimine ve 'MCC + Chiller' toplamına girer.",
    "alt_sayac": "'MCC + Chiller' toplamına girer (MCC panosu, kule vb.).",
    "kontrol": "Hiçbir toplama girmez: okunur, günlük değeri kaydedilir ve merkezde görünür (karşılaştırma). "
               "Enerji yönden bağımsız okunur.",
    "su_ana": "Su Tüketimi (m³) bu sayaçtan otomatik yazılır (birden çok ana su sayacı varsa toplamı); veri "
              "girişinden elle düzeltilebilir.",
    "su_alt": "Yalnız kendi sütununa yazılır, su toplamına girmez.",
    "gaz_kazan": "Kazan Doğalgaz (m³) bu sayaçtan otomatik yazılır (birden çoksa toplamı).",
    "gaz_kojen": "Kojen Doğalgaz (m³) bu sayaçtan otomatik yazılır (birden çoksa toplamı).",
    "gaz_alt": "Yalnız kendi sütununa yazılır, gaz toplamlarına girmez.",
    "isi": "Isı sayacı (kWh): kendi sütununa yazılır, elektrik toplamlarına girmez.",
}


def bms_sayac_satirlari(bms) -> list:
    """Okunan BMS sayaç satırları (Nokta Türü = sayaç, Durum = okunan değer)."""
    return [s for s in bms or [] if s.get("Nokta Türü") == SAYAC and s.get("Durum") == OKUNAN
            and s.get("Sayaç Türü") in SAYAC_TURLERI and s.get("Point Name")]


def tur_uyarilari(eski: dict, yeni: dict) -> list:
    """Yeni eklenen ya da türü değişen sayacın hangi toplama girdiği — önizlemede gösterilir."""
    cikti = []
    if "bms" in yeni:
        once_b = {_katla(s.get("Point Name")): s.get("Sayaç Türü") for s in bms_sayac_satirlari(eski.get("bms"))}
        for s in bms_sayac_satirlari(yeni["bms"]):
            if once_b.get(_katla(s["Point Name"])) != s["Sayaç Türü"]:
                cikti.append("%s (BMS sayacı) → %s: %s Değer ENDEKS olmalı (sürekli artan toplam); günlük tüketim "
                             "gece 23:59 okumalarının farkıdır, ilk gün boş kalır." % (
                                 s["Point Name"], s["Sayaç Türü"], _TUR_ETKI.get(s["Sayaç Türü"], "")))
    if "analizorler" not in yeni:
        return cikti
    once = {_katla(s.get("AD")): s.get("TÜR") for s in eski.get("analizorler") or [] if s.get("IP ADRESI")}
    for s in yeni["analizorler"]:
        if s.get("IP ADRESI") and s.get("TÜR") in _TUR_ETKI and once.get(_katla(s.get("AD"))) != s["TÜR"]:
            cikti.append("%s → %s: %s" % (s.get("AD"), s["TÜR"], _TUR_ETKI[s["TÜR"]]))
    once_b = {_katla(s.get("AD")): s.get("BİRİM") for s in eski.get("analizorler") or [] if s.get("IP ADRESI")}
    for s in yeni["analizorler"]:
        if s.get("IP ADRESI") and s.get("BİRİM") == "m³" and once_b.get(_katla(s.get("AD"))) != "m³":
            cikti.append("%s → m³: günlük değer m³ olarak yeni bir sütuna yazılır, canlı güç (kW) listesinde görünmez. "
                         "Cihazdan okunan sayı değişmez; ilk okumayı sayacın ekranındaki m³ değeriyle karşılaştırın."
                         % s.get("AD"))
    sebeke = [s["AD"] for s in yeni["analizorler"] if s.get("IP ADRESI") and s.get("TÜR") == "sebeke"]
    sebeke += [s["Point Name"] for s in bms_sayac_satirlari(yeni["bms"] if "bms" in yeni else eski.get("bms"))
               if s.get("Sayaç Türü") == "sebeke"]
    if len(sebeke) > 1:
        cikti.append("Birden çok 'sebeke' sayacı var (%s) — Şebeke değeri yalnız ilkinden hesaplanır."
                     % ", ".join(sebeke))
    return cikti


# ═══════════════════════════ kayıt ═══════════════════════════
def kaydet(veri: dict, base: str = None, kullanici: str = "", yeniden_baslat: bool = True) -> dict:
    """Doğrulanmış tabloları ayar dosyalarına yazar (yalnız veri'de olan tablolar).
    Hata varsa ValueError. Dönüş: {"yazilan": [...], "yedek": klasör}."""
    base = base or BURASI
    veri = normalize(veri)
    if "analizorler" in veri:                      # GRUP yazılan sayacın kartı diyagramda çizilsin
        diyagrama_yerlestir(veri, mevcut(base))
    hatalar, _ = dogrula(veri, base)
    if hatalar:
        raise ValueError("Doğrulama hatası: " + "; ".join(hatalar[:5]))
    y = _yollar(base)
    eski = mevcut(base)
    f = fark(eski, veri)
    veri = {t: v for t, v in veri.items() if t in f and fark_var({t: f[t]})}   # yalnız değişen tablolar
    if not veri:
        return {"yazilan": [], "yedek": None, "ozet": {}}
    bekleyen = _json_oku(y["bekleyen"], {})
    if not isinstance(bekleyen, dict):
        bekleyen = {}
    yazilacak = {}

    if "analizorler" in veri or "bms" in veri:
        sj = _json_oku(y["sayac"], {})
        if not isinstance(sj, dict):
            sj = {"sayaclar": sj or []}
        onceki = list(sj.get("sayaclar") or [])
        onceki_modbus = [s for s in onceki if not _sayaclar.bms_mi(s)]
        onceki_bms = [s for s in onceki if _sayaclar.bms_mi(s)]
        kullanilan = {s.get("sutun") for s in onceki if s.get("sutun")}
        liste, bms_liste = onceki_modbus, onceki_bms
    if "analizorler" in veri:
        ad_kayit = {_katla(s.get("ad")): s for s in onceki_modbus}
        ip_kayit = {s.get("ip"): s for s in onceki_modbus if s.get("ip")}
        liste, bek = [], []
        for s in veri["analizorler"]:
            if not s.get("IP ADRESI"):
                bek.append(dict(s))
                continue
            birim = s["BİRİM"]
            # ad değiştiyse IP'den bulunur: sayaç aynı, geçmiş sütun korunur
            e = ad_kayit.get(_katla(s["AD"])) or ip_kayit.get(s["IP ADRESI"]) or {}
            sutun = e.get("sutun") if _sayaclar.birim(e) == birim else None    # birim değişirse yeni sütun
            if not sutun:
                sutun = sutun_uret(s["AD"], kullanilan, birim)   # yeni sayaç: günlük değeri bu sütuna yazılır
                kullanilan.add(sutun)
            k = {"ad": s["AD"], "ip": s["IP ADRESI"], "marka": s["MARKA"].lower(), "tur": s["TÜR"],
                 "sutun": sutun or "", "kritik": s.get("KRİTİK") == "Evet"}
            if birim != "kWh":
                k["birim"] = birim
            if s.get("BİNA"):
                k["bina"] = s["BİNA"]
            if s.get("NOT"):
                k["not"] = s["NOT"]
            k.update(_ed.kayit_alanlari(k, s.get("DİYAGRAM"), s.get("GRUP")))   # yalnız otomatikten farklıysa
            liste.append(k)
        bekleyen["analizorler"] = bek
    if "bms" in veri:
        nokta_kayit = {_katla(s.get("nokta") or s.get("ad")): s for s in onceki_bms}
        bms_liste = []
        for s in bms_sayac_satirlari(veri["bms"]):
            tur = s["Sayaç Türü"]
            birim = _sayaclar.BIRIM.get(tur, "kWh")
            e = nokta_kayit.get(_katla(s["Point Name"])) or {}
            sutun = e.get("sutun") if e.get("sutun") and _sayaclar.birim(e) == birim else None
            if not sutun:
                sutun = sutun_uret(s["Point Name"], kullanilan, birim)    # birim değişirse yeni sütun
                kullanilan.add(sutun)
            bms_liste.append({"ad": s["Point Name"], "kaynak": "bms", "nokta": s["Point Name"], "tur": tur,
                              "birim": birim, "carpan": s.get("Çarpan") or 1.0, "sutun": sutun,
                              "kritik": bool(e.get("kritik"))})
    if "analizorler" in veri or "bms" in veri:
        sj["sayaclar"] = liste + bms_liste
        yazilacak[y["sayac"]] = (json.dumps(sj, ensure_ascii=False, indent=1) + "\n").encode("utf-8")

    if "bms" in veri:
        import openpyxl
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = SABLON_SAYFA
        ws.append(BMS_ADRES)
        for s in veri["bms"]:
            if s["Durum"] == OKUNAN:
                ws.append([s[a] for a in BMS_ADRES])
        b = io.BytesIO()
        wb.save(b)
        yazilacak[y["sablon"]] = b.getvalue()
        bekleyen["bms"] = [dict(s) for s in veri["bms"] if s["Durum"] != OKUNAN]

    if "ahu" in veri or "salon_nokta" in veri:             # iki tablo aynı dosyada: değişmeyeni olduğu gibi kalır
        liste = [{"ahu_adi": s.get("Santral") or s.get("Salon"), "lokasyon": s["Bina"], "nokta_tipi": s["Nokta Tipi"],
                  "gateway_ip": s["Gateway IP"], "dnet": s["Network (DNET)"], "mac_hex": s["MAC (DADR)"],
                  "obj_type": s["Object Type"], "obj_inst": s["Object Instance"]}
                 for t in ("ahu", "salon_nokta") for s in (veri[t] if t in veri else eski[t])]
        yazilacak[y["nokta"]] = (json.dumps(liste, ensure_ascii=False, indent=1) + "\n").encode("utf-8")

    if "salon" in veri:
        liste = [{k: v for k, v in dict({"bina": s["Bina"], "salon": s["Salon"], "santral": s["Santral"]},
                                        **{k: s.get(a) for a, k in SALON_SINIR.items()}, **{"not": s.get("Not")}).items()
                  if v is not None} for s in veri["salon"]]
        yazilacak[y["salon"]] = (json.dumps({"salonlar": liste}, ensure_ascii=False, indent=1) + "\n").encode("utf-8")

    if "analizorler" in veri or "bms" in veri:
        bekleyen["_aciklama"] = ("Ayar paneli: henüz okunmayan donanım (IP'si olmayan analizör; 'okunacak' ve "
                                 "'yazılabilir değer' BMS noktaları). Program bu dosyayı OKUMAZ; liste kaybolmasın "
                                 "diye saklanır. Panelden düzenleyin.")
        yazilacak[y["bekleyen"]] = (json.dumps(bekleyen, ensure_ascii=False, indent=1) + "\n").encode("utf-8")

    degisen = yazilacak

    zaman = datetime.now().strftime("%Y%m%d_%H%M%S")
    yedek = os.path.join(yollar.klasor(YEDEK_KLASOR + "/", base), zaman)
    os.makedirs(yedek, exist_ok=True)
    for p in degisen:
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(yedek, os.path.basename(p)))
    for p, icerik in degisen.items():
        _atomik_yaz(p, icerik)

    ozet = {t: {k: len(v) for k, v in d.items()} for t, d in f.items() if t in veri}
    try:
        g = yollar.yol(GUNLUK_DOSYA, base)
        os.makedirs(os.path.dirname(g), exist_ok=True)
        with open(g, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"zaman": datetime.now().isoformat(timespec="seconds"), "kullanici": kullanici,
                                 "dosyalar": [os.path.relpath(p, base) for p in degisen], "ozet": ozet,
                                 "yedek": os.path.relpath(yedek, base)}, ensure_ascii=False) + "\n")
    except OSError:
        pass
    if yeniden_baslat:
        try:
            with open(os.path.join(base, "_restart.flag"), "w", encoding="utf-8") as fh:
                fh.write("donanim paneli " + zaman)
        except OSError:
            pass
    return {"yazilan": [os.path.relpath(p, base) for p in degisen], "yedek": yedek, "ozet": ozet}


# ═══════════════════════════ Excel'e yazma (şablon / mevcut liste) ═══════════════════════════
def excel_yaz(veri: dict = None, lokasyon_adi: str = "", base: str = None) -> bytes:
    """Standart şablon biçiminde tek Excel. veri None ise boş şablon (örnek satırlı)."""
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.worksheet.datavalidation import DataValidation

    F = "Arial"
    bas_dolgu = PatternFill("solid", fgColor="012D75")
    girdi = PatternFill("solid", fgColor="FFF7D6")
    ince = Side(style="thin", color="C9D1E0")
    kenar = Border(left=ince, right=ince, top=ince, bottom=ince)
    bos = veri is None
    karsilik = sistem_karsiligi(base) if not bos else {}

    def sayfa(wb, ad, sutunlar, gen, satirlar, listeler):
        ws = wb.create_sheet(ad)
        for i, (s, g) in enumerate(zip(sutunlar, gen), 1):
            c = ws.cell(row=1, column=i, value=s)
            c.font = Font(name=F, bold=True, color="FFFFFF", size=10)
            c.fill = bas_dolgu
            c.border = kenar
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = g
        ws.row_dimensions[1].height = 30
        ws.freeze_panes = "A2"
        for r, satir in enumerate(satirlar, 2):
            for i, v in enumerate(satir, 1):
                c = ws.cell(row=r, column=i, value=v)
                c.font = Font(name=F, size=10)
                c.border = kenar
        son = max(len(satirlar) + 1, 2) + 200
        if bos:
            for r in range(len(satirlar) + 2, son + 1):
                for i in range(1, len(sutunlar) + 1):
                    c = ws.cell(row=r, column=i)
                    c.fill = girdi
                    c.border = kenar
        for kolon, secenek in listeler:                    # Excel, tırnak içindeki listeyi 255 karakterle sınırlar
            dv = DataValidation(type="list", formula1='"%s"' % ",".join(secenek), allow_blank=True,
                                showErrorMessage=True, error="Listeden seçin: " + ", ".join(secenek))
            ws.add_data_validation(dv)
            dv.add("%s2:%s%d" % (kolon, kolon, son))
        return ws

    wb = openpyxl.Workbook()
    wb.remove(wb.active)
    if bos:
        an = [["TRDP-1", "10.20.30.41", "A-BLOK", "Janitza", "trafo", "kWh", "Evet", "Bina Genel", None,
               "ÖRNEK SATIR — silip kendi satırlarınızı girin"]]
        bms = [["10.20.30.2", 2, "0x011C", 2098211, 0, 33, "DIS HAVA", OKUNAN, OLCUM, None, None, None],
               ["10.20.30.2", 2, "0x011C", 2098211, 0, 120, "SU ANA SAYAC", OKUNAN, SAYAC, "su_ana", 1, None]]
        ahu = [["A-BLOK", "Ahu-1", "SAT (°C)", "10.20.30.8", 16, "0x0101", 0, 22]]
        salon, salon_nokta = [], []      # örnek satır yok: ameliyathanesi olmayan lokasyon silmeyi unutursa salon sanılır
    else:
        an = [[s.get(a) for a in AN_SUTUN] for s in veri.get("analizorler") or []]
        bms = [[s.get(a) for a in BMS_SUTUN] + [karsilik.get(s.get("Point Name"))
                                                 or ("oto-set yazar" if s.get("Durum") == YAZILABILIR else None)]
               for s in veri.get("bms") or []]
        ahu, salon, salon_nokta = ([[s.get(a) for a in SUTUNLAR[t]] for s in veri.get(t) or []]
                                   for t in ("ahu", "salon", "salon_nokta"))
    sayfa(wb, "ANALIZORLER", AN_SUTUN, [18, 16, 10, 12, 12, 9, 9, 14, 26, 60], an,
          [("D", MARKALAR), ("E", TURLER), ("F", BIRIMLER), ("G", EVET_HAYIR), ("H", DIYAGRAM_YERLERI)])
    sayfa(wb, "SAHA OKUMA LISTESI", BMS_SUTUN + ["Sistem karşılığı"],
          [15, 12, 12, 16, 11, 12, 34, 18, 12, 13, 9, 40], bms,
          [("H", DURUMLAR), ("I", NOKTA_TURLERI), ("J", SAYAC_TURLERI)])
    sayfa(wb, "AHU NOKTALARI", AHU_SUTUN, [10, 12, 18, 15, 12, 12, 11, 12], ahu, [("C", NOKTA_TIPLERI)])
    sayfa(wb, "AMELIYATHANELER", SALON_SUTUN, [10, 12, 12, 12, 12, 12, 12, 12, 50], salon, [])
    sayfa(wb, "AMELIYATHANE NOKTALARI", SALON_NOKTA_SUTUN, [10, 12, 24, 15, 12, 12, 11, 12], salon_nokta,
          [("C", SALON_NOKTA_TIPLERI)])
    ws = wb.create_sheet("ACIKLAMA")
    ws.column_dimensions["A"].width = 24
    ws.column_dimensions["B"].width = 100
    ws["A1"] = "Lokasyon donanımı" + (" — " + lokasyon_adi if lokasyon_adi else "") + \
               (" (boş şablon)" if bos else " (%s)" % datetime.now().strftime("%d.%m.%Y %H:%M"))
    ws["A1"].font = Font(name=F, bold=True, size=13, color="012D75")
    for r, (a, b) in enumerate([
        ("Nasıl doldurulur", "Her sayfa bir liste. Seçimli sütunlarda açılır listeden seçin. İlk satırdaki sütun "
                             "adlarını değiştirmeyin. Doldurulan dosyayı Enerji portalı → Lokasyon Donanımı "
                             "panelinden yükleyin; panel doğrular, önizleme gösterir, onaydan sonra kaydeder."),
        ("ANALIZORLER", "AD tekil ve kalıcı (geçmiş veri bu adla tutulur). IP'si olmayan satır bekleyen "
                        "listede durur, okunmaz. TÜR: trafo · sebeke · uretim (kojen) · chiller · alt_sayac · kontrol "
                        "(okunur, hiçbir toplama girmez; ör. iki kojenin ortak step-up sayacı) · su_ana · su_alt · "
                        "gaz_kazan · gaz_kojen · gaz_alt · isi. BİRİM: kWh ya da m³; boş = türün birimi (su ve "
                        "doğalgaz m³, diğerleri kWh). Yalnız kontrol sayacı iki birimde de olabilir. DİYAGRAM: sayacın "
                        "Enerji Diyagramı'ndaki yeri (Bina Genel · Bina Mekanik · Yok); boş = otomatik (trafo → "
                        "Bina Genel, chiller → Bina Mekanik). GRUP: trafo dışındaki sayacın grubu (ör. MCC PANOLARI, "
                        "SOĞUTMA KULELERİ); aynı grubu yazan sayaçlar diyagramda bir arada görünür; yeni grubun kartı "
                        "kendiliğinden çizilir (DİYAGRAM boşsa Bina Mekanik tarafında)."),
        ("SAHA OKUMA LISTESI", "Durum: okunan değer = program okur · yazılabilir değer = oto-set yazar (bu panel "
                               "değiştirmez, yalnız listeler) · okunacak = henüz okunmuyor. Nokta Türü: sayaç · ölçüm · "
                               "durum · set · diğer. SAYAÇ (su, doğalgaz, ısı ya da BMS'ten okunan elektrik sayacı) "
                               "için Sayaç Türü seçin: elektrikte analizör türleri; su_ana (Su Tüketimi) · su_alt · "
                               "gaz_kazan (Kazan Doğalgaz) · gaz_kojen (Kojen Doğalgaz) · gaz_alt · isi. Nokta ENDEKS "
                               "vermeli (sürekli artan toplam, ör. m³) — anlık debi (m³/h) olmaz. Çarpan: değeri "
                               "türün birimine çevirir (ör. darbe başına 10 litre → 0,01); BMS noktanın birimini "
                               "bildiriyorsa (MWh, litre) program çevirmeyi kendisi yapar. Sayaç gece 23:59'da "
                               "okunur; günlük tüketim iki okumanın farkıdır."),
        ("AHU NOKTALARI", "Mekanik Zeka'nın okuduğu santral noktaları. Bina + Santral + Nokta Tipi tekil olmalı."),
        ("AMELIYATHANELER", "Ameliyathanesi olmayan lokasyonda boş kalır. Santral: salona hava veren santral, AHU "
                            "NOKTALARI sayfasındaki adıyla. Debi (m³/h) ve fark basınç (Pa) sınırları yalnız genel "
                            "sınırdan farklı salonda yazılır; genel sınırlar Mekanik Zeka → Ayarlar'dadır. "
                            "Örnek: A-BLOK · AML-1 · Ahu-1."),
        ("AMELIYATHANE NOKTALARI", "Her salon için sekiz nokta. Salon Kullanımda: 1 / active = salon kullanımda. Fark "
                                   "Basınç Seti salonun pozitif mi negatif mi olduğunu gösterir. Örnek: A-BLOK · AML-1 · "
                                   "Salon Sıcaklığı (°C) · 10.20.30.12 · 10 · 0x0102 · 2 · 681."),
        ("Sistem karşılığı", "Bilgi sütunu (program doldurur); yüklemede okunmaz."),
    ], 3):
        ws.cell(row=r, column=1, value=a).font = Font(name=F, bold=True, size=10)
        c = ws.cell(row=r, column=2, value=b)
        c.font = Font(name=F, size=10)
        c.alignment = Alignment(wrap_text=True, vertical="top")
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


def son_kayitlar(base: str = None, adet: int = 5) -> list:
    """Panelden yapılan son kayıtlar (yeniden başlatmadan sonra da görünsün diye dosyadan)."""
    try:
        with open(yollar.yol(GUNLUK_DOSYA, base or BURASI), encoding="utf-8") as f:
            satirlar = f.read().split(chr(10))
    except OSError:
        return []
    cikti = []
    for s in reversed([x for x in satirlar if x.strip()]):
        try:
            cikti.append(json.loads(s))
        except ValueError:
            continue
        if len(cikti) >= adet:
            break
    return cikti


# ═══════════════════════════ şifre ═══════════════════════════
_TUR_SAYISI = 200_000


def sifre_var(base: str = None) -> bool:
    d = _json_oku(yollar.yol(SIFRE_DOSYA, base or BURASI), {})
    return isinstance(d, dict) and bool(d.get("ozet")) and bool(d.get("tuz"))


def sifre_belirle(sifre: str, base: str = None):
    if len(sifre or "") < 6:
        raise ValueError("Şifre en az 6 karakter olmalı.")
    tuz = os.urandom(16)
    ozet = hashlib.pbkdf2_hmac("sha256", sifre.encode("utf-8"), tuz, _TUR_SAYISI)
    p = yollar.yol(SIFRE_DOSYA, base or BURASI)
    _atomik_yaz(p, json.dumps({"tuz": tuz.hex(), "ozet": ozet.hex(), "tur": _TUR_SAYISI,
                               "tarih": datetime.now().isoformat(timespec="seconds")}).encode("utf-8"))


def sifre_dogru(sifre: str, base: str = None) -> bool:
    d = _json_oku(yollar.yol(SIFRE_DOSYA, base or BURASI), {})
    try:
        ozet = hashlib.pbkdf2_hmac("sha256", (sifre or "").encode("utf-8"), bytes.fromhex(d["tuz"]),
                                   int(d.get("tur") or _TUR_SAYISI))
        return hmac.compare_digest(ozet.hex(), d["ozet"])
    except (KeyError, TypeError, ValueError):
        return False
