#!/usr/bin/env python3
"""ust_agent.py (rapor kuralları) ve agent_gorunum.py (canlı ekran) testi. Ağ gerekmez."""
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
import agent_gorunum as G  # noqa: E402
import ust_agent as U  # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ek=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("  ✓ " + ad)
    else:
        kaldi += 1
        print("  ✗ %s   %s" % (ad, ek))


AN = datetime(2026, 11, 10, 12, 0, tzinfo=timezone.utc)


def iso(dk):
    return (AN - timedelta(minutes=dk)).isoformat()


def bulgu(i=1, durum="acik", acilma=1, onem="kritik", son=5, **ek):
    b = {"id": i, "lokasyon_id": "maslak", "agent": "enerji", "anahtar": "diyagram_toplami:kural:2026-11-09",
         "kontrol": "diyagram_toplami", "bolum": "Enerji Diyagramı", "onem": onem,
         "baslik": "Enerji diyagramında Hastane Genel toplamı tutmuyor (09.11.2026)",
         "beklenen": "61.240 kWh", "bulunan": "58.904 kWh · fark −2.336 kWh",
         "denenen": "günü yeniden hesaplattı → fark sürüyor", "tekrar_adimi": "Diyagramı aç",
         "olasi_yer": "enerji_hesap.py", "durum": durum, "ilk_gorulme": iso(60), "son_gorulme": iso(son),
         "gorulme_sayisi": 4, "acilma_sayisi": acilma}
    b.update(ek)
    return b


def rapor(i=10, bulgu_id=1, durum="acik", acilma=1, **ic):
    icerik = {"acilma": acilma, "bulunan": "58.904 kWh · fark −2.336 kWh", "son_gorulme": iso(5),
              "gorulme_sayisi": 4}
    icerik.update(ic)
    return {"id": i, "rapor_no": "RPR-2026-1110-001", "bulgu_id": bulgu_id, "lokasyon_id": "maslak",
            "agent": "enerji", "tur": "ariza", "onem": "yuksek", "durum": durum, "baslik": "x",
            "icerik": icerik, "olaylar": [{"zaman": iso(60), "olay": "acildi", "metin": "açıldı"}]}


def tur_satiri(lok="maslak", dk=5, agent="enerji"):
    return {"lokasyon_id": lok, "agent": agent, "tur_zamani": iso(dk)}


print("kararlar: rapor açma")
k = U.kararlar([bulgu()], [], [tur_satiri()], AN)
c("açık bulgu için rapor açılır", len(k["yeni"]) == 1 and k["guncelle"] == [], k)
r = k["yeni"][0]
c("rapor bulgunun bütün alanlarını taşır",
  all(r["icerik"][a] for a in ("beklenen", "bulunan", "denenen", "tekrar_adimi", "olasi_yer", "bolum")))
c("önem eşlemesi kritik → yüksek", r["onem"] == "yuksek" and r["durum"] == "acik" and r["tur"] == "ariza")
c("açılış olayı yazılır", r["olaylar"][0]["olay"] == "acildi")
k = U.kararlar([bulgu()], [rapor()], [tur_satiri()], AN)
c("aynı açılış için ikinci rapor açılmaz", k["yeni"] == [], k["yeni"])
k = U.kararlar([bulgu(acilma=3, onem="uyari")], [], [], AN)
c("3. kez açılan bulgu tekrarlayan sayılır, önem yükselir",
  k["yeni"][0]["icerik"].get("tekrarlayan") and k["yeni"][0]["onem"] == "yuksek"
  and any(o["olay"] == "tekrarlayan" for o in k["yeni"][0]["olaylar"]))
c("kapanmış bulgu için rapor açılmaz", U.kararlar([bulgu(durum="kapandi")], [], [], AN)["yeni"] == [])
_elle = dict(rapor(durum="kapandi"), icerik={"acilma": 1})
c("elle kapatılan iş emri, sorun sürse de yeniden açılmaz",
  U.kararlar([bulgu()], [], [], AN, gecmis=[_elle])["yeni"] == [])
c("aynı sorun kapanıp YENİDEN çıkarsa (açılma 2) yeni iş emri açılır",
  len(U.kararlar([bulgu(acilma=2)], [], [], AN, gecmis=[_elle])["yeni"]) == 1)
c("'bilgi' önemindeki bulgu iş emri açmaz", U.kararlar([bulgu(onem="bilgi")], [], [], AN)["yeni"] == [])

print("kararlar: takip ve kapanış")
k = U.kararlar([bulgu(durum="kapandi")], [rapor()], [], AN)
c("kimse dokunmadan bulgu kapandı → rapor 'kendiliğinden' kapanır",
  k["guncelle"][0][1]["durum"] == "kapandi" and "kendiliğinden" in k["guncelle"][0][1]["cozum"])
k = U.kararlar([bulgu(durum="kapandi")], [rapor(durum="dogrulaniyor", dogrulama_zamani=iso(30))], [], AN)
c("yama sonrası bulgu kapandı → 'agent tekrar kontrolü geçti'",
  k["guncelle"][0][1]["durum"] == "kapandi" and "doğrulandı" in k["guncelle"][0][1]["cozum"]
  and k["guncelle"][0][1]["olaylar"][-1]["olay"] == "dogrulandi")
