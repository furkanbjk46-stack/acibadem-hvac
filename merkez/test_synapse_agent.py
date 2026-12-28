#!/usr/bin/env python3
"""synapse_agent.py testi — ağ ve sunucu yok; veritabanı (PostgREST) ve sunucu bilgileri taklit edilir."""
import os
import re
import ssl
import sys
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
import synapse_agent as S  # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ek=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("  ✓ " + ad)
    else:
        kaldi += 1
        print("  ✗ %s   %s" % (ad, ek))


IST = S.IST
SIMDI = datetime(2026, 11, 11, 14, 0, tzinfo=IST)          # 11:00 UTC


def iso(dk_once, saat_dilimsiz=False):
    z = SIMDI - timedelta(minutes=dk_once)
    return z.replace(tzinfo=None).isoformat() if saat_dilimsiz else z.astimezone(timezone.utc).isoformat()


def cert(baslangic_gun=100, bitis_gun=95, seri="A1"):
    return {"baslangic": SIMDI - timedelta(days=baslangic_gun), "bitis": SIMDI + timedelta(days=bitis_gun),
            "seri": seri, "veren": "Deneme CA"}


class SahteSunucu:
    def __init__(self, disk=(50, 100, 50), bellek=(4000, 16000), servis=None, yedek="var", yuk=(0.4, 2),
                 aktarim=(), ekran="saglikli", sertifika=None):
        self._disk, self._bellek, self._servis, self._yedek, self._yuk = disk, bellek, servis or {}, yedek, yuk
        self._aktarim = aktarim
        self._ekran = ekran
        self._sertifika = sertifika or cert()

    def sertifika(self):
        if isinstance(self._sertifika, Exception):
            raise self._sertifika
        return self._sertifika

    def ekran_kontrol(self):
        if self._ekran == "saglikli":
            return {"zaman": iso(20), "ekranlar": [{"grup": g, "kod": g, "ad": g, "durum": "gecti", "sorunlar": []}
                                                   for g in ("ana", "detay", "ozet", "yonetim")]}
        return self._ekran

    def enerji_aktarim(self, simdi):
        return None if self._aktarim is None else list(self._aktarim)

    def yuk(self):
        if isinstance(self._yuk, Exception):
            raise self._yuk
        return self._yuk

    def disk(self):
        return self._disk

    def bellek(self):
        return self._bellek

    def servis(self, ad):
        return self._servis.get(ad, "active")

    def yedekler(self):
        if self._yedek == "var":
            return [{"ad": "synapse_db_20261111_013000.dump", "bayt": 1, "zaman": SIMDI.replace(hour=1, minute=30)}]
        return self._yedek


def saglikli_veri():
    return {
        "lokasyonlar": [{"lokasyon_id": "maslak", "isim": "Maslak", "ping_zamani": iso(2, True), "versiyon": "13.6"},
                        {"lokasyon_id": "altunizade", "isim": "Altunizade", "ping_zamani": iso(1, True),
                         "versiyon": "13.6"}],
        "energy_data": [{"lokasyon_id": "maslak", "Tarih": "2026-11-10"},
                        {"lokasyon_id": "altunizade", "Tarih": "2026-11-10T00:00:00"}],
        "canli_guc": [{"lokasyon_id": "maslak", "cihaz": "S%d" % i, "olcum_zamani": iso(1)} for i in range(10)],
        "guncellemeler": [],
        "komutlar": [{"id": 1, "lokasyon": "maslak", "nokta_adi": "AHU1", "durum": "tamamlandi",
                      "created_at": iso(30), "executed_at": iso(29)}],
        "agent_bulgular": [],
    }


class SahteDb:
    """PostgREST taklidi: GET tabloyu döner, POST/PATCH çağrıları kaydedilir."""

    def __init__(self, veri, anahtarsiz=401, portal=200):
        self.veri, self.anahtarsiz, self.portal = veri, anahtarsiz, portal
        self.yazilan, self.okunan = [], []

    def __call__(self, url, yontem="GET", govde=None, ek=None, anahtarsiz=False, zaman_asimi=20):
        if url == S.PORTAL_SAGLIK:
            return self.portal, "ok"
        yol = url.split("/rest/v1/")[1]
        tablo = yol.split("?")[0]
        if anahtarsiz:
            return self.anahtarsiz, "[]"
        if yontem != "GET":
            self.yazilan.append((yontem, yol, govde))
            return 201 if yontem == "POST" else 204, None
        self.okunan.append(yol)
        satir = list(self.veri.get(tablo, []))
        m = re.search(r"durum=in\.\(([^)]*)\)", yol)
        if m:
            satir = [r for r in satir if r.get("durum") in m.group(1).split(",")]
        return 200, satir


