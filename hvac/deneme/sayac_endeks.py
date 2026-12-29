# -*- coding: utf-8 -*-
"""
SAYAÇ ENDEKSİ — trafo, kojen ve şebeke sayaçlarının saat başı endeksi (15.12.2026)
==================================================================================

Kullanıcı isteği (15.12.2026): hastane toplamı (şebeke + kojen) ile trafo toplamı arasındaki fark,
seçilen iki saatin (ör. 10:00 ve 12:00) endeks farkıyla kontrol edilecek; endeksler veritabanına yazılsın.

NASIL:
  data_collector her saat başı ANA sayaçların (tür: trafo, uretim, sebeke) endeksini AYNI ANDA okur.
  Okuyucu günlük okumayla aynıdır (modbus_get_kwh) ve cihaz kilidini paylaşır. Okunamayan sayaç birkaç
  kez yeniden denenir; yine okunamazsa değer BOŞ yazılır, tahmin edilmez. Her satırda gerçek okuma
  zamanı da durur. Günlük tüketim referansına ve günlük okuma dosyasına DOKUNMAZ.

  Kayıt veri/sayac_endeks.json'da birikir; cloud_sync ~10 dakikada bir gönderilmemiş saatleri
  merkezdeki sayac_endeks tablosuna (veritabani/degisiklikler/014) yollar.

İki saat arasındaki tüketim = sonraki endeks − önceki endeks. Kojen endeksi Giren + Verilen toplamı,
şebeke endeksi Giren − Verilen'dir (data_collector.modbus_get_kwh).

REAKTİF (29.12.2026): şebeke sayacının endüktif ve kapasitif endeksi (kVArh) aynı satıra yazılır
(data_collector.modbus_get_reaktif; tablo sütunları: veritabani/degisiklikler/017). Diğer sayaçlarda boştur.
Reaktif okunamazsa kWh kaydı bundan etkilenmez.
"""
import json
import logging
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
from datetime import datetime

import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))
DOSYA = "veri/sayac_endeks.json"
OZET = "durum/sayac_endeks_ozet.json"
TABLO = "sayac_endeks"
TURLER = ("trafo", "uretim", "sebeke")
REAKTIF = ("enduktif_kvarh", "kapasitif_kvarh")
# GEÇİCİ (29.12.2026): endüktif / kapasitif endeksi hemen görmek için şebeke bu saate kadar 10 dakikada bir
# okunur, sonra kendiliğinden yalnız saat başına döner. Sonraki yamada silinecek.
GECICI_BITIS = datetime(2026, 12, 29, 16, 0)
GECICI_DK = 10
PENCERE_DK = 5                # saat başından sonra en geç bu kadar dakika içinde başlanır; geçtiyse o saat atlanır
DENEME = 3
DENEME_BEKLEME_SN = 5.0
KONTROL_SN = 2.0
SAKLA_SAAT = 24 * 60          # yerel dosyada tutulan saat (merkez kalıcı kaynaktır)
GONDER_SAAT = 48              # bir turda en çok bu kadar saat gönderilir
logger = logging.getLogger("sayac_endeks")
_dosya_kilidi = threading.Lock()


def _json_oku(p) -> dict:
    try:
        with open(p, encoding="utf-8") as f:
            veri = json.load(f)
        return veri if isinstance(veri, dict) else {}
    except (OSError, ValueError):
        return {}


def _json_yaz(p, veri):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    gecici = p + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, sort_keys=True)
    os.replace(gecici, p)              # yarım dosya okunmasın


def oku(base_dir=None) -> dict:
    """{"2026-12-16T10:00:00+03:00": [{"sayac", "tur", "endeks_kwh", "enduktif_kvarh", "kapasitif_kvarh",
    "okuma_zamani"}, ...]} — reaktif alanlar 29.12.2026 öncesi kayıtlarda yoktur."""
    return _json_oku(yollar.dosya_icin(DOSYA, base_dir or BURASI))


def ana_sayaclar(analizorler, sayac_listesi) -> list:
    """[(cihaz, tür)] — yalnız trafo / uretim / sebeke. Tür sayaç tanımından gelir (kontrol sayacı girmez)."""
    tur = {s.get("ad"): s.get("tur") for s in sayac_listesi or []}
    return [(d, tur[d.get("name")]) for d in analizorler or [] if tur.get(d.get("name")) in TURLER]


def olc(cihazlar, okuyucu, kilit_al=None, deneme=DENEME, bekleme=DENEME_BEKLEME_SN, reaktif=None) -> list:
    """Bütün sayaçları aynı anda okur; okunamayanı yeniden dener. reaktif: şebeke sayacının
    (endüktif, kapasitif) okuyucusu; okunamazsa None döner."""
    def tek(dev, tur):
        deger, reak = None, None if reaktif and tur == "sebeke" else (None, None)
        for i in range(max(1, deneme)):
            if i:
                time.sleep(bekleme)
            try:
                with kilit_al(dev) if kilit_al else nullcontext():
                    if deger is None:
                        deger = okuyucu(dev)
                    if reak is None:
                        reak = reaktif(dev)
            except Exception as e:
                logger.warning("%s endeksi okunamadı: %s", dev.get("name"), e)
            if deger is not None and reak is not None:
                break
        return {"sayac": dev.get("name"), "tur": tur, "endeks_kwh": deger, **dict(zip(REAKTIF, reak or (None, None))),
                "okuma_zamani": datetime.now().astimezone().isoformat(timespec="seconds")}

    if not cihazlar:
        return []
    with ThreadPoolExecutor(max_workers=len(cihazlar), thread_name_prefix="endeks") as havuz:
        return list(havuz.map(lambda x: tek(*x), cihazlar))


