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
SQL = "".join(open(os.path.join(BURASI, "..", "..", "veritabani", "degisiklikler", x), encoding="utf-8").read()
              for x in ("010_kojen_calisma.sql", "015_kojen_calisma_hesaplanan.sql"))
c("010 + 015 tablosu gönderilen sütunlarla aynı",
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

# 7) Boşluk doldurma (17.12.2026): program dursa da sayaç endeksi ilerler
import struct  # noqa: E402

AD = {"KOJEN-1"}


class Saha:
    """Gerçek güç eğrisi + sayaç (endeks float32, canlı okumada 8 turda bir okunur)."""

    def __init__(self, guc, bas, taban=23790984.0):
        self.guc, self.t, self.kwh = guc, bas, taban
        self.dir = tempfile.mkdtemp(prefix="kojen_bosluk_")
        self.s, self.n = None, 0

    def baslat(self):
        self.s, self.n = KS.Sayac(base_dir=self.dir, esik_kw=50), 0      # program yeniden açıldı

    def ilerle(self, son, acik=True, okunur=True, endeks=True):
        while self.t < son:
            if acik:
                self.n += 1
                kw = self.guc(self.t) if okunur else None
                kwh = struct.unpack("f", struct.pack("f", self.kwh))[0] if endeks and okunur and self.n % 8 == 1 else None
                self.s.isle([{"cihaz": "KOJEN-1", "kw": kw, "kwh": kwh}], AD, self.t)
            self.kwh += self.guc(self.t) * 15 / 3600.0
            self.t += timedelta(seconds=15)

    def gun(self, tarih):
        k = self.s.veri["gunler"].get(tarih, {}).get("kojenler", {}).get("KOJEN-1", {})
        return {a: round(k.get(a, 0) / 3600.0, 2) for a in ("calisan_sn", "olculen_sn", "dolan_sn", "dolan_calisan_sn")}


def gece(guc):
    """6 Aralık 23:26'da duran, 7 Aralık 07:46'da açılan program (Maslak'taki gerçek olay)."""
    h = Saha(guc, datetime(2026, 12, 6, 20, 0))
    h.baslat()
    h.ilerle(datetime(2026, 12, 6, 23, 26))
    h.ilerle(datetime(2026, 12, 7, 7, 46), acik=False)
    h.baslat()
    h.ilerle(datetime(2026, 12, 7, 12, 0))
    return h


h = gece(lambda z: 680.0)
g6, g7 = h.gun("2026-12-06"), h.gun("2026-12-07")
c("gece durdu, kojen hep çalıştı → boşluk tam çalışma, güne bölünür",
  abs(g6["dolan_calisan_sn"] - 0.57) < 0.04 and abs(g7["dolan_calisan_sn"] - 7.77) < 0.03, (g6, g7))
c("ölçülen + doldurulan = geçen süre (12 saat)", abs(g7["olculen_sn"] + g7["dolan_sn"] - 12.0) < 0.02, g7)
c("ölçülen değere karışmaz", abs(g7["calisan_sn"] - 4.23) < 0.03, g7)

h = gece(lambda z: 12.4)
g7 = h.gun("2026-12-07")
c("gece durdu, kojen hep kapalıydı (12 kW bekleme) → doldurulur, çalışma 0",
  g7["dolan_calisan_sn"] == 0 and abs(g7["dolan_sn"] - 7.77) < 0.03, g7)

h = gece(lambda z: 560.0 + 120.0 * (z.hour % 3) / 2)
c("yük oynasa da (560-680 kW) hep çalıştı → tam", abs(h.gun("2026-12-07")["dolan_calisan_sn"] - 7.77) < 0.03,
  h.gun("2026-12-07"))

h = gece(lambda z: 680.0 if z < datetime(2026, 12, 7, 2, 0) else 12.0)
g6, g7 = h.gun("2026-12-06"), h.gun("2026-12-07")
c("02:00'de durmuş → 2 saat, çalışma boşluğun başına yazılır",
  abs(g6["dolan_calisan_sn"] - 0.57) < 0.04 and abs(g7["dolan_calisan_sn"] - 2.0) < 0.1, (g6, g7))

h = gece(lambda z: 680.0 if z >= datetime(2026, 12, 7, 5, 0) else 12.0)
g6, g7 = h.gun("2026-12-06"), h.gun("2026-12-07")
c("05:00'te başlamış → 2,77 saat, sona yazılır (önceki gün 0)",
  g6["dolan_calisan_sn"] == 0 and abs(g7["dolan_calisan_sn"] - 2.77) < 0.1, (g6, g7))

h = gece(lambda z: 12.0 if datetime(2026, 12, 7, 1, 0) <= z < datetime(2026, 12, 7, 4, 0) else 680.0)
top = h.gun("2026-12-06")["dolan_calisan_sn"] + h.gun("2026-12-07")["dolan_calisan_sn"]
c("gece 3 saat durup yeniden başlamış → 5,33 saat", abs(top - 5.33) < 0.1, top)

h = Saha(lambda z: 12.0 if datetime(2026, 12, 7, 3, 0) <= z < datetime(2026, 12, 7, 3, 40) else 681.0,
         datetime(2026, 12, 5, 0, 0))
h.baslat()
h.ilerle(datetime(2026, 12, 6, 23, 26))
h.ilerle(datetime(2026, 12, 7, 7, 46), acik=False)
h.baslat()
h.ilerle(datetime(2026, 12, 7, 8, 0))
top = h.gun("2026-12-06")["dolan_calisan_sn"] + h.gun("2026-12-07")["dolan_calisan_sn"]
c("sabit yükte çalışan kojenin 40 dk'lık duruşu da yakalanır (7,67 saat)", abs(top - 7.67) < 0.1, top)

h = Saha(lambda z: 680.0, datetime(2026, 12, 9, 8, 0))
h.baslat()
h.ilerle(datetime(2026, 12, 9, 9, 0))
h.ilerle(datetime(2026, 12, 9, 12, 0), okunur=False)
h.ilerle(datetime(2026, 12, 9, 13, 0))
g = h.gun("2026-12-09")
c("program açık, sayaç 3 saat cevap vermedi → doldurulur", abs(g["dolan_calisan_sn"] - 3.0) < 0.03
  and abs(g["calisan_sn"] - 2.0) < 0.03, g)

h = Saha(lambda z: 680.0, datetime(2026, 12, 9, 8, 0))
h.baslat()
h.ilerle(datetime(2026, 12, 9, 9, 0))
h.ilerle(datetime(2026, 12, 9, 9, 2), acik=False)
h.baslat()
h.ilerle(datetime(2026, 12, 9, 10, 0), endeks=False)
g = h.gun("2026-12-09")
c("yama sonrası 2 dk yeniden başlatma → endekssiz de kapanır (durum aynı)",
  0.03 <= g["dolan_calisan_sn"] <= 0.06 and abs(g["olculen_sn"] + g["dolan_sn"] - 2.0) < 0.02, g)

h = Saha(lambda z: 680.0, datetime(2026, 12, 9, 8, 0))
h.baslat()
h.ilerle(datetime(2026, 12, 9, 9, 0))
h.ilerle(datetime(2026, 12, 9, 12, 0), acik=False)
h.kwh = 100.0                                            # sayaç değişti / sıfırlandı
h.baslat()
h.ilerle(datetime(2026, 12, 9, 13, 0))
c("sayaç sıfırlandı → boşluk boş kalır, uydurulmaz", h.gun("2026-12-09")["dolan_sn"] == 0, h.gun("2026-12-09"))
h.ilerle(datetime(2026, 12, 9, 14, 0), acik=False)
h.baslat()
h.ilerle(datetime(2026, 12, 9, 15, 0))
c("sıfırlamadan sonraki boşluk yeni endeksle dolar", abs(h.gun("2026-12-09")["dolan_calisan_sn"] - 1.0) < 0.03,
  h.gun("2026-12-09"))

d8 = tempfile.mkdtemp()
os.makedirs(os.path.join(d8, "veri"))
with open(os.path.join(d8, "veri", "kojen_calisma.json"), "w", encoding="utf-8") as f:
    json.dump({"gunler": {"2026-12-16": {"esik_kw": 50, "kojenler": {"KOJEN-1": {"calisan_sn": 3600, "olculen_sn": 7200}}}}}, f)
eski = KS.Sayac(base_dir=d8, esik_kw=50)
for i in range(9):
    eski.isle([{"cihaz": "KOJEN-1", "kw": 700, "kwh": 5000.0}], AD, datetime(2026, 12, 17, 9, 0, 0) + timedelta(seconds=15 * i))
c("eski sürümün dosyasıyla açılır, geçmiş değişmez",
  eski.veri["gunler"]["2026-12-16"]["kojenler"]["KOJEN-1"] == {"calisan_sn": 3600, "olculen_sn": 7200})
r = KS.satirlar("maslak", d8)["2026-12-16"]
c("doldurma yoksa gönderim izi eski sürümle aynı (geçmiş yeniden gitmez)", KS._iz(r) ==
  __import__("hashlib").sha1(json.dumps([("KOJEN-1", 1.0, 2.0, 50)]).encode()).hexdigest()[:16], r)

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
