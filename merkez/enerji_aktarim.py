# -*- coding: utf-8 -*-
"""
ENERJİ AKTARIMI — Canlı İzleme → Enerji Yönetim portalı (aylık dosya)
=====================================================================

Enerji Yönetim portalı (ayrı uygulama, ayrı veritabanı) lokasyonların günlük
şebeke tüketimini ve kojen üretimini bu modülün yazdığı dosyadan okur; Synapse
veritabanına bağlanmaz (belgeler/sunucu_talepleri/ENERJI_AKTARIM_KLASOR_TALEBI.md).

Klasör: ENERJI_AKTARIM_KLASOR ortam değişkeni, yoksa /opt/ortak/enerji_aktarim

Her ay için iki dosya:
  enerji_YYYY-AA.csv   lokasyon_id, lokasyon_adi, tarih, sebeke_kwh, kojen_uretim_kwh
                       (UTF-8 BOM'lu, ayraç virgül, ondalık nokta; ayın her günü için
                        her lokasyona bir satır; veri olmayan gün BOŞ, 0 değil)
  enerji_YYYY-AA.json  özet: satır sayısı, lokasyon toplamları, eksik / şüpheli günler,
                       CSV'nin SHA-256 özeti. Önce CSV, sonra JSON yazılır; JSON olan ay
                       tamamdır. İkisi de geçici adla yazılıp adı değiştirilir (atomik).

Takvim (agent_servisi.py, her 30 dk tur):
  * ayın 1'i 10:00'dan sonra bir önceki ay yazılır;
  * ayın 1–5'i arasında günde bir yeniden yazılır (geç gelen veri girsin);
  * son GERIYE_AY ayın dosyası yoksa (servis kapalıydı) hemen yazılır.
  BASLANGIC'tan (Aralık 2026) önceki aylar hiç yazılmaz: geçmiş Enerji'de Excel'den kalır.

Değerler: sebeke_kwh şebekeden net çekiş (kojen fazlası şebekeye verildiğinde eksi
olabilir), kojen_uretim_kwh kojen üretimi. Şüpheli gün: şebeke 0 ve kojen 0/boş.

Bağımlılık: yalnız stdlib. Veritabanına yalnız OKUR (energy_data'dan 4 sütun).

    python enerji_aktarim.py --durum
    python enerji_aktarim.py --ay 2026-11         → o ayı yaz
"""
import csv
import hashlib
import io
import json
import logging
import math
import os
import re
import sys
import tempfile
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

KLASOR = os.environ.get("ENERJI_AKTARIM_KLASOR", "").strip() or "/opt/ortak/enerji_aktarim"
BASLANGIC = (2026, 12)    # ilk aktarılan ay (01.01.2027'de yazılır); öncesi aktarılmaz (kullanıcı kararı, 08.12.2026)
IST = timezone(timedelta(hours=3))
SURUM = 1
YAZMA_SAATI = 10          # ayın 1'i bu saatten sonra önceki ay yazılır
YENIDEN_YAZ_GUN = 5       # ayın 1..5'i arasında günde bir yeniden yazılır
UYARI_SAATI = 12          # ayın 1'i bu saatte dosya yoksa uyarı
GERIYE_AY = 3             # eksik dosyası kendiliğinden tamamlanan ay sayısı
TUR_SN = 30 * 60
SAYFA = 1000
SUTUNLAR = ("lokasyon_id", "lokasyon_adi", "tarih", "sebeke_kwh", "kojen_uretim_kwh")
AYLAR = ("Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran", "Temmuz", "Ağustos", "Eylül",
         "Ekim", "Kasım", "Aralık")
_AD = re.compile(r"^enerji_(\d{4})-(\d{2})\.json$")

logger = logging.getLogger("enerji_aktarim")


# ── takvim yardımcıları ─────────────────────────────────────────────────────
def ay_araligi(yil, ay):
    bas = date(yil, ay, 1)
    son = (date(yil + (ay == 12), ay % 12 + 1, 1) - timedelta(days=1))
    return bas, son


def onceki_ay(yil, ay, kac=1):
    n = yil * 12 + (ay - 1) - kac
    return n // 12, n % 12 + 1


def donem(yil, ay):
    return "%04d-%02d" % (yil, ay)


def donem_adi(yil, ay):
    return "%s %d" % (AYLAR[ay - 1], yil)


