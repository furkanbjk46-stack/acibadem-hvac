# -*- coding: utf-8 -*-
"""portal_ekran.py testi (Enerji / Mekanik Zeka agent'ları, aşama 3) — ağ yok.

    python test_portal_ekran.py         → saf denetimler, kum havuzu, kaynak kuralları (saniyeler)
    python test_portal_ekran.py --tam   → + gerçek Enerji ekran turu bu klasörün verisiyle (~1-3 dk)
"""
import ast
import os
import re
import subprocess
import sys
import tempfile
import time

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")
import portal_ekran as P  # noqa: E402

gecti = kaldi = 0


def c(ad, kosul, ek=""):
    global gecti, kaldi
    if kosul:
        gecti += 1
        print("PASS " + ad)
    else:
        kaldi += 1
        print("FAIL %s   %s" % (ad, ek))


_APP = open(os.path.join(BURASI, "app_portal.py"), encoding="utf-8").read()
_KAYNAK = open(os.path.join(BURASI, "portal_ekran.py"), encoding="utf-8").read()

# 1) Denetim
_s = P.denetle("genel", "Enerji portalı", istisnalar=["KeyError: 'Tarih'"], hata_kutulari=["<b>Veri</b> yok"],
               metinler=["Şebeke: nan kWh", "Tanınan finans", "MASLAK detayı ekranında boş değer (nan)"],
               sekmeler=["PDF Rapor"], beklenen_sekmeler=("PDF Rapor", "Tahmin & Trend"))
_a = {x["ayirt"]: x for x in _s}
c("istisna kritik, hata kutusu uyarı (düz metin)", _a["genel:istisna"]["onem"] == "kritik"
  and _a["genel:hata_kutusu"]["bulunan"] == "Veri yok", _s)
c("görünür nan bulunur; Türkçe kelime ve agent'ın kendi uyarısı sayılmaz",
  _a["genel:bos_deger"]["bulunan"] == "Şebeke: nan kWh", _a.get("genel:bos_deger"))
c("eksik sekme", _a["genel:sekme_yok"]["bulunan"] == "Tahmin & Trend")
_t = {"sorunlar": [{"ayirt": "genel:bos_deger", "bulunan": "x nan"}]}
c("seçim çizimi temel ekrandaki sorunu tekrar saymaz",
  P.tekrarsiz(_t, {"sorunlar": [{"ayirt": "tahmin:bos_deger", "bulunan": "x nan"}]})["durum"] == "gecti")

# 2) Veri girişi karşılaştırması
_f = P.form_farklari({"entry_sebeke": 1000.0, "entry_kojen1": 0.0, "entry_su": 50.2, "entry_ch_set": 6.5},
                     {"Sebeke_Tuketim_kWh": 1000.3, "Kojen1_kWh": 812.0, "Su_Tuketimi_m3": float("nan"),
                      "Chiller_Set_Temp_C": None})
c("0,5 içindeki fark sayılmaz; dosyada boş alan karşılaştırılmaz; gerçek fark yazılır",
  _f == ["Kojen1_kWh: formda 0.0, dosyada 812.0"], _f)
_ss = dict(re.findall(r'_set_ss\("(entry_\w+)",\s*"(\w+)"', _APP))
c("form ↔ sütun eşlemesi app_portal._set_ss ile aynı",
  all(_ss.get(k) == v for k, v in P.FORM_ALANLARI), [(k, v, _ss.get(k)) for k, v in P.FORM_ALANLARI if _ss.get(k) != v])
c("sekme adları app_portal TAB_NAMES ile aynı", all('"%s"' % t in _APP.split("TAB_NAMES = [")[1].split("]")[0]
                                                    for t in P.SEKMELER))
c("tahmin hedefleri app_portal _TH_HEDEF ile aynı",
  '_TH_HEDEF = {"toplam": "Toplam tüketim", "sogutma": "Soğutma (chiller)"}' in _APP)
for anahtar in ("entry_tarih", "ed_tarih", "dash_month_select", "dash_cmp_year_select", "pdf_month_select",
                "pdf_mode_radio", "monthly_report_month", "view_start_date", "forecast_year_select", "gm_hedef"):
    c("seçim anahtarı app_portal'da var: " + anahtar, 'key="%s"' % anahtar in _APP)