def ortam(veri=None, **ek):
    db = SahteDb(veri or saglikli_veri(), **{k: ek.pop(k) for k in ("anahtarsiz", "portal") if k in ek})
    return S.Ortam("https://x/synapse-db", "anahtar", simdi=SIMDI, http=db, sunucu=SahteSunucu(**ek)), db


def kodlar(liste):
    return sorted(b["anahtar"] for b in liste)


print("Sağlıklı sistem")
o, db = ortam()
s = S.tur(o)
c("bütün kontroller geçti", s["ozet"]["gecti"] == s["ozet"]["toplam"] == len(S.KONTROLLER), s["kontroller"])
c("bulgu yok, bulgu yazılmadı", not s["bulgular"] and not any("agent_bulgular" in y[1] for y in db.yazilan))
tur_yaz = [y for y in db.yazilan if y[1].startswith("agent_turlar")]
c("tur satırı (merkez, synapse) yazıldı", len(tur_yaz) == 1 and tur_yaz[0][2]["lokasyon_id"] == "merkez"
  and tur_yaz[0][2]["agent"] == "synapse" and tur_yaz[0][2]["surum"] == S.SURUM)
c("gönderim başarılı", s["gonderim"] == "gönderildi", s["gonderim"])

print("\nYetki sınırı: hiçbir okuma select=* kullanmaz, yalnız izinli sütunlar")
IZINLI = {"lokasyonlar": {"lokasyon_id", "isim", "son_sync", "versiyon", "durum", "ping_zamani", "bakim_ozet"},
          "energy_data": {"lokasyon_id", "Tarih"}, "canli_guc": {"lokasyon_id", "cihaz", "olcum_zamani"},
          "guncellemeler": {"id", "versiyon", "hedef", "durum", "created_at"},
          "komutlar": {"id", "lokasyon", "nokta_adi", "durum", "created_at", "executed_at"},
          "lokasyon_hatalari": {"lokasyon_id", "gun", "anahtar", "sablon", "adet", "ilk", "son", "ornek"}}
for yol in db.okunan:
    tablo, sorgu = yol.split("?")[0], yol.split("?")[1]
    sec = set(re.search(r"select=([^&]*)", sorgu).group(1).split(","))
    if tablo in IZINLI:
        c("%s yalnız izinli sütunlar (%s)" % (tablo, ",".join(sorted(sec))), sec <= IZINLI[tablo], sec - IZINLI[tablo])
    else:
        c("%s okuması select=* değil" % tablo, "*" not in sec)
c("yazılan tablolar yalnız agent_turlar / agent_bulgular",
  all(y[1].split("?")[0] in ("agent_turlar", "agent_bulgular") for y in db.yazilan))

print("\nSorunlu sistem")
v = saglikli_veri()
v["lokasyonlar"][1]["ping_zamani"] = iso(25, True)                      # altunizade 25 dk sessiz
v["lokasyonlar"][1]["versiyon"] = "13.5"
v["energy_data"] = [{"lokasyon_id": "maslak", "Tarih": "2026-11-10"}, {"lokasyon_id": "altunizade", "Tarih": "2026-11-08"}]
v["canli_guc"] = ([{"lokasyon_id": "maslak", "cihaz": "S%d" % i, "olcum_zamani": iso(1)} for i in range(6)]
                  + [{"lokasyon_id": "maslak", "cihaz": "B%d" % i, "olcum_zamani": iso(40)} for i in range(4)]
                  + [{"lokasyon_id": "altunizade", "cihaz": "A1", "olcum_zamani": iso(90)}])
