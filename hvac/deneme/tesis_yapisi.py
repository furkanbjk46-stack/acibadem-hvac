# -*- coding: utf-8 -*-
"""
TESİS YAPISI — lokasyonun trafo / kojen / chiller / kazan sayısı ve ısıtma-soğutma hatları (08.12.2026)
====================================================================================================

Enerji veri giriş ekranı eskiden her lokasyonda Maslak düzenini gösteriyordu (4 trafo, 4 kojen).
Artık yalnız lokasyonda var olan kalemler gösterilir.

Kaynak:
  * sayılar      → ayar/tesis_yapisi.json  {"trafo", "kojen", "chiller", "kazan"}
  * hatlar       → ayar/bacnet_esleme.json "isitma_hatlari" (tek kaynak kalsın; köprü, Mekanik Zeka,
                   raporlar zaten oradan okur). 1 hat = tek hat sütunları (liste boş), 2 hat = hat listesi.
Dosya YOKSA (Maslak ve eski kurulumlar) bugünkü düzen sürer: 4 trafo, 4 kojen, 5 chiller.

Nereden değişir:
  * ilk kurulum: KURULUM.bat → python tesis_yapisi.py --sor   (dosya varsa sormaz)
  * sonradan   : Enerji portalı → Lokasyon Donanımı → "Tesis yapısı" (şifreli panel)

Üst sınırlar merkezdeki tablo sütunlarından gelir (TRDP1-4, Kojen1-4, Chiller1-5); daha fazlası tablo
değişikliği ister. İki hatlı yeni lokasyon merkezde de var olan 2 hat sütunlarını kullanır (Mas1_*, Mas2_*);
ekranda görünen ad lokasyonun verdiği hat adıdır.
"""
import argparse
import json
import os
import re
import shutil
import sys
from datetime import datetime

import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))
DOSYA = "ayar/tesis_yapisi.json"
ESLEME = "ayar/bacnet_esleme.json"
YEDEK_KLASOR = "durum/tesis_yapisi_yedek"
SINIR = {"trafo": (0, 4), "kojen": (0, 4), "chiller": (0, 5), "kazan": (0, 10)}
VARSAYILAN = {"trafo": 4, "kojen": 4, "chiller": 5, "kazan": None}     # dosya yoksa: bugünkü (Maslak) düzen
ETIKET = {"trafo": "Trafo", "kojen": "Kojen", "chiller": "Chiller", "kazan": "Kazan"}
HAT_SUTUN = ("Mas%d_Isitma_Temp", "Mas%d_Kazan_Temp", "Mas%d_Sogutma_Temp")   # merkezdeki 2 hat sütunları
_AD = re.compile(r"^[\wÇĞİÖŞÜçğıöşü .\-/]{1,20}$")


def _oku(goreli, base):
    try:
        with open(yollar.yol(goreli, base), encoding="utf-8-sig") as f:
            v = json.load(f)
        return v if isinstance(v, dict) else None
    except (OSError, ValueError):
        return None


def yukle(base: str = None) -> dict:
    """{"trafo", "kojen", "chiller", "kazan", "hat", "hat_adlari", "tanimli"}.
    tanimli=False: dosya yok, bugünkü düzen (4/4/5) kullanılıyor."""
    base = base or BURASI
    d = _oku(DOSYA, base)
    y = dict(VARSAYILAN)
    if d:
        for k, (alt, ust) in SINIR.items():
            try:
                y[k] = min(ust, max(alt, int(d[k])))
            except (KeyError, TypeError, ValueError):
                pass
    import bacnet_esleme
    hatlar = bacnet_esleme.hatlar(base)
    y["hat"] = 2 if len(hatlar) >= 2 else 1
    y["hat_adlari"] = [str(h.get("etiket") or h.get("ad")) for h in hatlar[:2]] if y["hat"] == 2 else []
    y["tanimli"] = d is not None
    return y


def dogrula(yapi: dict) -> list:
    """Hata listesi (boşsa geçerli)."""
    hatalar = []
    for k, (alt, ust) in SINIR.items():
        v = yapi.get(k)
        if not isinstance(v, int) or isinstance(v, bool) or not alt <= v <= ust:
            hatalar.append("%s sayısı %d ile %d arasında olmalı." % (ETIKET[k], alt, ust))
    if yapi.get("hat") not in (1, 2):
        hatalar.append("Hat sayısı 1 ya da 2 olmalı.")
    elif yapi["hat"] == 2:
        adlar = [str(a or "").strip() for a in (yapi.get("hat_adlari") or [])]
        if len(adlar) != 2 or not all(adlar):
            hatalar.append("İki hattın da adı yazılmalı (ör. ATA-1, ATA-2).")
        elif not all(_AD.match(a) for a in adlar):
            hatalar.append("Hat adı en fazla 20 karakter; harf, rakam, boşluk, - . / kullanılabilir.")
        elif adlar[0].casefold() == adlar[1].casefold():
            hatalar.append("İki hattın adı farklı olmalı.")
    return hatalar


def _yeni_hatlar(eski: list, yapi: dict) -> list:
    if yapi["hat"] == 1:
        return []
    cikti = []
    for i, ad in enumerate([str(a).strip() for a in yapi["hat_adlari"]]):
        h = dict(eski[i]) if i < len(eski) else {
            "isitma": HAT_SUTUN[0] % (i + 1), "kazan": HAT_SUTUN[1] % (i + 1), "sogutma": HAT_SUTUN[2] % (i + 1)}
        if i >= len(eski) or str(h.get("etiket") or h.get("ad")) != ad:
            h["ad"] = ad.upper()
            h["etiket"] = ad
        cikti.append(h)
    return cikti


