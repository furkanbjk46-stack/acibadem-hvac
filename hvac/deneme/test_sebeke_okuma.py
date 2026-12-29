# -*- coding: utf-8 -*-
"""Şebeke sayacının bütün değerlerinin 10 dakikada bir okunması (sebeke_okuma.py, 29.12.2026).

    python test_sebeke_okuma.py
"""
import os
import re
import socket
import struct
import sys
import tempfile
import threading
from datetime import datetime, timedelta

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import data_collector as DC  # noqa: E402
import sayac_endeks as SE  # noqa: E402
import sebeke_okuma as SO  # noqa: E402
import yollar  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, detay=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, "  ", str(detay)[:400])


# ── 1) Okuma: PAC gibi cevap veren sahte sayaç (yalnız 127.0.0.1). Her adreste değer = adres ──
A = SO.ARALIKLAR["siemens"]
REG, BASLAR = {}, set()
for bas, bit, bicim in A:
    for adres in range(bas, bit + 1, SO._ADIM[bicim]):
        ham = struct.pack(">" + bicim, adres)
        BASLAR.add(adres)
        for i in range(0, len(ham), 2):
            REG[adres + i // 2] = ham[i:i + 2]
REG[1], REG[2] = struct.pack(">f", float("nan"))[:2], struct.pack(">f", float("nan"))[2:]
istek, hatali, kapat = [], set(), set()
sunucu = socket.create_server(("127.0.0.1", 0))


def hizmet():
    while True:
        k, _ = sunucu.accept()
        with k:
            while True:
                p = k.recv(12)
                if len(p) < 12:
                    break
                _i, _p, _u, birim, islev, adres, adet = struct.unpack(">HHHBBHH", p)
                istek.append((islev, adres, adet))
                if adres in kapat:
                    break
                # Kılavuz s.40: değerin ortasından başlayan / ortasında biten okuma hata verir
                if adres in hatali or adres not in BASLAR or adres + adet - 1 not in REG or adres + adet in REG and adres + adet not in BASLAR:
                    k.sendall(struct.pack(">HHHBBB", 1, 0, 3, birim, 0x83, 2))
                    continue
                v = b"".join(REG[adres + i] for i in range(adet))
                k.sendall(struct.pack(">HHHBBB", 1, 0, 3 + len(v), birim, 3, len(v)) + v[:10])
                k.sendall(v[10:])                     # cevap iki parça gelir


threading.Thread(target=hizmet, daemon=True).start()
PORT = sunucu.getsockname()[1]
DEV = {"name": "SEBEKE", "ip": "127.0.0.1", "brand": "siemens", "sebeke": True}
v = SO.cihaz_oku(DEV, PORT, bekleme=0)
c("131 adresin hepsi okunur, sayı olmayan yazılmaz", len(BASLAR) == 131 and set(v) == {str(a) for a in BASLAR} - {"1"}, len(v))
c("her değer kendi adresinden", all(v[k] == float(k) for k in v))
c("yalnız okuma işlevi, istek 125 register'ı aşmaz", all(i[0] == 3 and i[2] <= 125 for i in istek) and len(istek) == len(A), istek)
istek.clear()
hatali.add(203)
v = SO.cihaz_oku(DEV, PORT, bekleme=0)
c("verilmeyen aralık boş, ötekiler tam; boşuna yeniden denenmez", "203" not in v and "801" in v and len(istek) == len(A), istek)
hatali.clear()
istek.clear()
kapat.add(501)
v = SO.cihaz_oku(DEV, PORT, bekleme=0)
c("bağlantı koparsa yalnız eksik aralıklar yeniden denenir", "201" in v and "801" not in v
  and [i[1] for i in istek] == [1, 75, 145, 203, 501, 501, 501], istek)
kapat.update(a[0] for a in A)
c("hiç okunamazsa boş", SO.cihaz_oku(DEV, PORT, bekleme=0) == {})
kapat.clear()
kilit, gorulen = threading.Lock(), []
SO.cihaz_oku(DEV, PORT, kilit_al=lambda d: gorulen.append(d["name"]) or kilit, bekleme=0)
c("cihaz kilidi altında okunur", gorulen == ["SEBEKE"] and not kilit.locked())

# ── 2) Zamanlama ve döngü ──
t = datetime(2026, 12, 30, 10, 20, 3)
c("dilim başında bir kez; geç kalan dilim atlanır", SO.sirasi_mi(t, None) and not SO.sirasi_mi(t, SO.dilim(t))
  and not SO.sirasi_mi(t.replace(minute=25), None))


class Dur(Exception):
    pass


def dongu_dene(tur, analizorler):
    kalan = [tur]

    def uyu(_sn):
        kalan[0] -= 1
        if kalan[0] <= 0:
            raise Dur

    eski = DC.ANALYZERS, DC.MODBUS_PORT, SO.time.sleep, SO.PENCERE_DK, SO.BURASI
    DC.ANALYZERS, DC.MODBUS_PORT, SO.time.sleep, SO.PENCERE_DK, SO.BURASI = analizorler, PORT, uyu, SO.DILIM_DK, dd
    try:
        SO.dongu()
        return "başlamadı"
    except Dur:
        return "döndü"
    finally:
        DC.ANALYZERS, DC.MODBUS_PORT, SO.time.sleep, SO.PENCERE_DK, SO.BURASI = eski


dd = tempfile.mkdtemp(prefix="sebeke_")
once = SO.dilim(datetime.now())
dongu_dene(3, [DEV])
istek.clear()
dongu_dene(1, [DEV])
K = SE._json_oku(yollar.dosya_icin(SO.DOSYA, dd))
ayni = SO.dilim(datetime.now()) == once               # test tam dilim sınırında koşarsa ikinci dilim de yazılır
c("döngü dilimi bir kez yazar, yeniden başlayınca tekrar okumaz", not ayni or (list(K) == [SO._anahtar(once)] and not istek), list(K))
c("okuma sayaç adıyla ve adresleriyle yazılır", len(K[SO._anahtar(once)]["SEBEKE"]) == 130)
c("adresi bilinmeyen marka ya da başka sayaç okunmaz", dongu_dene(1, [{"name": "K", "brand": "siemens", "ip": "x"},
  {"name": "J", "brand": "janitza", "ip": "x", "sebeke": True}]) == "başlamadı")

# ── 3) Kayıt ve gönderim ──
d = tempfile.mkdtemp(prefix="sebeke_")
for i in range(SO.SAKLA + 5):
    if i < 3 or i > SO.SAKLA:                         # dosya her seferinde yazılır: sınırı görmeye yetecek kadar
        SO.kaydet(t + timedelta(minutes=10 * i), {"SEBEKE": {"801": float(i)}}, d)
c("kayıt birikir", len(SE._json_oku(yollar.dosya_icin(SO.DOSYA, d))) == 7)
eski_sakla, SO.SAKLA = SO.SAKLA, 4
SO.kaydet(t + timedelta(days=9), {"SEBEKE": {"801": 9.0}}, d)
SO.SAKLA = eski_sakla
c("yalnız en yeni okumalar tutulur", [x["SEBEKE"]["801"] for x in SE._json_oku(yollar.dosya_icin(SO.DOSYA, d)).values()][-1] == 9.0
  and len(SE._json_oku(yollar.dosya_icin(SO.DOSYA, d))) == 4)


class Istemci:
    def __init__(self, hata=False):
        self.hata, self.giden = hata, []

    def table(self, ad):
        self.ad = ad
        return self

    def upsert(self, satirlar, on_conflict=None, returning=None):
        self.son, self.cakisma = satirlar, on_conflict
        return self

    def execute(self):
        if self.hata:
            raise RuntimeError("relation does not exist")
        self.giden += self.son


c("tablo yokken hata fırlatmaz, okuma bekler", "hata" in SO.gonder(Istemci(True), "maslak", d))
ist = Istemci()
c("bekleyenlerin hepsi gider", SO.gonder(ist, "maslak", d)["satir"] == 4 and ist.ad == "sebeke_kayit")
c("satır: zaman dilimli, sayaç, değerler", re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d0:03[+-]\d\d:\d\d", ist.giden[-1]["zaman"])
  and ist.giden[-1]["sayac"] == "SEBEKE" and ist.giden[-1]["degerler"] == {"801": 9.0}, ist.giden[-1])
c("gönderilen yeniden gitmez", SO.gonder(Istemci(), "maslak", d)["satir"] == 0)
SO.kaydet(t + timedelta(days=9, minutes=10), {"SEBEKE": {"801": 10.0}}, d)
c("yeni okuma tek başına gider", SO.gonder(Istemci(), "maslak", d)["satir"] == 1)
SQLP = os.path.join(BURASI, "..", "..", "veritabani", "degisiklikler", "018_sebeke_kayit.sql")
if os.path.exists(SQLP):                              # acibadem-hvac reposunda veritabani/ yok
    SQL = open(SQLP, encoding="utf-8").read()
    c("SQL: anahtar ve sütunlar gönderimle aynı, tablo kapalı açılır", "PRIMARY KEY (%s)" % ist.cakisma.replace(",", ", ") in SQL
      and all(re.search(r"^  %s\s" % k, SQL, re.M) for k in ist.giden[0]) and "ENABLE ROW LEVEL SECURITY" in SQL)

# ── 4) Bağlantılar ──
oku = lambda a: open(os.path.join(BURASI, a), encoding="utf-8").read()  # noqa: E731
c("data_collector kendi kilidiyle başlatır", "sebeke_okuma.baslat(kilit_al=cihaz_kilidi)" in oku("data_collector.py"))
c("cloud_sync gönderir", "sebeke_okuma.gonder(client, lokasyon_id)" in oku("cloud_sync.py"))
c("lokasyonda ekranı yok", "sebeke_okuma" not in oku("app_portal.py") + oku("main_portal.py"))
c("dosya katmanları", (yollar.katman(SO.DOSYA), yollar.katman(SO.OZET)) == ("veri", "durum"))

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