k = U.kararlar([bulgu(son=2)], [rapor(durum="dogrulaniyor", dogrulama_zamani=iso(20))], [], AN)
c("yamadan hemen sonra (pay içinde) sorun görülse de rapor açılmaz", not any(
    a.get("durum") == "acik" for _, a in k["guncelle"]), k["guncelle"])
k = U.kararlar([bulgu(son=2)], [rapor(durum="dogrulaniyor", dogrulama_zamani=iso(120))], [], AN)
g = k["guncelle"][0][1]
c("pay geçtikten sonra sorun sürüyor → 'düzeltme tutmadı', yeniden açılır",
  g["durum"] == "acik" and g["icerik"]["deneme"] == 1 and "dogrulama_zamani" not in g["icerik"]
  and g["olaylar"][-1]["olay"] == "tutmadi")
k = U.kararlar([bulgu(acilma=2)], [rapor(acilma=1)], [], AN)
c("bulgu kapanıp yeniden açıldıysa eski rapor kapanır, yeni açılış için yeni rapor açılır",
  k["guncelle"][0][1]["durum"] == "kapandi" and len(k["yeni"]) == 1 and k["yeni"][0]["icerik"]["acilma"] == 2)
k = U.kararlar([bulgu(gorulme_sayisi=9)], [rapor()], [], AN)
c("açık raporun kanıtı tazelenir (görülme sayısı)", k["guncelle"] and k["guncelle"][0][1]["icerik"]["gorulme_sayisi"] == 9)
k = U.kararlar([bulgu()], [rapor()], [], AN)
c("değişiklik yoksa yazma yapılmaz", k == {"yeni": [], "guncelle": []}, k)

print("kararlar: döngü korumaları (22.12.2026)")
_kok = lambda i=10, durum="acik", acilma=3, **ic: rapor(i=i, durum=durum, acilma=acilma, tekrarlayan=True,
                                                       kontrol="portal_sagligi", **ic)
_b = lambda **ek: bulgu(kontrol="portal_sagligi", **ek)
k = U.kararlar([_b(acilma=4)], [], [], AN, gecmis=[_kok(durum="kapandi")])
c("4. açılışta yeni iş emri açılmaz, kök neden iş emri yeniden açılır",
  k["yeni"] == [] and [(i, a["durum"], a["kapanma"], a["icerik"]["acilma"]) for i, a in k["guncelle"]]
  == [(10, "acik", None, 4)], k)
c("elle kapatılan kök neden iş emri aynı açılışta sessiz kalır",
  U.kararlar([_b(acilma=4)], [], [], AN, gecmis=[_kok(durum="kapandi", acilma=4)]) == {"yeni": [], "guncelle": []})
k = U.kararlar([_b(durum="kapandi", acilma=3, kapanma=iso(10))], [_kok()], [tur_satiri()], AN)
c("tekrarlayan sorun bir tur görülmeyince kapanmaz, gözleme alınır", k["guncelle"][0][1]["durum"] == "dogrulaniyor"
  and k["guncelle"][0][1]["icerik"]["gozlem_baslangic"] == iso(10), k)
_goz = lambda dk, **ic: _kok(durum="dogrulaniyor", gozlem_baslangic=iso(dk), **ic)
_kap = _b(durum="kapandi", acilma=3, kapanma=iso(2000))
c("gözlem 24 saati doldurmadan kapanmaz", U.kararlar([_kap], [_goz(1400)], [tur_satiri()], AN)["guncelle"] == [])
k = U.kararlar([_kap], [_goz(1500)], [tur_satiri()], AN)
c("24 saat hiç görülmedi → kapanır; yama yoksa 'doğrulandı' denmez", k["guncelle"][0][1]["durum"] == "kapandi"
  and "doğrulandı" not in k["guncelle"][0][1]["cozum"], k)
k = U.kararlar([_kap], [_goz(1500, dogrulama_zamani=iso(1600))], [tur_satiri()], AN)
c("yama sonrası 24 saat temiz → 'doğrulandı'", k["guncelle"][0][1]["olaylar"][-1]["olay"] == "dogrulandi", k)
c("gözlem sırasında agent sustuysa süre dolmuş sayılmaz",
  not [1 for i, _ in U.kararlar([_kap], [_goz(1500)], [tur_satiri(dk=300)], AN)["guncelle"] if i == 10])
k = U.kararlar([_b(acilma=4)], [_goz(300, dogrulama_zamani=iso(400))], [], AN)
g = k["guncelle"][0][1]
c("gözlemde yeniden çıktı → yama tutmadı, aynı iş emri, ikinci iş emri yok", k["yeni"] == [] and len(k["guncelle"]) == 1
  and g["durum"] == "acik" and g["icerik"]["deneme"] == 1 and "gozlem_baslangic" not in g["icerik"], k)
k = U.kararlar([_b(acilma=4)], [_goz(10, dogrulama_zamani=iso(20))], [], AN)
g = k["guncelle"][0][1]
c("yama henüz ulaşmamışken yeniden çıktı → tutmadı sayılmaz, doğrulama sürer",
  g["durum"] == "dogrulaniyor" and not g["icerik"].get("deneme"), k)
