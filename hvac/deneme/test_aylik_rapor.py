# -*- coding: utf-8 -*-
"""Aylık birleşik raporun otomatik üretimi: takvim, tekrar deneme, gönderim, bulgu listesi. Ağ gerekmez."""
import base64
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import pandas as pd  # noqa: E402

import aylik_rapor as A  # noqa: E402
from kural_tanimlari import TASARRUF  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, " ", str(ek)[:400])


# ── takvim ──
var, yok = (lambda y, a: True), (lambda y, a: False)
z = datetime
c("ayın 1'i 09:00'dan önce üretilmez", A.uretilecek(z(2027, 1, 1, 8, 59), {}, var) is None)
c("ayın 1'i 09:00'da önceki ay", A.uretilecek(z(2027, 1, 1, 9, 0), {}, var) == (2026, 12))
c("son günün kaydı yoksa 12:00'ye kadar bekler", A.uretilecek(z(2027, 1, 1, 11, 59), {}, yok) is None)
c("12:00'den sonra eldeki veriyle", A.uretilecek(z(2027, 1, 1, 12, 0), {}, yok) == (2026, 12))
c("PC kapalıysa sonra telafi eder", A.uretilecek(z(2027, 1, 14, 3, 0), {"donem": "2026-11", "uretildi": "x"}, var) == (2026, 12))
c("üretilen ay yeniden üretilmez", A.uretilecek(z(2027, 1, 14), {"donem": "2026-12", "uretildi": "x"}, var) is None)
c("kaydı olmayan ay yeniden denenmez", A.uretilecek(z(2027, 1, 14), {"donem": "2026-12", "veri_yok": True}, var) is None)
d = {"donem": "2026-12", "deneme": 1, "son_deneme": "2027-01-01T09:00:00"}
c("hatadan sonra 60 dk beklenir", A.uretilecek(z(2027, 1, 1, 9, 59), d, var) is None)
c("60 dk sonra yeniden denenir", A.uretilecek(z(2027, 1, 1, 10, 0), d, var) == (2026, 12))
c("5 denemeden sonra bırakılır", A.uretilecek(z(2027, 1, 2), dict(d, deneme=5), var) is None)
c("mart 1'i şubat raporu", A.uretilecek(z(2028, 3, 1, 9), {}, var) == (2028, 2))


# ── tur: üretim + gönderim ──
class Istemci:
    def __init__(self, hata=None):
        self.hata, self.giden = hata, []

    def table(self, ad):
        self.ad = ad
        return self

    def upsert(self, satir, on_conflict=None, returning=None):
        self.bekleyen = (self.ad, satir, on_conflict, returning)
        return self

    def execute(self):
        if self.hata:
            raise RuntimeError(self.hata)
        self.giden.append(self.bekleyen)


kok = tempfile.mkdtemp(prefix="aylik_test_")
try:
    def uretici(yil, ay):
        pdf, js = A.dosyalar(yil, ay, kok)
        A._yaz(pdf, b"%PDF-deneme")
        A._yaz(js, json.dumps({"uretim": "2027-01-01T09:05:00+03:00", "surum": "14.52", "maddeler": []}).encode())
        return 0, "tamam"

    simdi = z(2027, 1, 1, 12, 5)
    c("başarısız üretim gönderilmez", A.tur(Istemci(), "maslak", simdi, lambda y, a: (1, "hata metni"), kok) == [])
    c("hata ve deneme sayısı kaydedilir", (A.durum_oku(kok)["deneme"], A.durum_oku(kok)["hata"]) == (1, "hata metni"))
    c("istisna da deneme sayılır", A.tur(Istemci(), "maslak", z(2027, 1, 1, 13, 6), lambda y, a: 1 / 0, kok) == []
      and A.durum_oku(kok)["deneme"] == 2)
    kopuk = Istemci("ağ yok")
    c("ağ yokken üretilir, gönderim bekler", A.tur(kopuk, "maslak", z(2027, 1, 1, 14, 7), uretici, kok) == ["uretildi"]
      and A.durum_oku(kok)["gonderim_hatasi"])
    acik = Istemci()
    c("sonraki turda yalnız gönderilir", A.tur(acik, "maslak", z(2027, 1, 1, 14, 17), lambda y, a: 1 / 0, kok) == ["gonderildi"])
    tablo, satir, cakisma, donus = acik.giden[0]
    c("satır biçimi", (tablo, satir["lokasyon_id"], satir["donem"], cakisma, donus)
      == ("aylik_raporlar", "maslak", "2026-12-01", "lokasyon_id,donem", "minimal"))
    c("PDF base64", base64.b64decode(satir["pdf_b64"]) == b"%PDF-deneme" and satir["surum"] == "14.52")
    c("gönderilen yeniden gönderilmez", A.tur(acik, "maslak", z(2027, 1, 5), uretici, kok) == [] and len(acik.giden) == 1)
    c("bağlantı yoksa üretir ama göndermez", A.tur(None, "maslak", z(2027, 2, 1, 12, 1), uretici, kok) == ["uretildi"])
    A.durum_yaz({}, kok)
    c("kaydı olmayan ay: veri_yok", A.tur(acik, "yeni", z(2027, 2, 1, 12, 1), lambda y, a: (3, ""), kok) == []
      and A.durum_oku(kok)["veri_yok"])
