#!/usr/bin/env python3
"""enerji_aktarim.py testi — ağ yok; veritabanı cevabı taklit edilir, dosyalar geçici klasöre yazılır."""
import csv
import hashlib
import io
import json
import os
import re
import shutil
import sys
import tempfile
import urllib.parse
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
import enerji_aktarim as E  # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ek=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("  ✓ " + ad)
    else:
        kaldi += 1
        print("  ✗ %s   %s" % (ad, ek))


IST = timezone(timedelta(hours=3))


def an(y, a, g, s=10, dk=0):
    return datetime(y, a, g, s, dk, tzinfo=IST)


def satir(lok, t, s, k):
    return {"lokasyon_id": lok, "Tarih": t, "Sebeke_Tuketim_kWh": s, "Kojen_Uretim_kWh": k}


def csv_oku(bayt):
    return list(csv.DictReader(io.StringIO(bayt.decode("utf-8-sig"))))


print("Takvim")
c("ay aralığı (şubat, artık yıl değil)", E.ay_araligi(2026, 2) == (datetime(2026, 2, 1).date(), datetime(2026, 2, 28).date()))
c("aralık sonu", E.ay_araligi(2026, 12)[1].isoformat() == "2026-12-31")
c("önceki ay yılı geçer", E.onceki_ay(2027, 1) == (2026, 12) and E.onceki_ay(2026, 3, 3) == (2025, 12))
c("dönem adı Türkçe", E.donem_adi(2026, 11) == "Kasım 2026")

print("\nDosya içeriği")
veri = [satir("maslak", "2026-11-01", 34067.4, 83858.0), satir("maslak", "2026-11-02", -120.5, 95000),
        satir("maslak", "2026-11-03", 0, 0), satir("maslak", "2026-11-04", None, 80000),
        satir("kartal", "2026-11-30", 1000, None), satir("maslak", "2026-12-01", 1, 1)]
bayt, oz = E.hazirla(veri, 2026, 11, {"maslak": "Acıbadem Maslak"}, an(2026, 12, 1))
s = csv_oku(bayt)
c("BOM'lu UTF-8, başlık sırası sabit", bayt.startswith(b"\xef\xbb\xbf")
  and bayt.decode("utf-8-sig").splitlines()[0] == ",".join(E.SUTUNLAR))
c("her lokasyona ayın her günü (2 × 30 satır)", len(s) == 60 and oz["satir"] == 60, len(s))
c("ay dışındaki satır alınmaz", not any(r["tarih"] == "2026-12-01" for r in s))
m = {r["tarih"]: r for r in s if r["lokasyon_id"] == "maslak"}
c("lokasyon adı hastane listesinden, yoksa kimlik", m["2026-11-01"]["lokasyon_adi"] == "Acıbadem Maslak"
  and next(r for r in s if r["lokasyon_id"] == "kartal")["lokasyon_adi"] == "kartal")
c("değer ondalık noktayla, gereksiz sıfırsız", m["2026-11-01"]["sebeke_kwh"] == "34067.4"
  and m["2026-11-01"]["kojen_uretim_kwh"] == "83858", m["2026-11-01"])
c("eksi şebeke (net) korunur", m["2026-11-02"]["sebeke_kwh"] == "-120.5")
c("verisiz gün boş, 0 değil", m["2026-11-10"]["sebeke_kwh"] == "" and m["2026-11-10"]["kojen_uretim_kwh"] == "")
c("şebekesi boş gün boş yazılır", m["2026-11-04"]["sebeke_kwh"] == "" and m["2026-11-04"]["kojen_uretim_kwh"] == "80000")
lm = oz["lokasyonlar"]["maslak"]
c("eksik günler (şebeke yok) listelenir", len(lm["eksik"]) == 27 and "2026-11-04" in lm["eksik"]
  and lm["veri_gun"] == 3, (len(lm["eksik"]), lm["veri_gun"]))
c("şebeke 0 ve kojen 0 → şüpheli", lm["supheli"] == ["2026-11-03"], lm["supheli"])
c("toplamlar yalnız şebekesi olan günlerden", lm["sebeke_kwh"] == round(34067.4 - 120.5, 3)
  and lm["kojen_uretim_kwh"] == 83858 + 95000, lm)
c("kojen boş, şebeke var → eksik sayılmaz", "2026-11-30" not in oz["lokasyonlar"]["kartal"]["eksik"])
c("SHA-256 CSV ile aynı", oz["sha256"] == hashlib.sha256(bayt).hexdigest())
c("özet dönemi ve CSV adı", oz["donem"] == "2026-11" and oz["csv"] == "enerji_2026-11.csv"
  and oz["olusturma"].startswith("2026-12-01T10:00"), oz["olusturma"])

