# -*- coding: utf-8 -*-
"""Kojen çalışma saati (kojen_saat.py, 02.12.2026) — canlı güçten günlük süre.

    python test_kojen_saat.py
"""
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import kojen_saat as KS  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, detay=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, "  ", detay)


KOJ = {"KOJEN-1", "KOJEN-2"}


def tur(k1, k2, trdp=500.0):
    return [{"cihaz": "TRDP-1", "kw": trdp}, {"cihaz": "KOJEN-1", "kw": k1}, {"cihaz": "KOJEN-2", "kw": k2}]


def kojen(s, tarih, ad):
    return s.veri["gunler"][tarih]["kojenler"][ad]


# 1) Eşik ve süre
d = tempfile.mkdtemp(prefix="kojen_saat_")
s = KS.Sayac(base_dir=d, esik_kw=50)
t0 = datetime(2026, 12, 2, 10, 0, 0)
s.isle(tur(700, 0), KOJ, t0)
c("ilk tur süre saymaz", "2026-12-02" not in s.veri["gunler"])
for i in range(1, 241):                                  # 240 × 15 sn = 1 saat
    s.isle(tur(700, 30), KOJ, t0 + timedelta(seconds=15 * i))
k1, k2 = kojen(s, "2026-12-02", "KOJEN-1"), kojen(s, "2026-12-02", "KOJEN-2")
c("700 kW → 1 saat çalıştı", k1["calisan_sn"] == 3600, k1)
c("30 kW (eşik altı) → çalışmadı ama ölçüldü", k2["calisan_sn"] == 0 and k2["olculen_sn"] == 3600, k2)
c("trafo kojen sayılmaz", "TRDP-1" not in s.veri["gunler"]["2026-12-02"]["kojenler"])

s.isle(tur(50, 51), KOJ, t0 + timedelta(seconds=15 * 241))
k1, k2 = kojen(s, "2026-12-02", "KOJEN-1"), kojen(s, "2026-12-02", "KOJEN-2")
c("tam 50 kW çalışıyor sayılmaz (ÜZERİ)", k1["calisan_sn"] == 3600, k1)
c("51 kW çalışıyor", k2["calisan_sn"] == 15, k2)

# 2) Okunamayan kojen ve boşluk
s.isle(tur(None, 700), KOJ, t0 + timedelta(seconds=15 * 242))
k1 = kojen(s, "2026-12-02", "KOJEN-1")
c("okunamayan tur ne çalışma ne ölçüm", k1["calisan_sn"] == 3600 and k1["olculen_sn"] == 3615, k1)
once = dict(kojen(s, "2026-12-02", "KOJEN-2"))
s.isle(tur(700, 700), KOJ, t0 + timedelta(seconds=15 * 242 + 600))   # 10 dk boşluk (program durdu)
c("uzun boşluk sayılmaz (tahmin yok)", kojen(s, "2026-12-02", "KOJEN-2") == once)
s.isle(tur(700, 700), KOJ, t0 + timedelta(seconds=15 * 242 + 615))
c("boşluktan sonra sayım sürer", kojen(s, "2026-12-02", "KOJEN-2")["calisan_sn"] == once["calisan_sn"] + 15)

# 3) Gece yarısı bölünür
s2 = KS.Sayac(base_dir=tempfile.mkdtemp(prefix="kojen_gece_"), esik_kw=50)
s2.isle(tur(700, 700), KOJ, datetime(2026, 12, 2, 23, 59, 50))
s2.isle(tur(700, 700), KOJ, datetime(2026, 12, 3, 0, 0, 5))
c("gece yarısı aralığı iki güne bölünür",
  kojen(s2, "2026-12-02", "KOJEN-1")["calisan_sn"] == 10 and kojen(s2, "2026-12-03", "KOJEN-1")["calisan_sn"] == 5)
c("gün değişince dosyaya yazılır", os.path.exists(os.path.join(s2.base_dir, "veri", "kojen_calisma.json")))

# 4) Kalıcılık: program yeniden başlasa gün kaybolmaz
for i in range(KS.YAZ_HER_N):
    s.isle(tur(700, 700), KOJ, t0 + timedelta(seconds=15 * 242 + 630 + 15 * i))
yeni = KS.Sayac(base_dir=d, esik_kw=50)
_bellek, _dosya = kojen(s, "2026-12-02", "KOJEN-1"), kojen(yeni, "2026-12-02", "KOJEN-1")
c("yeniden başlayınca biriken saat okunur (en çok 1 dk kayıp — dakikada bir yazılır)",
  0 <= _bellek["calisan_sn"] - _dosya["calisan_sn"] <= KS.YAZ_HER_N * 15 and _dosya["calisan_sn"] >= 3600,
  (_bellek, _dosya))
c("eşik gün kaydında", yeni.veri["gunler"]["2026-12-02"]["esik_kw"] == 50)