v["guncellemeler"] = [{"id": "y1", "versiyon": "13.7", "hedef": "maslak", "durum": "bekliyor", "created_at": iso(45)},
                      {"id": "y2", "versiyon": "13.7", "hedef": "altunizade", "durum": "bekliyor", "created_at": iso(5)},
                      {"id": "y3", "versiyon": "13.4", "hedef": "maslak", "durum": "hata", "created_at": iso(600)},
                      {"id": "y4", "versiyon": "13.6", "hedef": "maslak", "durum": "tamamlandi", "created_at": iso(60)}]
v["komutlar"] = [{"id": 1, "lokasyon": "maslak", "nokta_adi": "AHU1", "durum": "bekliyor", "created_at": iso(20)},
                 {"id": 2, "lokasyon": "maslak", "nokta_adi": "AHU2", "durum": "bekliyor", "created_at": iso(3)},
                 {"id": 3, "lokasyon": "maslak", "nokta_adi": "AHU3", "durum": "dogrulanamadi", "created_at": iso(100)}]
o, db = ortam(v, anahtarsiz=200, portal=502, disk=(93, 100, 7), bellek=(500, 16000),
              servis={"nginx": "failed"}, yuk=(3.4, 2), yedek=[{"ad": "synapse_db_20261109_013000.dump", "bayt": 1,
                                                  "zaman": SIMDI - timedelta(hours=40)}])
s = S.tur(o)
b = {x["anahtar"]: x for x in s["bulgular"]}
beklenen = {"lokasyon_baglanti:altunizade", "gunluk_esitleme:altunizade", "canli_sayac:maslak:bayat",
            "canli_sayac:altunizade:akis", "yama_kuyrugu:bekliyor:y1", "yama_kuyrugu:hata:y3", "komutlar:bekleyen",
            "komutlar:basarisiz", "surum:fark", "anahtarsiz_erisim:energy_data", "synapse_portal:saglik",
            "sunucu:disk", "sunucu:bellek", "sunucu:servis:nginx", "sunucu:yedek", "sunucu:islemci"}
c("beklenen bulguların hepsi, fazlası yok", set(b) == beklenen, set(b) ^ beklenen)
c("çevrimdışı 25 dk → uyarı (60 dk altı)", b["lokasyon_baglanti:altunizade"]["onem"] == "uyari")
c("5 dk'lık yama bekleme sayılmaz", "yama_kuyrugu:bekliyor:y2" not in b)
c("hata ile biten yama kritik", b["yama_kuyrugu:hata:y3"]["onem"] == "kritik")
c("3 dk'lık komut bekleme sayılmaz, 20 dk'lık sayılır", "AHU1" in b["komutlar:bekleyen"]["bulunan"]
  and "AHU2" not in b["komutlar:bekleyen"]["bulunan"])
c("bayat sayaç listesi kanıtta", b["canli_sayac:maslak:bayat"]["kanit"]["sayaclar"] == ["B0", "B1", "B2", "B3"])
c("sürüm farkı yalnız bilgi", b["surum:fark"]["onem"] == "bilgi")
c("anahtarsız erişim açık → kritik", b["anahtarsiz_erisim:energy_data"]["onem"] == "kritik")
c("disk %93 kritik, servis kritik, 40 saatlik yedek uyarı",
  b["sunucu:disk"]["onem"] == "kritik" and b["sunucu:servis:nginx"]["onem"] == "kritik"
  and b["sunucu:yedek"]["onem"] == "uyari")
c("işlemci yükü çekirdek başına 1.7 → kritik (G2)", b["sunucu:islemci"]["onem"] == "kritik"
  and b["sunucu:islemci"]["kanit"] == {"yuk15": 3.4, "cekirdek": 2}, b.get("sunucu:islemci"))
for _yk, _bek in (((1.7, 2), "uyari"), ((1.2, 2), None), (OSError("getloadavg yok"), None)):
    _o, _ = ortam(saglikli_veri(), yuk=_yk)
    _b = {x["anahtar"]: x for x in S.tur(_o)["bulgular"]}
    c("işlemci yükü %s → %s" % (_yk, _bek), (_b.get("sunucu:islemci") or {}).get("onem") == _bek, _b.get("sunucu:islemci"))
_saat = iter([100.0, 104.5] + [200.0] * 50)
_gercek_monotonic = S.time.monotonic
S.time.monotonic = lambda: next(_saat)
try:
    _yb = S.k_synapse_portal(ortam(saglikli_veri())[0])
finally:
    S.time.monotonic = _gercek_monotonic