_, oz2 = E.hazirla([satir("maslak", "2026-11-05", None, None), satir("maslak", "2026-11-05", 10, 5)], 2026, 11)
c("aynı güne çift kayıt: dolu olan kalır, işaretlenir", oz2["lokasyonlar"]["maslak"]["sebeke_kwh"] == 10
  and oz2["lokasyonlar"]["maslak"]["cift"] == ["2026-11-05"])
_, oz3 = E.hazirla([satir("maslak", "2026-11-05", float("nan"), "abc")], 2026, 11)
c("NaN / metin değer boş sayılır", "2026-11-05" in oz3["lokasyonlar"]["maslak"]["eksik"])
b4, oz4 = E.hazirla([], 2026, 11)
c("verisiz ay: yalnız başlık", oz4["satir"] == 0 and oz4["lokasyonlar"] == {} and len(csv_oku(b4)) == 0)

print("\nVeritabanı okuma")
istekler = []


def sahte_getir(adres, key):
    istekler.append(adres)
    q = urllib.parse.parse_qs(urllib.parse.urlsplit(adres).query)
    ofset = int(q["offset"][0])
    toplam = 2300
    return [satir("maslak", "2026-11-01", i, 0) for i in range(ofset, min(ofset + E.SAYFA, toplam))]


r = E.oku("https://db/", "k", 2026, 11, getir=sahte_getir)
c("sayfalı okuma: 1000'lik sayfalar, eksiksiz", len(r) == 2300 and len(istekler) == 3, (len(r), len(istekler)))
q = urllib.parse.parse_qs(urllib.parse.urlsplit(istekler[0]).query)
c("yalnız 4 sütun, ay sınırları", q["select"] == ["lokasyon_id,Tarih,Sebeke_Tuketim_kWh,Kojen_Uretim_kWh"]
  and q["Tarih"] == ["gte.2026-11-01", "lte.2026-11-30"] and istekler[0].startswith("https://db/rest/v1/energy_data?"), q)
_d = os.path.dirname(os.path.abspath(__file__))
_sql = "".join(open(os.path.join(_d, "..", "veritabani", f), encoding="utf-8").read()
               for f in ("07_synapse_agent_yetkisi.sql", os.path.join("degisiklikler", "011_enerji_aktarim_okuma.sql")))
_izin = set()
for m_ in re.finditer(r"GRANT SELECT \(([^)]*)\)\s+ON public\.energy_data\s+TO ust_agent", _sql):
    _izin |= {x.strip().strip('"') for x in m_.group(1).split(",")}
c("okunan her sütun ust_agent'a açık (07 + 011)",
  set(q["select"][0].split(",")) <= _izin, _izin)

print("\nBaşlangıç (Aralık 2026)")
c("ilk aktarılan ay Aralık 2026", E.BASLANGIC == (2026, 12))
kl0 = tempfile.mkdtemp(prefix="aktarim_bas_")
try:
    c("08.12.2026: Kasım ve öncesi yazılmaz", E.yapilacaklar(an(2026, 12, 8), kl0) == [])
    c("01.01.2027 09:00: henüz yazılmaz", E.yapilacaklar(an(2027, 1, 1, 9), kl0) == [])
    c("01.01.2027 10:00: Aralık 2026 yazılır, öncesi yok", E.yapilacaklar(an(2027, 1, 1, 10), kl0) == [(2026, 12)])
    c("01.12.2026'da Kasım için uyarı yok", E.uyarilar(kl0, an(2026, 12, 1, 13)) == [])
    try:
        E.ay_yaz("https://db", "k", 2026, 11, kl0, getir=lambda a, k: [])
        c("Kasım 2026 elle de yazılmaz", False)
    except ValueError:
        c("Kasım 2026 elle de yazılmaz", os.listdir(kl0) == [])
finally:
    shutil.rmtree(kl0, ignore_errors=True)

