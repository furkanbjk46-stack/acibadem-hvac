# -*- coding: utf-8 -*-
"""
ŞEBEKE SAYACI — bütün değerlerin 10 dakikada bir okunması (29.12.2026)
======================================================================

Lokasyonda ekranı yoktur: değerler okunur, Synapse sebeke_kayit tablosuna gönderilir, merkezden
araclar/sebeke_degerleri.py ile bakılır (değerlerin adı ve birimi oradadır).

  • data_collector başlatır (Modbus tek süreçte kalsın); :00 :10 :20 ... dilimlerinde TEK bağlantıda okur.
  • veri/sebeke_okuma.json: son 3 günün okumaları (merkez kalıcı kaynaktır). cloud_sync her turda (≈1 dk)
    gönderilmemişleri yollar. Kaçırılan dilim sonradan UYDURULMAZ.
  • Değerler sayacın verdiği birimde ve adresiyle yazılır: {"801": 48901000123.0, ...}. Okunamayan yazılmaz.

ADRESLER: Siemens SENTRON PAC3200 kılavuzu A5E01168664B-04, s.40-43 (131 değer). Başka markanın şebeke
sayacı adresi eklenmeden okunmaz. Yalnız OKUR (Modbus işlev 3).
"""
import logging
import math
import os
import socket
import struct
import threading
import time
from datetime import datetime, timedelta

import yollar
from sayac_endeks import _json_oku, _json_yaz

logger = logging.getLogger("sebeke_okuma")
BURASI = os.path.dirname(os.path.abspath(__file__))
DOSYA = "veri/sebeke_okuma.json"
OZET = "durum/sebeke_okuma_ozet.json"
TABLO = "sebeke_kayit"
DILIM_DK = 10
PENCERE_DK = 4                # dilim başından en geç bu kadar dakika sonra okunur; geçtiyse dilim atlanır
SAKLA = 3 * 24 * 60 // DILIM_DK
GONDER_OKUMA = 50             # bir turda en çok bu kadar okuma gönderilir
DENEME = 3
DENEME_BEKLEME_SN = 5.0
KONTROL_SN = 2.0

# Marka → (ilk adres, son adres, biçim): f = Float, L = işaretsiz tam sayı (2 register), d = Double (4 register).
# Her satır bir istektir (en çok 125 register); sayaç bir aralığı vermezse ötekiler yine okunur.
ARALIKLAR = {"siemens": ((1, 73, "f"), (75, 143, "f"), (145, 201, "f"), (203, 221, "L"),
                         (501, 515, "f"), (517, 519, "L"), (801, 837, "d"))}
_ADIM = {"f": 2, "L": 2, "d": 4}


def _tam_al(s, adet):
    veri = b""
    while len(veri) < adet:
        parca = s.recv(adet - len(veri))
        if not parca:
            raise OSError("cihaz bağlantıyı kapattı")
        veri += parca
    return veri


def _oku(ip, araliklar, port, timeout=3.0) -> dict:
    """{aralık: {adres: değer}}; cihazın vermediği aralık boş sözlük, okunamayan sonuçta yok."""
    sonuc = {}
    try:
        with socket.create_connection((ip, port), timeout=timeout) as s:
            s.settimeout(timeout)
            for a in araliklar:
                bas, bit, bicim = a
                adim = _ADIM[bicim]
                s.sendall(struct.pack(">HHHBBHH", 1, 0, 6, 1, 3, bas, bit - bas + adim))
                cevap = _tam_al(s, 9)
                if cevap[7] != 3:                     # Modbus hata cevabı 9 bayttır
                    logger.debug("Şebeke sayacı %d-%d adreslerini vermedi (Modbus hata %d)", bas, bit, cevap[8])
                    sonuc[a] = {}
                    continue
                n = (bit - bas) // adim + 1
                degerler = struct.unpack(">%d%s" % (n, bicim), _tam_al(s, cevap[8]))
                sonuc[a] = {str(bas + i * adim): v for i, v in enumerate(degerler) if math.isfinite(v)}
    except (OSError, struct.error) as e:
        logger.debug("Şebeke sayacı okunamadı (%s): %s", ip, e)
    return sonuc