c("Synapse 4,5 sn'de yanıt verirse 'yavaş' uyarısı (G2)",
  len(_yb) == 1 and _yb[0]["anahtar"] == "synapse_portal:yavas" and _yb[0]["onem"] == "uyari", _yb)
c("her bulguda başlık, beklenen, bulunan dolu",
  all(x["baslik"] and x["beklenen"] and x["bulunan"] for x in s["bulgular"]))
yaz = [y for y in db.yazilan if y[1].startswith("agent_bulgular?on_conflict")]
c("bulgular tek upsert ile yazıldı", len(yaz) == 1 and len(yaz[0][2]) == len(beklenen))
c("yazılan bulgular merkez/synapse, açık, ilk görülme 1",
  all(r["lokasyon_id"] == "merkez" and r["agent"] == "synapse" and r["durum"] == "acik"
      and r["gorulme_sayisi"] == 1 and r["acilma_sayisi"] == 1 for r in yaz[0][2]))
c("özet: 9 kontrol sorunlu", s["ozet"]["sorun"] == 9 and s["ozet"]["acik_bulgu"] == len(beklenen), s["ozet"])

print("\nBulgu ömrü veritabanından (diske yazılmaz)")
v = saglikli_veri()
v["lokasyonlar"][1]["ping_zamani"] = iso(25, True)
ilk = iso(300)
v["agent_bulgular"] = [
    {"anahtar": "lokasyon_baglanti:altunizade", "kontrol": "lokasyon_baglanti", "durum": "acik", "ilk_gorulme": ilk,
     "gorulme_sayisi": 4, "acilma_sayisi": 2},
    {"anahtar": "sunucu:disk", "kontrol": "sunucu", "durum": "acik", "ilk_gorulme": ilk, "gorulme_sayisi": 1,
     "acilma_sayisi": 1},
    {"anahtar": "gunluk_esitleme:maslak", "kontrol": "gunluk_esitleme", "durum": "acik", "ilk_gorulme": ilk,
     "gorulme_sayisi": 1, "acilma_sayisi": 1},
]
o, db = ortam(v)
kapat_once = datetime(2026, 11, 11, 8, 0, tzinfo=IST)                  # 09:00'dan önce: eşitleme atlanır
o._simdi = kapat_once
for r in v["lokasyonlar"]:
    r["ping_zamani"] = (kapat_once - timedelta(minutes=2)).replace(tzinfo=None).isoformat()
v["lokasyonlar"][1]["ping_zamani"] = (kapat_once - timedelta(minutes=25)).replace(tzinfo=None).isoformat()
for r in v["canli_guc"]:
    r["olcum_zamani"] = (kapat_once - timedelta(minutes=1)).isoformat()
s = S.tur(o)
yaz = [y for y in db.yazilan if y[1].startswith("agent_bulgular?on_conflict")][0][2]
r = [x for x in yaz if x["anahtar"] == "lokasyon_baglanti:altunizade"][0]
c("açık bulgu tekrar görülünce sayaç artar, ilk görülme korunur",
  r["gorulme_sayisi"] == 5 and r["acilma_sayisi"] == 2 and r["ilk_gorulme"] == ilk)
yamalar = [y for y in db.yazilan if y[0] == "PATCH"]
c("artık görülmeyen bulgu kapanır (sunucu:disk)",
  len(yamalar) == 1 and "sunucu%3Adisk" in yamalar[0][1] and yamalar[0][2]["durum"] == "kapandi")
c("atlanan kontrolün açık bulgusu kapanmaz (eşitleme 09:00 öncesi)",
  not any("gunluk_esitleme" in y[1] for y in yamalar) and s["kontroller"][1]["durum"] == "atlandi")

v["agent_bulgular"] = [{"anahtar": "lokasyon_baglanti:altunizade", "kontrol": "lokasyon_baglanti",
                        "durum": "kapandi", "ilk_gorulme": ilk, "gorulme_sayisi": 9, "acilma_sayisi": 2}]
o, db = ortam(v)
o._simdi = kapat_once
S.tur(o)
r = [y for y in db.yazilan if y[1].startswith("agent_bulgular?on_conflict")][0][2][0]
c("kapanmış bulgu yeniden açılınca açılma +1, görülme 1, ilk görülme yenilenir",
  r["acilma_sayisi"] == 3 and r["gorulme_sayisi"] == 1 and r["ilk_gorulme"] != ilk and r["kapanma"] is None)

