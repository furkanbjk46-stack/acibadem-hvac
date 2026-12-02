# -*- coding: utf-8 -*-
"""
KOJEN ÇALIŞMA SAATİ — canlı güçten günlük çalışma süresi (02.12.2026)
=====================================================================

Kullanıcı kararı (02.12.2026): kojenlerin günlük çalışma saati canlı güçten çıkarılır; kojen gücü
50 kW'ın ÜZERİNDEYKEN "çalışıyor" sayılır. Saat ekranda (Synapse / Synergy) gösterilmez, yalnız
merkezdeki veritabanında (kojen_calisma tablosu, veritabani/degisiklikler/010) birikir; ileride
geçmişe dönük kullanılacak.

NASIL:
  canli_guc döngüsü (~15 sn) her turdan sonra isle() çağırır. İki tur arasındaki süre, kojenin O
  TURDAKİ gücüne göre sayılır:
      okunabildiyse  → olculen_sn += süre
      güç > eşik     → calisan_sn += süre
  Okunamayan kojenin süresi ikisine de girmez; olculen_saat < 24 ise o günün bir kısmı ölçülmemiştir
  (program kapalı, sayaç cevap vermedi). Turlar arası AZAMI_ARALIK_SN'den uzunsa (program durdu,
  bilgisayar uyudu) o boşluk hiç sayılmaz — tahmin edilmez. Gece yarısını aşan aralık iki güne bölünür.

  Biriken değer veri/kojen_calisma.json'da durur (program yeniden başlasa da gün kaybolmaz);
  cloud_sync ~10 dakikada bir değişen günleri merkeze gönderir (gonder()).

Eşik: ayar/canli_guc_ayar.json "kojen_calisma_esik_kw" (varsayılan 50). Gün kaydına o gün kullanılan
eşik de yazılır.
"""
import hashlib
import json
import logging
import os
import threading
from datetime import datetime, timedelta

import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))
DOSYA = "veri/kojen_calisma.json"
OZET = "durum/kojen_calisma_ozet.json"
TABLO = "kojen_calisma"
VARSAYILAN_ESIK_KW = 50.0
AZAMI_ARALIK_SN = 90          # 15 sn'lik turun birkaç katı; daha uzun boşluk ölçülmemiş sayılır
SAKLA_GUN = 400               # yerel dosyada tutulan gün (merkez kalıcı kaynaktır)
YAZ_HER_N = 4                 # dosyaya kaç turda bir yazılsın (4 × 15 sn = 1 dk)
logger = logging.getLogger("kojen_saat")


def _dosya(base_dir=None):
    return yollar.dosya_icin(DOSYA, base_dir or BURASI)


def oku(base_dir=None) -> dict:
    """{"gunler": {"YYYY-MM-DD": {"esik_kw": 50, "kojenler": {ad: {"calisan_sn", "olculen_sn"}}}}}"""
    try:
        with open(_dosya(base_dir), encoding="utf-8") as f:
            veri = json.load(f)
        if isinstance(veri, dict) and isinstance(veri.get("gunler"), dict):
            return veri
    except (OSError, ValueError):
        pass
    return {"gunler": {}}


def _yaz(veri, base_dir=None):
    p = _dosya(base_dir)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    gunler = veri["gunler"]
    for eski in sorted(gunler)[:-SAKLA_GUN]:
        del gunler[eski]
    gecici = p + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False, sort_keys=True)
    os.replace(gecici, p)              # yarım dosya okunmasın


def _parcalar(bas: datetime, son: datetime):
    """[bas, son) aralığını gün sınırlarında böl: [(tarih_str, saniye), ...]"""
    out = []
    while bas.date() < son.date():
        gece = datetime.combine(bas.date() + timedelta(days=1), datetime.min.time())
        out.append((bas.date().isoformat(), (gece - bas).total_seconds()))
        bas = gece
    out.append((bas.date().isoformat(), (son - bas).total_seconds()))
    return [(t, s) for t, s in out if s > 0]


