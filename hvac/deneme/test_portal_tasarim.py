# -*- coding: utf-8 -*-
"""Enerji portalı tasarım dili (29.10.2026): Mekanik Zeka başlığı + Synapse kartları.

    python test_portal_tasarim.py
"""
import ast
import os
import sys

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import portal_tasarim as PT  # noqa: E402

PORTAL = open(os.path.join(BURASI, "app_portal.py"), encoding="utf-8").read()
T = []


def c(ad, kosul, detay=""):
    T.append((ad, bool(kosul), detay))


# ── Başlık: Mekanik Zeka düzeni; yalnız Ana Sayfa (Ayarlar ve Bakım Kartları yok, 29.10.2026) ──
b = PT.baslik_html("Enerji ve Verimlilik", "Enerji Yönetimi & Raporlama",
                   [("Ana Sayfa", "geri", "http://x/")])
c("başlıkta Ana Sayfa var", "Ana Sayfa" in b)
c("başlıkta lokasyon / son kayıt yazısı yok (16.12.2026)", "Son kayıt" not in PORTAL)
c("düğme üst pencerede açılır (gömülü çerçeveden çıkar)", b.count('target="_top"') == 1)
_cagri = PORTAL.split("_pt.baslik_html(")[1].split("unsafe_allow_html")[0]
c("portal başlığında Ayarlar ve Bakım Kartları YOK", "Ayarlar" not in _cagri and "Bakım" not in _cagri, _cagri)
# Bakım uyarısı sayfa üstünde değil, Bildirimler panelinde
c("bakım uyarısı bildirimlerin içinde", '"kaynak": "bakim"' in PORTAL)
c("bakım uyarısı sayfa üstünde ayrı kutu değil",
  '"🔧 **Bu ay santral bakımları yapılmamıştır**' not in PORTAL)
c("başlık akan degrade + ışık çizgisi (Mekanik Zeka)", "synAkis" in PT.CSS and "synCizgi" in PT.CSS)
c("portal başlığı çiziyor, eski st.title yok",
  "_pt.baslik_html(" in PORTAL and 'st.title("⚡ Enerji ve Verimlilik")\n\n' not in PORTAL)

# ── Yazı tipi: Inter (Mekanik Zeka ile aynı) ──
c("yazı tipi Inter (internetten indirilmez; yüklü değilse sistem yazı tipi)",
  "font-family: Inter" in PT.CSS and "fonts.googleapis.com" not in PT.CSS)
c("simge yazı tipleri bozulmaz", "Material Symbols Rounded" in PT.CSS)

# ── Sekmeler: numarasız, emojisiz, simgeli ──
_agac = ast.parse(PORTAL)
_adlar = next(ast.literal_eval(d.value) for d in ast.walk(_agac)
              if isinstance(d, ast.Assign) and getattr(d.targets[0], "id", "") == "TAB_NAMES")
c("sekme sayısı simge listesiyle aynı", len(_adlar) == len(PT.SEKMELER), (len(_adlar), len(PT.SEKMELER)))
c("sekme adlarında numara yok", not any(a[:2].rstrip(")").isdigit() for a in _adlar), _adlar)
c("sekme adlarında emoji yok", all(ord(ch) < 0x2190 or ch in "ıİşŞğĞüÜöÖçÇ" for a in _adlar for ch in a), _adlar)
c("sekmeler simge kabında", 'st.container(key="enerji_sekmeler")' in PORTAL)
c("sekme yazısı büyük harfe çevrilmez", "text-transform: none !important" in PT.CSS)
c("her sekmeye simge kuralı", PT.sekme_css().count("::before") == len(PT.SEKMELER) * 2 or not PT.IK)

# ── Kartlar: değer olduğu gibi yazılır ──
k = PT.kart("enerji", "Dünkü Tüketim", "55.454", "kWh", "▲ %7,1", "syn-kotu")
c("kart değeri olduğu gibi", ">55.454<" in k)
c("kart metni kaçışlı (HTML enjekte edilmez)", "&lt;b&gt;" in PT.kart("enerji", "<b>", "1"))
c("bölüm başlığı (Synapse .sec)", "syn-sec" in PT.bolum("Kojen & Kaynak", "kojen"))
c("Dashboard Synapse kartlarını kullanır", PORTAL.count("_pt.kart(") + PORTAL.count("_pt.mini_kart(") >= 10)
c("Dashboard'da ÖZET / KOJEN & KAYNAK bölümleri",
  '_pt.bolum(f"Özet — {_gun_txt}"' in PORTAL and '_pt.bolum("Kojen & Kaynak"' in PORTAL)
c("sayma / JavaScript yok (değerler sabit)", "<script" not in open(os.path.join(BURASI, "portal_tasarim.py"),
                                                                  encoding="utf-8").read().lower())

