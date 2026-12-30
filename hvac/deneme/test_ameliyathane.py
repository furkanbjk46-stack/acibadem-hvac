# -*- coding: utf-8 -*-
"""Ameliyathane: panel tabloları, okuma, 17 kural, kaynak ayrımı, durum kaydı ve santral analizinden ayrılığı.
Çalıştırma: python test_ameliyathane.py   (ağ yok, geçici klasör)"""
import asyncio
import json
import os
import shutil
import sys
import tempfile
from datetime import datetime, timedelta

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import ameliyathane as A  # noqa: E402
import donanim as D  # noqa: E402
from kural_tanimlari import ESIKLER, KURALLAR, SABIT  # noqa: E402

GECEN = KALAN = 0


def c(ad, kosul, ek=""):
    global GECEN, KALAN
    GECEN, KALAN = GECEN + bool(kosul), KALAN + (not kosul)
    print(("PASS " if kosul else "FAIL ") + ad + ("" if kosul else "  → %s" % (ek,)))


T0 = datetime(2027, 1, 4, 10, 0)
IYI = {A.SET: 20, A.SICAKLIK: 20.3, A.NEM: 45, A.UFLEME: 3200, A.EMIS: 2000, A.BASINC: 10, A.BASINC_SET: 10, A.KULLANIM: 1}
ST = {("B", "S1"): {"sat": 14.0, "vana": 50.0, "alt": 13.0}}


def satir(ad, santral="S1", sinir=None, **d):
    v = dict(IYI, **{getattr(A, k): x for k, x in d.items()})
    return {"Type": "Ameliyathane", "Name": ad, "Location": "B", "AML": {"santral": santral, "sinir": sinir or {}, "deger": v}}


def kos(satirlar, kac=2, durum=None, st=ST, dk=15, t0=T0, cfg=None, oyna=True):
    """Aynı satırları üst üste `kac` okur; değerler milim oynar ki takılı sayılmasın."""
    for i in range(kac):
        l = json.loads(json.dumps(satirlar))
        for r in l:
            for t in (A.SICAKLIK, A.NEM, A.UFLEME, A.EMIS, A.BASINC):
                v = r["AML"]["deger"].get(t)
                if oyna and v not in (None, 0):
                    r["AML"]["deger"][t] = v + (i % 2) * 0.001
        s, durum = A.degerlendir(l, st, durum, t0 + timedelta(minutes=dk * i), dict(ESIKLER, **(cfg or {})), SABIT, KURALLAR)
    return {(r["AML"]["tur"], r["Name"]): r for r in s}, durum


def tek(kac=2, **d):
    return kos([satir("A1", **d)], kac)[0][("salon", "A1")]


# ── kurallar tek tek ──
r = tek()
c("normal salon: NORMAL, skor 0", (r["Rule"], r["Severity"], r["Score"]) == ("NORMAL", "OPTIMAL", 0), r)
for ad, d, kural, onem in (
        ("üfleme debisi düşük", {"UFLEME": 2900}, "AML_UFLEME_DEBISI_DUSUK", "WARNING"),
        ("üfleme debisi yüksek", {"UFLEME": 3600}, "AML_UFLEME_DEBISI_YUKSEK", "WARNING"),
        ("emiş debisi yüksek", {"EMIS": 2600}, "AML_EMIS_DEBISI_YUKSEK", "WARNING"),
        ("emiş debisi düşük", {"EMIS": 1400}, "AML_EMIS_DEBISI_DUSUK", "WARNING"),
        ("basınç ters", {"BASINC": -1}, "AML_BASINC_TERS", "CRITICAL"),
        ("basınç sıfır da ters", {"BASINC": 0}, "AML_BASINC_TERS", "CRITICAL"),
        ("basınç düşük", {"BASINC": 4}, "AML_BASINC_DUSUK", "CRITICAL"),
        ("basınç yüksek", {"BASINC": 16}, "AML_BASINC_YUKSEK", "WARNING"),
        ("nem yüksek", {"NEM": 61}, "AML_NEM_YUKSEK", "WARNING"),
        ("nem düşük", {"NEM": 29}, "AML_NEM_DUSUK", "WARNING"),
        ("sıcaklık uyarısı (soğuk)", {"SICAKLIK": 18.9}, "AML_SICAKLIK_UYARISI", "WARNING"),
        ("sıcaklık kritik (soğuk)", {"SICAKLIK": 18.4}, "AML_SICAKLIK_KRITIK", "CRITICAL")):
    r1, r2 = tek(1, **d), tek(2, **d)
    c(ad + ": tek okumada alarm yok, ikinci okumada %s" % kural,
      r1["Rule"] == "NORMAL" and "2 okumada" in r1["Reason"] and (r2["Rule"], r2["Severity"]) == (kural, onem)
      and r2["Score"] == KURALLAR[kural]["score"], (r1["Rule"], r2["Rule"], r2["Severity"]))
