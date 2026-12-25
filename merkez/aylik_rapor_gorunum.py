# -*- coding: utf-8 -*-
"""
AYLIK RAPOR — Synapse ekranları (Canlı Uyarılar satırı, lokasyon detayındaki pencere, özet PDF'i)
================================================================================================

Veri: aylik_ozetler (aylik_rapor_agent.py yazar) ve aylik_raporlar (lokasyonun gönderdiği PDF).
Hesap burada yapılmaz; agent'ın hazırladığı özet çizilir. Saf işlevler test_aylik_rapor_agent.py'de denenir.
"""
import base64
import html
import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from aylik_rapor_agent import ACIK, ay_adi, deger_metni, sayi

TAKIP_AY = 6                    # takip kaydında gösterilen son ay sayısı
ONEM_AD = {"yuksek": "Yüksek", "orta": "Orta", "dusuk": "Düşük"}
ONEM_RENK = {"yuksek": "#d03b3b", "orta": "#c98500", "dusuk": "#6b7a90"}
DURUM_RENK = {"ilk": "#2a78d6", "yeni": "#2a78d6", "tekrar": "#d03b3b", "devam": "#c98500", "olculemedi": "#6b7a90",
              "duzeldi": "#0b8a0b", "karar": "#6b7a90"}
DURUM_KISA = {"ilk": "Var", "yeni": "Yeni", "tekrar": "Yeniden", "devam": "Sürüyor", "olculemedi": "Ölçülemedi",
              "duzeldi": "Düzeldi", "karar": "Reddedildi"}


def e(x):
    return html.escape("" if x is None else str(x), quote=True)


# ── okuma / yazma (PostgREST) ─────────────────────────────────────────────
def anahtar(st, key):
    """Varsa service_role anahtarı (aylik_ozetler anon'a kapalı), yoksa portal anahtarı."""
    cev = os.environ.get("SUPABASE_SERVICE_KEY", "").strip()
    if cev:
        return cev
    for yol in (os.path.join(os.path.expanduser("~"), ".streamlit", "secrets.toml"),
                os.path.join(os.getcwd(), ".streamlit", "secrets.toml")):
        if os.path.exists(yol):
            try:
                return str((st.secrets.get("supabase", {}) or {}).get("service_key") or key)
            except Exception:
                return key
    return key


def _istek(url, anahtar_, yol, metod="GET", govde=None):
    r = urllib.request.Request(
        url.rstrip("/") + "/rest/v1/" + yol, method=metod,
        data=None if govde is None else json.dumps(govde).encode("utf-8"),
        headers={"apikey": anahtar_, "Authorization": "Bearer " + anahtar_, "Content-Type": "application/json",
                 "Prefer": "return=minimal"})
    with urllib.request.urlopen(r, timeout=20) as c:
        return json.loads(c.read() or b"null")


def uyari_verisi(url, anahtar_):
    """(özet satırları, geciken {lokasyon: dönem}); tablo yoksa ya da okunamazsa boş."""
    try:
        o = _istek(url, anahtar_, "aylik_ozetler?select=lokasyon_id,donem,okundu,sayilar:ozet-%3Esayilar"
                                  "&order=donem.desc&limit=200") or []
        t = _istek(url, anahtar_, "agent_turlar?select=ozet&lokasyon_id=eq.merkez&agent=eq.aylik_rapor") or []
        return o, ((t[0].get("ozet") or {}).get("geciken") or {}) if t else {}
    except Exception:
        return [], {}


def son_ozet(url, anahtar_, lok):
    """Lokasyonun son özetinin dönemi ve okundu bilgisi (detay başlığındaki düğme için); yoksa None."""
    try:
        r = _istek(url, anahtar_, "aylik_ozetler?select=donem,okundu&lokasyon_id=eq.%s&order=donem.desc&limit=1"
                   % urllib.parse.quote(lok))
        return r[0] if r else None
    except Exception:
        return None