def cihaz_oku(dev, port=502, kilit_al=None, bekleme=DENEME_BEKLEME_SN) -> dict:
    """{adres: değer}; bağlantı koparsa yalnız eksik aralıklar yeniden denenir."""
    araliklar, okunan = ARALIKLAR[dev["brand"]], {}
    for i in range(DENEME):
        if i:
            time.sleep(bekleme)
        kilit = kilit_al(dev) if kilit_al else threading.Lock()
        with kilit:
            okunan.update(_oku(dev["ip"], [a for a in araliklar if a not in okunan], port))
        if len(okunan) == len(araliklar):
            break
    return {k: v for a in araliklar for k, v in okunan.get(a, {}).items()}


def dilim(simdi: datetime) -> datetime:
    return simdi.replace(minute=simdi.minute // DILIM_DK * DILIM_DK, second=0, microsecond=0)


def sirasi_mi(simdi: datetime, son) -> bool:
    d = dilim(simdi)
    return d != son and simdi - d < timedelta(minutes=PENCERE_DK)


def _anahtar(z: datetime) -> str:
    return z.astimezone().isoformat(timespec="seconds")


def kaydet(z: datetime, okumalar: dict, base_dir=None):
    """okumalar: {sayaç adı: {adres: değer}}. En yeni SAKLA dilim tutulur."""
    p = yollar.dosya_icin(DOSYA, base_dir or BURASI)
    veri = _json_oku(p)
    veri[_anahtar(z)] = okumalar
    _json_yaz(p, {k: veri[k] for k in sorted(veri)[-SAKLA:]})


def dongu(kilit_al=None):
    import data_collector as dc
    liste = [d for d in dc.ANALYZERS if d.get("sebeke") and d.get("brand") in ARALIKLAR]
    if not liste:
        logger.info("Adres listesi bilinen şebeke sayacı yok — 10 dakikalık okuma başlatılmadı")
        return
    simdi = dilim(datetime.now())
    son = simdi if _anahtar(simdi) in _json_oku(yollar.dosya_icin(DOSYA, BURASI)) else None
    logger.info("Şebeke sayacı %d dakikada bir okunuyor — %s", DILIM_DK, ", ".join(d["name"] for d in liste))
    while True:
        try:
            simdi = datetime.now()
            if sirasi_mi(simdi, son):
                son = dilim(simdi)
                okumalar = {d["name"]: v for d in liste for v in [cihaz_oku(d, dc.MODBUS_PORT, kilit_al)] if v}
                if okumalar:
                    kaydet(son, okumalar)
                else:
                    logger.warning("Şebeke sayacı okunamadı — %s dilimi boş kaldı", son.strftime("%H:%M"))
        except Exception as e:
            logger.warning("Şebeke sayacı okuması yazılamadı: %s", e)
        time.sleep(KONTROL_SN)


def baslat(kilit_al=None):
    # kilit_al çağırandan gelir (sayac_endeks.baslat ile aynı sebep: __main__ olarak çalışan toplayıcının kilidi)
    t = threading.Thread(target=dongu, kwargs={"kilit_al": kilit_al}, daemon=True, name="sebeke-okuma")
    t.start()
    return t


_UYARILDI = {"tablo": False}


def gonder(client, lokasyon_id, base_dir=None) -> dict:
    """Son gönderilenden yeni okumaları yollar. Tablo yoksa / bağlantı kesikse bekler, sonra gider."""
    base_dir = base_dir or BURASI
    p = yollar.dosya_icin(OZET, base_dir)
    veri, son = _json_oku(yollar.dosya_icin(DOSYA, base_dir)), str(_json_oku(p).get(lokasyon_id) or "")
    bekleyen = sorted(z for z in veri if z > son)[:GONDER_OKUMA]
    if not bekleyen:
        return {"satir": 0}
    satirlar = [{"lokasyon_id": lokasyon_id, "zaman": z, "sayac": s, "degerler": d} for z in bekleyen for s, d in veri[z].items()]
    try:
        client.table(TABLO).upsert(satirlar, on_conflict="lokasyon_id,zaman,sayac", returning="minimal").execute()
    except Exception as e:
        if not _UYARILDI["tablo"]:
            logger.warning("Şebeke okuması gönderilemedi (merkezde %s tablosu açık mı?): %s", TABLO, e)
            _UYARILDI["tablo"] = True
        return {"satir": 0, "hata": str(e)[:200]}
    _UYARILDI["tablo"] = False
    _json_yaz(p, {lokasyon_id: bekleyen[-1]})
    return {"satir": len(satirlar)}
