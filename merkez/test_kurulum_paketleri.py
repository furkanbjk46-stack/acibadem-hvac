#!/usr/bin/env python3
"""kurulum_paketleri.py testi (Ayarlar > Güncellemeler > Kurulum Paketi listesi). Ağ gerekmez."""
import os
import sys
import tempfile
import time
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import kurulum_paketleri as K  # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ek=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("  ✓ " + ad)
    else:
        kaldi += 1
        print("  ✗ %s  %s" % (ad, ek))


def zip_yaz(yol, bilgi=True):
    with zipfile.ZipFile(yol, "w") as z:
        if bilgi:
            z.writestr("PAKET_BILGI.txt", "Lokasyon kurulum paketi\n  lokasyon: atasehir\n  sürüm: 14.17+d727f04\n"
                                          "  hazırlandı: 08.12.2026 10:00\n  program dosyası: 120\n")
        z.writestr("KURULUM.bat", "@echo off\n")


print("klasör yok")
c("ulaşılamayan klasör → None", K.listele(os.path.join(tempfile.gettempdir(), "yok_kurulum_xyz")) is None)

with tempfile.TemporaryDirectory() as d:
    print("boş klasör")
    c("boş liste", K.listele(d) == [])

    eski = os.path.join(d, "paket_maslak.zip")
    zip_yaz(eski, bilgi=False)
    os.utime(eski, (time.time() - 86400, time.time() - 86400))
    yeni = os.path.join(d, "paket_atasehir.zip")
    zip_yaz(yeni)
    ozet = "a" * 64
    with open(yeni + ".sha256", "w", encoding="ascii") as f:
        f.write("%s *paket_atasehir.zip\n" % ozet)
    open(os.path.join(d, "notlar.txt"), "w").close()
    open(os.path.join(d, "kotu ad;rm.zip"), "w").close()
    open(os.path.join(d, "bozuk.zip"), "w").close()

    L = K.listele(d)
    adlar = [p["ad"] for p in L]
    print("liste")
    c("yalnız güvenli adlı zip'ler", set(adlar) == {"paket_atasehir.zip", "paket_maslak.zip", "bozuk.zip"}, adlar)
    c("en yeni önce", adlar[-1] == "paket_maslak.zip", adlar)
    p = next(x for x in L if x["ad"] == "paket_atasehir.zip")
    c("indirme adresi", p["adres"] == "/canliizleme-kurulum/paket_atasehir.zip", p["adres"])
    c("PAKET_BILGI: sürüm", p["surum"] == "14.17+d727f04", p)
    c("PAKET_BILGI: lokasyon", p["lokasyon"] == "atasehir", p)
    c("SHA-256 okunur", p["sha256"] == ozet, p["sha256"])
    c("tarih gg.aa.yyyy", len(p["tarih"]) == 16 and p["tarih"][2] == "." and p["tarih"][5] == ".", p["tarih"])
    m = next(x for x in L if x["ad"] == "paket_maslak.zip")
    c("bilgisiz paket: alanlar boş, hata yok", m["surum"] == "" and m["sha256"] == "", m)
    b = next(x for x in L if x["ad"] == "bozuk.zip")
    c("bozuk zip listelenir, çökmez", b["surum"] == "", b)

print("\n%d geçti, %d kaldı" % (gecti, kaldi))
sys.exit(1 if kaldi else 0)