k = U.kararlar([_b(acilma=5)], [_goz(300, dogrulama_zamani=iso(400), deneme=1, yama_sayisi=2)], [], AN)
g = k["guncelle"][0][1]
c("2. düzeltme de tutmadı → iş emri kilitlenir", g["icerik"].get("kilit") and g["olaylar"][-1]["olay"] == "kilit", k)
c("kilit iş emri kartında görünür", any(a[0] == "Kilitli" for a in G.rapor_karti(dict(_kok(deneme=2, kilit=True)))["alanlar"]))
k = U.kararlar([_b(acilma=2)], [], [], AN,
               gecmis=[rapor(durum="kapandi", kontrol="portal_sagligi", dogrulama_zamani=iso(900), yama_sayisi=1)])
c("2. açılışın yeni iş emri yama sayısını devralır, önceki yama tutmadı sayılır",
  k["yeni"][0]["icerik"]["yama_sayisi"] == 1 and k["yeni"][0]["icerik"]["deneme"] == 1
  and "dogrulama_zamani" not in k["yeni"][0]["icerik"], k)
k = U.kararlar([_b(acilma=3)], [], [], AN, gecmis=[rapor(i=n, durum="kapandi", acilma=n, deneme=n - 1) for n in (1, 2)])
c("yamasız yeniden açılmada deneme artmaz, sayaç korunur", k["yeni"][0]["icerik"]["deneme"] == 1, k)
k = U.kararlar([_b(acilma=4)], [_goz(300, gozlem_oncesi="duzeltiliyor")], [], AN)
c("başlanmış düzeltme gözlemden sonra 'düzeltiliyor' kalır", k["guncelle"][0][1]["durum"] == "duzeltiliyor", k)
k = U.kararlar([_b(acilma=9, onem="bilgi")], [_goz(300)], [], AN)
c("tekrarlayan bulgu 'bilgi'ye indiyse iş emri kapanır", k["guncelle"][0][1]["durum"] == "kapandi", k)
k = U.kararlar([dict(_b(acilma=9), agent="enerji")], [], [], AN,
               gecmis=[dict(_kok(durum="kapandi"), olaylar=[{"zaman": iso(1), "olay": "acildi", "metin": "x"}] * 90)])
c("iş emri geçmişi sınırlı kalır", len(k["guncelle"][0][1]["olaylar"]) == U.OLAY_SINIRI)
a = U.eylem_alanlari(_goz(300, yama_sayisi=1), "yama", "f", an=AN)
c("yama düğmesi yama sayısını artırır, temiz süreyi baştan başlatır",
  a["icerik"]["yama_sayisi"] == 2 and "gozlem_baslangic" not in a["icerik"])
k = U.kararlar([_kap], [_kok(durum="dogrulaniyor", dogrulama_zamani=iso(30))], [tur_satiri()], AN)
c("gözlemde gelen yamadan sonra süre yamadan başlar", k["guncelle"][0][1]["icerik"]["gozlem_baslangic"] == iso(30), k)
c("gözlemdeki iş emri agent kutusunu kırmızı yakmaz",
  "gözlemde" in G.gorunum([dict(tur_satiri(), kontroller=[])], [], [_goz(300)], AN)["agentlar"][G.DUGUM["enerji"]]["rozet"])

print("eleme: iş emri kime gider (is_emri_eleme)")
import is_emri_eleme as EL  # noqa: E402


def ie(i, anahtar, dk=300, durum="acik", agent="enerji", lok="maslak", onem="orta", **ic):
    return dict(rapor(i=i, bulgu_id=i, durum=durum, anahtar=anahtar, kontrol=anahtar.split(":")[0], **ic),
                agent=agent, lokasyon_id=lok, onem=onem, olusturma=iso(dk))


_y = lambda r, *baska: EL.yonlendir(r, [r, *baska], AN)[0]
AYLIK = {"aylik_rapor_geldi", "aylik_ozet"}      # aylık rapor agent'ı bulgu göndermez, iş emri açılmaz
c("her agent kontrolünün sınıfı var", set(G.KONTROL_AD) - AYLIK <= {k.split(":")[0] for k in EL.SINIF},
  set(G.KONTROL_AD) - {k.split(":")[0] for k in EL.SINIF})
c("sayaç okunamıyor / çevrimdışı → size", _y(ie(1, "sayac_erisimi:KULE-1")) == "size" and _y(ie(1, "lokasyon_baglanti:maslak")) == "size")
c("oto-set ve kural motoru → size", _y(ie(1, "oto_set:gecis")) == "size" and _y(ie(1, "sensor_mantigi:optimal")) == "size")
c("tanınmayan kontrol → size (güvenli taraf)", _y(ie(1, "yeni_kontrol:x")) == "size")
c("aynı kontrolün özel arızası ayrı sınıflanır", _y(ie(1, "portal_api:8005")) == "size" and _y(ie(1, "portal_api:uclar")) == "claude")
c("tarihli anahtar kontrol adına düşer", _y(ie(1, "yerel_bulut:yok:2026-12-02")) == "claude" and _y(ie(1, "yerel_bulut:erisim")) == "size")
c("kod arızası 2 saat dolmadan izlenir, dolunca Claude'a uygun",
  _y(ie(1, "ekran_rapor:x", 110)) == "izle" and _y(ie(1, "ekran_rapor:x", 125)) == "claude")
