# -*- coding: utf-8 -*-
"""Aylık rapor agent'ı: takip durumları, özet metni, tur ve Synapse görünümü. Ağ gerekmez."""
import copy
import os
import re
import sys
from datetime import datetime, timezone

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import aylik_rapor_agent as A  # noqa: E402
import aylik_rapor_gorunum as R  # noqa: E402
import agent_gorunum as G  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, " ", str(ek)[:400])


def madde(konu, deger=None, kaynak="kural", onem="orta", buyuk_kotu=True, etiket="gün sayısı"):
    return {"konu": konu, "kod": konu, "onem": onem, "baslik": "Sorun " + konu, "kanit": "kanıt", "oneri": "öneri",
            "kaynak": kaynak, "durum": None, "deger": None if deger is None else
            {"deger": deger, "birim": "gün", "etiket": etiket, "buyuk_kotu": buyuk_kotu}}


def rapor(ay, maddeler, olculen=("A", "B", "C", "D"), karar=(), gun=30, yil=2026, **ek):
    return {"donem": "%d-%02d-01" % (yil, ay), "ozet": dict(
        {"gun": gun, "ay_gun": 30, "gosterge": [
            {"kod": "total_hospital_consumption", "ad": "Hastane", "birim": "kWh", "deger": 1984119.0,
             "gecen_yil": 1911000.0, "degisim": 3.8, "yon": "up"},
            {"kod": "total_gas", "ad": "Doğalgaz", "birim": "m³", "deger": 1000.0, "gecen_yil": 2000.0, "degisim": -50.0}],
         "beklenen": {"sapma": 4.5}, "chiller": {"min": 35.0, "max": 80.0, "ort": 67.3, "cop": 6.97, "ust_sinir": 80,
                                                 "alt_sinir": 40, "ust_gun": 0, "alt_gun": 2},
         "santral": {"kritik": 6.1, "uyari": 9.2, "santral": 54}, "maddeler": maddeler, "olculen": list(olculen),
         "karar_verilen": list(karar)}, **ek)}


def durum(t, donem, konu):
    return next((s for s in t[donem] if s["konu"] == konu), {})


# ── takip ──
rap = [rapor(9, [madde("A", 2), madde("B"), madde("C", 5), madde("D")]),
       rapor(10, [madde("A", 3), madde("C", 5.2)], olculen=("A", "C", "D"), karar=("D",)),
       rapor(11, [madde("A", 1), madde("B"), madde("E")], olculen=("A", "B", "C"))]
t = A.takip(rap)
c("ilk rapor: hepsi 'ilk'", {s["durum_kod"] for s in t["2026-09-01"]} == {"ilk"})
a10 = durum(t, "2026-10-01", "A")
c("süren sorun: 2 aydır, arttı, kötüleşti", (a10["durum_kod"], a10["ay"], a10["yon"], a10["kotulesti"]) == ("devam", 2, "artti", True), a10)
c("metinde eski ve yeni değer", A.durum_metni(a10) == "2 aydır sürüyor, arttı (2 gün → 3 gün)", A.durum_metni(a10))
c("%10'dan az oynama: değişmedi", A.durum_metni(durum(t, "2026-10-01", "C")) == "2 aydır sürüyor, değişmedi")
c("veri yoksa ölçülemedi, düzeldi DENMEZ", durum(t, "2026-10-01", "B")["durum_kod"] == "olculemedi")
c("ölçülemeyen metni son görüldüğü ayı yazar", A.durum_metni(durum(t, "2026-10-01", "B")) == "Bu ay ölçülemedi (son: Eylül 2026)")
c("reddedilen bulgu 'karar'", durum(t, "2026-10-01", "D")["durum_kod"] == "karar")
b11 = durum(t, "2026-11-01", "B")
c("ölçülemeyen sonra yine görülürse sürüyor", b11["durum_kod"] == "devam" and b11["ilk_donem"] == "2026-09-01", b11)
c("azalan değer kötüleşme değil", durum(t, "2026-11-01", "A")["kotulesti"] is False)
c("ölçülen ve görülmeyen: düzeldi", durum(t, "2026-11-01", "C")["durum_kod"] == "duzeldi")
c("yeni sorun", durum(t, "2026-11-01", "E")["durum_kod"] == "yeni")
c("kapanan konu sonraki ayda listelenmez", durum(t, "2026-11-01", "D") == {})
t2 = A.takip(rap + [rapor(12, [madde("C", 9)], olculen=())])
c("düzelen yeniden çıkınca 'tekrar', sayaç 1", (durum(t2, "2026-12-01", "C")["durum_kod"], durum(t2, "2026-12-01", "C")["ay"]) == ("tekrar", 1))
c("ölçülen boşsa hiçbir sorun düzelmiş sayılmaz", {s["durum_kod"] for s in t2["2026-12-01"] if s["konu"] != "C"} == {"olculemedi"})
c("kapananlar listenin sonunda", [s["durum_kod"] in A.ACIK for s in t["2026-11-01"]] == sorted(
    (s["durum_kod"] in A.ACIK for s in t["2026-11-01"]), reverse=True))