def saat_anahtari(simdi: datetime) -> str:
    return simdi.replace(minute=0, second=0, microsecond=0).astimezone().isoformat(timespec="seconds")


def sirasi_mi(simdi: datetime, son_saat) -> bool:
    """Bu saatin endeksi şimdi okunmalı mı? Saat başını kaçıran program eski saati sonradan UYDURMAZ."""
    return simdi.minute < PENCERE_DK and saat_anahtari(simdi) != son_saat


def ara_anahtari(simdi: datetime):
    """GEÇİCİ deneme: süre dolmadıysa 10 dakikalık aralığın anahtarı; saat başı aralığında ve sonrasında None."""
    dk = simdi.minute // GECICI_DK * GECICI_DK
    if simdi >= GECICI_BITIS or not dk:
        return None
    return simdi.replace(minute=dk, second=0, microsecond=0).astimezone().isoformat(timespec="seconds")


def kaydet(saat, satirlar, base_dir=None):
    p = yollar.dosya_icin(DOSYA, base_dir or BURASI)
    with _dosya_kilidi:
        veri = _json_oku(p)
        veri[saat] = satirlar
        for eski in sorted(veri)[:-SAKLA_SAAT]:
            del veri[eski]
        _json_yaz(p, veri)


def dongu(kilit_al=None):
    import data_collector as dc
    import sayaclar
    cihazlar = ana_sayaclar(dc.ANALYZERS, sayaclar.yukle(dc.BASE_DIR))
    if not cihazlar:
        logger.info("Ana sayaç (trafo / kojen / şebeke) tanımlı değil — endeks kaydı başlatılmadı")
        return
    son_saat = max(oku(), default=None)            # program aynı saat içinde yeniden başlarsa ilk okuma korunur
    logger.info("Saatlik endeks kaydı başladı — %d sayaç", len(cihazlar))
    while True:
        try:
            simdi = datetime.now()
            if sirasi_mi(simdi, son_saat):
                son_saat = saat_anahtari(simdi)
                satirlar = olc(cihazlar, dc.modbus_get_kwh, kilit_al, reaktif=dc.modbus_get_reaktif)
                kaydet(son_saat, satirlar)
                eksik = [s["sayac"] for s in satirlar if s["endeks_kwh"] is None]
                logger.info("Endeks kaydı %s: %d/%d okundu%s", son_saat, len(satirlar) - len(eksik), len(satirlar),
                            " — okunamayan: " + ", ".join(eksik) if eksik else "")
            ara = ara_anahtari(simdi)
            if ara and ara not in oku():
                kaydet(ara, olc([x for x in cihazlar if x[1] == "sebeke"], dc.modbus_get_kwh, kilit_al,
                                reaktif=dc.modbus_get_reaktif))
        except Exception as e:
            logger.warning("Endeks kaydı yapılamadı: %s", e)
        time.sleep(KONTROL_SN)


def baslat(kilit_al=None):
    # kilit_al çağırandan gelir: data_collector ana program (__main__) olarak çalışırken buradan içe alınan
    # modülün kilit tablosu AYRI olur, canlı güç okumasıyla çakışma önlenemezdi.
    t = threading.Thread(target=dongu, kwargs={"kilit_al": kilit_al}, daemon=True, name="sayac-endeks")
    t.start()
    return t


# ── Merkeze gönderim (cloud_sync heartbeat döngüsünden) ───────────────────
_UYARILDI = {"tablo": False}


def gonder(client, lokasyon_id, base_dir=None) -> dict:
    """Gönderilmemiş saatleri upsert eder. Tablo yoksa / bağlantı kesikse saat bekler, sonra gider."""
    base_dir = base_dir or BURASI
    p = yollar.dosya_icin(OZET, base_dir)
    veri = oku(base_dir)
    giden = set(_json_oku(p).get(lokasyon_id) or [])
    bekleyen = sorted(s for s in veri if s not in giden)[:GONDER_SAAT]
    sonuc = {"saat": len(bekleyen), "satir": 0}
    satirlar = [{**dict.fromkeys(REAKTIF), **x, "lokasyon_id": lokasyon_id, "saat": s} for s in bekleyen for x in veri[s]]
    if not satirlar:
        return sonuc
    try:
        client.table(TABLO).upsert(satirlar, on_conflict="lokasyon_id,saat,sayac", returning="minimal").execute()
    except Exception as e:
        sonuc["hata"] = str(e)[:200]
        if not _UYARILDI["tablo"]:
            logger.warning("Sayaç endeksi gönderilemedi (merkezde %s tablosu açık mı?): %s", TABLO, e)
            _UYARILDI["tablo"] = True
        return sonuc
    _UYARILDI["tablo"] = False
    sonuc["satir"] = len(satirlar)
    _json_yaz(p, {lokasyon_id: sorted((giden | set(bekleyen)) & set(veri))})
    return sonuc