c('"Özel Tarih Aralığı" seçeneği app_portal\'da var', '"Özel Tarih Aralığı"' in _APP)

# 3) Ana süreç
c("sonuç satırı çıktıdan ayrılır", P._sonuc_satiri("log\n%s{\"ekranlar\": []}\n" % P.ISARET) == {"ekranlar": []})
_r = P.enerji_calistir(python=os.path.join(BURASI, "yok_python.exe"))
c("çocuk başlatılamazsa hata + zaman", "başlatılamadı" in _r["hata"] and _r["ekranlar"] == [] and _r["zaman_sn"])
_sayac = []
P._son.clear()
_s1 = P.enerji_sonucu("X", simdi=1000, calistir=lambda d: _sayac.append(d) or {"ekranlar": [], "zaman_sn": 1000},
                      arka=False)
P.enerji_sonucu("X", simdi=1000 + P.TUR_SN - 1, calistir=lambda d: _sayac.append(d) or {"zaman_sn": 0}, arka=False)
P.enerji_sonucu("X", simdi=1000 + P.TUR_SN, calistir=lambda d: _sayac.append(d) or {"ekranlar": [], "zaman_sn": 9e9},
                arka=False)
c("ekran turu saatte bir çalışır (arada önbellek)", len(_sayac) == 2, _sayac)

import threading  # noqa: E402
_kapi = threading.Event()
_arka = []


def _yavas_tur(d):
    _arka.append(d)
    _kapi.wait(5)
    return {"ekranlar": [{"kod": "genel"}], "zaman_sn": 5000}


P._son.clear()
_ilk = P.enerji_sonucu("Y", simdi=5000, calistir=_yavas_tur)
_ikinci = P.enerji_sonucu("Y", simdi=5001, calistir=_yavas_tur)
c("arka planda: agent turu beklemez, ilk sonuç gelene dek atlanır, ikinci tur başlatılmaz",
  "sürüyor" in (_ilk.get("atla") or "") and "sürüyor" in (_ikinci.get("atla") or "") and len(_arka) == 1, (_ilk, _arka))
_kapi.set()
P._calisan["Y"].join(5)
c("arka plan turu bitince sonucu döner", P.enerji_sonucu("Y", simdi=5002, calistir=_yavas_tur)["ekranlar"] == [{"kod": "genel"}])

_iz = os.path.join(tempfile.mkdtemp(), "iz.jsonl")
with open(_iz, "w", encoding="utf-8") as _f:
    _f.write('{"t": "basla", "kod": "genel", "ad": "Enerji portalı"}\n'
             '{"t": "ekran", "grup": "genel", "kod": "genel", "ad": "Enerji portalı", "sure_sn": 300, "sorunlar": []}\n'
             '{"t": "ag", "hedef": "api.open-meteo.com:443", "sure": 21, "hata": "TimeoutError"}\n'
             '{"t": "ag", "hedef": "api.open-meteo.com:443", "sure": 21, "hata": "TimeoutError"}\n'
             '{"t": "basla", "kod": "veri_girisi", "ad": "Veri girişi (07.12.2026)"}\n')
_b, _tk, _y = P.ilerleme_oku(_iz)
c("ilerleme: biten ekranlar, takıldığı ekran, yavaş ağ özeti",
  len(_b) == 1 and _tk == "Veri girişi (07.12.2026)" and _y == ["api.open-meteo.com:443 (2 kez, 42 sn, TimeoutError)"],
  (_b, _tk, _y))
_r = P.enerji_calistir(zaman_asimi=0.05)
c("süre aşımında hata, biten ekran yoksa boş liste; ilerleme dosyası silinir",
  "bitmedi" in _r["hata"] and "0 ekran çizildi" in _r["hata"] and _r["ekranlar"] == [], _r)