for ad, d in (("üfleme", {"UFLEME": 3000}), ("üfleme üst", {"UFLEME": 3500}), ("emiş", {"EMIS": 1500}), ("basınç", {"BASINC": 5}),
              ("basınç üst", {"BASINC": 15}), ("nem", {"NEM": 30}), ("nem üst", {"NEM": 60}), ("sıcaklık 0,9", {"SICAKLIK": 20.9})):
    c("tam sınır normaldir: " + ad, kos([satir("A1", **d)], 3, oyna=False)[0][("salon", "A1")]["Rule"] == "NORMAL")
r = tek(1, NEM=None)
c("okunamayan nokta hemen bildirilir", r["Rule"] == "AML_VERI_HATASI" and "Salon Nemi" in r["Reason"], r["Reason"])
r = tek(1, SICAKLIK=55)
c("olamayacak değer hemen: sensör arızalı, sıcaklık kuralı çalışmaz", r["Rule"] == "AML_SENSOR_ARIZALI" and "55" in r["Reason"], r)
c("eksi debi ölçüm hatasıdır", tek(1, EMIS=-50)["Rule"] == "AML_SENSOR_ARIZALI")
s, _ = kos([satir("A1")], 26, oyna=False)
c("6 saatten uzun hiç değişmeyen değer: takılı sensör", s[("salon", "A1")]["Rule"] == "AML_SENSOR_ARIZALI"
  and "hiç değişmiyor" in s[("salon", "A1")]["Reason"], s[("salon", "A1")]["Reason"])
s, _ = kos([satir("A1")], 20, oyna=False)
c("6 saat dolmadan takılı sayılmaz", s[("salon", "A1")]["Rule"] == "NORMAL")
s, _ = kos([satir("A1", UFLEME=0, EMIS=0, KULLANIM=0)], 40, oyna=False)
c("kapalı VAV'ın 0 debisi takılı sensör sayılmaz", "Debisi" not in s[("salon", "A1")]["Reason"], s[("salon", "A1")]["Reason"])

# ── boş salon, bekleme, süreklilik ──
r = tek(3, KULLANIM=0, BASINC=-5, NEM=80, UFLEME=500)
c("boş salonda kurallar susar", (r["Rule"], r["Status"], r["Severity"]) == ("STANDBY", "STANDBY", "OPTIMAL") and r["Action"] == "Salon boş", r)
c("boş salonda okunamayan nokta yine bildirilir", tek(1, KULLANIM=0, NEM=None)["Rule"] == "AML_VERI_HATASI")
r = tek(2, KULLANIM=None, NEM=70)
c("kullanım okunamazsa salon dolu sayılır, kuralları çalışır", "Nemi Yüksek" in r["Action"] and "Verisi Eksik" in r["Action"], r["Action"])
s, d = kos([satir("A1", KULLANIM=0)], 1)
s, d2 = kos([satir("A1", KULLANIM=0)], 1, d, t0=T0 + timedelta(days=3))
c("3 gün boş: bilgi satırı, ekranda gri", s[("salon", "A1")]["Rule"] == "AML_SUREKLI_BOS" and s[("salon", "A1")]["Status"] == "STANDBY"
  and s[("salon", "A1")]["Severity"] == "OPTIMAL", s)