def ozetleri_oku(url, anahtar_, lok):
    return _istek(url, anahtar_, "aylik_ozetler?select=donem,ozet,okundu,hazirlama&lokasyon_id=eq.%s"
                                 "&order=donem.desc&limit=24" % urllib.parse.quote(lok)) or []


def rapor_pdf(url, anahtar_, lok, donem):
    r = _istek(url, anahtar_, "aylik_raporlar?select=pdf_b64&lokasyon_id=eq.%s&donem=eq.%s"
               % (urllib.parse.quote(lok), donem))
    return base64.b64decode(r[0]["pdf_b64"]) if r and r[0].get("pdf_b64") else None


def okundu_yaz(url, anahtar_, lok, donem):
    """Bu dönemi ve daha eskilerini okundu işaretler; Canlı Uyarılar satırı kalkar."""
    _istek(url, anahtar_, "aylik_ozetler?lokasyon_id=eq.%s&donem=lte.%s&okundu=is.null"
           % (urllib.parse.quote(lok), donem), "PATCH", {"okundu": datetime.now(timezone.utc).isoformat()})


# ── Canlı Uyarılar ────────────────────────────────────────────────────────
def canli_uyarilar(satirlar, geciken, adlar):
    """{lokasyon: [(renk, metin)]} — lokasyonun yalnız EN SON özeti, okunmadıysa."""
    son, cikti = {}, {}
    for s in satirlar:
        if s["lokasyon_id"] not in son or str(s["donem"]) > str(son[s["lokasyon_id"]]["donem"]):
            son[s["lokasyon_id"]] = s
    for lok, s in son.items():
        if s.get("okundu"):
            continue
        n = s.get("sayilar") or (s.get("ozet") or {}).get("sayilar") or {}
        parca = [ad % n[k] for k, ad in (("devam", "%d sürüyor"), ("yeni", "%d yeni"), ("tekrar", "%d yeniden çıktı"),
                                       ("olculemedi", "%d ölçülemedi")) if n.get(k)]
        metin = "📄 %s: %s birleşik analiz raporu hazır · %s%s" % (
            e(adlar.get(lok, lok)), ay_adi(s["donem"]), "%d sorun" % n["acik"] if n.get("acik") else "sorun yok",
            " (%s)" % ", ".join(parca) if parca else "")
        cikti.setdefault(lok, []).append(("r" if n.get("yuksek") else "y", metin))
    for lok, donem in (geciken or {}).items():
        cikti.setdefault(lok, []).append(("y", "📄 %s: %s birleşik analiz raporu gelmedi" % (e(adlar.get(lok, lok)), ay_adi(donem))))
    return cikti


# ── takip kaydı ───────────────────────────────────────────────────────────
def takip_kaydi(ozetler, donem, ay=TAKIP_AY):
    """(dönemler, [(başlık, [durum kodu | None])]) — seçili aydan geriye doğru son `ay` rapor."""
    secili = sorted((o for o in ozetler if str(o["donem"])[:10] <= donem), key=lambda o: str(o["donem"]))[-ay:]
    ad, kod = {}, {}
    for i, o in enumerate(secili):
        for s in o["ozet"].get("satirlar") or []:
            ad[s["konu"]] = s["baslik"]
            kod.setdefault(s["konu"], [None] * len(secili))[i] = s["durum_kod"]
    sira = sorted(ad, key=lambda k: (kod[k][-1] not in ACIK, -sum(x in ACIK for x in kod[k]), ad[k]))
    return [str(o["donem"])[:10] for o in secili], [(ad[k], kod[k]) for k in sira]


# ── pencere içeriği ───────────────────────────────────────────────────────
def _cip(metin, renk):
    return ("<span style='display:inline-block;padding:1px 9px;border-radius:999px;font-size:11.5px;font-weight:650;"
            "color:%s;background:%s1f;border:1px solid %s66;white-space:nowrap;'>%s</span>" % (renk, renk, renk, e(metin)))


def _satirli(x):
    return e(x).replace("\n", "<br>")