# Takılma teşhisi (14.21): AppTest'in süre sınırı takılan betiği durduramıyor (Maslak 08.12.2026: 25 dk, 0 ekran)
c("çocukta yanıtsız ağ için süre sınırı ve yığın bekçisi kurulur",
  "socket.setdefaulttimeout(AG_SURE_SINIRI_SN)" in open(P.__file__, encoding="utf-8").read()
  and P.CIZIM_SINIRI_SN < P.YIGIN_SN < P.CIKIS_SN < P.SURE_SINIRI_SN)
_td = tempfile.mkdtemp()
with open(os.path.join(_td, "takil.py"), "w", encoding="utf-8") as _f:
    _f.write("def bekle(e):\n    e.wait(10)\n")
sys.path.insert(0, _td)
import takil  # noqa: E402
_ev = threading.Event()
_th = threading.Thread(target=takil.bekle, args=(_ev,), daemon=True)
_th.start()
time.sleep(0.2)
_yo = P.yigin_ozeti(sys._current_frames(), [_td])
_ev.set()
c("yığın özeti: kendi dosyamızdaki satır → beklediği alt çağrı",
  len(_yo) == 1 and _yo[0].startswith("takil.py:2 bekle → threading.py:") and "wait" in _yo[0], _yo)

_iz2 = os.path.join(tempfile.mkdtemp(), "iz.jsonl")
os.environ[P.ILERLEME] = _iz2
_cik = []
_ev2 = threading.Event()
_th2 = threading.Thread(target=takil.bekle, args=(_ev2,), daemon=True)
_th2.start()
P._su_an.update(kod="genel", ad="Enerji portalı", bas=time.monotonic())
P.yigin_bekcisi([_td], yigin_sn=0.2, cikis_sn=0.6, aralik=0.05, cikis=_cik.append)
time.sleep(1.2)
_ev2.set()
P._su_an.clear()
os.environ.pop(P.ILERLEME)
_yer, _kap = P.takilma_oku(_iz2)
c("bekçi: süre aşılınca takıldığı yeri bir kez yazar, sonra süreci kapatır",
  _kap and _cik == [3] and len(_yer) == 1 and _yer[0].startswith("takil.py:2 bekle"),
  (_yer, _kap, _cik, open(_iz2, encoding="utf-8").read()[:400]))
c("takılma kaydı yoksa boş", P.takilma_oku(os.path.join(_td, "yok.jsonl")) == ([], False))

_asil_run = P.subprocess.run


def _sahte_run(*a, **k):                             # çocuk takılıp bekçi tarafından kapatılmış gibi
    with open(k["env"][P.ILERLEME], "a", encoding="utf-8") as f:
        f.write('{"t": "basla", "kod": "genel", "ad": "Enerji portalı"}\n'
                '{"t": "yigin", "kod": "genel", "ad": "Enerji portalı", "sure": 270, '
                '"yerler": ["cloud_sync.py:88 baglan → ssl.py:1103 read"]}\n'
                '{"t": "cikis", "ad": "Enerji portalı", "sure": 360}\n')
    return P.subprocess.CompletedProcess(a, 3, "", "")


P.subprocess.run = _sahte_run
try:
    _r = P.enerji_calistir()
finally:
    P.subprocess.run = _asil_run
c("bekçi kapattıysa: hata takıldığı ekranı ve dosya / satırı söyler",
  "tur kesildi" in _r["hata"] and "takıldığı ekran: Enerji portalı" in _r["hata"]
  and "takıldığı yer: cloud_sync.py:88 baglan → ssl.py:1103 read" in _r["hata"]
  and _r["takilma"] == ["cloud_sync.py:88 baglan → ssl.py:1103 read"], _r)

c("özet", P.ozet({"ekranlar": [{"kod": "genel", "sorunlar": []}, {"kod": "rapor:x", "sorunlar": [1]}]})
  == "2 ekran, 1 sorunlu (rapor:x)" and P.ozet({"atla": "y"}) == "atlandı: y")