kucuk = A.takip([rapor(1, [madde("X", 6, buyuk_kotu=False)]), rapor(2, [madde("X", 4, buyuk_kotu=False)])])
c("küçük değeri kötü olan ölçü azalınca kötüleşir", durum(kucuk, "2026-02-01", "X")["kotulesti"] is True)
fark = A.takip([rapor(1, [madde("X", 6)]), rapor(2, [madde("X", 9, etiket="başka ölçü")])])
c("farklı ölçüler karşılaştırılmaz", durum(fark, "2026-02-01", "X")["yon"] is None)
eksik = A.takip([rapor(1, [], gun=21), rapor(2, [])])
c("eksik gün veri sorunu olur", durum(eksik, "2026-01-01", "VERI_GUN_EKSIK")["deger"]["deger"] == 9)
c("tam ayda eksik gün düzeldi", durum(eksik, "2026-02-01", "VERI_GUN_EKSIK")["durum_kod"] == "duzeldi")
c("sıra bağımsız ve girdiyi değiştirmez", A.takip(copy.deepcopy(rap)[::-1]) == t)

# ── özet ──
o = A.ozetler(rap)
m = {p["baslik"]: p["metin"] for p in o["2026-10-01"]["yorum"]}
c("tüketim cümlesi", "1.984.119 kWh" in m["Tüketim"] and "%3,8 fazla" in m["Tüketim"] and "beklenenden %4,5 fazla" in m["Tüketim"], m)
c("chiller cümlesi", "ortalama %67 (en düşük %35, en yüksek %80)" in m["Soğutma ve chiller"]
  and "2 gün %40 sınırının altında" in m["Soğutma ve chiller"], m)
c("takip cümlesi önceki ayı söyler", m["Takip"].startswith("Eylül 2026 raporuna göre 2 sorun sürüyor"), m["Takip"])
c("kötüleşen yazılır", "Kötüleşen: Sorun A." in m["Takip"], m["Takip"])
c("sayılar", o["2026-10-01"]["sayilar"]["acik"] == 3 and o["2026-10-01"]["sayilar"]["olculemedi"] == 1, o["2026-10-01"]["sayilar"])
g = A.ozetler([rapor(1, [madde("KAZAN_GAZ_YOK", kaynak="veri")])])["2026-01-01"]["yorum"]
gm = {p["baslik"]: p["metin"] for p in g}
c("gaz kaydı bozuksa azalma tasarruf sayılmaz", "Doğalgaz" not in gm and "güvenilmemeli" in gm["Veri kalitesi"], gm)
c("ilk raporda karşılaştırma yok", "ilk raporu" in gm["Takip"])
bos = A.ozetler([rapor(1, []), rapor(4, [])])["2026-04-01"]["yorum"][-1]["metin"]
c("arada eksik ay söylenir", "Arada 2 ayın raporu yok" in bos and "açık sorun yok" in bos, bos)
c("boş rapor çizilir", A.ozetler([{"donem": "2026-01-01", "ozet": {}}])["2026-01-01"]["sayilar"]["acik"] == 0)