# ── Dashboard dönem seçimi (29.10.2026): kaydırıcı ve mod kalktı, iki ay karşılaştırılır ──
c("Grafik Aralığı kaydırıcısı kaldırıldı", 'key="dash_year_slider"' not in PORTAL and 'key="dash_scope_radio"' not in PORTAL)
c("Karşılaştırma modu kaldırıldı", 'key="dash_mode_radio"' not in PORTAL)
c("yıl + ay + karşılaştırılacak yıl + ay seçimi var",
  all(('key="%s"' % k) in PORTAL for k in ("dash_year_select", "dash_month_select",
                                           "dash_cmp_year_select", "dash_cmp_month_select")))
c("karşılaştırma seçilen iki aya göre",
  "yoy_month_compare(df, int(sel_year), int(sel_month), int(cmp_year), int(cmp_month))" in PORTAL)

# ── Enerji diyagramı: Synapse kart dili ──
c("diyagramda emoji başlık kalmadı", "🏢 Bina Genel" not in PORTAL and "⚙️ Bina Mekanik" not in PORTAL)
# 30.11.2026: yerleşim enerji_diyagrami.py'ye taşındı (grup simgesi orada, kartta _ik ile çizilir)
import enerji_diyagrami as _ED  # noqa: E402
c("diyagram Synapse simgeleri", _ED._ESKI_GRUP_SIMGE.get("CHILLER") == "sogutma"
  and "_ed_gor.hazirla(" in PORTAL and "_ed_gor.html(_veri)" in PORTAL and "_ed_yer.topoloji(" in PORTAL
  and "IK.ikon(" in open(os.path.join(BURASI, "enerji_diyagrami_gorunum.py"), encoding="utf-8").read())

# ── 16.12.2026 tasarımı: sabit başlık, kart başlıkları, dar ekran ──
c("durum, rapor düğmeleri ve bildirimler başlık kartında", '_ust_baslik = st.container(key="ust_baslik")' in PORTAL
  and "_ust_baslik.columns(" in PORTAL and "Sistem Hazır" in PT.durum_html("Sistem Hazır"))
c("geniş ekranda sabit, dar ekranda akışta", PT.TEMA.index(".st-key-ust_baslik { position:fixed")
  < PT.TEMA.index(".st-key-ust_baslik { position:relative"))
c("yeni kart metinleri kaçışlı", all("<b>" not in x for x in (
    PT.kart_basi("kayit", "<b>", "<b>", "<b>"), PT.mini_kart("trdp", "<b>", "<b>", "<b>", "<b>"),
    PT.alt_baslik("trdp", "<b>", "<b>"), PT.onizleme([("<b>", "<b>", "#000")], "<b>"))))
c("küçük kart değeri olduğu gibi", ">18.401<" in PT.mini_kart("sebeke", "Şebeke", "18.401", "kWh"))
c("beş sütunlu ızgara", "syn-izgara syn-bes" in PT.izgara([k], sinif="syn-bes"))

c("Veri Girişi'nde chiller set önerisi yok (16.12.2026)", "Chiller Set Önerisi" not in PORTAL)

c("bildirimler yalnız başlıktaki düğmede: hep durur, sayfada şerit / açık kutu yok (16.12.2026)",
  'st.expander(f"Bildirimler' not in PORTAL and "syn-serit" not in PORTAL
  and 'container(key="bildirim_yok").popover(' in PORTAL and 'container(key=f"bildirim_{_en_agir}").popover(' in PORTAL)

# ── Simge modülü: Synapse'tekinin AYNISI (ayrışmasın) ──
_merkez = os.path.join(BURASI, "..", "..", "merkez", "ikonlar.py")
if os.path.exists(_merkez):     # yalnız geliştirme deposunda (lokasyonda merkez/ yok)
    c("synapse_ikonlar.py = merkez/ikonlar.py",
      open(_merkez, encoding="utf-8").read() == open(os.path.join(BURASI, "synapse_ikonlar.py"),
                                                       encoding="utf-8").read())

# ── /enerji çerçevesi kalktı (Mekanik Zeka /hvac gibi doğrudan açılır) ──
_mp = open(os.path.join(BURASI, "main_portal.py"), encoding="utf-8").read()
_enerji = _mp.split('@app.get("/enerji"')[1].split("\n# ", 1)[0]   # yalnız bu rotanın gövdesi
c("/enerji çerçevesiz açılır", "RedirectResponse" in _enerji and "_iframe_wrapper_html(" not in _enerji)

for ad, ok, detay in T:
    print(("PASS " if ok else "FAIL ") + ad + ("" if ok else "   " + str(detay)[:300]))
_g = sum(1 for _, ok, _ in T if ok)
print("\n%d/%d PASS" % (_g, len(T)))
raise SystemExit(1 if _g != len(T) else 0)