# 4) Kum havuzu (ayrı süreçte; bu süreci bozmamak için)
_tmp = tempfile.mkdtemp()
_kod = r'''
import os, sys, tempfile, urllib.request
sys.path.insert(0, %r)
import portal_ekran as P
izinli = tempfile.mkdtemp()
P.kum_havuzu([izinli])
sonuc = []
def dene(ad, f):
    try:
        f(); sonuc.append(ad + "=serbest")
    except P.YazmaEngellendi:
        sonuc.append(ad + "=engel")
    except Exception as e:
        sonuc.append(ad + "=serbest")      # bağlantı hatası vb.: engellenmedi
hedef = %r
dene("open_w", lambda: open(os.path.join(hedef, "a.csv"), "w"))
dene("open_r", lambda: open(__file__).read())
dene("mkstemp", lambda: tempfile.mkstemp(dir=hedef))
import time
_tmax, tempfile.TMP_MAX = tempfile.TMP_MAX, 10 ** 9   # Maslak'taki eski Python: Windows'ta TMP_MAX ≈ 2 milyar
_b = time.monotonic()
dene("mkstemp_eski_python", lambda: tempfile.mkstemp(suffix=".tmp", prefix="energy_", dir=hedef))
sonuc[-1] += "" if time.monotonic() - _b < 5 else "_YAVAS"
tempfile.TMP_MAX = _tmax
dene("replace", lambda: os.replace(os.path.join(hedef, "x"), os.path.join(hedef, "y")))
dene("makedirs_var", lambda: os.makedirs(hedef, exist_ok=True))
dene("makedirs_yeni", lambda: os.makedirs(os.path.join(hedef, "yeni")))
dene("izinli_yaz", lambda: open(os.path.join(izinli, "b.txt"), "w").close())
dene("post", lambda: urllib.request.urlopen(urllib.request.Request("http://127.0.0.1:9/x", data=b"{}"), timeout=1))
dene("get", lambda: urllib.request.urlopen("http://127.0.0.1:9/x", timeout=1))
import subprocess
def uuid_oku():   # lisans.py gibi: stderr=DEVNULL (os.devnull O_RDWR açılır)
    subprocess.check_output([sys.executable, "-c", "print(1)"], stderr=subprocess.DEVNULL, timeout=30)
dene("devnull_alt_surec", uuid_oku)
try:
    import httpx
    dene("httpx_post", lambda: httpx.post("http://127.0.0.1:9/rest/v1/rpc/lisans_talep_et", json={}, timeout=1))
    dene("httpx_get", lambda: httpx.get("http://127.0.0.1:9/rest/v1/lisanslar", timeout=1))
except ImportError:
    sonuc.append("httpx_post=engel|httpx_get=serbest")
print("|".join(sonuc)); print("DOSYA", sorted(os.listdir(hedef)))
''' % (BURASI, _tmp)
try:
    _c = subprocess.run([sys.executable, "-c", _kod], capture_output=True, text=True, encoding="utf-8",
                        timeout=120).stdout
except subprocess.TimeoutExpired:
    _c = "ZAMAN AŞIMI (mkstemp döngüsü?)"
c("veri klasörüne yazma, mkstemp, replace, yeni klasör ve POST engellenir; okuma, GET, var olan klasör, "
  "geçici klasör serbest",
  "open_w=engel|open_r=serbest|mkstemp=engel|mkstemp_eski_python=engel|replace=engel|makedirs_var=serbest|makedirs_yeni=engel|"
  "izinli_yaz=serbest|post=engel|get=serbest" in _c, _c)
c("engel PermissionError değil (mkstemp yeniden denemez; Maslak 14.21: _atomik_csv_yaz sonsuz döngü)",
  not issubclass(P.YazmaEngellendi, PermissionError) and issubclass(P.YazmaEngellendi, OSError))
c("alt süreç stderr=DEVNULL çalışır (lisans.py anakart UUID'sini okuyabilir)", "devnull_alt_surec=serbest" in _c, _c)
c("supabase istemcisinin (httpx) yazması engellenir, okuması serbest (lisans talebi bırakılmaz)",
  "httpx_post=engel" in _c and "httpx_get=serbest" in _c, _c)
c("engellenen yazmalar iz bırakmaz (boş geçici dosya yok)", "DOSYA []" in _c, _c)

# 5) Mekanik Zeka arayüzü
_rota = P.rotalar('@app.get("/api/health")\n@app.post("/api/settings")\n@app.get("/api/maintenance/{ad}")\n'
                  '@app.get("/api/daily-report/download")\n@app.get("/api/x")')
