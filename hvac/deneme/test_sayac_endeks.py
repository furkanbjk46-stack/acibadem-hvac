# -*- coding: utf-8 -*-
"""Saat başı sayaç endeksi (sayac_endeks.py, 15.12.2026).

    python test_sayac_endeks.py
"""
import json
import os
import sys
import tempfile
import threading
import time
from datetime import datetime

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import sayac_endeks as SE  # noqa: E402
import yollar  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, detay=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, "  ", detay)


# 1) Hangi sayaçlar: Maslak şablonu
with open(os.path.join(BURASI, "ornek_ayar", "maslak", "sayaclar.json"), encoding="utf-8") as f:
    LISTE = json.load(f)["sayaclar"]
AN = [{"name": s["ad"], "ip": s.get("ip")} for s in LISTE]
ana = SE.ana_sayaclar(AN, LISTE)
c("dört trafo + dört kojen + şebeke", {d["name"] for d, _ in ana} ==
  {"TRDP-1", "TRDP-2", "TRDP-3", "TRDP-4", "KOJEN-1", "KOJEN-2", "KOJEN-3", "KOJEN-4", "SEBEKE"}, ana)
c("kontrol sayacı (STEP-UP) girmez",
  SE.ana_sayaclar([{"name": "STEP-UP-3"}], [{"ad": "STEP-UP-3", "tur": "kontrol"}]) == [])

# 2) Okuma
CIHAZ = [({"name": "A"}, "trafo"), ({"name": "B"}, "uretim"), ({"name": "X"}, "sebeke")]
say = {}


def okuyucu(d):
    say[d["name"]] = say.get(d["name"], 0) + 1
    if d["name"] == "B" and say["B"] < 3:
        return None                                  # iki kez kopuyor, üçüncüde okunuyor
    if d["name"] == "X":
        raise OSError("kopuk")
    return 1000.5


r = {x["sayac"]: x for x in SE.olc(CIHAZ, okuyucu, bekleme=0)}
c("okunan endeks yazılır", r["A"]["endeks_kwh"] == 1000.5 and r["A"]["tur"] == "trafo", r["A"])
c("kopan sayaç yeniden denenir", r["B"]["endeks_kwh"] == 1000.5 and say["B"] == 3, say)
c("okunamayan BOŞ kalır, tur düşmez", r["X"]["endeks_kwh"] is None and say["X"] == 3, r["X"])
c("gerçek okuma zamanı saat dilimiyle", datetime.fromisoformat(r["A"]["okuma_zamani"]).tzinfo is not None)
c("okunan sayaç boşuna yeniden okunmaz", say["A"] == 1, say)

bas = time.time()
SE.olc([({"name": str(i)}, "trafo") for i in range(9)], lambda d: time.sleep(0.3) or 1.0)
c("dokuz sayaç AYNI ANDA okunur", time.time() - bas < 1.2, time.time() - bas)

kilit = threading.Lock()
gorulen = []
SE.olc([({"name": "A"}, "trafo")], lambda d: gorulen.append(kilit.locked()) or 1.0, kilit_al=lambda d: kilit)
c("okuma cihaz kilidi altında", gorulen == [True] and not kilit.locked(), gorulen)

# 2b) Şebekenin reaktif endeksi (29.12.2026)
SEB = [({"name": "S"}, "sebeke"), ({"name": "K"}, "uretim")]
rs = []


def reaktif(d):
    rs.append(d["name"])
    return None if len(rs) < 2 else (10.5, 3.25)       # ilk okuma kopuk


kwh = []
r = {x["sayac"]: x for x in SE.olc(SEB, lambda d: kwh.append(d["name"]) or 5.0, bekleme=0, reaktif=reaktif)}
c("şebekede endüktif ve kapasitif yazılır", (r["S"]["enduktif_kvarh"], r["S"]["kapasitif_kvarh"]) == (10.5, 3.25), r["S"])
c("reaktif yalnız şebekeden okunur, kopunca yeniden denenir", rs == ["S", "S"], rs)
c("kojen satırında reaktif boş", r["K"]["enduktif_kvarh"] is None and r["K"]["kapasitif_kvarh"] is None, r["K"])
c("reaktif yeniden denenirken okunmuş kWh yeniden okunmaz", kwh.count("S") == 1, kwh)
r = SE.olc(SEB[:1], lambda d: 5.0, bekleme=0, reaktif=lambda d: None)[0]
c("reaktif hiç okunamazsa kWh yine yazılır", r["endeks_kwh"] == 5.0 and r["enduktif_kvarh"] is None, r)
r = SE.olc(SEB[:1], lambda d: None, bekleme=0, reaktif=lambda d: (1.0, 2.0))[0]
c("kWh okunamazsa reaktif yine yazılır", r["endeks_kwh"] is None and r["kapasitif_kvarh"] == 2.0, r)