c("tekrarlayan kod arızası beklemeden Claude'a uygun", _y(ie(1, "portal_api:uclar", 5, tekrarlayan=True)) == "claude")
c("kilitli iş emri → size", _y(ie(1, "ekran_rapor:x", kilit=True, deneme=2)) == "size")
c("gözlemdeki iş emri izlenir", _y(ie(1, "portal_api:uclar", durum="dogrulaniyor", tekrarlayan=True, gozlem_baslangic=iso(5))) == "izle")
c("yaması doğrulanan / düzeltilen iş ikinci kez alınmaz", _y(ie(1, "ekran_rapor:x", durum="dogrulaniyor")) == "suruyor"
  and _y(ie(1, "ekran_rapor:x", durum="duzeltiliyor")) == "suruyor")
_kes = ie(2, "lokasyon_baglanti:maslak", agent="synapse", lok="merkez")
c("lokasyon çevrimdışıyken kod arızası beklemede", _y(ie(1, "otomatik_analiz:gecikti"), _kes) == "izle")
c("başka lokasyonun kesintisi etkilemez", _y(ie(1, "otomatik_analiz:gecikti", lok="atasehir"), _kes) == "claude")
_cap = dict(ie(3, "x"), icerik={"capraz": "yama_sonrasi:maslak"})
c("yama sonrası portal açılmadı → size; o sırada diğer işler bekler", _y(_cap) == "size" and _y(ie(1, "ekran_rapor:x"), _cap) == "izle")
c("anahtarı olmayan eski iş emri kontrol adıyla sınıflanır", _y(dict(ie(1, "ekran_rapor"), icerik={"kontrol": "ekran_rapor"})) == "claude")
_is = EL.is_kuyrugu([ie(n, "ekran_detay:g%d" % n, 200 + n % 2, agent="synapse", lok="merkez") for n in range(1, 14)]
                    + [ie(50, "ekran_rapor:x", 200, onem="yuksek"), ie(51, "sayac_erisimi:K", 900)], AN)
c("aynı anda açılan 13 ekran arızası tek iş; önemli olan önce; saha arızası kuyrukta yok",
  [len(x["raporlar"]) for x in _is] == [1, 13] and _is[0]["raporlar"] == [50], _is)
c("ayrı zamanda açılanlar ayrı iştir", len(EL.is_kuyrugu([ie(n, "ekran_rapor:%d" % n, 200 * n) for n in (1, 2, 3)], AN)) == 3)
_g = G.gorunum([tur_satiri()], [], [ie(1, "sayac_erisimi:K")], AN)
c("iş emri kartında yönlendirme görünür", ["Yönlendirme", "Size · saha / bağlantı arızası"] in _g["raporlar"][0]["alanlar"], _g["raporlar"][0]["alanlar"])
k = U.kararlar([bulgu()], [], [], AN)
c("yeni iş emri arıza anahtarını taşır", k["yeni"][0]["icerik"]["anahtar"] == "diyagram_toplami:kural:2026-11-09")

print("kararlar: doğrulama penceresi (kontrole göre)")
_y = datetime(2026, 11, 10, 13, 25, tzinfo=timezone.utc)            # 16:25 İstanbul
_ist = lambda z: z.astimezone(U.IST).strftime("%d.%m %H:%M")
c("15 dk'lık kontrol (portal): yama + 60 dk", _ist(U.dogrulama_siniri("portal_sagligi", _y)) == "10.11 17:25")
c("sayaç (23:59 okuma): ertesi 00:30", _ist(U.dogrulama_siniri("sayac_erisimi", _y)) == "11.11 00:30")
c("günlük veri kontrolü: ertesi 09:00", _ist(U.dogrulama_siniri("diyagram_toplami", _y)) == "11.11 09:00")
c("sabah 07:00 yaması: aynı gün 09:00", _ist(U.dogrulama_siniri("hava_durumu", datetime(2026, 11, 10, 4, 0, tzinfo=timezone.utc))) == "10.11 09:00")
c("00:00 sayaç yaması 00:30'a 60 dk kalmadan: ertesi gece", _ist(U.dogrulama_siniri("sayac_erisimi", datetime(2026, 11, 10, 21, 10, tzinfo=timezone.utc))) == "12.11 00:30")
_sayac = lambda son, **ic: U.kararlar([bulgu(kontrol="sayac_erisimi", onem="uyari", son=son)],
                                      [rapor(durum="dogrulaniyor", kontrol="sayac_erisimi", **ic)], [], AN)
_g = _sayac(2, dogrulama_zamani=iso(120))
c("sayaç yaması 2 saat sonra hâlâ görülse de (gece okuması gelmedi) 'tutmadı' denmez",
  not any(a.get("durum") == "acik" for _, a in _g["guncelle"]), _g["guncelle"])
_g = U.kararlar([bulgu(kontrol="sayac_erisimi", onem="uyari", son=2)],
                [rapor(durum="dogrulaniyor", kontrol="sayac_erisimi", dogrulama_zamani=iso(1500),
                       dogrulama_sinir=iso(600))], [], AN)