print("\n'all' yaması lokasyon başına (yama_uygulamalari)")
v = saglikli_veri()
v["guncellemeler"] = [{"id": "ya", "versiyon": "14.0", "hedef": "all", "durum": "bekliyor", "created_at": iso(45)},
                      {"id": "yb", "versiyon": "14.1", "hedef": "all", "durum": "bekliyor", "created_at": iso(40)}]
v["yama_uygulamalari"] = [{"yama_id": "ya", "lokasyon_id": "maslak", "durum": "tamamlandi"},
                          {"yama_id": "yb", "lokasyon_id": "maslak", "durum": "hata"}]
o, db = ortam(v)
b = {x["anahtar"]: x for x in S.tur(o)["bulgular"]}
c("'all' yamasını almayan lokasyon adıyla bildirilir", "bekliyor:ya" in str(b)
  and "almayan: altunizade" in b["yama_kuyrugu:bekliyor:ya"]["baslik"], list(b))
c("bir lokasyonda hata veren 'all' yaması kritik (satır henüz kapanmamış olsa da)",
  b.get("yama_kuyrugu:hata:yb", {}).get("onem") == "kritik" and "maslak" in b["yama_kuyrugu:hata:yb"]["baslik"])
v["yama_uygulamalari"] = None                     # tablo yok (004 uygulanmadan önce)
o, db = ortam(v)
gercek2 = db.__call__
o.http = lambda url, yontem="GET", *a, **k: (404, "yok") if "yama_uygulamalari" in url else gercek2(url, yontem, *a, **k)
d = {x["kod"]: x["durum"] for x in S.tur(o)["kontroller"]}
c("uygulama tablosu okunamazsa yama kontrolü eski hâliyle çalışır", d["yama_kuyrugu"] == "sorun", d)

print("\nLokasyon ayar değişiklikleri (K1)")
v = saglikli_veri()
v["ayar_degisiklikleri"] = [
    {"lokasyon_id": "maslak", "zaman": iso(30), "dosya": "sayaclar.json", "alan": "sayaclar[KULE-9].ip", "kullanici": "teknik1"},
    {"lokasyon_id": "maslak", "zaman": iso(20), "dosya": "hvac_settings.json", "alan": "TARGET_DT_CHILLER", "kullanici": "teknik1"},
    {"lokasyon_id": "atasehir", "zaman": iso(10), "dosya": "hvac_settings.json", "alan": "SAT_COOLING_MIN", "kullanici": "x"},
]
o, db = ortam(v)
b = [x for x in S.tur(o)["bulgular"] if x["kontrol"] == "ayar_degisikligi"]
c("kritik ayar (sayaç listesi) değişince lokasyon başına bilgi bulgusu", len(b) == 1 and b[0]["onem"] == "bilgi"
  and "maslak" in b[0]["baslik"] and "sayaclar.json" in b[0]["baslik"] and "teknik1" in b[0]["bulunan"], b)
c("sıradan ayar değişikliği bulgu açmaz (yalnız Yönetim'de listelenir)",
  not any("atasehir" in x["anahtar"] for x in b))
c("ayar değişikliği okuması yalnız gerekli sütunlar", any(y.startswith("ayar_degisiklikleri?select=lokasyon_id,zaman,dosya,alan,kullanici")
                                                         for y in db.okunan))

print("\nHata dayanıklılığı")
v = saglikli_veri()
o, db = ortam(v)
gercek = db.__call__


def yetkisiz(url, yontem="GET", *a, **k):
    if "canli_guc" in url:
        return 401, "permission denied"
    return gercek(url, yontem, *a, **k)


o.http = yetkisiz
s = S.tur(o)
d = {k["kod"]: k["durum"] for k in s["kontroller"]}
c("okunamayan tablo kontrolü 'atlandi', diğerleri çalışır", d["canli_sayac"] == "atlandi" and d["sunucu"] == "gecti", d)


def patlak(o):
    raise ValueError("beklenmedik")


s = S.tur(ortam()[0], [("x", "X", patlak)] + S.KONTROLLER)
c("çöken kontrol 'hata' olur, tur sürer", s["kontroller"][0]["durum"] == "hata"
  and s["ozet"]["gecti"] == len(S.KONTROLLER))