# ── geciken ──
an = lambda *x: datetime(*x, tzinfo=timezone.utc)
k = [{"lokasyon_id": "maslak", "donem": "2026-11-01", "uretim": "x"}]
c("ayın 1'i 14:00'ten önce gecikme yok", A.geciken(k, an(2027, 1, 1, 10, 59)) == {})
c("14:00'ten sonra gelmeyen rapor", A.geciken(k, an(2027, 1, 1, 11, 1)) == {"maslak": "2026-12-01"})
c("rapor gelmişse gecikme yok", A.geciken(k, an(2026, 12, 23, 9)) == {})
c("hiç rapor göndermeyen lokasyon sayılmaz", A.geciken([], an(2027, 1, 5)) == {})


# ── tur ──
class Db:
    taban = "x/"

    def __init__(self):
        self.t, self.yazma = {"aylik_raporlar": [], "aylik_ozetler": [], "agent_turlar": []}, []

    def oku(self, yol):
        tablo, _, sorgu = yol.partition("?")
        s = list(self.t[tablo])
        for p in sorgu.split("&"):
            alan, _, i = p.partition("=")
            op, _, d = i.partition(".")
            if op == "eq":
                s = [r for r in s if str(r.get(alan)) == d]
            elif op == "gte":
                s = [r for r in s if str(r.get(alan)) >= d]
        return copy.deepcopy(s)

    def http(self, url, metod, satir, ek):
        tablo = url[len(self.taban):].split("?")[0]
        anahtar = url.split("on_conflict=")[1].split(",")
        self.yazma.append((tablo, satir))
        for r in self.t[tablo]:
            if all(r.get(a) == satir[a] for a in anahtar):
                r.update(satir)
                return 201, None
        self.t[tablo].append(dict(satir))
        return 201, None


db = Db()
for r in rap:
    db.t["aylik_raporlar"].append(dict(r, lokasyon_id="maslak", uretim="u1"))
AN = an(2026, 12, 2, 9)
s = A.tur(db, AN)
c("bütün aylar hazırlanır", s["hazirlanan"] == ["maslak 2026-09", "maslak 2026-10", "maslak 2026-11"], s)
c("tur satırı merkez / aylik_rapor", db.yazma[-1][0] == "agent_turlar" and db.yazma[-1][1]["lokasyon_id"] == "merkez"
  and db.yazma[-1][1]["agent"] == "aylik_rapor")
c("değişiklik yoksa özet yazılmaz", A.tur(db, AN)["hazirlanan"] == [])
for r in db.t["aylik_ozetler"]:
    r["okundu"] = "2026-12-02"
db.t["aylik_raporlar"][2]["uretim"] = "u2"
A.tur(db, AN)
c("aynı sorunlarla yeniden gelen rapor okundu kalır", db.t["aylik_ozetler"][2]["okundu"] == "2026-12-02")
db.t["aylik_raporlar"][1].update(uretim="u3", ozet=rapor(10, [])["ozet"])
s = A.tur(db, AN)
c("önceki ay değişince sonraki özet de yenilenir", s["hazirlanan"] == ["maslak 2026-10", "maslak 2026-11"], s)
c("değişen özet yeniden okunmamış olur", db.t["aylik_ozetler"][1]["okundu"] is None and db.t["aylik_ozetler"][0]["okundu"])
db.t["aylik_raporlar"].append({"lokasyon_id": "bozuk", "donem": "2026-11-01", "uretim": "1", "ozet": "bozuk"})
db.t["aylik_raporlar"].append(dict(rapor(11, []), lokasyon_id="saglam", uretim="1"))
s = A.tur(db, AN)
c("bozuk rapor ötekileri durdurmaz", s["hata"] and s["hazirlanan"] == ["saglam 2026-11"], s)
c("bozuk rapor kontrolde hata", [x["durum"] for x in db.t["agent_turlar"][0]["kontroller"]] == ["gecti", "hata"])

# ── Synapse görünümü ──
uy = R.canli_uyarilar([{"lokasyon_id": "maslak", "donem": "2026-11-01", "okundu": None, "sayilar": {"acik": 4, "devam": 2, "yeni": 2}},
                       {"lokasyon_id": "maslak", "donem": "2026-10-01", "okundu": None, "sayilar": {"acik": 9}},
                       {"lokasyon_id": "x", "donem": "2026-11-01", "okundu": "2026-12-01", "sayilar": {"acik": 1}},
                       {"lokasyon_id": "x", "donem": "2026-10-01", "okundu": None, "sayilar": {"acik": 1}}],
                      {"y": "2026-11-01"}, {"maslak": "Mas<lak"})