# 5) Merkeze satırlar
sat = KS.satirlar("maslak", d)["2026-12-02"]
r1 = [x for x in sat if x["kojen"] == "KOJEN-1"][0]
c("satır: saat cinsinden, 2 hane", r1["calisma_saat"] == round(_dosya["calisan_sn"] / 3600, 2)
  and r1["lokasyon_id"] == "maslak" and r1["tarih"] == "2026-12-02" and r1["esik_kw"] == 50, r1)


class Tablo:
    def __init__(self, ist, hata=False):
        self.ist, self.hata = ist, hata

    def upsert(self, satir, on_conflict=None, returning=None):
        self.ist.append((satir, on_conflict))
        return self

    def execute(self):
        if self.hata:
            raise RuntimeError("relation kojen_calisma does not exist")
        return self


class Istemci:
    def __init__(self, hata=False):
        self.giden, self.hata = [], hata

    def table(self, ad):
        assert ad == "kojen_calisma"
        return Tablo(self.giden, self.hata)


bozuk = Istemci(hata=True)
sn = KS.gonder(bozuk, "maslak", d)
c("tablo yoksa hata döner, çökmez", "hata" in sn)
ist = Istemci()
sn = KS.gonder(ist, "maslak", d)
c("tablo açılınca bekleyen günler gider", sn["satir"] == 2 and ist.giden[0][1] == "lokasyon_id,tarih,kojen", sn)
sn = KS.gonder(ist, "maslak", d)
c("değişmeyen gün tekrar gitmez", sn["satir"] == 0 and len(ist.giden) == 1)
s.isle(tur(700, 700), KOJ, t0 + timedelta(seconds=15 * 242 + 630 + 15 * KS.YAZ_HER_N))
for i in range(KS.YAZ_HER_N * 20):
    s.isle(tur(700, 700), KOJ, t0 + timedelta(seconds=15 * 242 + 645 + 15 * KS.YAZ_HER_N + 15 * i))
sn = KS.gonder(ist, "maslak", d)
c("bugünün saati arttıkça yeniden gider", sn["satir"] == 2, sn)

# 6) Bağlantılar
CG = open(os.path.join(BURASI, "canli_guc.py"), encoding="utf-8").read()
CS = open(os.path.join(BURASI, "cloud_sync.py"), encoding="utf-8").read()
c("canlı güç döngüsü biriktiriciyi besler (üretim sayaçları)",
  "kojen.isle(olcumler" in CG and 'd.get("uretim")' in CG)
import canli_guc  # noqa: E402
c("eşik varsayılanı 50 kW", canli_guc.VARSAYILAN_AYAR["kojen_calisma_esik_kw"] == 50.0)
c("cloud_sync gönderir", "kojen_saat.gonder(client, lokasyon_id)" in CS)
import yollar  # noqa: E402
c("dosyalar yollar kaydında (veri/ ve durum/)",
  yollar.katman("veri/kojen_calisma.json") == "veri" and yollar.katman("durum/kojen_calisma_ozet.json") == "durum")
SQL = open(os.path.join(BURASI, "..", "..", "veritabani", "degisiklikler", "010_kojen_calisma.sql"),
           encoding="utf-8").read()
c("010 tablosu gönderilen sütunlarla aynı",
  all(k in SQL for k in r1) and "PRIMARY KEY (lokasyon_id, tarih, kojen)" in SQL)
# Kojen listesi yalnız "uretim" türü (14.12.2026): "kontrol" sayaçları da "uretim": True taşır
_liste = [{"name": "KOJEN-1", "uretim": True, "tur": "uretim"},
          {"name": "KOJEN-1 DOGALGAZ", "uretim": True, "tur": "kontrol"},
          {"name": "STEP-UP-3", "uretim": True, "tur": "kontrol"},
          {"name": "TRDP-1", "tur": "trafo"},
          {"name": "ESKI-KOJEN", "uretim": True}]
c("kojen listesi: kontrol sayaçları (doğalgaz, STEP-UP) kojen sayılmaz",
  canli_guc.kojen_adlari(_liste) == {"KOJEN-1", "ESKI-KOJEN"}, canli_guc.kojen_adlari(_liste))
import sayaclar as _SY  # noqa: E402
_tmp = tempfile.mkdtemp()
os.makedirs(os.path.join(_tmp, "ayar"))
with open(os.path.join(_tmp, "ayar", "sayaclar.json"), "w", encoding="utf-8") as f:
    json.dump({"sayaclar": [
        {"ad": "KOJEN-1", "ip": "10.0.0.2", "marka": "janitza", "tur": "uretim"},
        {"ad": "KOJEN-1 DOGALGAZ", "ip": "10.0.0.9", "marka": "siemens", "tur": "kontrol"}]}, f)
try:
    _an = _SY.analizorler(_tmp)
except Exception as e:  # noqa: BLE001
    _an = [{"hata": str(e)}]
c("sayaç tanımından gelen liste: yalnız KOJEN-1 kojen",
  canli_guc.kojen_adlari(_an, _tmp) == {"KOJEN-1"}, _an)
c("ekrana çıkmaz: Synergy/Synapse kodunda kullanılmıyor",
  "kojen_saat" not in open(os.path.join(BURASI, "app_portal.py"), encoding="utf-8").read())

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