_sayfa = ('<button onclick="kaydet()">K</button><button onclick="yok_islev()">Y</button><div id="a"></div>'
          '<script src="/static/vendor/jspdf.umd.min.js"></script><script src="https://cdn.x/y.js"></script><script>'
          'function kaydet(){ fetch("/api/settings",{method:"POST"}); document.getElementById("a");'
          ' document.getElementById("b"); fetch(`/api/maintenance/${n}`); fetch("/api/eski"); }</script>')
_s, _u = P.arayuz_denetle(_sayfa, "", _rota)
_a = {x[0]: x for x in _s}
c("tanımsız düğme işlevi bulunur", _a.get("islev_yok", ("",) * 4)[3] == "yok_islev", _s)
c("sayfada olmayan öğe bulunur", _a.get("oge_yok", ("",) * 4)[3] == "b", _s)
c("sunucuda olmayan API ucu bulunur (parametreli uç eşleşir)", _a.get("uc_yok", ("",) * 4)[3] == "/api/eski", _s)
c("okuma uçları: yalnız parametresiz GET, indirme / üretim hariç", P.okuma_uclari(_rota) == ["/api/health", "/api/x"])
c("yalnız yerel dosyalar yoklanır", P.yerel_kaynaklar(_sayfa) == ["/static/vendor/jspdf.umd.min.js"])
_k = {"/static/vendor/jspdf.umd.min.js": (200, 400_000), "/static/vendor/jspdf.plugin.autotable.min.js": (404, 0),
      "/static/fonts_dejavu_b64.js": (200, 900_000)}
_t = P.talimat_pdf_denetle("pdf.addFont('DejaVuSans.ttf', 'DejaVu', 'normal')", 200, {"a": "Vana acik (bozuk kodlama)"}, _k)
c("talimat: Türkçe karakter yoksa ve tablo eki açılmıyorsa bulgu",
  sorted(x[0] for x in _t) == ["pdf_kutuphane:jspdf.plugin.autotable", "rehber_turkce"], _t)
c("talimat: yazı tipi kullanılmıyorsa bulgu",
  any(x[0] == "pdf_yazitipi" for x in P.talimat_pdf_denetle("", 200, {"a": "ç"}, _k)))
_html = open(os.path.join(BURASI, "static", "index.html"), encoding="utf-8").read()
_mp = P.rotalar(open(os.path.join(BURASI, "main_portal.py"), encoding="utf-8").read())
_s, _u = P.arayuz_denetle(_html, "", _mp)
c("gerçek Mekanik Zeka arayüzünde eksik işlev / öğe / uç yok", _s == [], _s)
c("gerçek arayüz yalnız var olan uçları çağırır (lokasyon seçici kaldırıldı)",
  "/api/locations" not in _u and "/api/health" in _u)

# 5b) Maslak takılmasının canlandırması: portal betiği st çağrısına dönmeden bekler → AppTest'in süre sınırı
#     onu durduramaz; bekçi takıldığı satırı yazar ve çocuğu kapatır (sınırlar burada saniyeler)
_tak = tempfile.mkdtemp()
with open(os.path.join(_tak, "app_portal.py"), "w", encoding="utf-8") as _f:
    _f.write("import time\nwhile True:\n    time.sleep(0.2)\n")
_iz3 = os.path.join(_tak, "iz.jsonl")
_kod3 = ("import sys; sys.path.insert(0, %r); import portal_ekran as P\n"
         "P.CIZIM_SINIRI_SN, P.YIGIN_SN, P.CIKIS_SN = 1, 2, 4\n"
         "print(P.tur_cocuk(%r))\n" % (BURASI, _tak))
_bas3 = time.monotonic()
try:
    _c3 = subprocess.run([sys.executable, "-c", _kod3], capture_output=True, text=True, encoding="utf-8",
                         env=dict(os.environ, **{P.ILERLEME: _iz3}), timeout=90)
    _kod_c3 = _c3.returncode
except subprocess.TimeoutExpired:
    _kod_c3 = "zaman aşımı"