s, d3 = kos([satir("A1", KULLANIM=1)], 1, d2, t0=T0 + timedelta(days=3, minutes=15))
s, _ = kos([satir("A1", KULLANIM=0)], 1, d3, t0=T0 + timedelta(days=3, minutes=30))
c("arada bir kez dolu görünürse gün sayımı baştan", s[("salon", "A1")]["Rule"] == "STANDBY")
_, d = kos([satir("A1")], 1)
s, d = kos([satir("A1", SET=17)], 3, d, t0=T0 + timedelta(minutes=15))
c("set değişince 60 dk sıcaklık kuralı bekler", s[("salon", "A1")]["Rule"] == "NORMAL" and "bekliyor" in s[("salon", "A1")]["Reason"], s)
s, _ = kos([satir("A1", SET=17)], 3, d, t0=T0 + timedelta(minutes=75))
c("60 dk geçince alarm verir", s[("salon", "A1")]["Rule"] == "AML_SICAKLIK_KRITIK", s[("salon", "A1")]["Rule"])
_, d = kos([satir("A1", KULLANIM=0)], 1)
s, _ = kos([satir("A1", SICAKLIK=24)], 3, d, t0=T0 + timedelta(minutes=15))
c("salon yeni kullanıma geçtiyse sıcaklık kuralı bekler", s[("salon", "A1")]["Rule"] == "NORMAL")
_, d = kos([satir("A1", NEM=70)], 1)
s, _ = kos([satir("A1", NEM=70)], 1, d, t0=T0 + timedelta(hours=3))
c("okuma 60 dakikadan uzun kesildiyse üst üste sayımı baştan", s[("salon", "A1")]["Rule"] == "NORMAL")

# ── negatif salon ──
n = {"BASINC_SET": -10, "UFLEME": 2000, "EMIS": 3500}
c("negatif salonda −10 Pa normal, debi sınırı uygulanmaz", tek(2, BASINC=-10, **n)["Rule"] == "NORMAL")
c("negatif salon pozitife dönmüş: ters", tek(2, BASINC=1, **n)["Rule"] == "AML_BASINC_TERS")
r = tek(2, BASINC=-3, BASINC_SET=-10, UFLEME=2500, EMIS=2400)
c("negatif zayıf ve emiş üflemeden az: neden emiş yetersiz", r["Rule"] == "AML_BASINC_DUSUK" and "emiş yetersiz" in r["Reason"], r["Reason"])
c("negatif fazla güçlü", tek(2, BASINC=-16, **n)["Rule"] == "AML_BASINC_YUKSEK")
r = tek(2, BASINC=-3, BASINC_SET=None, UFLEME=2000)
c("basınç seti okunamıyorsa yön bilinmez: basınç ve debi kuralı durur", r["Rule"] == "AML_VERI_HATASI" and "durdu" in r["Reason"]
  and " · " not in r["Action"], r)
x = satir("A1", BASINC=4); del x["AML"]["deger"][A.BASINC_SET]
c("basınç seti hiç tanımlı değilse salon pozitiftir, veri hatası vermez", kos([x])[0][("salon", "A1")]["Rule"] == "AML_BASINC_DUSUK")

# ── tek alarm: neden üstteki kuraldan, önem en ağırından ──
r = tek(2, BASINC=3, UFLEME=2500)
c("üfleme düşük + basınç düşük: neden üfleme, önem Kritik 9", (r["Rule"], r["Severity"], r["Score"]) == ("AML_UFLEME_DEBISI_DUSUK", "CRITICAL", 9)
  and r["Action"] == "KRİTİK: Fark Basınç Düşük · Üfleme Debisi Düşük", (r["Rule"], r["Action"]))
c("emiş yüksek + basınç düşük: neden emiş", tek(2, BASINC=3, EMIS=2800)["Rule"] == "AML_EMIS_DEBISI_YUKSEK")
r = tek(2, BASINC=3, UFLEME=3800)
c("fazla üfleme düşük basıncın nedeni sayılmaz", r["Rule"] == "AML_BASINC_DUSUK" and "Üfleme Debisi Yüksek" in r["Action"], r["Action"])
r = tek(2, BASINC=-2, NEM=None)
c("ölçülmüş kritik bulgu veri uyarısının önüne geçer", r["Rule"] == "AML_BASINC_TERS" and "Salon Nemi" in r["Reason"], r)

