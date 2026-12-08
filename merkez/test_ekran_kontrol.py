# -*- coding: utf-8 -*-
"""ekran_kontrol.py testi (agent aşama 3) — ağ yok.

    python test_ekran_kontrol.py         → saf denetimler + kaynak kuralları (saniyeler)
    python test_ekran_kontrol.py --tam   → + gerçek çizim: örnek veri sunucusuyla tam tur (~2-3 dk)
"""
import ast
import json
import os
import sys
import urllib.request

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
import ekran_kontrol as E  # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ek=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("  ✓ " + ad)
    else:
        kaldi += 1
        print("  ✗ %s   %s" % (ad, ek))


print("Görünür metin ve boş değer")
_md = ('<style>.a{x:NaN}</style><script>if(isNaN(v)) v = null;</script><!-- None -->'
       '<div class="k" data-deger="nan">Toplam <b>1.234</b> kWh</div>')
c("stil, betik, yorum ve öznitelikler görünmez", E.gorunur_metin(_md).split() == ["Toplam", "1.234", "kWh"])
c("gizli 'nan' boş değer sayılmaz", E.denetle("a", "A", metinler=[_md]) == [])
_s = E.denetle("ana", "Ana sayfa", metinler=["<p>Şebeke: nan kWh</p>", "Kojen None", "Tanınan, Nane, finans"])
c("görünür nan / None bulunur, Türkçe kelime içindeki 'nan' bulunmaz",
  len(_s) == 1 and _s[0]["ayirt"] == "ana:bos_deger" and _s[0]["onem"] == "uyari"
  and "Şebeke: nan kWh" in _s[0]["bulunan"] and "Kojen None" in _s[0]["bulunan"] and "Tanınan" not in _s[0]["bulunan"], _s)
c("agent'ın kendi bulgusu (uyarı listesinde) boş değer sayılmaz",
  E.denetle("ana", "A", metinler=["Merkez: 🤖 MASLAK detayı ekranında boş değer (nan)"]) == [])
c("&lt;etiket&gt; kaçışı açılır", "<b>" in E.gorunur_metin("&lt;b&gt;"))

print("\nDenetim")
_s = E.denetle("detay:maslak", "MASLAK detayı", istisnalar=["KeyError: 'Tarih'"],
               hata_kutulari=["<b>Veri</b> okunamadı"], dugmeler={"detay_geri": True},
               beklenen_dugmeler=("detay_geri", "yok_dugme"), sekmeler=["Dashboard"],
               beklenen_sekmeler=("Dashboard", "Canlı İzleme"))
_a = {x["ayirt"]: x for x in _s}
c("istisna kritik", _a.get("detay:maslak:istisna", {}).get("onem") == "kritik"
  and "KeyError" in _a["detay:maslak:istisna"]["bulunan"], _s)
c("hata kutusu uyarı, düz metin", _a.get("detay:maslak:hata_kutusu", {}).get("bulunan") == "Veri okunamadı")
c("eksik ve devre dışı düğme ayrı", _a.get("detay:maslak:dugme_yok", {}).get("bulunan") == "yok_dugme"
  and _a.get("detay:maslak:dugme_kapali", {}).get("bulunan") == "detay_geri")
c("eksik sekme", _a.get("detay:maslak:sekme_yok", {}).get("bulunan") == "Canlı İzleme")
c("sorunsuz ekran boş liste", E.denetle("x", "X", dugmeler={"a": False}, beklenen_dugmeler=("a",)) == [])
c("ayırt anahtarları kararlı (aynı sorun her turda aynı bulgu)",
  [x["ayirt"] for x in E.denetle("k", "K", hata_kutulari=["a"])]
  == [x["ayirt"] for x in E.denetle("k", "K", hata_kutulari=["b farklı metin"])])

_t = {"sorunlar": [{"ayirt": "detay:m:bos_deger", "bulunan": "nan °C"}]}
_v = E.tekrarsiz(_t, {"durum": "sorun", "sorunlar": [{"ayirt": "detay:m:grafik=Su:bos_deger", "bulunan": "nan °C"},
                                                    {"ayirt": "detay:m:grafik=Su:bos_deger2", "bulunan": "nan °C"},
                                                    {"ayirt": "detay:m:grafik=Su:istisna", "bulunan": "KeyError"}]})
c("grafik görünümü temel ekrandaki sorunu tekrar saymaz, yenisini sayar",
  [x["ayirt"] for x in _v["sorunlar"]] == ["detay:m:grafik=Su:bos_deger2", "detay:m:grafik=Su:istisna"]
  and _v["durum"] == "sorun")
c("yalnız tekrar varsa görünüm geçer",
  E.tekrarsiz(_t, {"durum": "sorun", "sorunlar": [{"ayirt": "x:bos_deger", "bulunan": "nan °C"}]})["durum"] == "gecti")

print("\nÇark durumları")
_v = json.dumps({"lok": {"maslak": {"durum": "on"}, "kartal": {"durum": "off"}, "bodrum": {"durum": "yok"}}})
_html = '<div class="ck-sahne" data-surum="1" data-veri="%s">' % _v.replace('"', "&quot;")
c("data-veri'den on / off / yok", E.cark_durumlari(["x", _html]) == {"maslak": "on", "kartal": "off", "bodrum": "yok"})
c("çark yoksa boş", E.cark_durumlari(["<div>eski</div>"]) == {})

print("\nAna süreç")
c("sonuç satırı uygulama çıktısından ayrılır",
  E._sonuc_satiri("log\n%s{\"ekranlar\": []}\nson satır" % E.ISARET) == {"ekranlar": []}
  and E._sonuc_satiri("yalnız log") is None)