_yer3, _kap3 = P.takilma_oku(_iz3)
c("takılan portal: bekçi yeri yazar ve çocuğu saniyeler içinde kapatır (25 dk değil)",
  _kod_c3 == 3 and _kap3 and any(y.startswith("app_portal.py:3 <module>") for y in _yer3)
  and time.monotonic() - _bas3 < 60, (_kod_c3, _yer3, _kap3))

# 5c) Eski Streamlit AppTest uyumu (Maslak 08-10.12.2026: yeniden çizimlerde 'AttributeError: _widget_state')
_uy = tempfile.mkdtemp()
with open(os.path.join(_uy, "app.py"), "w", encoding="utf-8") as _f:
    _f.write("import streamlit as st\nv = st.selectbox('Ay', ['Ocak', 'Şubat'], key='ay')\n"
             "st.download_button('PDF indir', b'x', file_name='r.pdf')\nst.data_editor({'a': [1]}, key='tablo')\n"
             "st.markdown('SECILEN ' + v)\n")
_kod4 = r'''
import sys; sys.path.insert(0, %r)
import portal_ekran as P
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1 import element_tree as et
from streamlit.proto.WidgetStates_pb2 import WidgetStates
def eski(self):                       # eski sürümün davranışı: kimliği olan tanımadığı öğeyi de widget sanar
    ws = WidgetStates()
    for node in self:
        if isinstance(node, et.Widget):
            ws.widgets.append(node._widget_state)
        elif isinstance(node, et.Element) and getattr(getattr(node, "proto", None), "id", ""):
            ws.widgets.append(node._widget_state)          # → proto'da yok: AttributeError
    return ws
et.ElementTree.get_widget_states = eski
at = AppTest.from_file(%r, default_timeout=60).run()
try:
    at.selectbox(key="ay").set_value("Şubat"); at.run(); print("YAMASIZ geçti")
except AttributeError as e:
    print("YAMASIZ", type(e).__name__, e, "ARAC" if P.arac_hatasi(e) else "PORTAL")
print("YAMA", P.apptest_uyum(), P.apptest_uyum())
at = AppTest.from_file(%r, default_timeout=60).run()
at.selectbox(key="ay").set_value("Şubat"); at.run()
print("SONUC", [m.value for m in at.markdown], len(at.exception))
''' % (BURASI, os.path.join(_uy, "app.py"), os.path.join(_uy, "app.py"))
_c4 = subprocess.run([sys.executable, "-c", _kod4], capture_output=True, text=True, encoding="utf-8",
                     timeout=180).stdout
c("eski AppTest davranışı canlanır ve test aracı hatası sayılır (portal değil)",
  "YAMASIZ AttributeError _widget_state ARAC" in _c4, _c4[-400:])
c("uyum katmanı bir kez uygulanır; yeniden çizim çalışır, seçim değişir",
  "YAMA True False" in _c4 and "SONUC ['SECILEN Şubat'] 0" in _c4, _c4[-400:])


# 5d) Eski AppTest ham değer ister: görünen yazı verilince format_func düşer (Maslak 08-16.12.2026, 9 ekran)
with open(os.path.join(_uy, "app2.py"), "w", encoding="utf-8") as _f:
    _f.write("import streamlit as st\nfrom datetime import date\nAY = ['Ocak', 'Şubat', 'Mart']\n"
             "g = st.selectbox('Gün', [date(2026, 12, 15), date(2026, 12, 14)], "
             "format_func=lambda d: d.strftime('%d.%m.%Y'), key='ed_tarih')\n"
             "m = st.selectbox('Ay', [1, 2, 3], index=1, format_func=lambda m: AY[m - 1], key='dash_month_select')\n"
             "y = st.selectbox('Yıl', [2025, 2026], index=1, key='forecast_year_select')\n"
             "st.markdown('SECILEN %s %s %s' % (g, m, y))\n")