# ── salona özel sınır ──
s, _ = kos([satir("A1", UFLEME=2300, sinir={"ufleme_min": 2000, "ufleme_max": 2500}), satir("A2", UFLEME=2300)])
c("salona özel debi sınırı yalnız o salonda geçerli", s[("salon", "A1")]["Rule"] == "NORMAL" and s[("salon", "A2")]["Rule"] == "AML_UFLEME_DEBISI_DUSUK")
s, _ = kos([satir("A1", UFLEME=2300)], cfg={"AML_UFLEME_DEBI_MIN": 2200})
c("genel sınır Ayarlar'dan değişir", s[("salon", "A1")]["Rule"] == "NORMAL")

# ── kaynak ayrımı ──
s, _ = kos([satir("A1", SICAKLIK=22), satir("A2", SICAKLIK=21.8)])
g = s.get(("santral", "S1"))
c("iki salon da sıcak: santral satırı açılır", g and g["Rule"] == "SALONU_KARSILAMIYOR" and s[("salon", "A1")]["AML"]["kaynak"] == "Santral", s.keys())
c("gereken hava en sıkışık salondan: 20 − (22 − 14) = 12 °C, alt sınırın altında", g["AML"]["gereken"] == 12 and "alt sınırından" in g["Reason"], g["Reason"])
s, _ = kos([satir("A1", SICAKLIK=22), satir("A2", SICAKLIK=21.8)], st={("B", "S1"): {"sat": 17.0, "vana": 97.0, "alt": 13.0}})
c("santral vanası tam açıksa kapasite yetmiyor", "kapasite yetmiyor" in s[("santral", "S1")]["Reason"], s[("santral", "S1")]["Reason"])
s, _ = kos([satir("A1", SICAKLIK=22), satir("A2", SICAKLIK=21.8)], st={("B", "S1"): {"sat": 17.0, "vana": 50.0, "alt": 13.0}})
c("vana kısıksa üfleme seti düşürülebilir", "düşürülebilir" in s[("santral", "S1")]["Reason"])
s, _ = kos([satir("A1", SICAKLIK=21.2, UFLEME=2700), satir("A2")])
c("yalnız biri sıcak, debi en çoka çıkınca set tutuyor: kaynak salon, santral satırı yok",
  s[("salon", "A1")]["AML"]["kaynak"] == "Salon" and ("santral", "S1") not in s and "ısıtıcı" in s[("salon", "A1")]["Reason"], s)
s, _ = kos([satir("A1", SICAKLIK=22, UFLEME=3450), satir("A2")])
c("yalnız biri sıcak, debi zaten yüksek: salon + santral", s[("salon", "A1")]["AML"]["kaynak"] == "Salon + Santral"
  and "son ısıtıcı" in s[("santral", "S1")]["Reason"], s.keys())
s, _ = kos([satir("A1", SICAKLIK=22), satir("A2", SICAKLIK=22, KULLANIM=0)])
c("boş salon karşılaştırmaya girmez", "hepsi sıcak" not in s[("salon", "A1")]["Reason"])
s, _ = kos([satir("A1", SICAKLIK=22)], st={})
c("santral üflemesi yoksa santral suçlanmaz, notu yazılır", ("santral", "S1") not in s and "okunamadığı" in s[("salon", "A1")]["Reason"], s)
s, _ = kos([satir("A1", SICAKLIK=18)])
c("soğuk salon: kaynak salon", s[("salon", "A1")]["AML"]["kaynak"] == "Salon" and ("santral", "S1") not in s)
s, _ = kos([satir("A1", UFLEME=2500), satir("A2", UFLEME=2600)])
c("iki salonun da debisi düşük: santral yetmiyor", s[("santral", "S1")]["Rule"] == "SALON_DEBILERI_YETERSIZ" and "santral kaynaklı" in s[("salon", "A1")]["Reason"])
s, _ = kos([satir("A1", UFLEME=2500), satir("A2")])
c("yalnız birinin debisi düşük: santral satırı yok", ("santral", "S1") not in s)
s, _ = kos([satir("A1", NEM=65), satir("A2", NEM=66)])
c("iki salonun da nemi yüksek: santral", s[("santral", "S1")]["Rule"] == "SALON_NEMI_TUTMUYOR")
s, _ = kos([satir("A1", NEM=65), satir("A2", NEM=25)])
c("nem ters yönlerdeyse santrale yazılmaz", ("santral", "S1") not in s)
s, _ = kos([satir("A1", NEM=65), dict(satir("A2", NEM=66), Location="C")])
c("aynı adlı santral başka binadaysa karışmaz", not any(k[0] == "santral" for k in s))
_, d = kos([satir("A1"), satir("A2")], 1)
_, d = kos([satir("A1")], 1, d)
c("listeden çıkarılan salonun durum kaydı silinir", list(d) == ["B|A1"], list(d))
c("her kuralın tanımı Excel'den geliyor", all(k in KURALLAR for k in A.SIRA + A.SANTRAL_SIRA) and len(A.SIRA + A.SANTRAL_SIRA) == 17)