def dosya_yolu(klasor, yil, ay, uzanti):
    return os.path.join(klasor, "enerji_%s.%s" % (donem(yil, ay), uzanti))


def _simdi(simdi=None):
    return (simdi or datetime.now(timezone.utc)).astimezone(IST)


def _tr(iso):
    return "%s.%s.%s" % (iso[8:10], iso[5:7], iso[:4])


# ── veritabanı (PostgREST, yalnız okuma) ────────────────────────────────────
def _getir(adres, key, zaman_asimi=30):
    istek = urllib.request.Request(adres, headers={"apikey": key, "Authorization": "Bearer " + key,
                                                   "Accept": "application/json"})
    with urllib.request.urlopen(istek, timeout=zaman_asimi) as c:
        return json.load(c)


def oku(url, key, yil, ay, getir=None):
    """O ayın energy_data satırları (tüm lokasyonlar): lokasyon_id, Tarih, şebeke, kojen."""
    getir = getir or _getir
    bas, son = ay_araligi(yil, ay)
    taban = url.rstrip("/") + "/rest/v1/energy_data?"
    liste, ofset = [], 0
    while True:
        q = urllib.parse.urlencode([
            ("select", "lokasyon_id,Tarih,Sebeke_Tuketim_kWh,Kojen_Uretim_kWh"),
            ("Tarih", "gte." + bas.isoformat()), ("Tarih", "lte." + son.isoformat()),
            ("order", "lokasyon_id.asc,Tarih.asc"), ("limit", str(SAYFA)), ("offset", str(ofset))])
        parca = getir(taban + q, key) or []
        liste.extend(parca)
        if len(parca) < SAYFA:
            return liste
        ofset += SAYFA


def _sayi(v):
    if v is None or v == "":
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(f) or math.isinf(f) else f


def _metin(v):
    if v is None:
        return ""
    s = "%.3f" % v
    s = s.rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


# ── dosya içeriği ────────────────────────────────────────────────────────────
def hazirla(satirlar, yil, ay, isimler=None, simdi=None):
    """(csv_bayt, ozet) — ayın her günü için her lokasyona bir satır."""
    isimler = isimler or {}
    bas, son = ay_araligi(yil, ay)
    gunler = [(bas + timedelta(days=i)).isoformat() for i in range((son - bas).days + 1)]
    veri, cift = {}, {}
    for r in satirlar:
        lok = str(r.get("lokasyon_id") or "").strip()
        t = str(r.get("Tarih") or "")[:10]
        if not lok or not (gunler[0] <= t <= gunler[-1]):
            continue
        d = (_sayi(r.get("Sebeke_Tuketim_kWh")), _sayi(r.get("Kojen_Uretim_kWh")))
        onceki = veri.setdefault(lok, {}).get(t)
        if onceki is not None:
            cift.setdefault(lok, []).append(t)
            if sum(x is not None for x in onceki) > sum(x is not None for x in d):
                continue                                  # daha dolu olan kayıt kalır
        veri[lok][t] = d

    tampon = io.StringIO()
    w = csv.writer(tampon, lineterminator="\n")
    w.writerow(SUTUNLAR)
    lokasyonlar, n = {}, 0
    for lok in sorted(veri):
        ad = (isimler.get(lok) or {}).get("isim", lok) if isinstance(isimler.get(lok), dict) \
            else (isimler.get(lok) or lok)
        top_s = top_k = 0.0
        eksik, supheli, veri_gun = [], [], 0
        for g in gunler:
            s, k = veri[lok].get(g, (None, None))
            w.writerow((lok, ad, g, _metin(s), _metin(k)))
            n += 1
            if s is None:
                eksik.append(g)
                continue
            veri_gun += 1
            top_s += s
            top_k += k or 0.0
            if s == 0 and not k:
                supheli.append(g)
        lokasyonlar[lok] = {"ad": ad, "gun": len(gunler), "veri_gun": veri_gun,
                            "sebeke_kwh": round(top_s, 3), "kojen_uretim_kwh": round(top_k, 3),
                            "eksik": eksik, "supheli": supheli, "cift": sorted(set(cift.get(lok, [])))}
    bayt = tampon.getvalue().encode("utf-8-sig")
    ozet = {"surum": SURUM, "donem": donem(yil, ay), "baslangic": gunler[0], "bitis": gunler[-1],
            "olusturma": _simdi(simdi).isoformat(timespec="seconds"),
            "kaynak": "Canlı İzleme (Synapse) energy_data",
            "csv": os.path.basename(dosya_yolu("", yil, ay, "csv")), "sha256": hashlib.sha256(bayt).hexdigest(),
            "satir": n, "sutunlar": list(SUTUNLAR), "lokasyonlar": lokasyonlar}
    return bayt, ozet


