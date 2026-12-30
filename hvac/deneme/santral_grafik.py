# -*- coding: utf-8 -*-
"""
SANTRAL GRAFİĞİ — Mekanik Zeka "Grafik Tablosu" sekmesinin verisi (28.12.2026)
==============================================================================

Kendisi kayıt TUTMAZ, her analizde yazılan dosyaları okur:
  veri/ahu_okuma_gecmis/ahu_bacnet_YYYYMMDD_HHMM.csv      santral: vana, sıcaklık, set, Start/Stop (90 gün)
  veri/ahu_analiz_gecmis/hvac_analysis_YYYYMMDD_HHMM.csv  analiz sonucu; çalışan chiller / kazanın ΔT'si (90 gün)
  veri/merkez_okuma_gecmis/YYYY-AA.csv                    chiller / kazan okumaları (merkez_cihaz.py)
  veri/chiller_yuk_gecmis/YYYY-AA.csv                     çalışan chiller'ın yükü (chiller_yuk.py)
  veri/ahu_okuma_gecmis/ameliyathane_YYYYMMDD.csv         ameliyathane salonları (ameliyathane.py, 90 gün)

hazirla() → son 7 gün (bugün dahil), 15 dakikalık dilimler; cihaz başına aynı uzunlukta diziler:
  hepsi            o çalışma (1/0), d sonuç (sonuclar listesindeki sıra), s set °C
  ahu              c/h soğutma/ısıtma vanası %, u/e üfleme/emiş °C
  ch, kaz          y yük %, g/k giriş/çıkış suyu °C, f ΔT °C (işini doğru yapıyorsa artı)
  aml              t/n sıcaklık/nem, vu/ve üfleme/emiş debisi, p/b fark basıncı/seti, x aralık (ameliyathane.grafik)
Chiller / kazanın kendi kaydı başlamadan önceki dilimlerde (merkez_ilk) çalışma, analiz satırından bilinir:
program yalnız çalışan cihazı analiz eder. Su sıcaklığı o dilimlerde yoktur.
Okunamayan değer None kalır (0 sayılmaz). Dilimde birden çok okuma varsa ortalaması, çalışma ve sonuçta
sonuncusu alınır. Okuması olmayan dilim, yalnız analiz sıklığı yüzünden boşsa önceki okumayla dolar
(ör. 30 dk'da bir analiz); okuma gerçekten aksadıysa boş kalır.
"""
import bisect
import csv
import logging
import os
import re
import threading
from datetime import datetime, timedelta

import ameliyathane
import kural_tanimlari
import merkez_cihaz
import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))
DILIM_DK = 15
GUN = 7
AYNI_ANALIZ_DK = 5             # aynı analizin dosyaları bu kadar arayla yazılabilir
SALON_GECIKME_DK = 12          # salonlar santrallerden sonra okunur: bu kadar sonrası aynı analiz sayılır
NOKTA = {"Cool Valve (%)": 0, "Heat Valve (%)": 1, "SAT (°C)": 2, "Return (°C)": 3, "Set (°C)": 4, "Start/Stop": 5}
logger = logging.getLogger("santral_grafik")
_DAMGA = re.compile(r"_(\d{8}_\d{4})\.csv$")
_ONBELLEK = {}                 # dosya yolu → ((boyut, değişme), içerik): kayıt dosyaları bir kez okunur
_KILIT = threading.Lock()


def _sayi(v):
    try:
        f = float(str(v).replace(",", "."))
        return None if f != f else f
    except (TypeError, ValueError):
        return None


