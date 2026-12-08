"""Synapse Ayarlar → Güncellemeler: thapps'teki internetsiz kurulum paketlerinin listesi (08.12.2026)

Paketler araclar/kurulum_paketi.py --zip --yukle ile /opt/canliizleme_kurulum klasörüne gönderilir;
nginx bu klasörü /canliizleme-kurulum/ adresinden yayınlar. Synapse yalnız listeler, dosya yazmaz.
"""
import os
import re
import zipfile
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=3))

KLASOR = os.environ.get("KURULUM_PAKET_KLASOR", "/opt/canliizleme_kurulum")
INDIRME_YOLU = "/canliizleme-kurulum/"      # aynı sunucu, kök yol (nginx alias)
_GUVENLI_AD = re.compile(r"^[A-Za-z0-9._+-]+\.zip$")


def _paket_bilgi(zip_yolu):
    """Zip içindeki PAKET_BILGI.txt'ten lokasyon / sürüm / hazırlanma tarihi."""
    bilgi = {}
    try:
        with zipfile.ZipFile(zip_yolu) as z:
            ad = next((n for n in z.namelist() if n.replace("\\", "/").split("/")[-1] == "PAKET_BILGI.txt"), None)
            if not ad:
                return bilgi
            metin = z.read(ad)[:4000].decode("utf-8", "replace")
    except (OSError, zipfile.BadZipFile):
        return bilgi
    for anahtar in ("lokasyon", "sürüm", "hazırlandı"):
        m = re.search(r"^\s*%s:\s*(.+?)\s*$" % anahtar, metin, re.M)
        if m:
            bilgi[anahtar] = m.group(1)
    return bilgi


def _ozet(zip_yolu):
    try:
        with open(zip_yolu + ".sha256", encoding="ascii", errors="replace") as f:
            ilk = f.read(200).split()
        return ilk[0].lower() if ilk and re.fullmatch(r"[0-9a-fA-F]{64}", ilk[0]) else ""
    except OSError:
        return ""


def listele(klasor=None):
    """[{ad, adres, boyut_mb, tarih, lokasyon, surum, sha256}] — en yeni önce. Klasör yoksa / okunamazsa None."""
    klasor = klasor or KLASOR
    try:
        adlar = os.listdir(klasor)
    except OSError:
        return None
    paketler = []
    for ad in adlar:
        if not _GUVENLI_AD.match(ad):
            continue
        yol = os.path.join(klasor, ad)
        try:
            st_ = os.stat(yol)
        except OSError:
            continue
        b = _paket_bilgi(yol)
        paketler.append({
            "ad": ad,
            "adres": INDIRME_YOLU + ad,
            "boyut_mb": round(st_.st_size / 1048576, 1),
            "zaman": st_.st_mtime,
            "tarih": datetime.fromtimestamp(st_.st_mtime, IST).strftime("%d.%m.%Y %H:%M"),
            "lokasyon": b.get("lokasyon", ""),
            "surum": b.get("sürüm", ""),
            "hazirlandi": b.get("hazırlandı", ""),
            "sha256": _ozet(yol),
        })
    paketler.sort(key=lambda p: p["zaman"], reverse=True)
    return paketler