def ozet_html(o, ozetler):
    """Seçili ayın özeti. Zemini kendisi verir; açık ve koyu temada aynı görünür."""
    b = "<div style='font-size:13px;font-weight:700;color:#133273;margin:16px 0 6px;'>%s</div>"
    h = ["<div style='background:#fff;color:#24324d;border-radius:14px;padding:16px 20px;font-size:13.5px;"
         "line-height:1.55;font-family:Inter,system-ui,-apple-system,Segoe UI,sans-serif;'>"]
    for p in o.get("yorum") or []:
        h.append("<p style='margin:0 0 8px;color:#24324d;'><b>%s.</b> %s</p>" % (e(p["baslik"]), e(p["metin"])))
    acik = [s for s in o.get("satirlar") or [] if s["durum_kod"] in ACIK]
    kapali = [s for s in o.get("satirlar") or [] if s["durum_kod"] not in ACIK]
    h.append(b % ("Takip edilen sorunlar (%d)" % len(acik)))
    if not acik:
        h.append("<div style='color:#0b8a0b;'>Açık sorun yok.</div>")
    for s in acik:
        h.append("<div style='border:1px solid #dfe5ee;border-left:4px solid %s;border-radius:10px;padding:9px 13px;"
                 "margin-bottom:8px;'><div style='display:flex;gap:8px;align-items:center;flex-wrap:wrap;'>"
                 "<b style='color:#24324d;'>%s</b>%s</div>" % (
                     ONEM_RENK.get(s.get("onem"), "#6b7a90"), e(s["baslik"]),
                     _cip(s["durum_metin"], DURUM_RENK.get(s["durum_kod"], "#6b7a90"))))
        if s.get("kanit"):
            h.append("<div style='color:#46536b;margin-top:3px;'>%s</div>" % _satirli(s["kanit"]))
        if s.get("oneri"):
            h.append("<div style='color:#24324d;margin-top:3px;'><b>Öneri:</b> %s</div>" % _satirli(s["oneri"]))
        h.append("</div>")
    if kapali:
        h.append(b % "Kapanan konular")
        h += ["<div style='margin-bottom:4px;'>%s %s</div>" % (_cip(s["durum_metin"], DURUM_RENK[s["durum_kod"]]),
                                                               e(s["baslik"])) for s in kapali]
    donemler, kayit = takip_kaydi(ozetler, o["donem"])
    if kayit and len(donemler) > 1:
        th = "<th style='text-align:left;padding:5px 8px;font-size:11.5px;color:#46536b;font-weight:650;'>%s</th>"
        h.append(b % "Takip kaydı")
        h.append("<div style='overflow-x:auto;'><table style='border-collapse:collapse;width:100%;'><tr>" + th % "Konu"
                 + "".join(th % e(ay_adi(d)) for d in donemler) + "</tr>")
        for ad, kodlar in kayit:
            h.append("<tr style='border-top:1px solid #e8ecf3;'><td style='padding:5px 8px;color:#24324d;'>%s</td>%s</tr>" % (
                e(ad), "".join("<td style='padding:5px 8px;font-size:12px;font-weight:600;color:%s;'>%s</td>"
                               % (DURUM_RENK.get(k, "#aab4c4"), DURUM_KISA.get(k, "—")) for k in kodlar)))
        h.append("</table></div>")
    h.append("</div>")
    return "".join(h)


# ── özet PDF'i ────────────────────────────────────────────────────────────
def _yazi_tipi(ad):
    burasi = os.path.dirname(os.path.abspath(__file__))
    for k in ("/usr/share/fonts/truetype/dejavu", os.path.join(burasi, "fonts"),
              os.path.join(os.path.dirname(burasi), "hvac", "deneme", "fonts"), "C:/Windows/Fonts"):
        if os.path.exists(os.path.join(k, ad)):
            return os.path.join(k, ad)
    return None


def _rgb(hx):
    return int(hx[1:3], 16), int(hx[3:5], 16), int(hx[5:7], 16)