def _okuma_dosyasi(yol):
    """{(lokasyon, santral): [soğutma, ısıtma, üfleme, emiş, set, start]}"""
    d = {}
    with open(yol, newline="", encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            sira = NOKTA.get(r.get("Nokta_Tipi"))
            if sira is not None:
                d.setdefault((r.get("Lokasyon") or "", r.get("AHU_Adi") or ""), [None] * 6)[sira] = _sayi(r.get("Deger"))
    return d


def sinif(onem, kural, durum):
    """Ekrandaki mzSinif ile aynı: önem önce gelir, sonra analiz dışı (k kritik, u uyarı, d analiz dışı, n normal)."""
    if onem in ("CRITICAL", "WARNING"):
        return "k" if onem == "CRITICAL" else "u"
    from monthly_report.hvac_history import analiz_disi_mi
    return "d" if analiz_disi_mi({"Rule": kural, "Status": durum}) else "n"


UFLEME_KURALLARI = ("NOT_COOLING", "NOT_HEATING", "SAT_HIGH", "SAT_LOW")      # hvac_history ile aynı sayım


def _analiz_dosyasi(yol):
    """({(lokasyon, santral): (sınıf, metin)}, {chiller / kazan: ((sınıf, metin), ΔT, set)}, üfleme sorunu sayısı)"""
    d, m, ufleme = {}, {}, 0
    gun = _DAMGA.search(os.path.basename(yol))
    gun = gun.group(1)[:8] if gun else ""
    with open(yol, newline="", encoding="utf-8-sig", errors="replace") as f:
        for r in csv.DictReader(f):
            if r.get("Tip") == "Ameliyathane":             # ayrı grup: santral / chiller sayımına girmez
                continue
            r = merkez_cihaz.kayit_duzelt(r, gun)
            onem = next((v for k, v in r.items() if k and k.startswith("Sid")), "")   # sütun adında Kiril harf var
            metin = re.sub(r"^(KRİTİK|UYARI|ANALİZ DIŞI)\s*[:—-]\s*", "", r.get("Aksiyon") or "")
            sonuc = (sinif(onem, r.get("Kural"), r.get("Durum")), metin)
            sat = str(r.get("SAT_Durum") or "").upper()
            ufleme += r.get("Kural") in UFLEME_KURALLARI or "NOT_COOLING" in sat or "NOT_HEATING" in sat
            if str(r.get("Tip") or "").upper() == "AHU":
                d[(r.get("Mahal") or "", r.get("Ekipman") or "")] = sonuc
            else:
                m[r.get("Ekipman") or ""] = (sonuc, _sayi(r.get("Delta_T_C")), _sayi(r.get("Set_C")))
    return d, m, ufleme


def _yuk_dosyasi(yol):
    """{zaman metni: {"CH-1": yük}}"""
    d = {}
    with open(yol, newline="", encoding="utf-8", errors="replace") as f:
        for r in csv.DictReader(f):
            d.setdefault(r.get("Zaman") or "", {})["CH-%s" % r.get("Chiller")] = _sayi(r.get("Yuk"))
    return d


def _dosyalar(klasor, ilk, son):
    """{damga: yol} — ilk/son günler (YYYYMMDD) arasındaki kayıtlar."""
    d = {}
    if os.path.isdir(klasor):
        for ad in os.listdir(klasor):
            m = _DAMGA.search(ad)
            if m and ilk <= m.group(1)[:8] <= son:
                d[m.group(1)] = os.path.join(klasor, ad)
    return d


def _oku(yol, okuyucu, bos=()):
    try:
        st = os.stat(yol)
        kimlik = (st.st_size, st.st_mtime)
        eski = _ONBELLEK.get(yol)
        if eski is None or eski[0] != kimlik:
            eski = _ONBELLEK[yol] = (kimlik, okuyucu(yol))
        return eski[1]
    except Exception as e:
        logger.warning("santral grafiği: %s okunamadı: %s", os.path.basename(yol), e)
        return bos or {}


def _ad_sirasi(k):
    return [k[0]] + [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", k[1])]


def _ort(degerler, basamak):
    l = [v for v in degerler if v is not None]
    if not l:
        return None
    return round(sum(l) / len(l), basamak) if basamak else int(round(sum(l) / len(l)))


class _Olay:
    """Bir analizin bütün kayıtları (dakika farkıyla yazılan dosyalar aynı olayda toplanır)."""
    __slots__ = ("zaman", "okuma", "sonuc", "merkez_sonuc", "ufleme", "yuk", "merkez")

    def __init__(self, zaman, okuma=None, sonuc=None, merkez_sonuc=None, ufleme=0):
        self.zaman, self.okuma, self.sonuc, self.merkez_sonuc = zaman, okuma or {}, sonuc or {}, merkez_sonuc or {}
        self.ufleme = ufleme
        self.yuk, self.merkez = {}, {}


def _olaylar(base, bas, simdi):
    """Penceredeki analizler, eskiden yeniye. _KILIT altında çağrılır (önbellek)."""
    ilk, son = bas.strftime("%Y%m%d"), simdi.strftime("%Y%m%d")
    okuma = _dosyalar(yollar.yol("ahu_okuma_gecmis", base), ilk, son)
    analiz = _dosyalar(yollar.yol("ahu_analiz_gecmis", base), ilk, son)
    aylik = []                                                    # [(alan, okuyucu, dosya)]
    for alan, klasor, okuyucu in (("merkez", merkez_cihaz.KLASOR, merkez_cihaz.dosya_oku),
                                  ("yuk", "veri/chiller_yuk_gecmis", _yuk_dosyasi)):
        for ay in sorted({bas.strftime("%Y-%m"), simdi.strftime("%Y-%m")}):
            p = os.path.join(yollar.yol(klasor, base), ay + ".csv")
            if os.path.exists(p):
                aylik.append((alan, okuyucu, p))
    gerekli = set(okuma.values()) | set(analiz.values()) | {p for _, _, p in aylik}
    for y in [y for y in _ONBELLEK if y not in gerekli]:
        del _ONBELLEK[y]

    olaylar = []
    for damga in sorted(okuma):
        try:
            zaman = datetime.strptime(damga, "%Y%m%d_%H%M")
        except ValueError:
            continue
        if zaman <= simdi:
            sonuc = _oku(analiz[damga], _analiz_dosyasi, ({}, {}, 0)) if damga in analiz else ()
            olaylar.append(_Olay(zaman, _oku(okuma[damga], _okuma_dosyasi), *sonuc))
    for alan, okuyucu, p in aylik:
        zamanlar = [o.zaman for o in olaylar]
        for metin, deger in _oku(p, okuyucu).items():
            try:
                z = datetime.strptime(metin, "%Y-%m-%d %H:%M")
            except ValueError:
                continue
            if not bas <= z <= simdi:
                continue
            i = bisect.bisect_left(zamanlar, z)
            yakin = min((j for j in (i - 1, i) if 0 <= j < len(zamanlar)), key=lambda j: abs(zamanlar[j] - z), default=None)
            if yakin is not None and abs(zamanlar[yakin] - z) <= timedelta(minutes=AYNI_ANALIZ_DK):
                setattr(olaylar[yakin], alan, deger)
            elif alan == "merkez":                                # analiz yapılamadı ama cihazlar okundu
                yeni = _Olay(z)
                yeni.merkez = deger
                olaylar.append(yeni)
        olaylar.sort(key=lambda o: o.zaman)
    return olaylar


def gun_olaylari(base, gun):
    """Bir günün analizleri, eskiden yeniye. Aylık birleşik rapor da bu okumaları kullanır (monthly_report/analiz_ozet)."""
    bas = datetime(gun.year, gun.month, gun.day)
    with _KILIT:
        return _olaylar(base, bas, bas + timedelta(hours=23, minutes=59))


def _dilimle(zamanlar, bas, simdi, periyot_dk):
    """Dilim → kayıt sıraları. Boş dilim, son okuma analiz sıklığının 1,5 katından yeniyse onunla dolar."""
    dilim, onceki, siralar = {}, None, []
    for n, z in enumerate(zamanlar):
        dilim.setdefault(int((z - bas).total_seconds() // 60 // DILIM_DK), []).append(n)
    for i in range(min(GUN * 24 * 60 // DILIM_DK, int((simdi - bas).total_seconds() // 60 // DILIM_DK) + 1)):
        l = dilim.get(i)
        if l:
            onceki = l[-1]
        elif onceki is not None and (bas + timedelta(minutes=i * DILIM_DK) - zamanlar[onceki]) \
                < timedelta(minutes=1.5 * periyot_dk):
            l = [onceki]
        siralar.append(l or [])
    while siralar and not siralar[-1]:
        siralar.pop()
    return siralar


def merkez_deger(olay, ad, tur):
    """Chiller / kazanın bir okuması: [yük, giriş, çıkış, set, ΔT, çalışma]; bilinmiyorsa None."""
    kayit, satir, yuk = olay.merkez.get(ad), olay.merkez_sonuc.get(ad), olay.yuk.get(ad)
    if kayit:
        durum, y, giris, cikis, set_ = kayit
        calisma = int(durum >= 1) if durum is not None else (None if y is None else int(y > 0))
        fark = None if giris is None or cikis is None else (giris - cikis if tur == "ch" else cikis - giris)
    elif olay.merkez or not (olay.sonuc or olay.merkez_sonuc):
        return None                                               # cihaz okunamadı ya da analiz yok
    else:
        calisma, y, giris, cikis = int(bool(satir) or yuk is not None), yuk, None, None
        fark, set_ = satir[1:] if satir else (None, None)
    if not calisma:                                               # duran cihazın yükü ve ΔT'si anlamsız
        y = fark = None
    return [y, giris, cikis, set_, fark, calisma]


def _salon_zamani(z, zamanlar):
    """Salon okumasının ait olduğu analizin zamanı (salonlar santrallerden birkaç dakika sonra okunur)."""
    i = bisect.bisect_right(zamanlar, z) - 1
    return zamanlar[i] if i >= 0 and z - zamanlar[i] <= timedelta(minutes=SALON_GECIKME_DK) else z


def hazirla(base=None, simdi=None, periyot_dk=None):
    base, simdi = base or BURASI, simdi or datetime.now()
    if periyot_dk is None:
        from ahu_collector import analiz_periyot_dk
        periyot_dk = analiz_periyot_dk()
    bas = datetime(simdi.year, simdi.month, simdi.day) - timedelta(days=GUN - 1)
    with _KILIT:
        olaylar = _olaylar(base, bas, simdi)
    siralar = _dilimle([o.zaman for o in olaylar], bas, simdi, periyot_dk)
    salon = ameliyathane.gecmis(base, bas, simdi)
    zamanlar = [o.zaman for o in olaylar]
    salon_sira = _dilimle([_salon_zamani(z, zamanlar) for z, _ in salon], bas, simdi, periyot_dk)
    dolu = max(len(siralar), len(salon_sira))                     # bütün cihazların dizileri aynı uzunlukta olsun
    siralar += [[] for _ in range(dolu - len(siralar))]
    salon_sira += [[] for _ in range(dolu - len(salon_sira))]
    sonuclar, sonuc_no = [], {}

    def diziler(kimlik, alanlar, deger, sonuc):
        """deger(olay) → alanların sırasıyla değerler + çalışma; sonuc(olay) → (sınıf, metin)."""
        s = dict(kimlik, **{a: [] for a, _ in alanlar}, o=[], d=[])
        for l in siralar:
            satir = [v for v in (deger(olaylar[n]) for n in l) if v is not None]
            for i, (a, basamak) in enumerate(alanlar):
                s[a].append(_ort([v[i] for v in satir], basamak))
            calisma = [v[-1] for v in satir if v[-1] is not None]
            s["o"].append(int(calisma[-1] > 0.5) if calisma else None)
            x = [v for v in (sonuc(olaylar[n]) for n in l) if v]
            if x and x[-1] not in sonuc_no:
                sonuc_no[x[-1]] = len(sonuclar)
                sonuclar.append(list(x[-1]))
            s["d"].append(sonuc_no[x[-1]] if x else None)
            if kimlik["tur"] != "ahu" and s["o"][-1] == 0:        # dilim içinde duran cihaz: "durdu" ile çelişmesin
                s["y"][-1] = s["f"][-1] = s["d"][-1] = None
        return s

    cihazlar = [diziler({"tur": "ahu", "l": k[0], "a": k[1]}, (("c", 0), ("h", 0), ("u", 1), ("e", 1), ("s", 1)),
                        lambda o: o.okuma.get(k), lambda o: o.sonuc.get(k))
                for k in sorted({k for o in olaylar for k in o.okuma}, key=_ad_sirasi)]
    if olaylar:
        for ad, c in merkez_cihaz.cihazlar(base).items():
            cihazlar.append(diziler({"tur": c["tur"], "l": "", "a": ad}, (("y", 0), ("g", 1), ("k", 1), ("s", 1), ("f", 1)),
                                    lambda o: merkez_deger(o, ad, c["tur"]),
                                    lambda o: (o.merkez_sonuc.get(ad) or (None,))[0]))
    esik = merkez_cihaz._esikler(base)
    if salon:
        cihazlar += ameliyathane.grafik(salon, salon_sira, base, esik, kural_tanimlari.SABIT)
    ilk = next((o.zaman for o in olaylar if o.merkez), None)
    return {"success": True, "baslangic": bas.strftime("%Y-%m-%d"), "gun": GUN, "dilim_dk": DILIM_DK,
            "periyot_dk": periyot_dk, "son_okuma": olaylar[-1].zaman.strftime("%d.%m.%Y %H:%M") if olaylar else "",
            "merkez_ilk": ilk.strftime("%d.%m.%Y %H:%M") if ilk else "",
            "merkez_ilk_dilim": int((ilk - bas).total_seconds() // 60 // DILIM_DK) if ilk else None,
            "salon_ilk": salon[0][0].strftime("%d.%m.%Y %H:%M") if salon else "",
            "salon_ilk_dilim": int((salon[0][0] - bas).total_seconds() // 60 // DILIM_DK) if salon else None,
            "salon_son": salon[-1][0].strftime("%d.%m.%Y %H:%M") if salon else "",
            "salon_sinir": ameliyathane.genel_sinir(esik), "salon_sapma": esik["AML_BASINC_SET_SAPMA"],
            "dolu": dolu, "sonuclar": sonuclar, "cihazlar": cihazlar}
