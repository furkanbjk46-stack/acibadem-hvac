# -*- coding: utf-8 -*-
"""Analiz sonucu dosyası okunurken yazılsa da yarım görünmez (RPR-2026-1223-001, 29.12.2026)."""
import json
import logging
import os
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
logging.disable(logging.CRITICAL)
import ahu_collector as A                                        # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    gecti, basarisiz = gecti + bool(kosul), basarisiz + (not kosul)
    print("PASS" if kosul else "FAIL", ad, "" if kosul else str(ek)[:300])


d = tempfile.mkdtemp(prefix="analiz_dosyasi_")
yol = os.path.join(d, "sonuc.json")
VERI = {"timestamp": "t", "sonuc": {"recs_table": {"rows": [{"Name": "Santral-%d" % i, "Şiddet": "KRİTİK", "SAT (°C)": 18.5,
                                                             "Aciklama": "x" * 200} for i in range(400)]}}}


def duz_oku(p):
    with open(p, encoding="utf-8") as f:
        return json.load(f)


def oku_yaz(yaz, oku, sn=2.0):
    """Biri yazarken öteki okur → [okuma sayısı, hatalı okuma]."""
    dur, sayac = threading.Event(), [0, 0]

    def okuyucu():
        while not dur.is_set():
            try:
                oku(yol)
                sayac[0] += 1
            except (ValueError, OSError):
                sayac[1] += 1
            time.sleep(0.003)                                     # sahada ekran başına dakikada bir okunur
    A._json_yaz(yol, VERI, indent=2)
    t = threading.Thread(target=okuyucu)
    t.start()
    bitis = time.monotonic() + sn
    while time.monotonic() < bitis:
        yaz()
    dur.set()
    t.join()
    return sayac


def eski_yazim():
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(VERI, f, ensure_ascii=False, indent=2)


c("eski yazım hatayı gerçekten üretiyor (yarım dosya okunuyor)", oku_yaz(eski_yazim, duz_oku)[1] > 0)
s = oku_yaz(lambda: (A._json_yaz(yol, VERI, indent=2), time.sleep(0.002)), A.json_oku)
c("yeni yazım ve okumada hiç hata çıkmaz", s[0] > 20 and s[1] == 0, s)
c("içerik aynı, geçici dosya kalmaz", json.load(open(yol, encoding="utf-8")) == VERI and os.listdir(d) == ["sonuc.json"], os.listdir(d))
if os.name == "nt":
    f = open(yol, encoding="utf-8")                               # biri dosyayı 0,3 sn açık tutuyor
    threading.Timer(0.3, f.close).start()
    A._json_yaz(yol, {"a": 1})
    c("dosya okunuyorsa kısa süre beklenir", json.load(open(yol, encoding="utf-8")) == {"a": 1})
    with open(yol, encoding="utf-8"):                             # hiç bırakılmıyor: analiz çıktıları yine de durmaz
        A._json_yaz(yol, {"a": 2})
    c("dosya bırakılmazsa eskisi gibi doğrudan yazılır", json.load(open(yol, encoding="utf-8")) == {"a": 2}
      and os.listdir(d) == ["sonuc.json"], os.listdir(d))
with open(yol, "w", encoding="utf-8") as f:                      # gerçekten bozuk dosya gizlenmez
    f.write('{"a": ')
try:
    A.json_oku(yol)
    hata = None
except ValueError as e:
    hata = e
c("bozuk dosyanın hatası yine görünür", hata is not None)

# portalın gerçek ucu: analiz art arda yazılırken hep 200 dönmeli
import main_portal as M                                          # noqa: E402
from fastapi.testclient import TestClient                        # noqa: E402
M.AUTO_RESULT_FILE = yol
A._json_yaz(yol, VERI, indent=2)
ist, kodlar = TestClient(M.app), []
s = oku_yaz(lambda: (A._json_yaz(yol, VERI, indent=2), time.sleep(0.005)),
            lambda _: kodlar.append(ist.get("/api/last_auto_analysis").status_code))
c("/api/last_auto_analysis analiz yazılırken de 200 döner", len(kodlar) > 20 and set(kodlar) == {200},
  {k: kodlar.count(k) for k in set(kodlar)})

kaynak = open(A.__file__, encoding="utf-8").read()
c("ekranın okuduğu iki dosya da bu yolla yazılır", "_json_yaz(AHU_RESULTS_FILE" in kaynak
  and "_json_yaz(URETIM_TUKETIM_GECMIS_FILE" in kaynak and 'open(AHU_RESULTS_FILE, "w"' not in kaynak)

print(f"{gecti}/{gecti + basarisiz} PASS")
sys.exit(1 if basarisiz else 0)