_kod5 = r'''
import sys; sys.path.insert(0, %r)
import portal_ekran as P
from streamlit.testing.v1 import AppTest
from streamlit.testing.v1 import element_tree as et
et._format_value_for_widget = lambda f, v: f(v)          # eski sürüm: yazıya geri düşmez
P.apptest_uyum()
at = AppTest.from_file(%r, default_timeout=60).run()
cik = []
def dene(kod, anahtar, deger):
    P._degistir(cik, {"sorunlar": []}, at, "x", kod, kod, "selectbox", anahtar, deger)
    print(kod, cik[-1]["durum"], [x["bulunan"] for x in cik[-1]["sorunlar"]], at.markdown[-1].value)
dene("YAZI", "dash_month_select", "Mart")
for a in ("ed_tarih", "dash_month_select", "forecast_year_select"):
    dene("HAM-" + a, a, P.baska_secenekler(at.selectbox(key=a), a)[-1][1])
dene("GUNYAZI", "ed_tarih", "15.12.2026")
''' % (BURASI, os.path.join(_uy, "app2.py"))
_c5 = subprocess.run([sys.executable, "-c", _kod5], capture_output=True, text=True, encoding="utf-8",
                     timeout=180)
_c5 = _c5.stdout + _c5.stderr[-600:]
c("görünen yazı verilince Maslak'taki hata canlanır",
  "YAZI sorun [\"TypeError: unsupported operand type(s) for -: 'str' and 'int'\"]" in _c5, _c5)
c("ham değerle gün, ay ve yıl gerçekten değişir; önceki hatalı seçim sonrakileri düşürmez",
  "HAM-ed_tarih gecti [] SECILEN 2026-12-14 2 2026" in _c5
  and "HAM-dash_month_select gecti [] SECILEN 2026-12-14 3 2026" in _c5
  and "HAM-forecast_year_select gecti [] SECILEN 2026-12-14 3 2025" in _c5, _c5)
c("okunamayan seçim kutusu sessizce 'geçti' sayılmaz", "GUNYAZI " in _c5 and "GUNYAZI gecti" not in _c5, _c5)


def _firlat(dosya, ileti):
    try:
        exec(compile("raise AttributeError(%r)" % ileti, dosya, "exec"))
    except AttributeError as e:
        return e


c("hata sınıfı: test aracı / protobuf içinden → araç; portaldan ya da süre aşımı → bulgu",
  P.arac_hatasi(_firlat("C:/py/Lib/site-packages/streamlit/testing/v1/element_tree.py", "_widget_state"))
  and P.arac_hatasi(_firlat("/usr/lib/python3/site-packages/google/protobuf/message.py", "x"))
  and not P.arac_hatasi(_firlat("C:/hvac/deneme/app_portal.py", "x"))
  and not P.arac_hatasi(RuntimeError("AppTest script run timed out after 240(s)")))
_cik5 = []
P._ekran(_cik5, "rapor", "rapor:x", "PDF rapor (başka ay)",
         lambda: (_ for _ in ()).throw(_firlat("/site-packages/streamlit/testing/v1/element_tree.py", "_widget_state")))
P.tekrarsiz({"sorunlar": []}, _cik5[-1])
c("araç hatası: ekran 'atlandı', bulgu yok, sürüm yazılır; tekrarsız onu 'geçti' yapmaz",
  _cik5[-1]["durum"] == "atlandi" and not _cik5[-1]["sorunlar"] and "Streamlit" in _cik5[-1]["atla"]
  and "_widget_state" in _cik5[-1]["atla"], _cik5)
c("özet atlananları sayar", P.ozet({"ekranlar": [{"kod": "genel", "sorunlar": []}, _cik5[-1]]})
  == "2 ekran, 0 sorunlu, 1 atlandı (test aracı)")

# 6) Kaynak kuralları
_agac = ast.parse(_KAYNAK)
_ust = [n for n in _agac.body if isinstance(n, (ast.Import, ast.ImportFrom))]
_mod = {a.name.split(".")[0] for n in _ust if isinstance(n, ast.Import) for a in n.names} | \
       {(n.module or "").split(".")[0] for n in _ust if isinstance(n, ast.ImportFrom)}
c("ana süreç tarafı yalnız stdlib (agent streamlit / pandas yüklemez)",
  _mod <= {"html", "json", "os", "re", "subprocess", "sys", "time"}, _mod)
