# -*- coding: utf-8 -*-
"""mekanik_zeka_agent.py testi — sahte klasör, sahte saat, sahte ağ. Gerçek veriye ve ağa dokunmaz."""
import csv
import json
import os
import sys
import tempfile
from datetime import datetime, timedelta

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
import enerji_agent as C  # noqa: E402
import mekanik_zeka_agent as M  # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ek=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("PASS " + ad)
    else:
        kaldi += 1
        print("FAIL %s   %s" % (ad, ek))


SIMDI = datetime(2026, 11, 11, 12, 0)


def satir(lok, status="OK", severity="OPTIMAL", rule="", sat="OK", action="Optimal"):
    return {"Location": lok, "Status": status, "Severity": severity, "Rule": rule, "SAT Status": sat, "Action": action}


ARAYUZ = open(os.path.join(BURASI, "static", "index.html"), encoding="utf-8").read()


class Kur:
    def __init__(self, analiz_dk=5, oat=11.4, satirlar=None, oz="GECTI", oto_yazim="2026-11-11T08:00:20",
                 donmus=False, grafik_dk=5, kural=(True, 8, 23)):
        self.tmp = tempfile.TemporaryDirectory()
        self.d = self.tmp.name
        os.makedirs(os.path.join(self.d, "configs"))
        os.makedirs(os.path.join(self.d, "ahu_okuma_gecmis"))
        satirlar = satirlar if satirlar is not None else [satir("AHU-%d" % i) for i in range(20)]
        self.json("hvac_ahu_analiz_sonuclari.json", {
            "timestamp": (SIMDI - timedelta(minutes=analiz_dk)).isoformat(), "ahu_sayisi": len(satirlar),
            "oat": oat, "sonuc": {"recs_table": {"rows": satirlar}}})
        self.json(os.path.join("configs", "uretim_tuketim_gecmis.json"), [
            {"timestamp": (SIMDI - timedelta(minutes=grafik_dk)).strftime("%Y-%m-%d %H:%M:%S"),
             "uretilen_kw": 1330, "talep_kw": 1811}])
        self.json(os.path.join("configs", "oz_test_sonuc.json"),
                  {"durum": oz, "gecen": 197 if oz == "GECTI" else 190, "toplam": 197,
                   "kalan_dosyalar": [] if oz == "GECTI" else ["test_kural_onceligi.py"]})
        self.json(os.path.join("configs", "oto_set_durum.json"), {"donem": "gunduz", "zaman": oto_yazim})
        for i in range(4):
            z = (SIMDI - timedelta(minutes=10 * (4 - i))).strftime("%Y%m%d_%H%M")
            with open(os.path.join(self.d, "ahu_okuma_gecmis", "ahu_bacnet_%s.csv" % z), "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                w.writerow(["Timestamp", "AHU_Adi", "Lokasyon", "Nokta_Tipi", "Deger", "Durum"])
                for a in range(10):
                    for n in ("SAT", "RAT", "VANA"):
                        w.writerow([z, "AHU-%d" % a, "MAS-1", n, 20.0 + a + (0 if donmus else i * 0.1), "OK"])
        self.kural = kural
        self.api = {"/api/health": 200, "/api/last_auto_analysis": 200, "/api/instruction-guide": 200,
                    "/api/uretim_tuketim_gecmis": 200}
        self.sayfalar = {
            "/": (200, '<a href="/hvac">HVAC</a> <a href="/enerji">Enerji</a>'), "/hvac": (200, "<html>"),
            "/enerji": (200, "<html>"),
            "/api/maintenance": (200, json.dumps({"success": True, "data": {"cards": {
                "AHU-1": {"supply_sensor": "OK", "return_sensor": "FAULTY"}}},
                "components": ["supply_sensor", "return_sensor"], "statuses": ["OK", "FAULTY", "MAINTENANCE", "N/A"]})),
            "/api/maintenance/AHU-1": (200, json.dumps({"success": True})),
            "/api/settings": (200, json.dumps({"success": True, "settings": {"TARGET_DT_CHILLER": 5.0},
                                                "limits": {"TARGET_DT_CHILLER": [2.0, 7.0]}})),
            "/api/chiller_fcu_ayarlari": (200, json.dumps({"success": True, "ayarlar": {}})),
        }
        self.internet = 200
        self.istekler = []
        self.bekleme = []
        self.o = M.ortam(dizin=self.d, simdi=SIMDI, http=self.http, bekle=self.bekleme.append,
                         bulut={"url": "http://db", "key": "k", "lokasyon_id": "maslak"})

    def json(self, ad, veri):
        with open(os.path.join(self.d, ad), "w", encoding="utf-8") as f:
            json.dump(veri, f)

    def http(self, url, yontem="GET", basliklar=None, govde=None, zaman_asimi=15):
        self.istekler.append((yontem, url, govde))
        if url.startswith(M.PORTAL):
            yol = url[len(M.PORTAL):] or "/"
            if yol in self.sayfalar:
                return self.sayfalar[yol]
            if yol.startswith("/static/"):                 # arayüz dosyaları (aşama 3)
                return (200, ARAYUZ) if yol == "/static/index.html" else (200, "x" * 200_000)
        for uc, kod in self.api.items():
            if url.endswith(uc):
                return kod, ('{"adimlar": ["Vanayı kontrol et, çalıştır"]}' if uc == "/api/instruction-guide" else "x")
        if "open-meteo" in url:
            return (self.internet, "{}") if self.internet == 200 else (None, "getaddrinfo failed")
        if "/ayarlar?" in url:
            if self.kural is None:
                return 503, "hata"
            a, g, ge = self.kural
            return 200, json.dumps([{"key": "oto_set_aktif", "value": "true" if a else "false"},
                                    {"key": "oto_gunduz_saat", "value": str(g)}, {"key": "oto_gece_saat", "value": str(ge)}])
        return 201, ""

    def tur(self):
        return C.tur(self.o, M.KONTROLLER)


def anahtarlar(s):
    return sorted(b["anahtar"] for b in s["bulgular"])


def durumlar(s):
    return {k["kod"]: k["durum"] for k in s["kontroller"]}


# 1) Sağlıklı
k = Kur()
s = k.tur()
c("sağlıklı Mekanik Zeka'da bulgu yok", s["bulgular"] == [], anahtarlar(s))
c("on sekiz kontrolün hepsi geçti (watchdog elle çalıştırmada atlanır)", set(durumlar(s).values()) <= {"gecti", "atlandi"} and durumlar(s)["watchdog"] == "atlandi" and len(s["kontroller"]) == 18, durumlar(s))
c("arayüz ve talimat/PDF (aşama 3) gerçek index.html ile geçti",
  durumlar(s)["arayuz"] == "gecti" and durumlar(s)["talimat_pdf"] == "gecti", durumlar(s))
post = [g for y, u, g in k.istekler if y == "POST" and "agent_turlar" in u]
c("tur 'mekanik_zeka' agent'ı olarak yazılır", post and post[0]["agent"] == "mekanik_zeka", post[:1])
c("durum dosyası Enerji agent'ınkinden ayrı (durum/ katmanında)",
  os.path.exists(os.path.join(k.d, "durum", "mekanik_zeka_agent_durum.json"))
  and not os.path.exists(os.path.join(k.d, "durum", "enerji_agent_durum.json")))

# 2) Portal / API
k = Kur()
k.api["/api/health"] = None
s = k.tur()
b = [x for x in s["bulgular"] if x["kontrol"] == "portal_api"]
c("8005 yanıt vermiyorsa kritik (bir kez yeniden dener)", b and b[0]["onem"] == "kritik" and 20 in k.bekleme)
k = Kur()
k.api["/api/instruction-guide"] = 500
s = k.tur()
c("tek uç bozuksa uyarı", any(x["anahtar"] == "portal_api:uclar" and x["onem"] == "uyari" for x in s["bulgular"]))
k = Kur()
k.api["/api/last_auto_analysis"] = 404
c("henüz analiz yoksa (404) uç hatası sayılmaz", not any(x["kontrol"] == "portal_api" for x in k.tur()["bulgular"]))

# 3) Otomatik analiz
# 24.11.2026: analiz 2 saatte bir → olağan aralık (≤ 2 sa + süre payı) bulgu üretmez
c("analiz 2 saat once → bulgu yok (olagan aralik)", not any(x["anahtar"] == "otomatik_analiz:gecikti"
                                                         for x in Kur(analiz_dk=130).tur()["bulgular"]))
c("analiz 5 saat gecikti → uyarı", any(x["anahtar"] == "otomatik_analiz:gecikti" and x["onem"] == "uyari"
                                      for x in Kur(analiz_dk=300).tur()["bulgular"]))
c("analiz 10 saat gecikti → kritik", any(x["anahtar"] == "otomatik_analiz:gecikti" and x["onem"] == "kritik"
                                        for x in Kur(analiz_dk=600).tur()["bulgular"]))
# Analiz sıklığı Ayarlar'dan (ANALIZ_PERIYOT_DK): gecikme sınırı sıklığa uyar
def _sik(dk, **kw):
    k = Kur(**kw)
    k.json(os.path.join("configs", "hvac_settings.json"), {"ANALIZ_PERIYOT_DK": dk})
    return k.tur()["bulgular"]
_b = [x for x in _sik(5, analiz_dk=50, grafik_dk=50) if x["kontrol"] in ("otomatik_analiz", "talep_uretim")]
c("5 dk sıklıkta 50 dk gecikme uyarı, metinde sıklık yazar", len(_b) == 2 and all(x["onem"] == "uyari" for x in _b)
  and "5 dakikada bir" in _b[0]["beklenen"], _b)
c("5 dk sıklıkta 30 dk olağan", not [x for x in _sik(5, analiz_dk=30, grafik_dk=30) if x["kontrol"] in ("otomatik_analiz", "talep_uretim")])
_k = Kur(analiz_dk=63, grafik_dk=63)
_k.json(os.path.join("configs", "hvac_settings.json"), {"ANALIZ_PERIYOT_DK": 10})
_t = (SIMDI - timedelta(minutes=2)).timestamp()
os.utime(os.path.join(_k.d, "configs", "hvac_settings.json"), (_t, _t))
c("sıklık 2 dk önce düşürüldüyse sahte gecikme uyarısı yok",
  not [x for x in _k.tur()["bulgular"] if x["kontrol"] in ("otomatik_analiz", "talep_uretim")])
c("240 dk sıklıkta 5 saat olağan", not [x for x in _sik(240, analiz_dk=300) if x["kontrol"] == "otomatik_analiz"])
c("santralsiz analiz → kritik", any(x["anahtar"] == "otomatik_analiz:bos" for x in Kur(satirlar=[]).tur()["bulgular"]))

# 4) Dış hava
s = Kur(oat=20.0).tur()
c("analiz varsayılan 20 °C ile yapıldıysa yakalanır", "dis_hava:varsayilan" in anahtarlar(s), anahtarlar(s))
c("gerçek dış hava (20,3) yakalanmaz", "dis_hava:varsayilan" not in anahtarlar(Kur(oat=20.3).tur()))

# 5) AHU verisi ve sensör mantığı
sat = [satir("AHU-%d" % i) for i in range(14)] + [satir("AHU-V%d" % i, "ANALIZ_DISI", "CRITICAL", "SKIP_VERI_YOK", "NO DATA") for i in range(6)]
s = Kur(satirlar=sat).tur()
b = [x for x in s["bulgular"] if x["kontrol"] == "ahu_veri"]
c("santrallerin %30'undan veri yoksa yakalanır, santraller listelenir", b and "6 / 20" in b[0]["baslik"] and "AHU-V0" in b[0]["bulunan"])
sat = [satir("AHU-%d" % i) for i in range(19)] + [satir("AHU-V", "ANALIZ_DISI", "CRITICAL", "SKIP_VERI_YOK")]
c("tek santralde veri yoksa bulgu açılmaz", "ahu_veri:veri_yok" not in anahtarlar(Kur(satirlar=sat).tur()))
sat = [satir("AHU-%d" % i) for i in range(18)] + [satir("AHU-S", "ANALIZ_DISI", "WARNING", "SENSOR", "SENSOR_FAULT", "ANALİZ DIŞI — Sensör Arızası"),
                                                 satir("AHU-X", "OK", "OPTIMAL", "", "SENSOR_FAULT")]
s = Kur(satirlar=sat).tur()
b = [x for x in s["bulgular"] if x["kontrol"] == "sensor_mantigi"]
c("sensör arızalı satır OPTİMAL sayılıyorsa kritik (doğru ayrılan sayılmaz)",
  b and b[0]["onem"] == "kritik" and "AHU-X" in b[0]["bulunan"] and "AHU-S" not in b[0]["bulunan"])
sat = [satir("AHU-%d" % i) for i in range(19)] + [satir("AHU-K", "SENSOR_FAULT", "WARNING", "SENSOR_FAULT", "SENSOR_FAULT",
                                                       "Sensör Arızalı - ΔT Bant Kontrolü Atlandı")]
c("bakım kartında arızalı sensör (MZ-9): SENSOR_FAULT + UYARI doğrudur, bulgu açılmaz",
  "sensor_mantigi:optimal" not in anahtarlar(Kur(satirlar=sat).tur()))
sat[-1] = satir("AHU-K", "SENSOR_FAULT", "OPTIMAL", "SENSOR_FAULT", "SENSOR_FAULT")
c("aynı satır OPTİMAL görünüyorsa yakalanır (Maslak MAS-2 vakası)",
  "sensor_mantigi:optimal" in anahtarlar(Kur(satirlar=sat).tur()))
c("STOP santralleri (SKIP_STOP, OPTIMAL) normaldir", Kur(satirlar=[satir("A", "ANALIZ_DISI", "OPTIMAL", "SKIP_STOP", "STANDBY")] * 20).tur()["bulgular"] == [])

# 5b) Tutarsız satırlar ve ortalama skor kaydı (22.12.2026)
def _den(ad, denetim=""):
    r = satir(ad)
    r["Name"], r["Denetim"] = ad, denetim
    return r


c("denetim alanı yoksa (eski sürüm) tutarsız kontrolü atlanır", durumlar(Kur().tur())["tutarsiz"] == "atlandi")
c("hiç tutarsız satır yoksa bulgu yok",
  "tutarsiz:satir" not in anahtarlar(Kur(satirlar=[_den("AHU-%d" % i) for i in range(5)]).tur()))
s = Kur(satirlar=[_den("AHU-1"), _den("AHU-2", "K07: ısıtma modunda soğutma alarmı | K14: skor önemle uyuşmuyor")]).tur()
b = [x for x in s["bulgular"] if x["anahtar"] == "tutarsiz:satir"]
c("tutarsız satır varsa uyarı, santral ve denetim kodları bulguda",
  b and b[0]["onem"] == "uyari" and "AHU-2" in b[0]["bulunan"] and "AHU-1" not in b[0]["bulunan"]
  and "K07" in b[0]["olasi_yer"] and "K14" in b[0]["olasi_yer"], b)

M._kayit_kodu_zamani = lambda: SIMDI - timedelta(days=1)


def _gecmis(k, satirlar, sutun=True):
    alanlar = ["Tarih", "Analiz_Zamani", "Kritik_Sorun_Adet", "Uyari_Adet", "Optimal_Adet"] + (["Ort_Skor"] if sutun else [])
    with open(os.path.join(k.d, "hvac_analysis_history.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=alanlar, extrasaction="ignore")
        w.writeheader()
        for r in satirlar:
            w.writerow(r)
    return k


_SON = {"Tarih": "2026-11-11", "Analiz_Zamani": "2026-11-11 11:00:00", "Kritik_Sorun_Adet": 2, "Uyari_Adet": 5, "Optimal_Adet": 40}
c("geçmiş dosyası yoksa ortalama skor kontrolü atlanır", durumlar(Kur().tur())["ort_skor"] == "atlandi")
c("son kayıtta ortalama skor varsa bulgu yok",
  "ort_skor:bos" not in anahtarlar(_gecmis(Kur(), [dict(_SON, Ort_Skor=3.4)]).tur()))
b = [x for x in _gecmis(Kur(), [dict(_SON, Ort_Skor=3.1), dict(_SON, Ort_Skor="")]).tur()["bulgular"] if x["anahtar"] == "ort_skor:bos"]
c("son kayıtta ortalama skor boşsa uyarı", b and b[0]["onem"] == "uyari" and "boş" in b[0]["bulunan"], b)
c("sütun hiç yoksa da uyarı",
  "ort_skor:bos" in anahtarlar(_gecmis(Kur(), [_SON], sutun=False).tur()))
c("analiz edilen santral yoksa boş ortalama normaldir",
  "ort_skor:bos" not in anahtarlar(_gecmis(Kur(), [dict(_SON, Kritik_Sorun_Adet=0, Uyari_Adet=0, Optimal_Adet=0)]).tur()))
M._kayit_kodu_zamani = lambda: SIMDI
k = _gecmis(Kur(), [dict(_SON, Ort_Skor="")])
c("kod kurulmadan önce yazılmış kayıt sayılmaz (yayın sonrası ilk analizi bekler)",
  "ort_skor:bos" not in anahtarlar(k.tur()) and durumlar(k.tur())["ort_skor"] == "atlandi")
M._kayit_kodu_zamani = lambda: SIMDI - timedelta(days=1)

# 6) Donmuş okuma, grafik, öz test
s = Kur(donmus=True).tur()
c("son 4 okuma birebir aynıysa donmuş AHU kritik", any(x["anahtar"] == "donmus_ahu:son_okumalar" and x["onem"] == "kritik" for x in s["bulgular"]))
c("grafik 2 saatlik aralikta bayat sayilmaz", "talep_uretim:bayat" not in anahtarlar(Kur(grafik_dk=130).tur()))
c("grafik 5 saat güncellenmediyse uyarı", "talep_uretim:bayat" in anahtarlar(Kur(grafik_dk=300).tur()))
s = Kur(oz="KALDI").tur()
b = [x for x in s["bulgular"] if x["kontrol"] == "oz_test"]
c("öz test kaldıysa kritik, kalan dosya yazılır", b and b[0]["onem"] == "kritik" and "test_kural_onceligi.py" in b[0]["bulunan"])
s = Kur().tur()
c("öz test geçti, ayar farkı yok → bulgu yok", not [x for x in s["bulgular"] if x["kontrol"] == "oz_test"])
# Lokasyona özgü eşik normaldir: geçen öz testte yalnız BİLGİ (30.11.2026)
_k = Kur()
_k.json(os.path.join("configs", "oz_test_sonuc.json"),
        {"durum": "GECTI", "gecen": 201, "toplam": 201, "kalan_dosyalar": [],
         "ayar_farki": [{"ad": "TARGET_AIR_DT_AHU_HEAT", "varsayilan": 10.0, "lokasyon": 3}]})
b = [x for x in _k.tur()["bulgular"] if x["kontrol"] == "oz_test"]
c("ayar farkı varsa yalnız bilgi bulgusu (kritik değil)",
  len(b) == 1 and b[0]["onem"] == "bilgi" and "TARGET_AIR_DT_AHU_HEAT" in b[0]["bulunan"])

# 7) Oto-set (yalnız izler)
s = Kur(oto_yazim="2026-11-05T08:00:20").tur()
b = [x for x in s["bulgular"] if x["kontrol"] == "oto_set"]
c("son geçiş (bugün 08:00) uygulanmadıysa kritik", b and b[0]["onem"] == "kritik" and "11.11 08:00" in b[0]["baslik"]
  and "05.11.2026 08:00" in b[0]["bulunan"], b[0]["baslik"] if b else "")
c("oto-set için agent'ın denediği: yalnızca izler", b and "dokunmaz" in b[0]["denenen"])
k = Kur(oto_yazim="2026-11-10T23:00:10")
k.o._simdi = datetime(2026, 11, 11, 8, 20)             # 08:00 geçişinin üzerinden 30 dk geçmedi
c("geçiş saatinden sonra 30 dk pay tanınır", not any(x["kontrol"] == "oto_set" for x in k.tur()["bulgular"]))
c("oto-set kapalıysa (merkez ayarı) kontrol atlanır", durumlar(Kur(oto_yazim="2026-11-01T08:00:00", kural=(False, 8, 23)).tur())["oto_set"] == "atlandi")
c("kural okunamazsa atlanır, sorun sayılmaz", durumlar(Kur(kural=None).tur())["oto_set"] == "atlandi")
s = Kur(oto_yazim="2026-11-10T23:00:30").tur()
c("dünkü 23:00 yazıldı ama bugünkü 08:00 yazılmadıysa yine yakalanır", any(x["kontrol"] == "oto_set" for x in s["bulgular"]))
_kod = open(os.path.join(BURASI, "mekanik_zeka_agent.py"), encoding="utf-8").read()
_govde = _kod.split('"""', 2)[2]
c("agent oto_set / bacnet_writer'ı içe aktarmaz ve yazmaz",
  "import oto_set" not in _govde and "from oto_set" not in _govde and "bacnet_writer" not in _govde)
c("agent süreç başlatmaz / durdurmaz, dosyaya yazmaz", "subprocess" not in _govde and "to_csv" not in _govde
  and "open(" not in _govde.replace("with open(p, encoding", "").replace("with open(os.path.join(klasor, f), newline", "")
  .replace('with open(yol, newline="", encoding="utf-8-sig") as f', ""))   # ort_skor: yalnız okur

# 8) İnternet: bilgi (iş emri açmaz)
k = Kur()
k.internet = None
s = k.tur()
b = [x for x in s["bulgular"] if x["kontrol"] == "internet"]
c("internet yoksa 'bilgi' bulgusu (iş emri açmaz), sebep yazılır", b and b[0]["onem"] == "bilgi" and "getaddrinfo" in b[0]["bulunan"])

# 9) Watchdog iki agent'ı da izler
_wd = open(os.path.join(BURASI, "portal_watchdog.py"), encoding="utf-8").read()
c("watchdog Enerji ve Mekanik Zeka agent'larını ayrı ayrı başlatır",
  '"enerji_agent.py"' in _wd and '"mekanik_zeka_agent.py"' in _wd and "procs.append(_agent" not in _wd)

# 10) Giriş ekranı, watchdog, bakım kartı, ayarlar
k = Kur()
k.sayfalar["/hvac"] = (500, "hata")
k.sayfalar["/enerji"] = (500, "hata")
b = [x for x in k.tur()["bulgular"] if x["kontrol"] == "giris_qr"]
c("açılmayan /hvac ve /enerji tek bulguda", len(b) == 1 and "/hvac" in b[0]["bulunan"]
  and "/enerji" in b[0]["bulunan"], b)
# Saha QR'ı kaldırıldı (26.11.2026): agent artık /bakim ve /api/qr-config istemez
_ag = open(os.path.join(BURASI, "mekanik_zeka_agent.py"), encoding="utf-8").read()
c("agent QR uçlarını denetlemez", '_json(o, "/api/qr-config")' not in _ag and '"/bakim/AGENT-TEST"' not in _ag)
k = Kur()
k.sayfalar["/"] = (200, "<html>bos</html>")
c("giriş ekranında HVAC/Enerji bağlantısı yoksa bulgu", "giris_qr:giris" in anahtarlar(k.tur()))
k = Kur()
k.api["/api/health"] = None
for uc in ("/", "/api/maintenance", "/api/settings"):
    k.sayfalar[uc] = (None, "refused")
d = durumlar(k.tur())
c("8005 kapalıyken giriş / bakım / ayar kontrolleri atlanır (portal_api bildirir)",
  d["giris_qr"] == d["bakim_karti"] == d["ayarlar"] == "atlandi", d)

k = Kur()
k.o.watchdog_pid, k.o.surec_canli = 4321, lambda pid: False
b = [x for x in k.tur()["bulgular"] if x["kontrol"] == "watchdog"]
c("watchdog süreci yoksa kritik", len(b) == 1 and b[0]["onem"] == "kritik" and "4321" in b[0]["baslik"], b)
k = Kur()
k.o.watchdog_pid, k.o.surec_canli = 4321, lambda pid: pid == 4321
c("watchdog çalışıyorsa geçer", durumlar(k.tur())["watchdog"] == "gecti")
c("süreç denetimi gerçek süreçte çalışır (kendisi ve üst süreci canlı)",
  M._surec_canli(os.getpid()) and M._surec_canli(os.getppid()))

k = Kur()
k.sayfalar["/api/maintenance"] = (200, json.dumps({"success": True, "data": {"cards": {
    "AHU-1": {"supply_sensor": "BOZUK"}}}, "components": ["supply_sensor"], "statuses": ["OK", "FAULTY"]}))
a = anahtarlar(k.tur())
c("bakım kartında geçersiz durum yakalanır", "bakim_karti:durum" in a, a)
k = Kur()
k.sayfalar["/api/maintenance/AHU-1"] = (500, "x")
c("tek cihazın bakım kartı açılmazsa bulgu", "bakim_karti:tek" in anahtarlar(k.tur()))

k = Kur()
k.sayfalar["/api/settings"] = (200, json.dumps({"success": True, "settings": {"TARGET_DT_CHILLER": 9.0},
                                                "limits": {"TARGET_DT_CHILLER": [2.0, 7.0]}}))
b = [x for x in k.tur()["bulgular"] if x["anahtar"] == "ayarlar:sinir"]
c("aralık dışı ayar yakalanır", len(b) == 1 and "TARGET_DT_CHILLER=9.0" in b[0]["bulunan"], b)
k = Kur()
k.sayfalar["/api/chiller_fcu_ayarlari"] = (500, "x")
c("Chiller/FCU ayarları okunamazsa bulgu", "ayarlar:chiller_fcu" in anahtarlar(k.tur()))
k = Kur()
with open(os.path.join(k.d, "ahu_nokta_konfig.json"), "w", encoding="utf-8") as f:
    f.write('[{"gateway_ip": "192.168.0.6"}]')
with open(os.path.join(k.d, "configs", "ahu_nokta_konfig.json"), "w", encoding="utf-8") as f:
    f.write('[{"gateway_ip": "192.168.0.5"}]')
b = [x for x in k.tur()["bulgular"] if x["anahtar"] == "ayarlar:nokta_kopya"]
c("BACnet nokta dosyasının iki kopyası farklıysa bilgi bulgusu", len(b) == 1 and b[0]["onem"] == "bilgi", b)
k = Kur()
k.sayfalar["/api/chiller_fcu_ayarlari"] = (500, "x")
c("yeni kontroller portala yalnız GET atar (ayar / bakım kartı kaydetmez)",
  not any(y != "GET" and u.startswith(M.PORTAL) for y, u, _ in k.istekler))

print("\n%d/%d PASS" % (gecti, gecti + kaldi))
sys.exit(1 if kaldi else 0)