def ozet_pdf(lok_ad, o, ozetler):
    """Aylık özetin PDF'i (bytes)."""
    from fpdf import FPDF

    class P(FPDF):
        def footer(self):
            self.set_y(-12)
            self.set_font("D", "", 8)
            self.set_text_color(110, 120, 140)
            self.cell(0, 6, "Synapse · Aylık rapor agent'ı · Sayfa %d/{nb}" % self.page_no(), align="C")

    p = P()
    p.add_font("D", "", _yazi_tipi("DejaVuSans.ttf"))
    p.add_font("D", "B", _yazi_tipi("DejaVuSans-Bold.ttf") or _yazi_tipi("DejaVuSans.ttf"))
    p.set_auto_page_break(True, 18)
    p.set_margins(15, 14, 15)
    p.add_page()

    def yaz(metin, boy=9.5, kalin=False, renk="#24324d", ara=1.5, girinti=0):
        p.set_font("D", "B" if kalin else "", boy)
        p.set_text_color(*_rgb(renk))
        p.set_x(15 + girinti)
        p.multi_cell(180 - girinti, boy * 0.52, metin, new_x="LMARGIN", new_y="NEXT", align="L")
        p.ln(ara)

    def bolum(metin):
        if p.get_y() > 250:
            p.add_page()
        p.ln(2)
        yaz(metin, 11.5, True, "#133273", 1)
        p.set_draw_color(200, 208, 222)
        p.line(15, p.get_y(), 195, p.get_y())
        p.ln(2.5)

    yaz("%s · %s aylık özeti" % (lok_ad, ay_adi(o["donem"])), 15, True, "#133273", 0.5)
    eksik = "" if o.get("gun") == o.get("ay_gun") else " · %s/%s gün kayıtlı" % (o.get("gun"), o.get("ay_gun"))
    yaz("Birleşik tasarruf raporundan hazırlandı%s" % eksik, 8.5, renk="#6b7a90")
    bolum("Ayın özeti")
    for y in o.get("yorum") or []:
        yaz(y["baslik"], 9.5, True, ara=0.2)
        yaz(y["metin"], ara=2)
    acik = [s for s in o.get("satirlar") or [] if s["durum_kod"] in ACIK]
    kapali = [s for s in o.get("satirlar") or [] if s["durum_kod"] not in ACIK]
    bolum("Takip edilen sorunlar (%d)" % len(acik))
    if not acik:
        yaz("Açık sorun yok.")
    for i, s in enumerate(acik, 1):
        if p.get_y() > 255:
            p.add_page()
        yaz("%d. %s" % (i, s["baslik"]), 10, True, ara=0.2)
        yaz("%s · Önem: %s" % (s["durum_metin"], ONEM_AD.get(s.get("onem"), "Orta")), 8.5,
            renk=DURUM_RENK.get(s["durum_kod"], "#6b7a90"), ara=0.6, girinti=5)
        if s.get("kanit"):
            yaz(s["kanit"], 9, renk="#46536b", ara=0.6, girinti=5)
        if s.get("oneri"):
            yaz("Öneri: " + s["oneri"], 9, ara=2.5, girinti=5)
    if kapali:
        bolum("Kapanan konular")
        for s in kapali:
            yaz("%s: %s" % (s["baslik"], s["durum_metin"]), 9, ara=0.8)
    gos = o.get("gosterge") or []
    if gos:
        bolum("Göstergeler")
        p.set_draw_color(225, 230, 238)
        for j, (a, bu, ge, de) in enumerate([("Gösterge", "Bu dönem", "Geçen yıl", "Değişim")] + [
                (g["ad"], "%s %s" % (sayi(g["deger"], 0 if abs(g["deger"]) >= 100 else 1), g["birim"]),
                 "—" if g.get("gecen_yil") is None else sayi(g["gecen_yil"], 0 if abs(g["gecen_yil"]) >= 100 else 1),
                 "—" if g.get("degisim") is None else "%s%%%s" % ("+" if g["degisim"] >= 0 else "−",
                                                                sayi(abs(g["degisim"]), 1))) for g in gos]):
            p.set_font("D", "B" if j == 0 else "", 8.8)
            p.set_text_color(*_rgb("#46536b" if j == 0 else "#24324d"))
            for w, m, hiza in ((78, a, "L"), (40, bu, "R"), (36, ge, "R"), (26, de, "R")):
                p.cell(w, 6.2, m, border="B", align=hiza)
            p.ln()
    donemler, kayit = takip_kaydi(ozetler, o["donem"])
    if kayit and len(donemler) > 1:
        if p.get_y() + 14 + 6 * (len(kayit) + 1) > 279:     # tablo ikiye bölünmesin
            p.add_page()
        bolum("Takip kaydı")
        w = 114 / len(donemler)
        for j, (a, hucre) in enumerate([("Konu", [ay_adi(d) for d in donemler])] + kayit):
            p.set_font("D", "B" if j == 0 else "", 8)
            p.set_text_color(*_rgb("#46536b" if j == 0 else "#24324d"))
            while p.get_string_width(a) > 64 and len(a) > 4:
                a = a[:-2].rstrip(" …") + "…"
            p.cell(66, 6, a, border="B")
            for x in hucre:
                if j:
                    p.set_text_color(*_rgb(DURUM_RENK.get(x, "#aab4c4")))
                p.set_font("D", "B" if j == 0 else "", 7.4 if len(donemler) > 5 else 8)
                p.cell(w, 6, x if j == 0 else DURUM_KISA.get(x, "—"), border="B")
            p.ln()
    return bytes(p.output())