# ── okuma ──
def nokta(salon, tip, mac="0x01", inst=1):
    return {"ahu_adi": salon, "lokasyon": "B", "nokta_tipi": tip, "gateway_ip": "10.0.0.1", "dnet": 1, "mac_hex": mac, "obj_type": 0, "obj_inst": inst}


cagri, zaman = [], [0.0]


def sahte(ip, dn, mac, ot, oi):
    cagri.append((mac, oi))
    zaman[0] += 30 if mac == "0x01" else 0.1               # susan cihaz 30 sn bekletir
    return None if mac == "0x01" else 0.0 if oi == 1 else 5.0


iki = [nokta("A1", t, "0x01", i) for i, t in enumerate(A.NOKTA_TIPLERI)] + [nokta("A2", t, "0x02", i) for i, t in enumerate(A.NOKTA_TIPLERI)]
o = A.oku(iki, sahte, saat=lambda: zaman[0])
c("susan cihazın kalan noktaları beklenmez", sum(m == "0x01" for m, _ in cagri) == A.CIHAZ_KAYIP, cagri)
c("susan cihaz öbürünü etkilemez", o[("A2", "B")][A.NEM] == 5.0 and set(o[("A1", "B")].values()) == {None})
c("0 °C sıcaklık sensör arızasıdır (santraldeki gibi)", o[("A2", "B")][A.SICAKLIK] is None)
o2 = A.oku([nokta("A1", t, "0x03", i) for i, t in enumerate(A.NOKTA_TIPLERI)], lambda ip, dn, mac, ot, oi: None if oi < 4 else 5.0)
c("hemen hata dönen yanlış adresler aynı cihazdaki öbür noktaları durdurmaz", sum(v is not None for v in o2[("A1", "B")].values()) == 4, o2)
sira = iter([None, 1.0, 1.0, 7.0])
o = A.oku([nokta("A1", A.NEM), nokta("A1", A.EMIS), nokta("A1", A.BASINC)], lambda *a: next(sira))
c("cevabı kaçan nokta bir kez daha okunur", o[("A1", "B")] == {A.NEM: 7.0, A.EMIS: 1.0, A.BASINC: 1.0}, o)
saat = iter(range(0, 5000, 100))
n_ok = []
A.oku([nokta("A1", A.NEM, "0x%02x" % i) for i in range(20)], lambda *a: n_ok.append(1) or 1.0, sure=240, saat=lambda: next(saat))
c("süre dolunca okuma durur", len(n_ok) < 5, len(n_ok))