c("gece okumasından sonra da görülüyorsa 'tutmadı'", any(a.get("durum") == "acik" for _, a in _g["guncelle"]))
_g = U.kararlar([bulgu(onem="bilgi")], [rapor(durum="dogrulaniyor")], [], AN)
c("bulgu 'bilgi'ye indiyse açık iş emri kendiliğinden kapanır",
  _g["guncelle"] and _g["guncelle"][0][1]["durum"] == "kapandi" and _g["guncelle"][0][1]["olaylar"][-1]["olay"] == "bilgi")
_a = U.eylem_alanlari(rapor(kontrol="sayac_erisimi"), "yama", "f", "kablo değişti", _y, testler="test_enerji_agent 57/57")
c("yama: doğrulama sınırı ve koşan testler iş emrine yazılır",
  _ist(U.zaman(_a["icerik"]["dogrulama_sinir"])) == "11.11 00:30" and _a["icerik"]["testler"] == "test_enerji_agent 57/57"
  and "testler: test_enerji_agent 57/57" in _a["olaylar"][-1]["metin"])

print("kararlar: çapraz (susan agent)")
k = U.kararlar([], [], [tur_satiri("bodrum", 130), tur_satiri("maslak", 5), tur_satiri("merkez", 1, "ust")], AN)
c("45 dk'dır tur atmayan agent için çapraz rapor açılır",
  len(k["yeni"]) == 1 and k["yeni"][0]["tur"] == "capraz" and "bodrum" in k["yeni"][0]["baslik"])
cr = dict(rapor(i=11, bulgu_id=None), tur="capraz", icerik={"capraz": "susan:bodrum:enerji"})
k = U.kararlar([], [cr], [tur_satiri("bodrum", 130)], AN)
c("açık çapraz rapor varken ikincisi açılmaz", k["yeni"] == [])
k = U.kararlar([], [cr], [tur_satiri("bodrum", 3)], AN)
c("agent yeniden tur atınca çapraz rapor kapanır", k["guncelle"][0][1]["durum"] == "kapandi")
c("üst agent'ın kendi tur satırı susan agent sayılmaz",
  U.kararlar([], [], [tur_satiri("merkez", 500, "ust")], AN)["yeni"] == [])

print("yama sonrası (çapraz)")


def tk(agent, dk, durum="gecti", lok="maslak"):
    kod = U.PORTAL_KONTROLU[agent][0]
    return dict(tur_satiri(lok, dk, agent), kontroller=[{"kod": kod, "durum": durum, "mesaj": "8501 yanıt vermiyor"}])


def yama(dk, hedef="maslak", v="13.7"):
    return {"id": "y-%s" % dk, "versiyon": v, "hedef": hedef, "created_at": (AN - timedelta(minutes=dk)).isoformat()}


def kapali(agent, lok="maslak", ayirt=None):
    """Portalın yanıt vermediğini gösteren açık bulgu (ayirt verilirse aynı kontrolün başka bulgusu)."""
    kod, _, anahtar = U.PORTAL_KONTROLU[agent]
    return dict(bulgu(i=900, kontrol=kod), agent=agent, lokasyon_id=lok, anahtar="%s:%s" % (kod, ayirt) if ayirt else anahtar)


def capraz(k, lok="maslak"):
    return [r for r in k["yeni"] if (r["icerik"] or {}).get("capraz") == "yama_sonrasi:" + lok]


k = U.kararlar([kapali("enerji")], [], [tk("enerji", 5, "sorun"), tk("mekanik_zeka", 5)], AN, yamalar=[yama(30)])
y = capraz(k)
c("yamadan sonraki turda Enerji portalı açılmadıysa yama sonrası raporu", len(y) == 1
  and "13.7" in y[0]["baslik"] and "Enerji portalı" in y[0]["baslik"] and y[0]["onem"] == "yuksek", k["yeni"])
c("yamadan önceki tur sayılmaz (henüz karar yok)",
  capraz(U.kararlar([kapali("enerji")], [], [tk("enerji", 40, "sorun")], AN, yamalar=[yama(30)])) == [])
c("24 saatten eski yama izlenmez",
  capraz(U.kararlar([kapali("enerji")], [], [tk("enerji", 5, "sorun")], AN, yamalar=[yama(25 * 60)])) == [])
k = U.kararlar([kapali("enerji", ayirt="esitleme_hatasi")], [], [tk("enerji", 5, "sorun")], AN, yamalar=[yama(30)])
c("portal açık ama eşitleme kaydında eski hatalar var → 'portal açılmadı' denmez, yalnız kendi iş emri (28.12.2026)",
  capraz(k) == [] and len(k["yeni"]) == 1, k["yeni"])
c("tek bir API ucu hatalıysa 'Mekanik Zeka açılmadı' denmez",
  capraz(U.kararlar([kapali("mekanik_zeka", ayirt="uclar")], [], [tk("mekanik_zeka", 5, "sorun")], AN, yamalar=[yama(30)])) == [])
c("başka lokasyonun kapalı portalı sayılmaz",
  capraz(U.kararlar([kapali("enerji", "altunizade")], [], [tk("enerji", 5, "sorun")], AN, yamalar=[yama(30)])) == [])