print("\nEnerji aktarımı")


def aktarim_ortami(liste):
    o = ortam()[0]
    o.sunucu = SahteSunucu(aktarim=liste)
    return o


def _atlar(fn):
    try:
        fn()
    except S.Atla:
        return True
    return False


c("aktarım klasörü yoksa kontrol atlanır", _atlar(lambda: S.k_enerji_aktarim(aktarim_ortami(None))))
_b = S.k_enerji_aktarim(aktarim_ortami([("dosya:2026-11", "uyari", "Kasım 2026 enerji aktarım dosyası yazılmadı", "x")]))
c("dosya yoksa uyarı bulgusu", len(_b) == 1 and _b[0]["anahtar"] == "enerji_aktarim:dosya:2026-11"
  and _b[0]["onem"] == "uyari" and _b[0]["bolum"] == "Enerji aktarımı", _b)
c("sorun yoksa bulgu yok", S.k_enerji_aktarim(aktarim_ortami([])) == [])

print("\nEkran kontrolü (aşama 3)")


def ekran_ortami(sonuc):
    o = ortam()[0]
    o.sunucu = SahteSunucu(ekran=sonuc)
    return o


_EK = {"zaman": iso(30), "ekranlar": [
    {"grup": "ana", "kod": "ana", "ad": "Ana sayfa", "durum": "gecti", "sorunlar": []},
    {"grup": "detay", "kod": "detay:maslak", "ad": "MASLAK detayı", "durum": "sorun", "sorunlar": [
        {"ayirt": "detay:maslak:istisna", "onem": "kritik", "baslik": "MASLAK detayı ekranı hata veriyor",
         "bulunan": "KeyError: 'Tarih'"}]},
    {"grup": "detay", "kod": "detay:maslak:grafik=Su", "ad": "MASLAK detayı · Su grafiği", "durum": "sorun",
     "sorunlar": [{"ayirt": "detay:maslak:grafik=Su:bos_deger", "onem": "uyari", "baslik": "boş değer",
                   "bulunan": "Toplam nan kWh"}]}]}
c("ekran sonucu yoksa (portal içindeki yedek kopya / ilk tur) dört kontrol atlanır",
  all(_atlar(lambda f=f: f(ekran_ortami(None)))
      for f in (S.k_ekran_ana, S.k_ekran_detay, S.k_ekran_ozet, S.k_ekran_yonetim)))
c("sorunsuz ekran bulgu üretmez", S.k_ekran_ana(ekran_ortami(_EK)) == [])
_b = S.k_ekran_detay(ekran_ortami(_EK))
c("her ekran sorunu ayrı bulgu (anahtar ekran_detay:<ayirt>, önem korunur)",
  [b["anahtar"] for b in _b] == ["ekran_detay:detay:maslak:istisna", "ekran_detay:detay:maslak:grafik=Su:bos_deger"]
  and _b[0]["onem"] == "kritik" and _b[0]["bolum"] == "Lokasyon detayı"
  and "MASLAK detayı" in _b[0]["tekrar_adimi"] and _b[0]["olasi_yer"].endswith("lokasyon_detay.py"), _b)
c("bu turda çizilmeyen grup atlanır", _atlar(lambda: S.k_ekran_ozet(ekran_ortami(_EK))))
_h = {"zaman": iso(5), "hata": "tur 20 dk içinde bitmedi", "ekranlar": []}
_b = S.k_ekran_ana(ekran_ortami(_h))
c("tur tamamlanamadıysa yalnız ana kontrol uyarır, diğerleri atlanır (bulgusu kapanmaz)",
  len(_b) == 1 and _b[0]["anahtar"] == "ekran_ana:tur" and "20 dk" in _b[0]["bulunan"]
  and _atlar(lambda: S.k_ekran_detay(ekran_ortami(_h))), _b)
_e = dict(_EK, zaman=iso(4 * 60))
c("son tur 3 saatten eskiyse 'tamamlanamadı' uyarısı",
  [b["anahtar"] for b in S.k_ekran_ana(ekran_ortami(_e))] == ["ekran_ana:tur"]
  and _atlar(lambda: S.k_ekran_detay(ekran_ortami(_e))))