# ── lokasyon detayındaki pencere ──────────────────────────────────────────
def pencere(st, url, anahtar_, lok, lok_ad, yazilabilir):
    """st.dialog gövdesi."""
    try:
        ozetler = ozetleri_oku(url, anahtar_, lok)
    except Exception as h:
        st.warning("Aylık rapor okunamadı: %s" % type(h).__name__)
        return
    if not ozetler:
        st.info("Bu lokasyondan henüz aylık rapor gelmedi. Rapor her ayın 1'inde 09:00'da hazırlanır.")
        return
    donemler = [str(o["donem"])[:10] for o in ozetler]
    s1, s2, s3, s4 = st.columns([1.5, 1.3, 1.6, 1.3], vertical_alignment="bottom")
    donem = s1.selectbox("Dönem", donemler, format_func=ay_adi, key="aylik_rapor_donem")
    kayit = ozetler[donemler.index(donem)]
    dosya = "%s_%s" % (lok, donem[:7])
    with s2:
        st.download_button("Özet PDF", data=ozet_pdf(lok_ad, kayit["ozet"], ozetler), key="aylik_ozet_pdf",
                           file_name="aylik_ozet_%s.pdf" % dosya, mime="application/pdf", use_container_width=True)
    with s3:
        try:
            pdf = rapor_pdf(url, anahtar_, lok, donem)
        except Exception:
            pdf = None
        st.download_button("Birleşik rapor PDF", data=pdf or b"", disabled=not pdf, key="aylik_rapor_pdf",
                           file_name="birlesik_rapor_%s.pdf" % dosya, mime="application/pdf", use_container_width=True)
    with s4:
        if kayit.get("okundu"):
            st.button("Okundu", disabled=True, key="aylik_okundu", use_container_width=True)
        elif st.button("Okundu işaretle", key="aylik_okundu", type="primary", disabled=not yazilabilir,
                       use_container_width=True, help="Canlı Uyarılar'daki satırı kaldırır"):
            try:
                okundu_yaz(url, anahtar_, lok, donem)
                st.cache_data.clear()
                st.rerun()
            except Exception as h:
                st.error("Okundu yazılamadı: %s" % type(h).__name__)
    st.markdown(ozet_html(kayit["ozet"], ozetler), unsafe_allow_html=True)