y = capraz(U.kararlar([], [], [tk("enerji", 5, "hata")], AN, yamalar=[yama(30)]))
c("kontrolün kendisi çalışamadıysa 'kontrol edilemedi' diye açılır", len(y) == 1 and "kontrol edilemedi" in y[0]["baslik"], y)
c("portallar açıksa rapor yok",
  U.kararlar([], [], [tk("enerji", 5), tk("mekanik_zeka", 5)], AN, yamalar=[yama(30)])["yeni"] == [])
c("hedef 'all' her lokasyonu kapsar", len(capraz(U.kararlar(
    [kapali("mekanik_zeka", "altunizade")], [], [tk("mekanik_zeka", 5, "sorun", "altunizade")], AN,
    yamalar=[yama(30, "all")]), "altunizade")) == 1)
acik = {"id": 80, "durum": "acik", "bulgu_id": None, "icerik": {"capraz": "yama_sonrasi:maslak"}, "olaylar": []}
k = U.kararlar([], [acik], [tk("enerji", 5), tk("mekanik_zeka", 5)], AN, yamalar=[yama(30)])
c("portallar açılınca yama sonrası raporu kapanır", k["guncelle"] and k["guncelle"][0][1]["durum"] == "kapandi", k)
k = U.kararlar([kapali("enerji", ayirt="esitleme_hatasi")], [acik], [tk("enerji", 5, "sorun")], AN, yamalar=[yama(30)])
c("yanlış açılmış yama sonrası raporu, portal açıkken kapanır", [a["durum"] for i, a in k["guncelle"] if i == 80] == ["kapandi"], k)
k = U.kararlar([kapali("enerji")], [acik], [tk("enerji", 5, "sorun")], AN, yamalar=[yama(30)])
c("açık yama sonrası raporu ikinci kez açılmaz", capraz(k) == [] and k["guncelle"] == [], k)


print("tur (sahte veritabanı)")


class SahteDb(U.Db):
    def __init__(self, tablolar):
        self.t = tablolar
        self.yazilan = []

    def oku(self, yol):
        tablo, _, sorgu = yol.partition("?")
        satirlar = list(self.t.get(tablo, []))
        for parca in sorgu.split("&"):
            alan, _, ifade = parca.partition("=")
            if alan in ("select", "order", "limit") or not ifade:
                continue
            op, _, deger = ifade.partition(".")
            if op == "eq":
                satirlar = [r for r in satirlar if str(r.get(alan)) == deger]
            elif op == "in":
                liste = deger.strip("()").split(",")
                satirlar = [r for r in satirlar if str(r.get(alan)) in liste]
            elif op == "like":
                satirlar = [r for r in satirlar if str(r.get(alan)).startswith(deger.rstrip("*").replace("%2D", "-"))]
        return satirlar

    def ekle(self, tablo, satir):
        satir = dict(satir, id=100 + len(self.yazilan))
        self.t.setdefault(tablo, []).append(satir)
        self.yazilan.append(("ekle", tablo, satir))

    def degistir(self, tablo, filtre, alanlar):
        rid = int(filtre.split(".")[1])
        for r in self.t.get(tablo, []):
            if r["id"] == rid:
                r.update(alanlar)
        self.yazilan.append(("degistir", tablo, rid, alanlar))

    def ust_tur_yaz(self, ozet, an):
        self.yazilan.append(("tur", ozet))


db = SahteDb({"agent_bulgular": [bulgu()], "agent_raporlar": [
    {"id": 5, "rapor_no": "RPR-2026-1110-004", "durum": "kapandi", "bulgu_id": None, "icerik": {}}],
    "agent_turlar": [tur_satiri()]})
s = U.tur(db, AN)
c("ilk tur raporu açar, numara günün sıradaki numarası", s["acilan"] == ["RPR-2026-1110-005"], s)
c("üst agent kendi tur satırını yazar", db.yazilan[-1][0] == "tur" and db.yazilan[-1][1]["acilan"] == 1)
s = U.tur(db, AN)
c("ikinci tur aynı raporu tekrar açmaz", s["acilan"] == [], s)
db.t["agent_bulgular"][0]["durum"] = "kapandi"
s = U.tur(db, AN)
r = [x for x in db.t["agent_raporlar"] if x.get("rapor_no") == "RPR-2026-1110-005"][0]
c("bulgu kapanınca (açık bulgu sorgusunda yok) bağlı rapor yine bulunur ve kapanır", r["durum"] == "kapandi", r)
db2 = SahteDb({"agent_bulgular": [bulgu(i=7)], "agent_turlar": [], "agent_raporlar": [
    {"id": 70, "rapor_no": "RPR-2026-1110-009", "durum": "kapandi", "bulgu_id": 7, "icerik": {"acilma": 1}}]})
c("tur: elle kapatılmış iş emrinin bulgusu için yeni rapor açılmaz", U.tur(db2, AN)["acilan"] == [])
c("üst agent bulgulara ve diğer tablolara YAZMAZ",
  {y[1] for y in db.yazilan if y[0] in ("ekle", "degistir")} == {"agent_raporlar"})
c("gece yarısı İstanbul gününe göre numara",
  U.rapor_no(SahteDb({"agent_raporlar": []}), datetime(2026, 11, 10, 22, 30, tzinfo=timezone.utc))
  == "RPR-2026-1111-001")