import data_collector as DCM  # noqa: E402
REG = {817: 900000.0, 821: 100000.0, 825: 40000.0, 829: 2500.0}     # varh
asil, DCM._siemens_double = DCM._siemens_double, lambda ip, adres: REG.get(adres)
try:
    c("PAC3200: endüktif 817+821, kapasitif 825+829, kVArh",
      DCM.modbus_get_reaktif({"ip": "x", "brand": "siemens", "sebeke": True}) == (1000.0, 42.5))
    c("şebeke olmayan ya da adresi bilinmeyen sayaç: boş, hata değil",
      DCM.modbus_get_reaktif({"ip": "x", "brand": "siemens"}) == (None, None)
      and DCM.modbus_get_reaktif({"ip": "x", "brand": "janitza", "sebeke": True}) == (None, None))
    del REG[829]
    c("bir adres okunamazsa yarım değer yazılmaz",
      DCM.modbus_get_reaktif({"ip": "x", "brand": "siemens", "sebeke": True}) is None)
finally:
    DCM._siemens_double = asil

# 3) Zamanlama
t10 = datetime(2026, 12, 16, 10, 0, 1)
s10 = SE.saat_anahtari(t10)
c("saat anahtarı tam saat ve saat dilimli", s10.startswith("2026-12-16T10:00:00") and len(s10) == 25, s10)
c("saat başında okunur", SE.sirasi_mi(t10, None))
c("aynı saat ikinci kez okunmaz", not SE.sirasi_mi(t10.replace(minute=1), s10))
c("10:04'te başlayan program hâlâ okur", SE.sirasi_mi(t10.replace(minute=4), None))
c("10:05'ten sonra o saat atlanır (uydurulmaz)", not SE.sirasi_mi(t10.replace(minute=5), None))
c("12:00 yeni saattir", SE.sirasi_mi(t10.replace(hour=12), s10))

# 3b) GEÇİCİ 10 dakikalık deneme (29.12.2026 16:00'da kendiliğinden biter; sonraki yamada silinecek)
g = lambda *a: SE.ara_anahtari(datetime(2026, 12, *a))  # noqa: E731
c("10 dakikalık aralık anahtarı", g(29, 15, 10, 3)[:19] == "2026-12-29T15:10:00" and g(29, 15, 19, 59) == g(29, 15, 10))
c("saat başı aralığı normal kayda kalır", g(29, 15, 4) is None)
c("16:00'da ve sonrasında deneme biter", g(29, 16, 0) is None and g(29, 16, 10) is None and g(30, 9, 20) is None)


class Dur(Exception):
    pass