print("\nYazma ve takvim (başlangıç sınırı dışında, genel kurallar)")
E.BASLANGIC = (2026, 1)
kl = tempfile.mkdtemp(prefix="aktarim_test_")
try:
    E.yaz(kl, 2026, 11, bayt, oz)
    c("CSV ve JSON yazılır, geçici dosya kalmaz", sorted(os.listdir(kl)) == ["enerji_2026-11.csv", "enerji_2026-11.json"],
      os.listdir(kl))
    c("JSON geri okunur", E.ozet_oku(kl, 2026, 11)["sha256"] == oz["sha256"])
    with open(os.path.join(kl, "enerji_2026-11.csv"), "rb") as f:
        c("CSV birebir aynı", f.read() == bayt)
    liste = E.mevcut(kl)
    c("mevcut listesi", len(liste) == 1 and liste[0]["dosya"] == "enerji_2026-11.json" and liste[0]["csv_var"])
    c("okunamayan klasör → None", E.mevcut(os.path.join(kl, "yok")) is None)

    # 2026-11 yazıldı (01.12 10:00 olusturma). 2026-09 / 10 yok.
    c("ayın 1'i 09:00: önceki ay beklenir, eksik eski aylar yazılır",
      E.yapilacaklar(an(2026, 12, 1, 9), kl) == [(2026, 9), (2026, 10)], E.yapilacaklar(an(2026, 12, 1, 9), kl))
    open(os.path.join(kl, "enerji_2026-09.json"), "w").write(json.dumps({"donem": "2026-09"}))
    open(os.path.join(kl, "enerji_2026-10.json"), "w").write(json.dumps({"donem": "2026-10"}))
    c("1'i 10:00, aynı gün yazılmış → yazılmaz", E.yapilacaklar(an(2026, 12, 1, 10, 30), kl) == [])
    c("2'si: günde bir yeniden yazılır", E.yapilacaklar(an(2026, 12, 2, 8), kl) == [(2026, 11)])
    c("6'sı: yeniden yazılmaz", E.yapilacaklar(an(2026, 12, 6, 11), kl) == [])
    c("dosya yoksa ayın ortasında da yazılır (kaçan ay)", E.yapilacaklar(an(2027, 1, 15), kl)
      == [(2026, 12)], E.yapilacaklar(an(2027, 1, 15), kl))

    getir = lambda adres, key: [satir("maslak", "2026-12-01", 5, 6)] if "offset=0" in adres else []
    t = E.tur("https://db", "k", kl, an(2027, 1, 1, 10, 5), getir=getir)
    c("tur önceki ayı yazar", t["yazilan"] == ["2026-12 (31 satır)"] and not t["hata"], t)
    c("tur aynı gün ikinci kez yazmaz", E.tur("https://db", "k", kl, an(2027, 1, 1, 14), getir=getir)["yazilan"] == [])
    c("klasör yoksa tur atlar", "atlandi" in E.tur("https://db", "k", os.path.join(kl, "yok"), an(2027, 1, 1, 11)))

    def bozuk(adres, key):
        raise OSError("bağlantı yok")
    t = E.tur("https://db", "k", kl, an(2027, 1, 2, 11), getir=bozuk)
    c("veritabanı hatası tur'u düşürmez, eski dosya kalır", t["hata"] and t["hata"][0].startswith("2026-12: OSError")
      and E.ozet_oku(kl, 2026, 12)["satir"] == 31, t)
    c("hatada geçici dosya kalmaz", not [a for a in os.listdir(kl) if a.endswith(".tmp")])

    print("\nUyarılar")
    c("klasör yoksa None", E.uyarilar(os.path.join(kl, "yok"), an(2027, 1, 1, 13)) is None)
    u = E.uyarilar(kl, an(2027, 1, 1, 13))
    c("aralık dosyası var, 30 eksik gün → bilgi", len(u) == 1 and u[0][1] == "bilgi"
      and u[0][0] == "eksik:2026-12:maslak" and "30 eksik gün" in u[0][3], u)
    c("1'i 11:00, dosya yok → henüz uyarı yok", E.uyarilar(kl, an(2027, 2, 1, 11)) == [])
    u = E.uyarilar(kl, an(2027, 2, 1, 12))
    c("1'i 12:00, dosya yok → uyarı", len(u) == 1 and u[0][1] == "uyari" and u[0][0] == "dosya:2027-01"
      and "Ocak 2027" in u[0][2], u)
    bt, ot = E.hazirla([satir("maslak", "2026-11-%02d" % g, 100, 50) for g in range(1, 31)], 2026, 11)
    E.yaz(kl, 2026, 11, bt, ot)
    c("tam ay → uyarı yok", E.uyarilar(kl, an(2026, 12, 3, 9)) == [])
finally:
    shutil.rmtree(kl, ignore_errors=True)

print("\nKaynak")
_k = open(os.path.join(_d, "enerji_aktarim.py"), encoding="utf-8").read()
_ithal = set(re.findall(r"^(?:import|from) (\w+)", _k, re.M))
c("yalnız stdlib", _ithal <= {"csv", "hashlib", "io", "json", "logging", "math", "os", "re", "sys", "tempfile",
                              "urllib", "datetime"}, _ithal)
c("veritabanına yazmaz (yalnız GET)", "method=" not in _k and "POST" not in _k and "PATCH" not in _k)

print("\n%d geçti, %d kaldı" % (gecti, kaldi))
sys.exit(1 if kaldi else 0)