# ── panel: Excel gidiş dönüş, denetim, kayıt ──
kok = tempfile.mkdtemp(prefix="aml_")
try:
    os.makedirs(os.path.join(kok, "ayar"))
    ahu = [{"ahu_adi": "S1", "lokasyon": "B", "nokta_tipi": "SAT (°C)", "gateway_ip": "10.0.0.1", "dnet": 1, "mac_hex": "0x0A", "obj_type": 0, "obj_inst": 1}]
    np = os.path.join(kok, "ayar", "bacnet_noktalari.json")
    json.dump(ahu, open(np, "w", encoding="utf-8"))
    veri = {"salon": [dict({a: None for a in D.SALON_SUTUN}, Bina="B", Salon="A%d" % i, Santral="S1") for i in (1, 2)],
            "salon_nokta": [{"Bina": "B", "Salon": "A%d" % i, "Nokta Tipi": t, "Gateway IP": "10.0.0.2", "Network (DNET)": 10,
                             "MAC (DADR)": "0x0102", "Object Type": 2, "Object Instance": i * 10 + j} for i in (1, 2) for j, t in enumerate(A.NOKTA_TIPLERI)]}
    veri["salon"][0]["Üfleme En Az"] = 2000.0
    x = D.excel_yaz(veri, "Deneme", kok)
    g = D.excel_oku(x)
    c("Excel'e yazılan iki tablo aynen okunur", g["salon"] == veri["salon"] and sorted(map(str, g["salon_nokta"])) == sorted(map(str, veri["salon_nokta"])),
      (g["salon"][:1], g["salon_nokta"][:1]))
    h, u = D.dogrula(veri, kok)
    c("geçerli liste hatasız, uyarısız", not h and not u, (h, u))
    D.kaydet(veri, kok, yeniden_baslat=False)
    son = json.load(open(np, encoding="utf-8"))
    c("salon noktaları santral noktalarına dokunmadan aynı dosyaya eklenir", son[:1] == ahu and len(son) == 17, len(son))
    m = D.mevcut(kok)
    c("kayıttan geri okununca tablolar ayrı", len(m["ahu"]) == 1 and len(m["salon_nokta"]) == 16 and m["salon"][0]["Üfleme En Az"] == 2000, m["salon"][:1])
    D.kaydet({"ahu": [dict(m["ahu"][0], **{"Object Instance": 5})]}, kok, yeniden_baslat=False)
    son = json.load(open(np, encoding="utf-8"))
    c("yalnız santral listesi değişince salonlar kalır", len(son) == 17 and son[0]["obj_inst"] == 5)
    for ad, deg, metin in (("salonu tanımsız nokta", {"salon": veri["salon"][:1]}, "Ameliyathaneler tablosunda yok"),
                           ("aynı salon iki kez", {"salon": veri["salon"] + veri["salon"][:1]}, "aynı salon"),
                           ("en az > en çok", {"salon": [dict(veri["salon"][0], **{"Üfleme En Çok": 1500.0}), veri["salon"][1]]}, "küçük olmalı"),
                           ("santrali boş", {"salon": [dict(veri["salon"][0], Santral=None), veri["salon"][1]]}, "Santral boş")):
        h, _ = D.dogrula(dict(veri, **deg), kok)
        c("hata: " + ad, any(metin in z for z in h), h)
    _, u = D.dogrula(dict(veri, salon=[dict(veri["salon"][0], Santral="S9"), veri["salon"][1]], salon_nokta=[
        z for z in veri["salon_nokta"] if z["Nokta Tipi"] != A.KULLANIM or z["Salon"] != "A1"]), kok)
    c("uyarı: olmayan santral ve eksik kullanım noktası", any("S9" in z for z in u) and any("hep kullanımda" in z for z in u), u)

    # ── okuma turu: santral ve salon noktaları ayrılır ──
    import ahu_collector as ac
    ac.BASE_DIR, eski_nd = kok, ac._nokta_dosyasi
    ac._nokta_dosyasi = lambda: np
    ac._bacnet_oku = lambda *a: 12.0
    c("santral okuması salon noktasını almaz", len(ac.load_ahu_config()) == 1 and len(ac.load_salon_config()) == 16)
    s = ac.salon_satirlari_oku()
    c("salon satırları isteğe hazır", len(s) == 2 and s[0]["AML"]["santral"] == "S1" and s[0]["AML"]["sinir"] == {"ufleme_min": 2000.0} and A.satir_mi(s[0]), s[:1])
    csvler = [f for f in os.listdir(os.path.join(kok, "ahu_okuma_gecmis" if os.path.isdir(os.path.join(kok, "ahu_okuma_gecmis")) else "."))]
    c("salon okuması günlük dosyaya yazılır", any(f.startswith("ameliyathane_") for _, _, fl in os.walk(kok) for f in fl), csvler)
    json.dump(ahu, open(np, "w", encoding="utf-8"))
    c("salon girilmemiş lokasyonda hiçbir şey okunmaz", ac.salon_satirlari_oku() == [])
    ac.ameliyathane.oku, _y = (lambda *a, **k: 1 / 0), ac.ameliyathane.oku
    ac.load_salon_config, _z = (lambda: [1]), ac.load_salon_config
    c("salon okumasındaki hata santral analizini durdurmaz", ac.salon_satirlari_oku() == [])
    ac.ameliyathane.oku, ac.load_salon_config = _y, _z

    # ── main_portal: santral sonucu değişmez ──
    import monthly_report.hvac_history as hh              # main_portal'dan önce: o arka planda da yükler
    import main_portal as mp
    mp.HVACUtils.canonical_key("AML")
    c("'AML' sütunu eşlemede bozulmaz", mp.HVACUtils.canonical_key("AML") == "AML", mp.HVACUtils.canonical_key("AML"))
    _a = A.analiz
    A.analiz = lambda *x, **k: _a(*x, **dict(k, base=kok))       # durum kaydı geçici klasöre
    hh.HVACHistoryManager.save_analysis_summary = lambda self, **k: kayit.append(len(k["results"]))
    kayit = []
    santral = [{"Type": "AHU", "Name": "S1", "Location": "B", "Supply (°C)": 14, "Return (°C)": 24, "Set (°C)": 22, "Room (°C)": 24, "Cool Valve (%)": 60, "Heat Valve (%)": 0},
               {"Type": "AHU", "Name": "S2", "Location": "B", "Supply (°C)": 24, "Return (°C)": 23, "Set (°C)": 22, "Room (°C)": 26, "Cool Valve (%)": 100, "Heat Valve (%)": 0}]
    mp.OUTPUT_DIR = tempfile.mkdtemp(dir=kok)

    def analiz(rows):
        n = mp.HVACAnalyzer()                              # gerçek uçtaki gibi: önce sütun adları eşlenir
        return asyncio.run(mp.analyze_data(rows=[n.normalize_row(r) for r in json.loads(json.dumps(rows))], oat="20",
                                           engine="v2", tol_crit=None, tol_norm=None))
    a = analiz(santral)
    b = analiz(santral + [satir("A1", BASINC=-3), satir("A2")])
    b = analiz(santral + [satir("A1", BASINC=-3), satir("A2")])
    sil = lambda l: [{k: v for k, v in r.items()} for r in l if r.get("Type") != "Ameliyathane"]
    c("santral satırları salonlarla birebir aynı", sil(b["recs_table"]["rows"]) == a["recs_table"]["rows"])
    c("santral sayıları ve ortalaması aynı", {k: v for k, v in b["kpi"].items() if k != "aml"} == a["kpi"] and "aml" not in a["kpi"], (a["kpi"], b["kpi"]))
    c("geçmişe yalnız santraller yazılır", set(kayit) == {2}, kayit)
    c("salon listede, kritik en üstte", b["recs_table"]["rows"][0]["Name"] == "A1" and b["kpi"]["aml"] == {"salon": 2, "crit": 1, "warn": 0},
      (b["recs_table"]["rows"][0]["Name"], b["kpi"]["aml"]))
    _d = A.degerlendir
    A.degerlendir = lambda *x, **k: 1 / 0
    c("salon analizindeki hata santral sonucunu bozmaz", analiz(santral + [satir("A1")])["recs_table"]["rows"] == a["recs_table"]["rows"])
    A.degerlendir = _d
    c("alt sınır üst sınırı geçen ayar reddedilir", any("AML_NEM_MIN" in z for z in mp.config_dogrula(dict(mp.CONFIG, AML_NEM_MIN=45, AML_NEM_MAX=42))))
    c("varsayılan ayarlar geçerli", mp.config_dogrula(dict(mp.CONFIG)) == [], mp.config_dogrula(dict(mp.CONFIG)))
    html = open(os.path.join(BURASI, "static", "index.html"), encoding="utf-8").read()
    c("her ameliyathane sınırı Ayarlar ekranında", all('id="set_%s"' % k in html for k in ESIKLER if k.startswith("AML_")))
finally:
    shutil.rmtree(kok, ignore_errors=True)
print("%d/%d" % (GECEN, GECEN + KALAN))
sys.exit(1 if KALAN else 0)