print("servis / merkez devri")
c("tur satırına kaynak yazılır", U.tur(SahteDb({"agent_bulgular": [], "agent_raporlar": [], "agent_turlar": []}), AN,
                                       kaynak="servis")["ozet"]["kaynak"] == "servis")
_sv = lambda dk, kaynak: SahteDb({"agent_turlar": [{"lokasyon_id": "merkez", "agent": "ust", "tur_zamani": iso(dk),
                                                    "ozet": {"kaynak": kaynak}}]})
c("servis 2 dk önce tur attıysa merkezdeki yedek çalışmaz", U.servis_aktif(_sv(2, "servis"), AN))
c("servis 10 dk'dır susuyorsa merkez yedeği devreye girer", not U.servis_aktif(_sv(10, "servis"), AN))
c("son turu merkez yedeği attıysa servis yok sayılır", not U.servis_aktif(_sv(1, "merkez"), AN))
c("tur satırı yoksa servis yok", not U.servis_aktif(SahteDb({"agent_turlar": []}), AN))

print("eylemler (Synapse düğmeleri)")
r0 = rapor()
a = U.eylem_alanlari(r0, "baslat", "furkan", an=AN)
c("düzeltmeye başladım → duzeltiliyor, olay ve düzelten", a["durum"] == "duzeltiliyor" and a["duzelten"] == "furkan"
  and a["olaylar"][-1]["olay"] == "baslat" and len(r0["olaylar"]) == 1)
a = U.eylem_alanlari(r0, "yama", "furkan", "enerji_hesap düzeltildi, 3a2b1c", AN)
c("yama gönderildi → dogrulaniyor + doğrulama zamanı + not", a["durum"] == "dogrulaniyor"
  and a["icerik"]["dogrulama_zamani"] == AN.isoformat() and "3a2b1c" in a["cozum"])
a = U.eylem_alanlari(r0, "kapat", "furkan", "sahada kojen bakımdaydı", AN)
c("elle kapat → kapandi + kapanma + gerekçe", a["durum"] == "kapandi" and a["kapanma"] and "bakımdaydı" in a["cozum"])
k = U.kararlar([bulgu(durum="kapandi")], [dict(r0, durum="dogrulaniyor",
                                                icerik=U.eylem_alanlari(r0, "yama", "f", an=AN - timedelta(hours=1))["icerik"])], [], AN)
c("yama → bulgu kapandı zinciri raporu 'doğrulandı' diye kapatır", k["guncelle"][0][1]["olaylar"][-1]["olay"] == "dogrulandi")

print("gorunum")
turlar = [dict(tur_satiri(), kontroller=[{"kod": "diyagram_toplami", "durum": "sorun", "mesaj": "<b>x</b>"},
                                          {"kod": "gunluk_dongu", "durum": "gecti", "mesaj": ""}]),
          dict(tur_satiri("merkez", 1, "ust"))]
kotu = dict(rapor(), baslik="<script>alert(1)</script>", rapor_no="RPR-1",
            icerik={"bulunan": "<img src=x onerror=alert(1)>", "olasi_yer": "a & b", "acilma": 1},
            olusturma=iso(30), guncelleme=iso(10))
v = G.gorunum(turlar, [bulgu()], [kotu, dict(rapor(i=2), durum="kapandi", kapanma=iso(100))], AN)
c("açık iş emri olan agent 'hata' ve kırmızı rozet", v["agentlar"]["e"]["durum"] == "hata"
  and "1 açık iş emri" in v["agentlar"]["e"]["rozet"], v["agentlar"]["e"])
_vb = G.gorunum(turlar, [bulgu(i=1), bulgu(i=2, onem="bilgi"), bulgu(i=3)], [dict(rapor(), durum="kapandi", kapanma=iso(5))], AN)
c("iş emri yokken açık bulgular kırmızı yakmaz; bilinen ve bilgi ayrı yazılır",
  _vb["agentlar"]["e"]["durum"] == "ok" and "2 bilinen" in _vb["agentlar"]["e"]["rozet"]
  and "1 bilgi" in _vb["agentlar"]["e"]["rozet"], _vb["agentlar"]["e"])
c("kurulmamış agent'lar boş durumda", v["agentlar"]["m"]["durum"] is None and v["agentlar"]["s"]["durum"] is None)
c("üst agent 1 dk önce tur attı → çalışıyor, çipler yanık", v["ust"]["durum"] == "ok" and v["ust"]["cip"])
c("kontrol durumları agent'a göre sayfaya gider", v["kontroller"]["e"]["diyagram_toplami"]["durum"] == "sorun"
  and v["kontroller"]["m"] == {})
_vm = G.gorunum([dict(tur_satiri(agent="mekanik_zeka"), kontroller=[{"kod": "oto_set", "durum": "sorun", "mesaj": "x"}])], [], [], AN)
c("Mekanik Zeka turu kendi düğümünde ve adıyla görünür", _vm["kontroller"]["m"]["oto_set"]["ad"] == "Oto-set geçişi"
  and _vm["agentlar"]["m"]["durum"] == "ok" and _vm["kontroller"]["e"] == {})