def dongu_dene(saatler):
    """Döngüyü verilen anlarda birer tur çalıştırır; yazılan {anahtar: sayaçlar} döner."""
    import data_collector as dc
    kl, an = tempfile.mkdtemp(prefix="endeks_"), iter(saatler)
    asil = SE.oku, SE.kaydet, SE.datetime, SE.time.sleep, SE.ana_sayaclar, dc.modbus_get_kwh, dc.modbus_get_reaktif

    class Saat(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls.an

    def uyu(_):
        try:
            Saat.an = Saat(*next(an))
        except StopIteration:
            raise Dur
    okur, yazar = SE.oku, SE.kaydet
    SE.oku, SE.kaydet = lambda b=None: okur(kl), lambda s, x, b=None: yazar(s, x, kl)
    SE.ana_sayaclar = lambda a, l: [({"name": "T"}, "trafo"), ({"name": "S"}, "sebeke")]
    dc.modbus_get_kwh, dc.modbus_get_reaktif = lambda d: 7.0, lambda d: (2.0, 1.0)
    SE.datetime, SE.time.sleep = Saat, uyu
    try:
        uyu(0)
        SE.dongu()
    except Dur:
        pass
    finally:
        SE.oku, SE.kaydet, SE.datetime, SE.time.sleep, SE.ana_sayaclar, dc.modbus_get_kwh, dc.modbus_get_reaktif = asil
    return {k[11:16]: [x["sayac"] for x in v] for k, v in okur(kl).items()}


y = dongu_dene([(2026, 12, 29, 15, 7), (2026, 12, 29, 15, 10, 5), (2026, 12, 29, 15, 10, 25), (2026, 12, 29, 15, 21),
                (2026, 12, 29, 16, 0, 5), (2026, 12, 29, 16, 10), (2026, 12, 29, 17, 0, 5)])
c("döngü: 16:00'ya kadar 10 dk'da bir yalnız şebeke, sonra yalnız saat başı bütün sayaçlar",
  y == {"15:10": ["S"], "15:20": ["S"], "16:00": ["T", "S"], "17:00": ["T", "S"]}, y)

# 4) Kayıt ve gönderim
d = tempfile.mkdtemp(prefix="endeks_")
s12 = SE.saat_anahtari(t10.replace(hour=12))
SE.kaydet(s10, [{"sayac": "A", "tur": "trafo", "endeks_kwh": 100.0, "okuma_zamani": s10}], d)
SE.kaydet(s12, [{"sayac": "A", "tur": "trafo", "endeks_kwh": 350.0, "okuma_zamani": s12}], d)
c("iki saat dosyada, fark alınabilir", SE.oku(d)[s12][0]["endeks_kwh"] - SE.oku(d)[s10][0]["endeks_kwh"] == 250.0)


class Istemci:
    def __init__(self, hata=False):
        self.hata, self.giden = hata, []

    def table(self, ad):
        assert ad == "sayac_endeks"
        return self

    def upsert(self, satirlar, on_conflict=None, returning=None):
        self.son, self.cakisma = satirlar, on_conflict
        return self

    def execute(self):
        if self.hata:
            raise RuntimeError("relation sayac_endeks does not exist")
        self.giden += self.son


c("tablo yokken hata fırlatmaz", "hata" in SE.gonder(Istemci(True), "maslak", d))
ist = Istemci()
s = SE.gonder(ist, "maslak", d)
c("bekleyen saatler tablo açılınca gider", s["satir"] == 2 and len(ist.giden) == 2, s)
c("satır sütunları tabloyla aynı (reaktifsiz eski kayıtta da)", all(set(x) ==
  {"lokasyon_id", "saat", "sayac", "tur", "endeks_kwh", "enduktif_kvarh", "kapasitif_kvarh", "okuma_zamani"}
  for x in ist.giden), ist.giden[0])
c("gönderilen saat yeniden gönderilmez", SE.gonder(Istemci(), "maslak", d)["saat"] == 0)
eski = SE.SAKLA_SAAT
SE.SAKLA_SAAT = 1
SE.kaydet(s12, [], d)
SE.SAKLA_SAAT = eski
c("yerel dosya sınırlı, en yeni saat kalır", list(SE.oku(d)) == [s12])

# 5) Bağlantılar
DC = open(os.path.join(BURASI, "data_collector.py"), encoding="utf-8").read()
CS = open(os.path.join(BURASI, "cloud_sync.py"), encoding="utf-8").read()
c("data_collector kendi kilidiyle başlatır", "sayac_endeks.baslat(kilit_al=cihaz_kilidi)" in DC)
c("döngü reaktifi okutur", "reaktif=dc.modbus_get_reaktif" in open(SE.__file__, encoding="utf-8").read())
c("cloud_sync gönderir", "sayac_endeks.gonder(client, lokasyon_id)" in CS)
c("dosya katmanları", yollar.katman(SE.DOSYA) == "veri" and yollar.katman(SE.OZET) == "durum")
SQLP = os.path.join(BURASI, "..", "..", "veritabani", "degisiklikler", "014_sayac_endeks.sql")
if os.path.exists(SQLP):                             # acibadem-hvac reposunda veritabani/ yok
    SQL = open(SQLP, encoding="utf-8").read()
    SQL17 = open(os.path.join(os.path.dirname(SQLP), "017_sayac_endeks_reaktif.sql"), encoding="utf-8").read()
    c("reaktif sütunları SQL'de", all("ADD COLUMN IF NOT EXISTS %s double precision" % s in SQL17 for s in SE.REAKTIF))
    c("SQL anahtarı gönderimle aynı", "PRIMARY KEY (%s)" % ist.cakisma.replace(",", ", ") in SQL, ist.cakisma)

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)