def kaydet(yapi: dict, base: str = None, kullanici: str = "", yeniden_baslat: bool = True) -> dict:
    """Doğrular, yedekler, yazar. Hata varsa ValueError. Dönüş: {"yazilan": [...], "yedek": klasör|None}."""
    base = base or BURASI
    yapi = dict(yapi)
    for k in SINIR:
        try:
            yapi[k] = int(yapi.get(k))
        except (TypeError, ValueError):
            pass
    try:
        yapi["hat"] = int(yapi.get("hat"))
    except (TypeError, ValueError):
        pass
    hatalar = dogrula(yapi)
    if hatalar:
        raise ValueError(" ".join(hatalar))

    yazilacak = {}
    once = _oku(DOSYA, base) or {}
    sayilar = {k: yapi[k] for k in SINIR}
    if {k: once.get(k) for k in SINIR} != sayilar:
        yazilacak[yollar.yol(DOSYA, base)] = dict(sayilar, guncelleme=datetime.now().isoformat(timespec="seconds"),
                                                   kullanici=kullanici)
    es = _oku(ESLEME, base)
    eski_hatlar = [dict(h) for h in ((es or {}).get("isitma_hatlari") or []) if h.get("ad")]
    yeni_hatlar = _yeni_hatlar(eski_hatlar, yapi)
    if yeni_hatlar != eski_hatlar:
        es = dict(es or {"noktalar": {}})
        es["isitma_hatlari"] = yeni_hatlar
        yazilacak[yollar.yol(ESLEME, base)] = es
    if not yazilacak:
        return {"yazilan": [], "yedek": None}

    yedek = os.path.join(yollar.klasor(YEDEK_KLASOR + "/", base), datetime.now().strftime("%Y%m%d_%H%M%S"))
    os.makedirs(yedek, exist_ok=True)
    for p, icerik in yazilacak.items():
        if os.path.exists(p):
            shutil.copy2(p, os.path.join(yedek, os.path.basename(p)))
        os.makedirs(os.path.dirname(p), exist_ok=True)
        gecici = p + ".tmp"
        with open(gecici, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(icerik, ensure_ascii=False, indent=1) + "\n")
        os.replace(gecici, p)
    if yeniden_baslat:          # köprü hat sütunlarını açılışta okur
        try:
            with open(os.path.join(base, "_restart.flag"), "w", encoding="utf-8") as f:
                f.write("tesis yapisi " + datetime.now().strftime("%Y%m%d_%H%M%S"))
        except OSError:
            pass
    return {"yazilan": [os.path.relpath(p, base).replace("\\", "/") for p in yazilacak], "yedek": yedek}


def ozet(y: dict) -> str:
    hat = ("2 hat (%s)" % " / ".join(y["hat_adlari"])) if y["hat"] == 2 else "tek hat"
    return "%d trafo · %d kojen · %d chiller · %s kazan · %s" % (
        y["trafo"], y["kojen"], y["chiller"], "?" if y["kazan"] is None else y["kazan"], hat)


# ── kurulum sırasında sorma (KURULUM.bat) ─────────────────────────────────────────────────────
def _sor_sayi(metin, alt, ust, _girdi):
    while True:
        s = _girdi("      %s (%d-%d): " % (metin, alt, ust)).strip()
        if s.isdigit() and alt <= int(s) <= ust:
            return int(s)
        print("      Geçersiz — %d ile %d arasında bir sayı yazın." % (alt, ust))


def sor(base: str = None, _girdi=input) -> dict:
    base = base or BURASI
    print("[6/7] Tesis yapısı (Enerji veri giriş ekranı buna göre açılır; sonradan Lokasyon Donanımı'ndan "
          "değiştirilebilir)")
    while True:
        yapi = {k: _sor_sayi("%s sayısı" % ETIKET[k], *SINIR[k], _girdi) for k in ("trafo", "kojen", "chiller",
                                                                                      "kazan")}
        yapi["hat"] = _sor_sayi("Isıtma / soğutma hat sayısı", 1, 2, _girdi)
        yapi["hat_adlari"] = ([_girdi("      %d. hattın adı (ör. ATA-%d): " % (i, i)).strip() for i in (1, 2)]
                              if yapi["hat"] == 2 else [])
        hatalar = dogrula(yapi)
        if not hatalar:
            break
        print("      " + " ".join(hatalar) + " Tekrar girin.")
    kaydet(yapi, base, kullanici="kurulum", yeniden_baslat=False)
    print("      Kaydedildi: " + ozet(yukle(base)))
    return yapi


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    p = argparse.ArgumentParser(description="Lokasyonun tesis yapısı (trafo / kojen / chiller / kazan / hat)")
    p.add_argument("--sor", action="store_true", help="kurulumda sor (tanımlıysa sormaz)")
    p.add_argument("--yeniden", action="store_true", help="--sor ile: tanımlı olsa da yeniden sor")
    a = p.parse_args(argv)
    y = yukle()
    if a.sor and (a.yeniden or not y["tanimli"]):
        sor()
    else:
        print(("Tesis yapısı: " if y["tanimli"] else "Tesis yapısı tanımlı değil, varsayılan: ") + ozet(y))


if __name__ == "__main__":
    main()