import ekran_kontrol as _EKM  # noqa: E402
c("bayatlık eşiği iki modülde aynı", S.EKRAN_BAYAT_SN == _EKM.BAYAT_SN)

print("\nHata tekrarı: aynı Synapse bağlantı hatası sürüyor mu")
SERT = "<urlopen error [SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: unable to ge"
OTO = "oto_set: Merkezdeki kural okunamıyor (ağ/izin) ağ/izin hatası: "
KOMUT = "komutlari_isle genel hata: "


def hata(sablon, adet, gun="2026-11-11", ilk="13:06:00", son="13:59:00", lok="maslak"):
    """Tablodaki gibi: lokasyonun yerel saati +00 ile yazılmış görünür."""
    return {"lokasyon_id": lok, "gun": gun, "anahtar": sablon[:60] + sablon[-20:], "sablon": sablon, "adet": adet,
            "ilk": "%sT%s+00:00" % (gun, ilk), "son": "%sT%s+00:00" % (gun, son), "ornek": sablon}


def turlar(*satirlar):
    """Her öğe bir turda tabloda görünen satırlar. Dönüş: tur başına anahtarlar ("atla" = atlandı)."""
    S._HAFIZA.clear()
    cikti = []
    for s in satirlar:
        v = saglikli_veri()
        v["lokasyon_hatalari"] = s
        try:
            cikti.append(S.k_hata_tekrari(ortam(v)[0]))
        except S.Atla:
            cikti.append("atla")
    return cikti


_t = turlar([], [hata(OTO + SERT, 4), hata(KOMUT + SERT, 4)], [hata(OTO + SERT, 19), hata(KOMUT + SERT, 18)],
            [hata(OTO + SERT, 19), hata(KOMUT + SERT, 18)])
c("sertifika hatası artınca tek kritik bulgu, artış durunca kapanır (28.12.2026 arızası)",
  [len(x) for x in _t] == [0, 0, 1, 0] and _t[2][0]["anahtar"] == "hata_tekrari:maslak:sertifika"
  and _t[2][0]["onem"] == "kritik", _t)
_b = _t[2][0]
c("bulguda neden, etkilenen işler ve yerel saat yazar",
  "sertifikası doğrulanamıyor" in _b["baslik"] and "oto-set, saha komutları" in _b["baslik"]
  and "37 hata (ilk 11.11 13:06, son 11.11 13:59)" in _b["bulunan"] and "CERTIFICATE_VERIFY" in _b["bulunan"], _b)
DNS = "<urlopen error [Errno <n>] getaddrinfo failed>"
_t = turlar([], [hata(KOMUT + DNS, 40)], [hata(KOMUT + DNS, 40)])
c("kopup düzelen bağlantının topluca gelen hataları bulgu açmaz", _t == [[], [], []], _t)
_t = turlar([], [hata(KOMUT + DNS, 12)], [hata(KOMUT + DNS, 25)])
c("iki tur üst üste artan bağlantı hatası uyarı", len(_t[2]) == 1 and _t[1] == [] and _t[2][0]["onem"] == "uyari"
  and "DNS" in _t[2][0]["baslik"], _t)
c("gün içine dağılmış tek tük hatalar bulgu açmaz",
  not any(turlar(*[[hata(OTO + "<urlopen error timed out>", n)] for n in (0, 1, 3, 4, 8, 11)][1:])[1:]))
_g = ["OAT internetten çekilemedi: <urlopen error timed out> — BACnet dış hava sensörü (canlı) kullanıldı: <n>°C",
      "oto_set tahmin internetten alinamadi: <urlopen error timed out> — Synapse yedek yolu deneniyor",
      "hedefli_enerji_verileri.csv <n> saat eski (son okuma: <n>)", "oto_set: CH<n>_REM_SET — Cevap yok (zaman aşımı <n> sn)",
      "HVAC analiz API hatası: timed out", "Canlı güç turu hatası: timed out",
      "Validation warning: Ahu<n>: '…' aralık dışı (<n>°C)"]
c("internet, cihaz ve yerel hatalar sayılmaz (Maslak internetsiz)",
  turlar([], *[[hata(g, n) for g in _g] for n in (50, 100, 150)]) == [[], [], [], []])