def _atomik_yaz(yol, bayt):
    klasor = os.path.dirname(yol)
    fd, gecici = tempfile.mkstemp(dir=klasor, prefix=".", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(bayt)
            f.flush()
            os.fsync(f.fileno())
        try:
            os.chmod(gecici, 0o664)
        except OSError:
            pass
        os.replace(gecici, yol)
    except BaseException:
        try:
            os.unlink(gecici)
        except OSError:
            pass
        raise


def yaz(klasor, yil, ay, bayt, ozet):
    """Önce CSV, sonra JSON (JSON olan ay tamamdır)."""
    _atomik_yaz(dosya_yolu(klasor, yil, ay, "csv"), bayt)
    _atomik_yaz(dosya_yolu(klasor, yil, ay, "json"),
                json.dumps(ozet, ensure_ascii=False, indent=1).encode("utf-8"))


def ay_yaz(url, key, yil, ay, klasor=None, simdi=None, getir=None, isimler=None):
    if (yil, ay) < BASLANGIC:
        raise ValueError("%s aktarılmaz (ilk aktarılan ay %s)" % (donem(yil, ay), donem(*BASLANGIC)))
    klasor = klasor or KLASOR
    if isimler is None:
        isimler = _isimler()
    bayt, ozet = hazirla(oku(url, key, yil, ay, getir=getir), yil, ay, isimler, simdi)
    yaz(klasor, yil, ay, bayt, ozet)
    return ozet


def _isimler():
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import hastaneler
        return {k: v.get("isim", k) for k, v in hastaneler.yukle().items()}
    except Exception:
        return {}


# ── klasör durumu ────────────────────────────────────────────────────────────
def klasor_hazir(klasor=None):
    klasor = klasor or KLASOR
    return os.path.isdir(klasor) and os.access(klasor, os.W_OK | os.X_OK)


def ozet_oku(klasor, yil, ay):
    try:
        with open(dosya_yolu(klasor, yil, ay, "json"), encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def mevcut(klasor=None):
    """Klasördeki aylar (yeniden eskiye) — her biri özet + 'dosya'. Klasör okunamazsa None."""
    klasor = klasor or KLASOR
    try:
        adlar = os.listdir(klasor)
    except OSError:
        return None
    liste = []
    for ad in sorted(adlar, reverse=True):
        m = _AD.match(ad)
        if not m:
            continue
        oz = ozet_oku(klasor, int(m.group(1)), int(m.group(2)))
        if oz is not None:
            oz["dosya"] = ad
            oz["csv_var"] = os.path.exists(dosya_yolu(klasor, int(m.group(1)), int(m.group(2)), "csv"))
            liste.append(oz)
    return liste


def yapilacaklar(simdi=None, klasor=None):
    """Bu turda yazılacak aylar [(yil, ay), ...]."""
    klasor = klasor or KLASOR
    s = _simdi(simdi)
    bugun = s.date().isoformat()
    sonuc = []
    for kac in range(GERIYE_AY, 0, -1):
        y, a = onceki_ay(s.year, s.month, kac)
        if (y, a) < BASLANGIC:
            continue
        oz = ozet_oku(klasor, y, a)
        if kac == 1:
            if s.day == 1 and s.hour < YAZMA_SAATI:
                continue                                    # 1'i 10:00'u beklenir
            if oz is None or (s.day <= YENIDEN_YAZ_GUN and str(oz.get("olusturma", ""))[:10] != bugun):
                sonuc.append((y, a))
        elif oz is None:
            sonuc.append((y, a))
    return sonuc


def tur(url, key, klasor=None, simdi=None, getir=None):
    """Bir takvim turu: {'yazilan': [donem], 'hata': [..]} ya da {'atlandi': neden}."""
    klasor = klasor or KLASOR
    if not klasor_hazir(klasor):
        return {"atlandi": "klasör yok ya da yazılamıyor: %s" % klasor}
    yazilan, hata = [], []
    for y, a in yapilacaklar(simdi, klasor):
        try:
            oz = ay_yaz(url, key, y, a, klasor, simdi, getir)
            yazilan.append("%s (%d satır)" % (oz["donem"], oz["satir"]))
        except Exception as e:
            hata.append("%s: %s: %s" % (donem(y, a), type(e).__name__, str(e)[:120]))
    return {"yazilan": yazilan, "hata": hata}


def uyarilar(klasor=None, simdi=None):
    """Synapse uyarıları [(ayirt, onem, baslik, ayrinti)]. Klasör yoksa None."""
    klasor = klasor or KLASOR
    if not os.path.isdir(klasor):
        return None
    s = _simdi(simdi)
    y, a = onceki_ay(s.year, s.month)
    if (y, a) < BASLANGIC:
        return []
    oz = ozet_oku(klasor, y, a)
    cikti = []
    if oz is None:
        if s.day > 1 or s.hour >= UYARI_SAATI:
            cikti.append(("dosya:%s" % donem(y, a), "uyari",
                          "%s enerji aktarım dosyası yazılmadı" % donem_adi(y, a),
                          "%s bekleniyordu (ayın 1'i %02d:00)" % (os.path.basename(dosya_yolu(klasor, y, a, "json")),
                                                                  YAZMA_SAATI)))
        return cikti
    for lok, b in sorted((oz.get("lokasyonlar") or {}).items()):
        eksik, sup = b.get("eksik") or [], b.get("supheli") or []
        if eksik or sup:
            parca = []
            if eksik:
                parca.append("%d eksik gün (%s)" % (len(eksik), ", ".join(_tr(g)[:5] for g in eksik[:8])
                                                    + (" …" if len(eksik) > 8 else "")))
            if sup:
                parca.append("%d şüpheli gün, şebeke ve kojen 0 (%s)" % (len(sup), ", ".join(_tr(g)[:5] for g in sup[:8])))
            cikti.append(("eksik:%s:%s" % (donem(y, a), lok), "bilgi",
                          "%s %s aktarımında eksik veri" % (b.get("ad") or lok, donem_adi(y, a)),
                          "; ".join(parca)))
    return cikti


# ── komut satırı ─────────────────────────────────────────────────────────────
def _donem_coz(m):
    r = re.match(r"^(\d{4})-(\d{1,2})$", m or "")
    if not r or not 1 <= int(r.group(2)) <= 12:
        sys.exit("ay biçimi YYYY-AA olmalı: %r" % m)
    return int(r.group(1)), int(r.group(2))


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if "--durum" in argv or not argv:
        liste = mevcut()
        if liste is None:
            print("Klasör okunamıyor: %s" % KLASOR)
            return 1
        for oz in liste:
            print("%s  %5d satır  %s  %s" % (oz["donem"], oz.get("satir", 0), oz.get("olusturma", "")[:16],
                                            ", ".join("%s %d/%d gün" % (k, v.get("veri_gun", 0), v.get("gun", 0))
                                                      for k, v in (oz.get("lokasyonlar") or {}).items())))
        print("Uyarı: %s" % (uyarilar() or "yok"))
        return 0
    url = os.environ.get("SYNAPSE_URL", "").strip()
    key = os.environ.get("SYNAPSE_AGENT_KEY", "").strip()
    if not url or not key:
        sys.exit("SYNAPSE_URL ve SYNAPSE_AGENT_KEY ortam değişkenleri gerekli.")
    if not klasor_hazir():
        sys.exit("Klasör yok ya da yazılamıyor: %s" % KLASOR)
    if "--ay" in argv:
        aylar = [_donem_coz(argv[argv.index("--ay") + 1] if len(argv) > argv.index("--ay") + 1 else "")]

    else:
        sys.exit(__doc__)
    isimler = _isimler()
    for y, a in aylar:
        oz = ay_yaz(url, key, y, a, isimler=isimler)
        print("%s yazıldı: %d satır, %s" % (oz["donem"], oz["satir"],
                                          ", ".join("%s %d/%d gün" % (k, v["veri_gun"], v["gun"])
                                                    for k, v in oz["lokasyonlar"].items()) or "veri yok"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
