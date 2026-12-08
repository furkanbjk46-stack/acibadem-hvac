# -*- coding: utf-8 -*-
"""tesis_yapisi.py testi: varsayılan (Maslak) düzen, kayıt, hatlar, kurulumda sorma. Ağ gerekmez."""
import json
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import tesis_yapisi as T  # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ek=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("  GEÇTİ " + ad)
    else:
        kaldi += 1
        print("  KALDI %s  %s" % (ad, ek))


def yaz(base, goreli, veri):
    p = os.path.join(base, *goreli.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(veri, f, ensure_ascii=False)


def oku(base, goreli):
    with open(os.path.join(base, *goreli.split("/")), encoding="utf-8") as f:
        return json.load(f)


MASLAK_HAT = [{"ad": "MAS-1", "etiket": "Mas-1", "isitma": "Mas1_Isitma_Temp", "kazan": "Mas1_Kazan_Temp",
               "sogutma": "Mas1_Sogutma_Temp"},
              {"ad": "MAS-2", "etiket": "Mas-2", "isitma": "Mas2_Isitma_Temp", "kazan": "Mas2_Kazan_Temp",
               "sogutma": "Mas2_Sogutma_Temp"}]
kok = tempfile.mkdtemp(prefix="tesis_")
try:
    print("varsayılan (dosya yok)")
    b = os.path.join(kok, "bos")
    os.makedirs(b)
    y = T.yukle(b)
    c("dosya yoksa bugünkü düzen: 4 trafo, 4 kojen, 5 chiller, tek hat",
      (y["trafo"], y["kojen"], y["chiller"], y["hat"], y["tanimli"]) == (4, 4, 5, 1, False), y)

    print("Maslak (2 hat, tesis dosyası yok)")
    m = os.path.join(kok, "maslak")
    yaz(m, "ayar/bacnet_esleme.json", {"noktalar": {"MAS-1 ISITMA SICAKLIK": "Mas1_Isitma_Temp"},
                                       "isitma_hatlari": MASLAK_HAT})
    y = T.yukle(m)
    c("hatlar eşlemeden: 2 hat, adlar Mas-1 / Mas-2", y["hat"] == 2 and y["hat_adlari"] == ["Mas-1", "Mas-2"], y)
    r = T.kaydet(dict(y, trafo=4, kojen=4, chiller=5, kazan=3), m, yeniden_baslat=False)
    es = oku(m, "ayar/bacnet_esleme.json")
    c("aynı hatlarla kayıt: eşleme dosyasına dokunulmaz, noktalar korunur",
      r["yazilan"] == ["ayar/tesis_yapisi.json"] and es["isitma_hatlari"] == MASLAK_HAT
      and es["noktalar"] == {"MAS-1 ISITMA SICAKLIK": "Mas1_Isitma_Temp"}, (r, es))
    c("aynı değerle ikinci kayıt hiçbir şey yazmaz",
      T.kaydet(dict(T.yukle(m)), m, yeniden_baslat=False)["yazilan"] == [])
    r = T.kaydet(dict(T.yukle(m), hat_adlari=["Mas-1", "Mas-2 Yeni"]), m, yeniden_baslat=False)
    h = oku(m, "ayar/bacnet_esleme.json")["isitma_hatlari"]
    c("hat adı değişince sütunlar aynı kalır (geçmiş veri kopmaz)",
      h[1]["isitma"] == "Mas2_Isitma_Temp" and h[1]["etiket"] == "Mas-2 Yeni" and h[0] == MASLAK_HAT[0], h)
    c("değişiklikten önce yedek alınır", r["yedek"] and os.path.exists(os.path.join(r["yedek"], "bacnet_esleme.json")))

    print("yeni lokasyon")
    a = os.path.join(kok, "atasehir")
    os.makedirs(a)
    r = T.kaydet({"trafo": 2, "kojen": 0, "chiller": 3, "kazan": 2, "hat": 2, "hat_adlari": ["ATA-1", "ATA-2"]},
                 a, kullanici="test")
    y = T.yukle(a)
    c("sayılar ve hatlar kaydedilir", (y["trafo"], y["kojen"], y["chiller"], y["kazan"], y["hat"], y["tanimli"])
      == (2, 0, 3, 2, 2, True) and y["hat_adlari"] == ["ATA-1", "ATA-2"], y)
    h = oku(a, "ayar/bacnet_esleme.json")["isitma_hatlari"]
    c("yeni hatlar merkezdeki 2 hat sütunlarını kullanır",
      [x["isitma"] for x in h] == ["Mas1_Isitma_Temp", "Mas2_Isitma_Temp"] and h[0]["ad"] == "ATA-1", h)
    c("kayıt programı yeniden başlatır (köprü hat sütunlarını açılışta okur)",
      os.path.exists(os.path.join(a, "_restart.flag")))
    T.kaydet(dict(T.yukle(a), hat=1, hat_adlari=[]), a, yeniden_baslat=False)
    c("tek hatta dönülünce hat listesi boşalır (tek hat sütunları)",
      oku(a, "ayar/bacnet_esleme.json")["isitma_hatlari"] == [] and T.yukle(a)["hat"] == 1)

    print("doğrulama")
    for ad, yapi in (("trafo 5", {"trafo": 5}), ("eksi kojen", {"kojen": -1}), ("hat 3", {"hat": 3}),
                     ("2 hat ad yok", {"hat": 2, "hat_adlari": ["A", ""]}),
                     ("aynı ad", {"hat": 2, "hat_adlari": ["ata-1", "ATA-1"]})):
        tam = dict({"trafo": 2, "kojen": 1, "chiller": 2, "kazan": 1, "hat": 1, "hat_adlari": []}, **yapi)
        try:
            T.kaydet(tam, a, yeniden_baslat=False)
            c("geçersiz reddedilir: " + ad, False)
        except ValueError:
            c("geçersiz reddedilir: " + ad, True)

    print("kurulumda sorma")
    k = os.path.join(kok, "kurulum")
    os.makedirs(k)
    cevap = iter(["9", "2", "1", "4", "2", "2", "KOZ-1", "KOZ-2"])
    T.sor(k, _girdi=lambda _m: next(cevap))
    y = T.yukle(k)
    c("geçersiz cevap yeniden sorulur, sonra kaydedilir",
      (y["trafo"], y["kojen"], y["chiller"], y["kazan"], y["hat"]) == (2, 1, 4, 2, 2)
      and y["hat_adlari"] == ["KOZ-1", "KOZ-2"], y)
    c("kurulumda yeniden başlatma işareti bırakılmaz", not os.path.exists(os.path.join(k, "_restart.flag")))
finally:
    shutil.rmtree(kok, ignore_errors=True)

print("\n%d/%d PASS" % (gecti, gecti + kaldi))
sys.exit(1 if kaldi else 0)