c("yalnız son özet, sayılarıyla", uy["maslak"] == [("y", "📄 Mas&lt;lak: Kasım 2026 birleşik analiz raporu hazır · 4 sorun (2 sürüyor, 2 yeni)")], uy)
c("son özet okunduysa satır yok", "x" not in uy)
c("gelmeyen rapor yazılır", "Kasım 2026 birleşik analiz raporu gelmedi" in uy["y"][0][1])
c("yüksek önemli sorun kırmızı", R.canli_uyarilar([{"lokasyon_id": "m", "donem": "2026-11-01", "sayilar": {"acik": 1, "yuksek": 1}}], {}, {})["m"][0][0] == "r")
oz = [{"donem": d, "ozet": v, "okundu": None} for d, v in o.items()][::-1]
dn, ky = R.takip_kaydi(oz, "2026-10-01")
c("takip kaydı seçili aya kadar", dn == ["2026-09-01", "2026-10-01"] and ("Sorun A", ["ilk", "devam"]) in ky, ky)
kotu = A.ozetler([rapor(9, [dict(madde("A"), baslik="<script>", kanit="<b>x</b>")])])["2026-09-01"]
h = R.ozet_html(kotu, [{"donem": "2026-09-01", "ozet": kotu}])
c("rapordan gelen metin kaçırılır", "<script>" not in h and "<b>x</b>" not in h)
try:
    from fpdf import FPDF  # noqa: F401
    pdf = R.ozet_pdf("Acıbadem Maslak Hastanesi", o["2026-11-01"], oz)
    c("özet PDF'i üretilir", pdf[:5] == b"%PDF-" and len(pdf) > 5000)
except ImportError:
    print("ATLA fpdf2 yok")
T = [{"agent": "aylik_rapor", "lokasyon_id": "merkez", "tur_zamani": AN.isoformat(),
      "kontroller": db.t["agent_turlar"][0]["kontroller"], "ozet": {"son_donem": "2026-11-01", "lokasyon": 1, "geciken": {}, "hata": 0}}]
AN5 = an(2026, 12, 2, 9, 5)
v = G.gorunum(T, [], [], AN5)
c("şemada son rapor yazar", v["agentlar"]["r"]["rozet"].startswith("● son rapor Kasım 2026 · 1 lokasyon"), v["agentlar"]["r"])
c("kontrolleri kendi kutusunda", set(v["kontroller"]["r"]) == {"aylik_rapor_geldi", "aylik_ozet"})
T[0]["ozet"]["geciken"] = {"maslak": "2026-11-01"}
c("gelmeyen rapor kutuyu sarı yapar", G.gorunum(T, [], [], AN5)["agentlar"]["r"]["durum"] == "bekle")
sema = open(os.path.join(BURASI, "sunum", "agent_katmanlari.html"), encoding="utf-8").read()
c("şemada kutu ve rozet var", 'id="ag-r"' in sema and 'id="rz-r"' in sema and '"s", "r"]' in sema)
srv = open(os.path.join(BURASI, "agent_servisi.py"), encoding="utf-8").read()
c("servis döngüsü bağlı", "target=aylik_rapor_dongu" in srv and '"aylik_rapor": aylik_rapor_agent.tur(db)' in srv)
sql = open(os.path.join(BURASI, "..", "veritabani", "degisiklikler", "016_aylik_rapor.sql"), encoding="utf-8").read() \
    if os.path.exists(os.path.join(BURASI, "..", "veritabani", "degisiklikler", "016_aylik_rapor.sql")) else None
if sql:                                             # yalnız Canliizleme reposunda
    c("özetler lokasyona kapalı", "REVOKE ALL ON public.aylik_ozetler FROM anon, authenticated" in sql
      and not re.search(r"ON public\.aylik_ozetler[^;]*TO (anon|authenticated)", sql))
    c("lokasyon yalnız kendi raporunu yazar", sql.count("lokasyon_id = hvac_lok()") == 4)

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
