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
  bilgisayar uyudu) o boşluk ölçülmüş sayılmaz. Gece yarısını aşan aralık iki güne bölünür.

BOŞLUK DOLDURMA (17.12.2026; 3 ve 7 Aralık'ta program gece durunca 7-8 saat kayıp oluşmuştu):
  Program dursa da sayacın kWh endeksi ilerler. Kojenin son okunan zamanı, gücü ve endeksi dosyada
  ("son") saklanır; kojen yeniden okununca boşluktaki üretim = endeks farkı − ölçülen kısmın üretimi.
      üretim boştaki güç kadar        → boşlukta durmuş
      üretim çalışma gücü kadar       → boşluk boyunca çalışmış
      arada                           → süre = üretim / çalışma gücü (duran güç düşülerek)
  Kısa boşlukta (≤ KISA_BOSLUK_SN) endeks çözünürlüğü yetmez: önce ve sonra aynı durumdaysa o durum sürer.
  Sonuç ÖLÇÜLEN değere karıştırılmaz: dolan_sn (doldurulan süre) ve dolan_calisan_sn (içindeki çalışma)
  ayrı tutulur. Endeks yoksa / geriye gittiyse / anlamsızsa boşluk boş kalır, uydurulmaz.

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
KISA_BOSLUK_SN = 300          # bundan kısa boşlukta önceki ve sonraki durum aynıysa o durum sürmüş sayılır
AZAMI_DOLDUR_SN = 7 * 86400   # daha uzun boşluk doldurulmaz (güne dağıtılamaz)
TAM_PAY = (0.03, 0.15)        # boşluk ortalaması çalışma gücünden en çok bu kadar düşükse hep çalışmıştır; pay
                              # kojenin kendi yük oynamasına göre seçilir (sabit yükte %3, yük izleyende %15)
BOS_PAY = 0.03                # boştaki gücün üstünde çalışma gücünün bu kadarı "durmuş" sayılır
YAZ_HER_N = 4                 # dosyaya kaç turda bir yazılsın (4 × 15 sn = 1 dk)
logger = logging.getLogger("kojen_saat")


def _dosya(base_dir=None):
    return yollar.dosya_icin(DOSYA, base_dir or BURASI)


def oku(base_dir=None) -> dict:
    """{"gunler": {"YYYY-MM-DD": {"esik_kw": 50, "kojenler": {ad: {"calisan_sn", "olculen_sn"
    [, "dolan_sn", "dolan_calisan_sn"]}}}}, "son": {ad: son okuma durumu}}"""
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


def bosluk_calismasi(sure_sn, uretim_kwh, calisma_kw, bos_kw=0.0, oynama=0.05, gunluk_kw=None):
    """Boşlukta kojenin çalıştığı süre (sn); karar verilemiyorsa None.

    oynama: kojenin çalışırkenki ortalama yük sapması / ortalama güç (0.02 → hep aynı yükte).
    gunluk_kw: çalışırken günlük ortalama güç; gündüz duran program geceki düşük yükü duruş sanmasın."""
    if sure_sn <= 0 or uretim_kwh < -5.0:            # endeks geriye gitmiş (sayaç değişti / sıfırlandı)
        return None
    ort = max(0.0, uretim_kwh) / sure_sn * 3600.0
    bos_kw = bos_kw or 0.0
    if not calisma_kw:                               # çalışırken gücü hiç görülmedi: yalnız "durmuş" denebilir
        return 0.0 if ort <= bos_kw + 20.0 else None
    if ort <= bos_kw + BOS_PAY * calisma_kw:
        return 0.0
    if ort > 1.5 * calisma_kw:                       # bu kadar üretemez: endekse güvenilmez
        return None
    if ort >= (1.0 - min(TAM_PAY[1], max(TAM_PAY[0], 3.0 * oynama))) * min(calisma_kw, gunluk_kw or calisma_kw):
        return float(sure_sn)
    return sure_sn * (ort - bos_kw) / (calisma_kw - bos_kw)


class Sayac:
    """canli_guc döngüsünde yaşayan biriktirici. Tek iplikten çağrılır; kilit gonder() ile çakışmaya karşı."""

    def __init__(self, base_dir=None, esik_kw=None):
        self.base_dir = base_dir
        self.esik_kw = float(VARSAYILAN_ESIK_KW if esik_kw is None else esik_kw)
        self.son_zaman = None
        self._tur = 0
        self._kilit = threading.Lock()
        self.veri = oku(base_dir)
        if not isinstance(self.veri.get("son"), dict):
            self.veri["son"] = {}

    def isle(self, olcumler, kojen_adlari, simdi: datetime = None) -> None:
        """olcumler: canli_guc.Olcer.tur() çıktısı ({"cihaz", "kw", "kwh", ...}); kojen_adlari: üretim sayaçları."""
        simdi = simdi or datetime.now()
        onceki, self.son_zaman = self.son_zaman, simdi
        if not kojen_adlari:
            return
        aralik = (simdi - onceki).total_seconds() if onceki else None
        if aralik is not None and aralik <= 0:
            return                                   # saat geri gitti
        olculdu = aralik is not None and aralik <= AZAMI_ARALIK_SN
        olcum = {o.get("cihaz"): o for o in olcumler or [] if o.get("cihaz") in kojen_adlari}
        with self._kilit:
            if olculdu:
                for tarih, sn in _parcalar(onceki, simdi):
                    for ad in kojen_adlari:
                        k = self._gun(tarih, ad)
                        deger = (olcum.get(ad) or {}).get("kw")
                        if deger is None:
                            continue
                        k["olculen_sn"] = round(k["olculen_sn"] + sn, 1)
                        if abs(deger) > self.esik_kw:
                            k["calisan_sn"] = round(k["calisan_sn"] + sn, 1)
            for ad in kojen_adlari:
                o = olcum.get(ad) or {}
                if o.get("kw") is not None:
                    self._durum_isle(ad, abs(o["kw"]), o.get("kwh"), onceki if olculdu else simdi, simdi)
            self._tur += 1
            gun_degisti = onceki is not None and onceki.date() != simdi.date()
            if olculdu and (gun_degisti or self._tur % YAZ_HER_N == 0):
                try:
                    _yaz(self.veri, self.base_dir)
                except OSError as e:
                    logger.warning("Kojen çalışma saati dosyası yazılamadı: %s", e)

    def _gun(self, tarih, ad) -> dict:
        gun = self.veri["gunler"].setdefault(tarih, {"kojenler": {}})
        gun["esik_kw"] = self.esik_kw
        return gun["kojenler"].setdefault(ad, {"calisan_sn": 0.0, "olculen_sn": 0.0})

    # ── Boşluk doldurma ───────────────────────────────────────────────────
    def _durum_isle(self, ad, kw, kwh, bas: datetime, simdi: datetime):
        """Kojenin son durumunu günceller; [son okunan zaman, bas) ölçülmemiş aralığını kapatmaya çalışır.

        s: {"zaman", "kw": son okuma; "kwh": son endeks; "ara_kwh": o endeksten beri ölçülen üretim;
            "calisma_kw" / "bos_kw": çalışırken / dururken görülen güç; "gunluk_kw" / "sapma_kw": yük
            oynaması; "acik": [[bas, son], ...], "once": güç}"""
        s = self.veri["son"].setdefault(ad, {})
        try:
            son = datetime.fromisoformat(s["zaman"]) if s.get("zaman") else None
        except (TypeError, ValueError):
            son = None
        calisiyor = kw > self.esik_kw
        sn = (simdi - bas).total_seconds()
        s["ara_kwh"] = s.get("ara_kwh", 0.0) + kw * sn / 3600.0

        bosluk = (bas - son).total_seconds() if son else 0.0
        if bosluk > AZAMI_DOLDUR_SN:
            s["acik"], s["kwh"] = [], None
        elif bosluk > 0.5:
            once = s.get("kw") or 0.0
            if bosluk <= KISA_BOSLUK_SN and (once > self.esik_kw) == calisiyor:
                self._doldur(ad, [(son, bas)], bosluk if calisiyor else 0.0)
                s["ara_kwh"] += (once + kw) / 2.0 * bosluk / 3600.0
            elif s.get("kwh") is not None:
                if not s.get("acik"):
                    s["once"] = once
                s.setdefault("acik", []).append([son.isoformat(), bas.isoformat()])

        # Çalışma gücü yavaş izlenir (yaklaşık 1 saatlik ortalama); duran güç de öyle
        alan = "calisma_kw" if calisiyor else "bos_kw"
        pay = min(1.0, sn / 3600.0)
        s[alan] = round(kw if s.get(alan) is None else s[alan] + (kw - s[alan]) * pay, 2)
        if calisiyor:                                 # yük oynaması: günlük ortalamadan ortalama sapma
            pay = min(1.0, sn / 86400.0)
            s["gunluk_kw"] = round(s.get("gunluk_kw", kw) + (kw - s.get("gunluk_kw", kw)) * pay, 3)
            sapma = abs(kw - s["gunluk_kw"])
            s["sapma_kw"] = round(s.get("sapma_kw", 0.05 * kw) + (sapma - s.get("sapma_kw", 0.05 * kw)) * pay, 3)

        if kwh is not None:
            if s.get("acik"):
                self._boslugu_kapat(ad, s, kwh, kw)
            s["kwh"], s["ara_kwh"], s["acik"] = kwh, 0.0, []
        s["kw"], s["zaman"] = round(kw, 2), simdi.isoformat()

    def _boslugu_kapat(self, ad, s, kwh, kw):
        araliklar = [(datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in s["acik"]]
        sure = sum((b - a).total_seconds() for a, b in araliklar)
        once = s.get("once") or 0.0
        # Boşluğun iki ucundaki güç yükü daha iyi gösterir; kalkış / duruş anına denk gelen düşük okuma alınmaz
        genel = s.get("calisma_kw")
        uclar = [x for x in (once, kw) if x > self.esik_kw and x >= 0.6 * (genel or 0.0)]
        calisma_kw = sum(uclar) / len(uclar) if uclar else genel
        uretim = kwh - s["kwh"] - s["ara_kwh"]
        calisan = bosluk_calismasi(sure, uretim, calisma_kw, s.get("bos_kw"),
                                   s.get("sapma_kw", 0.0) / s["gunluk_kw"] if s.get("gunluk_kw") else 0.05,
                                   s.get("gunluk_kw"))
        if calisan is None:
            logger.warning("%s: %.1f saatlik kayıt boşluğu doldurulamadı (endeks farkı %.0f kWh)",
                           ad, sure / 3600.0, uretim)
            return
        yon = 0
        if (once > self.esik_kw) != (kw > self.esik_kw):
            yon = 1 if once > self.esik_kw else -1    # boşlukta durmuş → çalışma başta; başlamış → sonda
        self._doldur(ad, araliklar, calisan, yon)
        logger.info("%s: %.1f saatlik kayıt boşluğu endeksten dolduruldu — %.1f saat çalışmış (%.0f kWh)",
                    ad, sure / 3600.0, calisan / 3600.0, uretim)

    def _doldur(self, ad, araliklar, calisan, yon=0):
        """Boşluğu günlere böler. yon: 1 → çalışma boşluğun başında, -1 → sonunda, 0 → orantılı."""
        parca = [p for a, b in araliklar for p in _parcalar(a, b)]
        toplam = sum(sn for _, sn in parca)
        kalan = calisan
        for tarih, sn in (reversed(parca) if yon < 0 else parca):
            pay = min(sn, kalan) if yon else (sn * calisan / toplam if toplam else 0.0)
            kalan -= pay
            k = self._gun(tarih, ad)
            k["dolan_sn"] = round(k.get("dolan_sn", 0.0) + sn, 1)
            k["dolan_calisan_sn"] = round(k.get("dolan_calisan_sn", 0.0) + pay, 1)


# ── Merkeze gönderim (cloud_sync heartbeat döngüsünden) ───────────────────

def satirlar(lokasyon_id, base_dir=None) -> dict:
    """{tarih: [satır, ...]} — kojen_calisma tablosu satırları."""
    out = {}
    for tarih, gun in oku(base_dir)["gunler"].items():
        esik = gun.get("esik_kw")
        out[tarih] = [{"lokasyon_id": lokasyon_id, "tarih": tarih, "kojen": ad,
                       "calisma_saat": round(k.get("calisan_sn", 0) / 3600.0, 2),
                       "olculen_saat": round(k.get("olculen_sn", 0) / 3600.0, 2),
                       "hesaplanan_calisma_saat": round(k.get("dolan_calisan_sn", 0) / 3600.0, 2),
                       "hesaplanan_sure_saat": round(k.get("dolan_sn", 0) / 3600.0, 2),
                       "esik_kw": esik}
                      for ad, k in sorted((gun.get("kojenler") or {}).items())]
    return {t: v for t, v in out.items() if v}


def _iz(liste):
    ham = json.dumps([(x["kojen"], x["calisma_saat"], x["olculen_saat"], x["esik_kw"])
                      # Doldurulmuş değer yoksa iz eski sürümle aynı kalır: bütün geçmiş yeniden gönderilmez
                      + ((x["hesaplanan_calisma_saat"], x["hesaplanan_sure_saat"]) if x["hesaplanan_sure_saat"] else ())
                      for x in liste], sort_keys=True)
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