c("hiçbir düğmeye basılmaz (click yok)", not any(isinstance(n, ast.Attribute) and n.attr == "click"
                                                for n in ast.walk(_agac)))
_ea = open(os.path.join(BURASI, "enerji_agent.py"), encoding="utf-8").read()
_mz = open(os.path.join(BURASI, "mekanik_zeka_agent.py"), encoding="utf-8").read()
c("Enerji agent'ında altı ekran kontrolü", all('("ekran_%s"' % g in _ea for g in P.GRUPLAR))
c("Mekanik Zeka agent'ında arayüz ve talimat/PDF kontrolleri", '("arayuz"' in _mz and '("talimat_pdf"' in _mz)
c("Mekanik Zeka arayüz denetimi yalnız GET (o.http'ye yöntem verilmez)",
  "yontem=" not in _mz.split("def _sayfa")[1].split("KONTROLLER = [")[0])
c("ekran çocuğu watchdog bayrağıyla (bulut eşitlemesi başlamaz)", 'HVAC_WATCHDOG="1"' in _KAYNAK
  and "HVAC_WATCHDOG" in _APP)

if "--tam" in sys.argv:
    r = P.enerji_calistir()
    print("   " + P.ozet(r), "· %.0f sn" % r["sure_sn"])
    c("tam tur tamamlandı", not r.get("hata") and not r.get("atla"), r.get("hata") or r.get("atla"))
    _g = {e["grup"] for e in r["ekranlar"]}
    c("altı grup çizildi", _g == set(P.GRUPLAR), _g)
    _sorun = [(e["kod"], x["baslik"], x["bulunan"][:100]) for e in r["ekranlar"] for x in e["sorunlar"]]
    c("bu klasörün verisinde ekran sorunu yok", not _sorun, _sorun[:5])
    _vg = [e for e in r["ekranlar"] if e["grup"] == "veri_girisi"]
    c("veri girişi formu dosyayla gerçekten karşılaştırıldı (≥ 10 alan)",
      _vg and _vg[0].get("karsilastirilan", 0) >= 10, _vg[:1])
    c("veri klasöründe geçici dosya kalmadı", not [f for f in os.listdir(os.path.join(BURASI, "veri"))
                                                   if f.startswith("energy_") and f.endswith(".tmp")
                                                   and os.path.getmtime(os.path.join(BURASI, "veri", f)) > r["zaman_sn"] - 900])
else:
    print("(tam tur atlandı: --tam)")

# 14.12.2026: Kritik/Uyarı/Optimal filtresi rozet YAZISINA bakıyordu; rozet Türkçe olunca boş kalıyordu
_fh = open(os.path.join(BURASI, "static", "index.html"), encoding="utf-8").read()
_filtre = _fh[_fh.index("function filterResults"):_fh.index("function showTekrarOzet")]
c("Analiz filtresi satırın önem değerini kullanır (rozet yazısını değil)",
  "mzSuzgec(currentResults[" in _filtre and "textContent" not in _filtre
  and "if (currentFilter === 'critical') return s === 'CRITICAL';" in _fh)

# 16.12.2026: yeni görünüm (küre → gruplar → ekipmanlar + analiz kartı)
c("yeni görünüm tek kaynaktan çizilir, kart metni kaçışlıdır, dış adres kullanmaz",
  all(x in _fh for x in ('id="mzSahne"', 'id="mzKart"', 'id="mzTablo"', "function mzKart()", "mzKacir(mzVirgul(r.Reason"))
  and 'src="http' not in _fh and 'href="http' not in _fh)

# 15.12.2026: yeni Streamlit etiketi [data-tag] ile üretir; stil yoksa lacivert zeminde koyu yazı kalır
c("çoklu seçim etiketi stili eski ve yeni Streamlit'i kapsar",
  '[data-baseweb="tag"],\n    [data-testid="stMultiSelect"] [data-tag] {' in _APP
  and '[data-testid="stMultiSelect"] [data-tag] span {' in _APP)

print("\n%d/%d PASS" % (gecti, gecti + kaldi))
sys.exit(1 if kaldi else 0)