class Sayac:
    """canli_guc döngüsünde yaşayan biriktirici. Tek iplikten çağrılır; kilit gonder() ile çakışmaya karşı."""

    def __init__(self, base_dir=None, esik_kw=None):
        self.base_dir = base_dir
        self.esik_kw = float(VARSAYILAN_ESIK_KW if esik_kw is None else esik_kw)
        self.son_zaman = None
        self._tur = 0
        self._kilit = threading.Lock()
        self.veri = oku(base_dir)

    def isle(self, olcumler, kojen_adlari, simdi: datetime = None) -> None:
        """olcumler: canli_guc.Olcer.tur() çıktısı ({"cihaz", "kw", ...}); kojen_adlari: üretim sayaçları."""
        simdi = simdi or datetime.now()
        onceki, self.son_zaman = self.son_zaman, simdi
        if onceki is None or not kojen_adlari:
            return                                   # ilk tur: aralık yok
        aralik = (simdi - onceki).total_seconds()
        if aralik <= 0 or aralik > AZAMI_ARALIK_SN:
            return                                   # saat geri gitti / uzun boşluk: sayılmaz
        kw = {o.get("cihaz"): o.get("kw") for o in olcumler or [] if o.get("cihaz") in kojen_adlari}
        with self._kilit:
            for tarih, sn in _parcalar(onceki, simdi):
                gun = self.veri["gunler"].setdefault(tarih, {"kojenler": {}})
                gun["esik_kw"] = self.esik_kw
                for ad in kojen_adlari:
                    k = gun["kojenler"].setdefault(ad, {"calisan_sn": 0.0, "olculen_sn": 0.0})
                    deger = kw.get(ad)
                    if deger is None:
                        continue
                    k["olculen_sn"] = round(k["olculen_sn"] + sn, 1)
                    if abs(deger) > self.esik_kw:
                        k["calisan_sn"] = round(k["calisan_sn"] + sn, 1)
            self._tur += 1
            gun_degisti = onceki.date() != simdi.date()
            if gun_degisti or self._tur % YAZ_HER_N == 0:
                try:
                    _yaz(self.veri, self.base_dir)
                except OSError as e:
                    logger.warning("Kojen çalışma saati dosyası yazılamadı: %s", e)


# ── Merkeze gönderim (cloud_sync heartbeat döngüsünden) ───────────────────

def satirlar(lokasyon_id, base_dir=None) -> dict:
    """{tarih: [satır, ...]} — kojen_calisma tablosu satırları."""
    out = {}
    for tarih, gun in oku(base_dir)["gunler"].items():
        esik = gun.get("esik_kw")
        out[tarih] = [{"lokasyon_id": lokasyon_id, "tarih": tarih, "kojen": ad,
                       "calisma_saat": round(k.get("calisan_sn", 0) / 3600.0, 2),
                       "olculen_saat": round(k.get("olculen_sn", 0) / 3600.0, 2),
                       "esik_kw": esik}
                      for ad, k in sorted((gun.get("kojenler") or {}).items())]
    return {t: v for t, v in out.items() if v}


def _iz(liste):
    ham = json.dumps([(x["kojen"], x["calisma_saat"], x["olculen_saat"], x["esik_kw"]) for x in liste],
                     sort_keys=True)
    return hashlib.sha1(ham.encode("utf-8")).hexdigest()[:16]


def _ozet_oku(p, lokasyon_id):
    try:
        with open(p, encoding="utf-8") as f:
            veri = json.load(f)
        return dict(veri.get(lokasyon_id) or {}) if isinstance(veri, dict) else {}
    except (OSError, ValueError):
        return {}


def _ozet_yaz(p, lokasyon_id, ozet):
    os.makedirs(os.path.dirname(p), exist_ok=True)
    gecici = p + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        json.dump({lokasyon_id: ozet}, f, ensure_ascii=False)
    os.replace(gecici, p)


_UYARILDI = {"tablo": False}


def gonder(client, lokasyon_id, base_dir=None) -> dict:
    """Değişen günleri upsert eder. Tablo henüz yoksa (010 uygulanmadı) bir kez loglar, sonra sessiz kalır;
    gönderilemeyen günler özete işlenmez, tablo açılınca hepsi gider."""
    base_dir = base_dir or BURASI
    p = yollar.dosya_icin(OZET, base_dir)
    onceki = _ozet_oku(p, lokasyon_id)
    gunler = satirlar(lokasyon_id, base_dir)
    yeni = {t: _iz(v) for t, v in gunler.items()}
    degisen = sorted(t for t in yeni if onceki.get(t) != yeni[t])
    sonuc = {"gun": len(degisen), "satir": 0}
    if not degisen:
        return sonuc
    gidecek = [x for t in degisen for x in gunler[t]]
    try:
        client.table(TABLO).upsert(gidecek, on_conflict="lokasyon_id,tarih,kojen",
                                   returning="minimal").execute()
    except Exception as e:
        sonuc["hata"] = str(e)[:200]
        if not _UYARILDI["tablo"]:
            logger.warning("Kojen çalışma saati gönderilemedi (merkezde %s tablosu açık mı?): %s", TABLO, e)
            _UYARILDI["tablo"] = True
        return sonuc
    _UYARILDI["tablo"] = False
    sonuc["satir"] = len(gidecek)
    kalan = dict(onceki)
    kalan.update({t: yeni[t] for t in degisen})
    _ozet_yaz(p, lokasyon_id, {t: h for t, h in kalan.items() if t in yeni})
    return sonuc