_r = E.calistir(python=os.path.join(BURASI, "yok_python.exe"))
c("çocuk başlatılamazsa hata + zaman, son() aynı sonucu verir",
  "başlatılamadı" in _r["hata"] and _r["ekranlar"] == [] and _r["zaman"] and E.son() == _r, _r)
_r = E.calistir(zaman_asimi=0.05)
c("süre aşımı hata olur", "bitmedi" in (_r.get("hata") or ""), _r)
c("özet satırı", E.ozet({"ekranlar": [{"kod": "ana", "sorunlar": []}, {"kod": "detay:m", "sorunlar": [1]}]})
  == "2 ekran, 1 sorunlu (detay:m)" and E.ozet({"hata": "x"}) == "tamamlanamadı: x")
_s = E.son()
_s["hata"] = "değişti"
c("son() kopya döner (dışarıdan değişmez)", E.son()["hata"] != "değişti")

print("\nKaynak kuralları")
_kaynak = open(os.path.join(BURASI, "ekran_kontrol.py"), encoding="utf-8").read()
_ust = [n for n in ast.parse(_kaynak).body if isinstance(n, (ast.Import, ast.ImportFrom))]
_moduller = {a.name.split(".")[0] for n in _ust if isinstance(n, ast.Import) for a in n.names} | \
            {(n.module or "").split(".")[0] for n in _ust if isinstance(n, ast.ImportFrom)}
c("ana süreç tarafı yalnız stdlib (agent servisi streamlit yüklemez)",
  _moduller <= {"html", "json", "os", "re", "subprocess", "sys", "threading", "time", "datetime"}, _moduller)
import salt_okuma  # noqa: E402
c("bayrak salt_okuma ile aynı", E.BAYRAK == salt_okuma.EKRAN_KONTROL_BAYRAGI)
_app = open(os.path.join(BURASI, "app_merkez.py"), encoding="utf-8").read()
c("yapay zekâ analizi ekran kontrolünde başlatılmaz", "and not _IZLEYICI and not _EKRAN_KONTROL" in _app)
c("özet metrikleri app_merkez ile aynı", 'OZET_METRIKLERI = ("enerji", "dogalgaz", "sogutma", "su", "kojen")' in _app
  and E.OZET_METRIKLERI == ("enerji", "dogalgaz", "sogutma", "su", "kojen"))
c("Ayarlar sekmeleri app_merkez ile aynı", "st.tabs([%s])" % ", ".join('"%s"' % t for t in E.AYAR_SEKMELERI) in _app)
c("hiçbir düğmeye basılmaz (click çağrısı yok)",
  not any(isinstance(n, ast.Attribute) and n.attr == "click" for n in ast.walk(ast.parse(_kaynak))))
_sv = open(os.path.join(BURASI, "agent_servisi.py"), encoding="utf-8").read()
c("agent servisi ekran turunu ayrı iş parçacığında başlatır",
  'threading.Thread(target=ekran_dongu, name="ekran_kontrol", daemon=True).start()' in _sv)
import synapse_agent as S  # noqa: E402
import agent_gorunum as G  # noqa: E402
c("dört ekran kontrolü KONTROLLER'de ve adlı",
  all(k in [x[0] for x in S.KONTROLLER] and k in G.KONTROL_AD
      for k in ("ekran_ana", "ekran_detay", "ekran_ozet", "ekran_yonetim")))

print("\nSalt okuma (ekran kontrolü süreci)")
os.environ[E.BAYRAK] = "1"
salt_okuma.kur()
try:
    urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:9/rest/v1/ayarlar", data=b"{}", method="POST"),
                           timeout=1)
    _eng = False
except salt_okuma.YazmaEngellendi:
    _eng = True
except Exception:
    _eng = False
c("bayrakla her POST engellenir", _eng)
try:
    urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:9/rest/v1/rpc/synapse_sql_durumu", data=b"{}",
                                                  method="POST"), timeout=1)
    _ok = True
except salt_okuma.YazmaEngellendi:
    _ok = False
except Exception:
    _ok = True                                     # bağlantı hatası: engellenmedi demek
c("yalnız okuyan SQL durumu RPC'si serbest (Yönetim > SQL)", _ok)
del os.environ[E.BAYRAK]

if "--tam" in sys.argv:
    print("\nTam tur (örnek veri sunucusu)")
    for v in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        os.environ[v] = "http://127.0.0.1:9"
    os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
    import giris  # noqa: E402
    import _sim_sunucu  # noqa: E402
    _ortam = {"SYNAPSE_GIRIS_KULLANICI": "test", "SYNAPSE_GIRIS_PAROLA_HASH": giris.parola_hash_uret("yalniz-test"),
              "SYNAPSE_SIM_URL": _sim_sunucu.sunucu_baslat(8099)}
    _t = E.calistir(ek_ortam=_ortam)
    _g = {e["grup"] for e in _t["ekranlar"]}
    c("tur tamamlandı, dört grup çizildi", not _t.get("hata") and _g == {"ana", "detay", "ozet", "yonetim"},
      _t.get("hata"))
    _sorun = [(e["kod"], x["baslik"], x["bulunan"][:120]) for e in _t["ekranlar"] for x in e["sorunlar"]]
    c("örnek veride hiçbir ekranda sorun yok", not _sorun, _sorun[:5])
    c("kurulmamış lokasyon detayı ve grafik seçimleri çizildi",
      any(e["kod"] == "detay:kurulmamis" for e in _t["ekranlar"])
      and any(":grafik=" in e["kod"] for e in _t["ekranlar"]))
else:
    print("\n(tam tur atlandı: --tam)")

print("\n%d geçti, %d kaldı" % (gecti, kaldi))
sys.exit(1 if kaldi else 0)