finally:
    shutil.rmtree(kok, ignore_errors=True)

# ── kural kapsamı: yeni tasarruf kuralı eklenince takip de tanımlanmalı ──
c("her tasarruf kuralının girdisi tanımlı", set(TASARRUF) == set(A.GIRDI), set(TASARRUF) ^ set(A.GIRDI))
c("değeri tanımlı kurallar var olan kurallar", set(A.DEGER) <= set(TASARRUF), set(A.DEGER) - set(TASARRUF))

# ── bulgu listesi ──
on = [{"rule_id": "CHILLER_YUK_DUSUK", "severity": "INFO", "name": "Chiller Yükü Düşük",
       "message": "Yük düşük.\nÖNERİ: Birini kapatın.", "data": {"gun": 3}},
      {"rule_id": "CHILLER_SET_DIS_HAVA", "severity": "WARNING", "name": "Set", "message": "Set farkı.", "data": {"fark": 0.5}},
      {"rule_id": "EFFICIENCY_INDEX_DROP", "severity": "CRITICAL", "name": "Verimlilik",
       "message": "⚠️ Kayıp!\n\n🔍 OLASI SEBEPLER VE ÖNERİLER:\n1. Bakın", "data": {"index_change": 6}}]
al = {"bulgular": [{"kod": "SET_DIS_HAVA", "baslik": "Set değişmiyor", "kanit": "Bant ortalamaları", "oneri": "Seti yükseltin",
                    "kayit_durum": "Ölçüldü"},
                   {"kod": "ES_ZAMANLI_ISITMA_SOGUTMA", "baslik": "Eş zamanlı", "kanit": "k", "oneri": "o"}],
      "alt_bulgular": [], "ay_gun": {"ES_ZAMANLI_ISITMA_SOGUTMA": 0}}
m = {x["konu"]: x for x in A.maddeler(on, al, [{"kod": "SU_EKSIK", "onem": "dusuk", "baslik": "Su", "metin": "eksik"},
                                                   {"kod": None, "metin": "yalnız not"}])}
c("öneri mesajdan ayrılır", (m["CHILLER_YUK_DUSUK"]["kanit"], m["CHILLER_YUK_DUSUK"]["oneri"]) == ("Yük düşük.", "Birini kapatın."))
c("simgeler temizlenir", (m["EFFICIENCY_INDEX_DROP"]["kanit"], m["EFFICIENCY_INDEX_DROP"]["oneri"]) == ("Kayıp!", "1. Bakın"),
  m["EFFICIENCY_INDEX_DROP"])
c("aynı konu tek madde", m["SET_DIS_HAVA"]["kanit"] == "Set farkı.\nBant ortalamaları"
  and m["SET_DIS_HAVA"]["oneri"] == "Seti yükseltin" and m["SET_DIS_HAVA"]["deger"]["deger"] == 0.5, m["SET_DIS_HAVA"])
c("bu ay hiç görülmeyen pencere bulgusu alınmaz", "ES_ZAMANLI_ISITMA_SOGUTMA" not in m)
c("yalnız not olan satır madde değil", set(m) == {"CHILLER_YUK_DUSUK", "SET_DIS_HAVA", "EFFICIENCY_INDEX_DROP", "SU_EKSIK"}, set(m))
c("önem sırası", [x["onem"] for x in A.maddeler(on, None, [])] == ["yuksek", "orta", "dusuk"])

# ── ölçülebilen konular ──
g = pd.DataFrame({"Su_Tuketimi_m3": [0.0] * 25, "Kazan_Dogalgaz_m3": [5.0] * 25})
r = {"veri": {"days_with_data": 25, "summary": {"total_critical_issues": 0}},
     "kiyas": {"comparisons": {"total_hospital_consumption": {"current": 5, "previous": 4}}}, "chiller": None}
o = A.olculen_konular(r, g, {"olculen": ["SU_ARTISI_PAZAR", "ES_ZAMANLI_ISITMA_SOGUTMA"]}, ["SU_EKSIK"])
c("girdisi olan kural ölçülür", "TOTAL_CONSUMPTION_INCREASE" in o and "SU_EKSIK" in o, o)
c("değeri 0 olan sayım da ölçümdür", "HIGH_CRITICAL_COUNT" in o)
c("girdisi olmayan ölçülemez", not {"CHILLER_YUK_DUSUK", "MCC_SPIKE", "MAS_IMBALANCE"} & set(o), o)
c("sayacı boş alışkanlık ölçülemez", "SU_ARTISI_PAZAR" not in o and "ES_ZAMANLI_ISITMA_SOGUTMA" in o, o)
r["veri"]["days_with_data"] = 19
c("20 günden az veride hiçbir konu ölçülmüş sayılmaz", A.olculen_konular(r, g, {}, ["SU_EKSIK"]) == [])

# ── bağlantılar ──
cs = open(os.path.join(BURASI, "cloud_sync.py"), encoding="utf-8").read()
c("arka plan döngüsü bağlı", "_aylik_rapor_loop" in cs and "aylik_rapor" in cs)

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