c("açık rapor önce, kapanan sonra", [r["durum"] for r in v["raporlar"]] == ["acik", "kapandi"])
dok = json.dumps(v, ensure_ascii=False)
c("DB'den gelen HTML kaçırılır (script/img/&)", "<script>" not in dok and "<img" not in dok and "<b>x" not in dok
  and "&lt;script&gt;" in dok and "a &amp; b" in dok)
c("şu an: açık iş emri sayısı", v["su_an"]["baslik"] == "1 açık iş emri" and v["acik_sayisi"] == 1)
v2 = G.gorunum([dict(tur_satiri(dk=90))], [], [], AN)
c("90 dk tur yok → agent 'susuyor'", v2["agentlar"]["e"]["durum"] == "bekle" and "susuyor" in v2["agentlar"]["e"]["rozet"])
c("üst agent hiç çalışmadıysa 'hata'", v2["ust"]["durum"] == "hata")
v3 = G.gorunum([], [], [], AN)
import html as _html  # noqa: E402
c("hiç veri yokken 'henüz çalışmıyor' (metin HTML olarak kaçırılmış gelir)",
  _html.unescape(v3["su_an"]["baslik"]).startswith("Agent'lar henüz") and v3["anlik"] is None)

print("sayfa")
sablon = open(os.path.join(BURASI, "sunum", "agent_katmanlari.html"), encoding="utf-8").read()
sy = G.sayfa(sablon, v)
_yon = open(os.path.join(BURASI, "pages", "yonetim.py"), encoding="utf-8").read()
c("Claude anahtarı kartın içinde; kartın bastığı düğmeler ekranda var", 'id="oto"' in sablon and '".st-key-ag_oto_"' in sablon
  and '(("ac", "true"), ("kapat", "false"))' in _yon and 'key="ag_oto_" + _ok' in _yon)
c("veri sayfaya enjekte edilir, açık tema", "window.SYNAPSE_CANLI = " in sy and 'data-tema="acik"' in sy)
c("enjekte edilen JSON </script> içeremez", "</script" not in sy.split("window.SYNAPSE_CANLI = ")[1].split(";</script>")[0])
c("sayfada canlı mod var, simülasyon canlıda otomatik oynamaz",
  "function canliCiz" in sablon and re.search(r"if \(window\.SYNAPSE_CANLI\) \{ canliCiz", sablon)
  and "else { sifirla(); if (!azHareket)" in sablon)
_boy = sablon.split("function boyutla()")[1].split("function canliCiz")[0]
c("canlı ekran çerçeveyle birlikte Streamlit kabını da uzatır (alttaki düğmelerin üstüne binmez)",
  "childElementCount === 1" in _boy and "el.style.height = h" in _boy and "minHeight" in _boy)
_yon = open(os.path.join(BURASI, "pages", "yonetim.py"), encoding="utf-8").read()
c("Agent katmanları ilk çizim yüksekliği içeriği alacak kadar (≥ 2400)",
  int(re.search(r"_bilesen\.html\(_AG\.sayfa\(_sablon, _v\), height=(\d+)", _yon).group(1)) >= 2400)
c("canlıda 'Tam test kapısı' kutusu 'Doğrulama' olarak adlandırılır (sunucuda test koşmaz)",
  'tt[0].textContent = "Doğrulama"' in sablon)
c("sayfadaki kontrol eşlemesi enerji_agent kontrol kodlarıyla aynı",
  all(k in sablon for k in ("diyagram_toplami", "gunluk_dongu", "sayac_erisimi", "donmus_veri", "veri_kalitesi",
                            "hava_durumu", "yerel_bulut", "portal_sagligi")))
_ea = os.path.join(BURASI, "..", "hvac", "deneme", "enerji_agent.py")
if os.path.exists(_ea):
    _kodlar = set(re.findall(r'\("([a-z_]+)", "[^"]+", k_', open(_ea, encoding="utf-8").read()))
    _mz = os.path.join(BURASI, "..", "hvac", "deneme", "mekanik_zeka_agent.py")
    _kodlar |= set(re.findall(r'\("([a-z_]+)", "[^"]+", k_', open(_mz, encoding="utf-8").read()))
    _kodlar |= set(re.findall(r'\("([a-z_]+)", "[^"]+", k_', open(os.path.join(BURASI, "synapse_agent.py"),
                                                               encoding="utf-8").read()))
    c("üç agent'ın 51 kontrolünün hepsi ekranda adlandırılmış", _kodlar == set(G.KONTROL_AD) - AYLIK and len(_kodlar) == 51,
      _kodlar ^ set(G.KONTROL_AD))
    _kodlar |= AYLIK
    _sayfa_kod = set(re.findall(r'\["([a-z_]+)"[\],]', sablon.split("var KONTROL_KOD")[1].split("var DURUM_SIRA")[0]))
    _sayfa_kod |= set(re.findall(r', "([a-z_]+)"\]', sablon.split("var KONTROL_KOD")[1].split("var DURUM_SIRA")[0]))
    c("sayfadaki eşlemede geçen her kod gerçek bir kontrol", _sayfa_kod and _sayfa_kod <= _kodlar, _sayfa_kod - _kodlar)

print("\n%d geçti, %d kaldı" % (gecti, kaldi))
sys.exit(1 if kaldi else 0)