_t = turlar([hata(OTO + SERT, 30)], [hata(OTO + SERT, 45)], [hata(OTO + SERT, 60)])
c("servis yeniden başlayınca ilk tur atlanır (açık bulgu kapanmaz), sonraki turda sürer",
  _t[0] == "atla" and len(_t[1]) == len(_t[2]) == 1, _t)
_t = turlar([hata(KOMUT + DNS, 30)], [hata(KOMUT + DNS, 45)])
c("yeniden başlayınca süren bağlantı hatası bir sonraki turda görünür", _t[0] == "atla" and len(_t[1]) == 1, _t)
_d = hata(KOMUT + DNS, 90, gun="2026-11-10", ilk="22:30:00", son="23:59:00")
_t = turlar([], [dict(_d, adet=70)], [dict(_d, adet=85)], [_d, hata(KOMUT + DNS, 9, ilk="00:00:10", son="00:10:00")])
c("gece yarısı yeni güne geçince kapanmaz", [len(x) for x in _t] == [0, 0, 1, 1], _t)
_t = turlar([], [hata(OTO + SERT, 20), hata(OTO + SERT, 20, lok="altunizade")])
c("lokasyonlar ayrı bulgu", kodlar(_t[1]) == ["hata_tekrari:altunizade:sertifika", "hata_tekrari:maslak:sertifika"], _t)
_kaynak = "".join(open(os.path.join(os.path.dirname(os.path.abspath(S.__file__)), "..", "hvac", "deneme", d), encoding="utf-8").read()
                  for d in ("cloud_sync.py", "oto_set.py", "bacnet_writer.py", "ayar_kaydi.py", "kojen_saat.py", "sayac_endeks.py",
                            "aylik_rapor.py", "ahu_collector.py", "hava_durumu.py"))
_yok = [bas for bas, _ in S.HATA_ISLERI if bas not in _kaynak and bas != "oto_set: Merkezdeki kural"]
c("izlenen mesajlar lokasyon kodunda hâlâ var", not _yok and "Merkezdeki kural okunamıyor" in _kaynak, _yok)

print("\nSunucu sertifikası")


def sert(sonuc, temizle=True):
    if temizle:
        S._HAFIZA.clear()
    return S.k_sertifika(ortam(sertifika=sonuc)[0])


c("geçerli sertifika bulgu üretmez", sert(cert()) == [])
c("29 gün kala uyarı, 6 gün kala kritik, 31 gün kala yok",
  [[b["onem"] for b in sert(cert(bitis_gun=g))] for g in (31, 29, 6)] == [[], ["uyari"], ["kritik"]])
_b = sert(ssl.SSLCertVerificationError(1, "unable to get local issuer certificate"))
c("doğrulanamayan sertifika kritik", [b["anahtar"] for b in _b] == ["sertifika:dogrulama"] and _b[0]["onem"] == "kritik", _b)
c("bağlantı yoksa atlanır (sorun sayılmaz)", _atlar(lambda: sert(TimeoutError("timed out"))))
_b = sert(cert(baslangic_gun=4))
c("4 günlük sertifika yalnız bilgi (iş emri açmaz)", [(b["anahtar"], b["onem"]) for b in _b] == [("sertifika:degisti", "bilgi")], _b)
sert(cert())
_b = sert(cert(baslangic_gun=20, seri="B2"), temizle=False)
c("çalışırken değişen sertifika uyarı, sonraki turda da sürer",
  [(b["anahtar"], b["onem"]) for b in _b] == [("sertifika:degisti", "uyari")]
  and len(sert(cert(baslangic_gun=20, seri="B2"), temizle=False)) == 1, _b)
S._HAFIZA["sertifika"]["degisim"] = SIMDI - timedelta(hours=25)
c("değişiklik uyarısı 24 saat sonra kapanır", sert(cert(baslangic_gun=20, seri="B2"), temizle=False) == [])

print("\nSaat")
c("saat dilimsiz ping İstanbul saati kabul edilir", S.zaman("2026-11-11T14:00:00") == SIMDI)
c("UTC zaman doğru çevrilir", S.zaman("2026-11-11T11:00:00+00:00") == SIMDI)
c("bozuk zaman None", S.zaman("dün") is None and S.zaman(None) is None)

print("\n%d geçti, %d kaldı" % (gecti, kaldi))
sys.exit(1 if kaldi else 0)
