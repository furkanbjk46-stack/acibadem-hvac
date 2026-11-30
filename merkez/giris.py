# -*- coding: utf-8 -*-
"""
SYNAPSE — Giriş kapısı (kimlik doğrulama)
==========================================

app_merkez.py'nin başında (bağlantı ve ayarlar yüklendikten sonra) çağrılır:

    import giris
    giris.giris_kapisi()          # giriş yapılmamışsa ekranı basar ve durdurur

NEDEN GEREKLİ:
Merkez portal Supabase'e service_role anahtarıyla bağlanır (RLS'i bypass eder).
Yani portala erişebilen, veritabanına tam yetkili demektir. Bu yüzden portalın
önünde kimlik doğrulaması olmak zorundadır.

PAROLA SAKLAMA:
Parola düz metin olarak DEĞİL, PBKDF2-SHA256 (200.000 tur) karması olarak
Streamlit secrets içinde tutulur. Karma üretmek için:

    python giris.py "yeni-parola"

çıktısını Streamlit Cloud → Settings → Secrets içine yapıştır:

    [giris]
    kullanici = "acibadem"
    parola_hash = "pbkdf2_sha256$200000$....$...."

GÜVENLİK NOTU — fail-closed:
[giris] bölümü tanımlı değilse portal AÇILMAZ; kurulum talimatı gösterilir.
Aksi hâlde secrets'ı eklemeyi unutmak portalı herkese açık bırakırdı.
"""

import hashlib
import hmac
import os
import secrets as _secrets
import sys
import threading
import time

# ── Ayarlar ────────────────────────────────────────────────────────────────
PBKDF2_TUR       = 200_000   # iterasyon sayısı
OTURUM_SAAT      = 12        # bu kadar hareketsizlikten sonra oturum düşer
KILIT_ESIGI      = 8         # bu kadar hatalı denemeden sonra geçici kilit
KILIT_SURE_SN    = 300       # kilit süresi (5 dk)
MAKS_GECIKME_SN  = 8         # hatalı denemede uygulanan azami bekleme
CEREZ_AD         = "synapse_oturum"   # oturum çerezinin adı


# Hatalı deneme sayacı — süreç genelinde (tek ortak hesap olduğu için tek sayaç).
# session_state kullanılmaz: saldırgan yeni oturum açarak sayacı sıfırlayabilirdi.
_kilit = threading.Lock()
_durum = {"hata": 0, "son_hata": 0.0}


# ═══════════════════════════════════════════════════════════════════════════
# PAROLA KARMA
# ═══════════════════════════════════════════════════════════════════════════

def parola_hash_uret(parola: str, tuz: bytes = None) -> str:
    """Parolayı PBKDF2-SHA256 ile karmalar. Saklanabilir tek satır döner."""
    tuz = tuz or _secrets.token_bytes(16)
    ozet = hashlib.pbkdf2_hmac("sha256", parola.encode("utf-8"), tuz, PBKDF2_TUR)
    return "pbkdf2_sha256$%d$%s$%s" % (PBKDF2_TUR, tuz.hex(), ozet.hex())


def parola_dogrula(parola: str, kayit: str) -> bool:
    """Girilen parolayı saklanan karma ile karşılaştırır (zamanlama-güvenli)."""
    try:
        yontem, tur, tuz_hex, ozet_hex = kayit.split("$")
        if yontem != "pbkdf2_sha256":
            return False
        ozet = hashlib.pbkdf2_hmac(
            "sha256", parola.encode("utf-8"), bytes.fromhex(tuz_hex), int(tur))
        return hmac.compare_digest(ozet.hex(), ozet_hex)
    except Exception:
        return False


# ═══════════════════════════════════════════════════════════════════════════
# KABA KUVVET KORUMASI
# ═══════════════════════════════════════════════════════════════════════════

def _kilitli_mi():
    """(kilitli: bool, kalan_saniye: int)"""
    with _kilit:
        if _durum["hata"] < KILIT_ESIGI:
            return False, 0
        kalan = KILIT_SURE_SN - (time.time() - _durum["son_hata"])
        if kalan <= 0:
            _durum["hata"] = 0
            return False, 0
        return True, int(kalan)


def _hata_kaydet():
    with _kilit:
        _durum["hata"] += 1
        _durum["son_hata"] = time.time()
        sayi = _durum["hata"]
    # Artan gecikme: her hatada bekleme katlanır (deneme hızını düşürür)
    time.sleep(min(2 ** min(sayi, 5) * 0.25, MAKS_GECIKME_SN))


def _basari_kaydet():
    with _kilit:
        _durum["hata"] = 0


# ═══════════════════════════════════════════════════════════════════════════
# OTURUM ÇEREZİ — sayfa yenilemesinde oturumun düşmemesi için
# ═══════════════════════════════════════════════════════════════════════════
#
# NEDEN: Streamlit'in session_state'i tarayıcı oturumuna bağlıdır; F5'te sıfırlanır.
# Kalıcılık için imzalı bir jeton çerezde tutulur.
#
# GÜVENLİK TASARIMI:
#   * Çerezde parola YOKTUR — yalnızca "son kullanma zamanı + rastgele değer +
#     HMAC imzası" bulunur.
#   * İmza anahtarı parola karmasından türetilir; karma yalnızca sunucudadır.
#     Bu sayede saldırgan geçerli jeton UYDURAMAZ.
#   * Yan fayda: parola değiştirilince imza anahtarı da değişir → eski tüm
#     oturumlar kendiliğinden geçersiz olur.
#   * Süre sunucu tarafında doğrulanır; çerezdeki tarihe güvenilmez.
#
# Çerez yazma tarayıcı tarafında yapılır (Streamlit çerez yazamaz), ancak
# DOĞRULAMA tamamen sunucuda (st.context.cookies) yapılır — kritik olan budur.

def _imza_anahtari(parola_hash: str) -> bytes:
    """İmza anahtarını parola karmasından türetir (karma sunucuda kalır)."""
    return hashlib.sha256(("synapse-oturum-v1|" + parola_hash).encode()).digest()


def _jeton_uret(parola_hash: str, saniye: int) -> str:
    son = int(time.time()) + saniye
    rastgele = _secrets.token_hex(8)
    govde = "%d.%s" % (son, rastgele)
    imza = hmac.new(_imza_anahtari(parola_hash), govde.encode(), hashlib.sha256).hexdigest()
    return govde + "." + imza


def _jeton_gecerli(jeton: str, parola_hash: str) -> bool:
    """Jetonun imzasını ve süresini SUNUCUDA doğrular."""
    try:
        son_s, rastgele, imza = jeton.split(".")
        govde = "%s.%s" % (son_s, rastgele)
        beklenen = hmac.new(_imza_anahtari(parola_hash), govde.encode(),
                            hashlib.sha256).hexdigest()
        if not hmac.compare_digest(imza, beklenen):
            return False                      # imza tutmuyor → uydurma
        return int(son_s) > time.time()       # süresi dolmuş mu
    except Exception:
        return False


# ── Çerez okuma köprüsü ────────────────────────────────────────────────────
#
# NEDEN AYRI BİR KÜTÜPHANE:
# Streamlit Cloud'da yapılan ölçüm (?tani=1) şunu gösterdi:
#   * çerez tarayıcıya YAZILIYOR (synapse_oturum hem bileşende hem üst belgede var)
#   * ancak SUNUCU hiçbir çerez görmüyor: st.context.cookies TAMAMEN BOŞ,
#     tarayıcıda 9 çerez varken bile.
# Yani Cloud ortamında çerezler sunucu tarafına geçmiyor ve st.context.cookies
# kullanılamıyor. Değerin tarayıcıdan Python'a geri dönmesi için çift yönlü bir
# bileşen gerekiyor; extra-streamlit-components/CookieManager tam olarak bunu yapar.
#
# SAVUNMALI KURULUM: kütüphane yoksa veya hata verirse uygulama ÇÖKMEZ;
# st.context.cookies'e geri düşer (yerelde çalışır, Cloud'da oturum kalıcı olmaz).

def _cm():
    """CookieManager örneğini döner; kullanılamıyorsa None."""
    import streamlit as st
    if st.session_state.get("_cm_kullanilamaz"):
        return None
    cm = st.session_state.get("_cm")
    if cm is not None:
        return cm
    try:
        import extra_streamlit_components as stx
        cm = stx.CookieManager(key="synapse_cerez_yoneticisi")
        st.session_state["_cm"] = cm
        st.session_state.pop("_cm_hata", None)
        return cm
    except Exception as e:
        # Hata mesajı saklanır: ?tani=1 ekranında gösterilir. Kütüphane
        # yayın ortamında yüklenemezse sorunu buradan görebilmek gerekir.
        st.session_state["_cm_hata"] = "%s: %s" % (type(e).__name__, e)
        st.session_state["_cm_kullanilamaz"] = True
        return None


def _cerez_oku(ad: str) -> str:
    import streamlit as st
    cm = _cm()
    if cm is not None:
        try:
            # get_all() KULLANILIR, get() DEĞİL.
            #
            # Kütüphanede get(), yalnızca CookieManager NESNESİ OLUŞTURULURKEN
            # doldurulan bir önbelleği okur. Nesneyi session_state'te sakladığımız
            # için (ki saklamak zorundayız, yoksa her turda yeni bileşen oluşur)
            # o önbellek ilk çalıştırmadaki BOŞ haliyle donup kalıyordu ve
            # get() hep None dönüyordu.
            #
            # Belirtisi tam olarak şuydu: ?tani=1 ekranı (get_all çağırdığı için)
            # çerezi geçerli görüyor, ama giriş kapısı (get çağırdığı için)
            # göremeyip kullanıcıyı giriş ekranına atıyordu.
            #
            # get_all() bileşeni yeniden çalıştırır ve güncel çerezleri getirir.
            tum = cm.get_all(key="synapse_cerez_okuma") or {}
            deger = tum.get(ad)
            if deger:
                return str(deger)
        except Exception:
            pass
    try:
        return str(st.context.cookies.get(ad, "") or "")
    except Exception:
        return ""


_CEREZ_JS = """
// Cerezi olabildigince cok yoldan yazmayi dener ve isini garantiye alir.
//
// NEDEN BU KADAR YOL:
// Streamlit Cloud'da uygulama bir sarmalayici IFRAME icinde calisabiliyor.
// O durumda:
//   * window.parent.document erisimi capraz-kaynak olur ve HATA firlatir
//     -> tek basina window.parent kullanan yazim sessizce basarisiz olur
//   * cerez ucuncu-taraf baglamda kalir; SameSite=Lax ile TARAYICI GONDERMEZ
//     -> SameSite=None; Secure gerekir (yalnizca https'te gecerlidir)
// Bu yuzden once bilesenin KENDI belgesine (ki uygulamanin alan adina aittir)
// yazilir, sonra parent denenir; her birinde once None+Secure, tutmazsa Lax.
function _syn_yaz(ad, deger, saniye){
  var temel = ad + "=" + deger + "; path=/; max-age=" + saniye;
  var denemeler = [temel + "; SameSite=None; Secure", temel + "; SameSite=Lax"];
  var yazildi = false;

  for (var i = 0; i < denemeler.length && !yazildi; i++){
    try{
      document.cookie = denemeler[i];
      yazildi = document.cookie.indexOf(ad + "=") > -1;
    }catch(e){}
  }
  // Ust belgeye de dene (ayni kaynaksa calisir, degilse hata yutulur)
  for (var j = 0; j < denemeler.length; j++){
    try{ window.parent.document.cookie = denemeler[j]; }catch(e){}
  }
  return yazildi;
}
"""


def _cerez_yaz(jeton: str, saniye: int):
    """Çerezi tarayıcıya yazar (bkz. _CEREZ_JS içindeki gerekçe).

    Önce CookieManager denenir — çünkü okuma da onun üzerinden yapılıyor ve
    yazdığını kendi önbelleğinde de tutar. Kullanılamıyorsa doğrudan JS'e düşülür.
    """
    import streamlit as st
    import streamlit.components.v1 as components

    cm = _cm()
    if cm is not None:
        try:
            from datetime import datetime as _dt, timedelta as _td, timezone as _tz
            cm.set(CEREZ_AD, jeton,
                   expires_at=_dt.now(_tz.utc) + _td(seconds=saniye),
                   key="synapse_cerez_yaz")
            return
        except Exception:
            pass

    components.html(
        "<script>%s _syn_yaz(%r, %r, %d);</script>"
        % (_CEREZ_JS, CEREZ_AD, jeton, saniye), height=0)


def _cerez_sil():
    import streamlit.components.v1 as components

    import streamlit as st
    cm = _cm()
    # cm.delete yalnızca BİR KEZ çağrılır: her turda çağrılması hem yinelenen
    # bileşen anahtarı hatasına yol açar hem de her seferinde yeni bir rerun
    # tetikler.
    if cm is not None and not st.session_state.get("_cm_silindi"):
        st.session_state["_cm_silindi"] = True
        try:
            cm.delete(CEREZ_AD, key="synapse_cerez_sil")
        except Exception:
            pass

    components.html(
        """<script>
        var _a = %r;
        var _v = ["; SameSite=None; Secure", "; SameSite=Lax", ""];
        for (var i = 0; i < _v.length; i++){
          try{ document.cookie = _a + "=; path=/; max-age=0" + _v[i]; }catch(e){}
          try{ window.parent.document.cookie = _a + "=; path=/; max-age=0" + _v[i]; }catch(e){}
        }
        </script>""" % CEREZ_AD, height=0)


# ═══════════════════════════════════════════════════════════════════════════
# GÖRSEL
# ═══════════════════════════════════════════════════════════════════════════

# Giriş ekranı renkleri. Varsayılan KOYU tema (çark ekranının varsayılanıyla aynı);
# aydınlık tema html.ck-acik-tema sınıfıyla gelir (tema_acik_demo motoru, localStorage
# "ck_tema"). Aynı tercih ana ekranla ortaktır: girişte seçilen tema içeride de geçerli.
_KOYU = """
  --g-sayfa:radial-gradient(circle at 72% 28%, #6a6b6b 0%, #3b3c3c 45%, #1b1c1c 100%);
  --g-kart:linear-gradient(180deg, #0f3e3a 0%, #0d2524 22%, #0c0e0f 48%, #0b0b0c 100%);
  --g-kart-kenar:rgba(255,255,255,0.04); --g-golge:rgba(0,0,0,0.55);
  --g-yazi:#f4f5f5; --g-soluk:#a3a6a7; --g-vurgu:#2be0b8; --g-cizgi:#2fb79b;
  --g-alan:linear-gradient(180deg, #171818, #1e1f1f); --g-alan-kenar:rgba(255,255,255,0.05);
  --g-alan-yazi:#eef0f0; --g-alan-ipucu:#9a9d9e; --g-odak:rgba(43,224,184,0.20);
  --g-dugme:#22e3b5; --g-dugme-yazi:#0f3a31; --g-parilti:rgba(34,227,181,0.55);
  --g-tema-zemin:rgba(20,22,22,0.75);
"""
_ACIK = """
  --g-sayfa:radial-gradient(circle at 72% 28%, #ffffff 0%, #eef1f2 45%, #d9dee1 100%);
  --g-kart:linear-gradient(180deg, #cdebe5 0%, #e6f4f2 22%, #fbfcfc 48%, #ffffff 100%);
  --g-kart-kenar:rgba(15,31,61,0.08); --g-golge:rgba(19,50,115,0.25);
  --g-yazi:#0f1f3d; --g-soluk:#5a6a7c; --g-vurgu:#0b8f7c; --g-cizgi:#0f9a83;
  --g-alan:linear-gradient(180deg, #eef2f3, #f5f7f8); --g-alan-kenar:rgba(15,31,61,0.08);
  --g-alan-yazi:#0f1f3d; --g-alan-ipucu:#8692a1; --g-odak:rgba(11,143,124,0.16);
  --g-dugme:#22e3b5; --g-dugme-yazi:#0f3a31; --g-parilti:rgba(18,190,150,0.40);
  --g-tema-zemin:rgba(255,255,255,0.85);
"""


def _stil(tema: str = None):
    """Giriş ekranı stili. `tema`: ck_tema çerezi ("acik"/"koyu"/None). Tema betiği
    çalışana dek (html.ck-tema-hazir yokken) çerezdeki tema kullanılır; böylece aydınlık
    seçen kullanıcı sayfa açılırken bir an koyu ekran görmez."""
    import streamlit as st
    import giris_harita
    if tema is None:
        try:
            tema = st.context.cookies.get("ck_tema")
        except Exception:
            tema = None
    koyu =_KOYU + "  --g-harita:url('%s');\n" % giris_harita.veri_uri("#5e8783")
    acik = _ACIK + "  --g-harita:url('%s');\n" % giris_harita.veri_uri("#86b9b1")
    on_tema = ("html:not(.ck-tema-hazir){%s}" % acik) if tema == "acik" else ""
    st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@112,800&family=Space+Grotesk:wght@300;400;500;600;700&display=swap');
html{%s}
html.ck-acik-tema{%s}
%s
.stApp, .stApp *{ font-family:"Space Grotesk",Inter,system-ui,-apple-system,Segoe UI,sans-serif; }
body, .stApp { -webkit-font-smoothing: antialiased; }
html, body, [data-testid="stAppViewContainer"]{ background:var(--g-sayfa) !important; }
[data-testid="stHeader"]{background:transparent !important;}
[data-testid="stDecoration"], [data-testid="stToolbar"],
[data-testid="stSidebarCollapsedControl"], [data-testid="InputInstructions"]{display:none !important;}
footer, #MainMenu{visibility:hidden;}
.block-container{padding-top:5vh !important; padding-bottom:5vh !important;}

/* ── Kart (tasarımdaki dikey ekran) ── */
.st-key-giris_panel{
  max-width:466px !important; margin:0 auto !important;
  background:var(--g-kart) !important; border:1px solid var(--g-kart-kenar) !important;
  border-radius:6px !important; padding:0 32px 44px !important;
  overflow:hidden; position:relative;
  box-shadow:0 40px 90px -30px var(--g-golge) !important;
}
.st-key-giris_panel [data-testid="stVerticalBlock"]{gap:0 !important;}
.st-key-giris_panel [data-testid="stForm"]{border:none !important;padding:0 !important;background:transparent !important;}

/* Üst bölüm: harita + düğümler + başlık */
.g-bas{position:relative;margin:0 -32px;padding:338px 44px 0;}
.g-harita{position:absolute;left:0;right:0;top:0;height:380px;pointer-events:none;
  background:var(--g-harita) no-repeat;background-size:540px auto;background-position:-70px 14px;
  -webkit-mask-image:linear-gradient(180deg,#000 0%%,#000 45%%,transparent 92%%);
          mask-image:linear-gradient(180deg,#000 0%%,#000 45%%,transparent 92%%);}
.g-dugumler{position:absolute;left:0;top:0;width:466px;height:340px;pointer-events:none;overflow:visible;}
.g-dugumler circle{fill:var(--g-vurgu);filter:drop-shadow(0 0 6px var(--g-vurgu));}
.g-dugumler polyline{fill:none;stroke:var(--g-cizgi);stroke-width:1.2;}
.g-dugumler text{fill:var(--g-cizgi);font-family:"Space Grotesk",sans-serif;font-weight:300;font-size:19px;letter-spacing:0.5px;}
.st-key-giris_panel .g-baslik{position:relative;margin:0;color:var(--g-yazi) !important;
  font-family:"Archivo","Space Grotesk",sans-serif !important;font-weight:800;font-stretch:112%%;
  font-size:47px;line-height:1;letter-spacing:-0.5px;white-space:nowrap;}
.st-key-giris_panel .g-alt{position:relative;margin:24px 0 0;color:var(--g-soluk) !important;
  font-size:17px;line-height:1.35;font-weight:400;}

/* ── Alanlar: etiket "// ...", hap biçimli koyu kutu ── */
.st-key-giris_panel [data-testid="stForm"] [data-testid="stVerticalBlock"]{padding-top:48px;}
.st-key-giris_panel [data-testid="stTextInput"]{margin-bottom:30px;}
.st-key-giris_panel [data-testid="stTextInput"] label{margin:0 0 12px 25px !important;min-height:0 !important;}
.st-key-giris_panel [data-testid="stTextInput"] label p{
  font-size:14.5px !important;font-weight:600 !important;color:var(--g-yazi) !important;letter-spacing:0 !important;
}
.st-key-giris_panel [data-testid="stTextInput"] label p::before{content:"// ";}
.st-key-giris_panel [data-testid="stTextInputRootElement"],
.st-key-giris_panel [data-testid="stTextInput"] [data-baseweb="input"]{
  background:var(--g-alan) !important;border:1px solid var(--g-alan-kenar) !important;
  border-radius:999px !important;overflow:hidden;min-height:68px;align-items:center;
  box-shadow:inset 0 1px 3px rgba(0,0,0,0.25);
  transition:border-color .18s ease, box-shadow .18s ease;
}
.st-key-giris_panel [data-testid="stTextInputRootElement"]:focus-within,
.st-key-giris_panel [data-testid="stTextInput"] [data-baseweb="input"]:focus-within{
  border-color:var(--g-vurgu) !important;box-shadow:0 0 0 4px var(--g-odak) !important;
}
.st-key-giris_panel [data-testid="stTextInput"] [data-baseweb="base-input"],
.st-key-giris_panel [data-testid="stTextInput"] input{background:transparent !important;border:none !important;}
.st-key-giris_panel [data-testid="stTextInput"] input{
  color:var(--g-alan-yazi) !important;-webkit-text-fill-color:var(--g-alan-yazi) !important;
  font-size:17px !important;padding:20px 30px !important;
}
.st-key-giris_panel [data-testid="stTextInput"] input::placeholder{
  color:var(--g-alan-ipucu) !important;-webkit-text-fill-color:var(--g-alan-ipucu) !important;opacity:1;
}
.st-key-giris_panel [data-testid="stTextInput"] button{
  background:transparent !important;border:none !important;margin-right:18px !important;
  color:var(--g-alan-ipucu) !important;
}
html body .st-key-giris_panel [data-testid="stTextInput"] button,
html body .st-key-giris_panel [data-testid="stTextInput"] button svg,
html body .st-key-giris_panel [data-testid="stTextInput"] button svg *,
html body .st-key-giris_panel [data-testid="stTextInput"] button span{color:var(--g-alan-ipucu) !important;fill:var(--g-alan-ipucu) !important;}
.st-key-giris_panel input:-webkit-autofill{
  -webkit-box-shadow:0 0 0 60px #1b1c1c inset !important;-webkit-text-fill-color:var(--g-alan-yazi) !important;
}
html.ck-acik-tema .st-key-giris_panel input:-webkit-autofill{-webkit-box-shadow:0 0 0 60px #f1f4f5 inset !important;}

/* ── Giriş düğmesi: parlayan, ince çizgi dokulu turkuaz hap ── */
.st-key-giris_panel [data-testid="stFormSubmitButton"]{margin-top:18px;}
.st-key-giris_panel [data-testid="stFormSubmitButton"] button,
.st-key-giris_panel .stButton button{
  width:100%% !important;min-height:78px !important;border-radius:999px !important;border:none !important;
  background:
    repeating-linear-gradient(135deg, rgba(255,255,255,0.10) 0 1px, transparent 1px 5px),
    var(--g-dugme) !important;
  box-shadow:0 0 26px 2px var(--g-parilti), 0 10px 30px -6px var(--g-parilti) !important;
  transition:transform .15s ease, box-shadow .2s ease, filter .2s ease !important;
}
.st-key-giris_panel [data-testid="stFormSubmitButton"] button p,
.st-key-giris_panel .stButton button p{
  color:var(--g-dugme-yazi) !important;font-size:17px !important;font-weight:600 !important;
}
.st-key-giris_panel [data-testid="stFormSubmitButton"] button p::after{content:"   ›";font-weight:700;}
.st-key-giris_panel [data-testid="stFormSubmitButton"] button:hover,
.st-key-giris_panel .stButton button:hover{
  filter:brightness(1.05);transform:translateY(-1px);
  box-shadow:0 0 34px 4px var(--g-parilti), 0 12px 34px -6px var(--g-parilti) !important;
}

/* ── Alt satır (tasarımdaki taç simgeli bağlantının yeri) ── */
.st-key-giris_panel .g-dip{display:flex;align-items:center;justify-content:center;gap:12px;
  margin-top:44px;color:var(--g-yazi) !important;font-size:16.5px;font-weight:500;}
.g-dip svg{width:24px;height:18px;fill:var(--g-yazi);}
.st-key-giris_panel [data-testid="stAlert"]{border-radius:16px;margin-top:10px;}
/* Kurulum ekranı (giriş bilgisi tanımlı değilken) */
.st-key-giris_panel .g-ust{padding-top:40px;color:var(--g-soluk) !important;font-size:12px;letter-spacing:2px;text-transform:uppercase;}
.st-key-giris_panel .g-mrk{color:var(--g-yazi) !important;font-family:"Archivo",sans-serif;font-weight:800;font-size:40px;margin:6px 0 4px;}
.st-key-giris_panel .g-ust ~ .g-alt{margin:0 0 12px;}

/* ── Tema düğmesi (ana ekrandaki ile aynı tercih) ── */
html body a.g-tema{position:fixed;top:16px;right:20px;z-index:5;display:inline-flex;align-items:center;
  padding:7px 14px;border-radius:999px;border:1px solid var(--g-kart-kenar);background:var(--g-tema-zemin);
  font-size:12px;font-weight:600;text-decoration:none !important;cursor:pointer;}
html body a.g-tema, html body a.g-tema span{color:var(--g-soluk) !important;}
html body a.g-tema:hover span{color:var(--g-vurgu) !important;}
.g-tema .g-t-acik{display:none;}
html.ck-acik-tema .g-tema .g-t-acik{display:inline;}
html.ck-acik-tema .g-tema .g-t-koyu{display:none;}

@media (max-width: 520px){
  .block-container{padding-left:12px !important;padding-right:12px !important;}
  .st-key-giris_panel{padding:0 24px 36px !important;}
  .g-bas{margin:0 -24px;padding:280px 30px 0;}
  /* Harita ve düğümler 466 px'lik çizim üzerine kurulu: dar kartta birlikte küçülür */
  .g-harita, .g-dugumler{right:auto;width:466px;transform:scale(0.78);transform-origin:0 0;}
  .st-key-giris_panel .g-baslik{font-size:40px;}
}
</style>
""" % (koyu, acik, on_tema), unsafe_allow_html=True)


# ═══════════════════════════════════════════════════════════════════════════
# GİRİŞ KAPISI
# ═══════════════════════════════════════════════════════════════════════════

def _ayarlar():
    """Giriş bilgilerini döner. (kullanici, parola_hash)

    Önce Streamlit secrets, sonra ortam değişkenleri okunur. Ortam değişkeni
    yolu YALNIZCA sunum/demo içindir (SUNUM_BASLAT.bat bunları ayarlar);
    Streamlit Cloud'da bu değişkenler bulunmadığı için üretimde devreye girmez
    ve fail-closed davranış korunur.
    """
    import streamlit as st

    # ÖNCE ortam değişkenleri: yalnızca sunum uygulamasında tanımlıdırlar.
    # Sıra bilinçli — secrets önce okunsaydı, secrets dosyası bulunmayan demo
    # uygulamasında Streamlit sayfanın tepesine "No secrets found" uyarısı
    # basıyordu (sunumda görünmemeli).
    ad = os.environ.get("SYNAPSE_GIRIS_KULLANICI", "").strip()
    ph = os.environ.get("SYNAPSE_GIRIS_PAROLA_HASH", "").strip()
    if ad and ph:
        return ad, ph

    try:
        g = st.secrets.get("giris", {})
        return (str(g.get("kullanici", "") or ""),
                str(g.get("parola_hash", "") or ""))
    except Exception:
        return "", ""


# ═══════════════════════════════════════════════════════════════════════════
# İZLEYİCİ LİNKİ (şifresiz, SALT OKUNUR)
# ═══════════════════════════════════════════════════════════════════════════
# Başka bir programdaki butondan Synapse'e şifre sormadan girilebilsin diye.
# Link: ...streamlit.app/?izle=<jeton>  (ör. &detay=maslak&sekme=canli ile)
#
# İzleyici tüm sayfaları ve tüm lokasyonları GÖRÜR, hiçbir şeyi DEĞİŞTİREMEZ:
# yazma düğmeleri kapatılır, Ayarlar (Supabase anahtarı dahil) gizlenir ve
# salt_okuma.py veritabanına giden her yazma isteğini en alt katmanda reddeder.
#
# Jeton, Streamlit secrets'taki [izleme] anahtar değerinden HMAC ile türetilir;
# tahmin edilemez. Link sızarsa anahtarı değiştirmek eski linki anında
# geçersiz kılar. [izleme] bölümü yoksa özellik KAPALIDIR (fail-closed).
#
#     [izleme]
#     anahtar = "<uzun rastgele metin>"
#
# Linkteki jetonu üretmek için:  python merkez/giris.py --izleme-jetonu

_IZLEME_ETIKET = b"synapse-izleyici-v1"


def izleme_jetonu_uret(anahtar: str) -> str:
    return hmac.new(anahtar.encode("utf-8"), _IZLEME_ETIKET,
                    hashlib.sha256).hexdigest()[:32]


def _izleme_anahtari() -> str:
    import streamlit as st
    v = os.environ.get("SYNAPSE_IZLEME_ANAHTAR", "").strip()   # yalnız sunum/test
    if v:
        return v
    try:
        return str((st.secrets.get("izleme", {}) or {}).get("anahtar", "") or "").strip()
    except Exception:
        return ""


def izleme_jetonu_gecerli(jeton: str) -> bool:
    anahtar = _izleme_anahtari()
    if len(anahtar) < 16 or not jeton:       # kısa/boş anahtar → kapalı
        return False
    return hmac.compare_digest(str(jeton), izleme_jetonu_uret(anahtar))


def izleyici_mi() -> bool:
    import streamlit as st
    return bool(st.session_state.get("izleyici"))


def _jeton_kalan_sn(jeton) -> float:
    """Jetonun son kullanma zamanına kalan saniye (çözülemezse 0)."""
    try:
        return int(str(jeton).split(".")[0]) - time.time()
    except Exception:
        return 0.0


def oturum_yetkili_mi(parola_hash: str) -> bool:
    """Açık oturum HÂLÂ geçerli kimlik bilgisine mi dayanıyor? (05.11.2026)

    Önceden açık oturumda yalnızca "giriş yapılmış mı" ve hareketsizlik süresine
    bakılıyordu: parola ya da izleme anahtarı değişse de açık sekme 12 saatlik
    hareketsizliğe kadar içeride kalıyordu. Artık her çalıştırmada:
      * tam yetkili: oturumun jetonu GÜNCEL parola karmasıyla imzalı ve süresi
        dolmamış olmalı (parola değişince imza tutmaz);
      * izleyici: girişte kullanılan link jetonu GÜNCEL izleme anahtarıyla
        hâlâ tutmalı (anahtar değişince ya da kaldırılınca düşer).
    """
    import streamlit as st
    if izleyici_mi():
        return izleme_jetonu_gecerli(str(st.session_state.get("izleyici_jeton") or ""))
    return _jeton_gecerli(str(st.session_state.get("giris_jeton") or ""), parola_hash)


def _oturumu_dusur():
    import streamlit as st
    for k in ("giris_ok", "giris_son_hareket", "giris_jeton", "izleyici", "izleyici_jeton"):
        st.session_state.pop(k, None)


def oturum_gecerli() -> bool:
    """Oturum açık ve süresi dolmamış mı?"""
    import streamlit as st
    if not st.session_state.get("giris_ok"):
        return False
    son = st.session_state.get("giris_son_hareket", 0)
    if time.time() - son > OTURUM_SAAT * 3600:
        st.session_state["giris_ok"] = False
        return False
    st.session_state["giris_son_hareket"] = time.time()
    return True


def _kurulum_ekrani():
    import streamlit as st
    _stil()
    _, orta, _ = st.columns([1, 2.4, 1])
    with orta:
        with st.container(key="giris_panel"):
            st.markdown("<div class='g-ust'>Acıbadem Sağlık Grubu</div>"
                        "<div class='g-mrk'>SYNAPSE</div>"
                        "<div class='g-alt'>Kurulum Gerekli</div>", unsafe_allow_html=True)
            st.markdown("---")
            st.warning("Giriş bilgileri tanımlı değil — portal güvenlik gereği kapalı.")
            st.markdown(
                "**Streamlit Cloud → Settings → Secrets** içine şunu ekleyin:\n\n"
                "```toml\n[giris]\nkullanici = \"acibadem\"\n"
                "parola_hash = \"<asagidaki komutun ciktisi>\"\n```\n\n"
                "Karma üretmek için bilgisayarınızda:\n\n"
                "```bash\npython merkez/giris.py \"secmek-istediginiz-parola\"\n```")
    st.stop()


def giris_kapisi():
    """Giriş yapılmamışsa giriş ekranını basar ve uygulamayı durdurur."""
    import streamlit as st

    kullanici_ad, parola_hash = _ayarlar()
    if not kullanici_ad or not parola_hash:
        _kurulum_ekrani()
        return

    # Teşhis ekranı — giriş yapılmış olsun olmasın çalışır, gizli değer göstermez
    try:
        _tani = str(st.query_params.get("tani", "") or "")
    except Exception:
        _tani = ""
    if _tani == "1":
        _tani_ekrani(parola_hash)
        st.stop()

    # ── İzleyici linki: şifresiz, salt okunur ──
    try:
        _izle = str(st.query_params.get("izle", "") or "")
    except Exception:
        _izle = ""
    if _izle and izleme_jetonu_gecerli(_izle):
        if not (st.session_state.get("giris_ok") and not izleyici_mi()):
            # (Zaten tam yetkili giriş yapmış biri linke tıklarsa yetkisi düşürülmez)
            st.session_state["giris_ok"] = True
            st.session_state["izleyici"] = True
            st.session_state["izleyici_jeton"] = _izle   # her turda yeniden doğrulanır
            st.session_state["giris_son_hareket"] = time.time()
        try:
            del st.query_params["izle"]   # jeton adres çubuğunda kalmasın
        except Exception:
            pass

    # Açık oturum her çalıştırmada GÜNCEL parola / izleme anahtarıyla doğrulanır
    # (05.11.2026): erişimi kaldırılan kişi açık sekmesiyle devam edemesin.
    if st.session_state.get("giris_ok") and not oturum_yetkili_mi(parola_hash):
        _oturumu_dusur()

    if izleyici_mi():
        # İzleyiciye ASLA tam yetkili oturum çerezi yazılmaz; oturum yalnızca
        # bu tarayıcı sekmesinde sürer (link her tıklamada jetonu yeniden getirir).
        if oturum_gecerli():
            return
        st.session_state.pop("izleyici", None)

    if oturum_gecerli():
        # KENDİNİ ONARAN ÇEREZ YAZIMI:
        # Çerez yalnızca "giriş sonrası ilk çalıştırmada" yazılsaydı, o tek
        # denemenin kaçırıldığı durumda (bileşen render edilmeden yeni bir
        # rerun olması gibi) oturum kalıcı olmaz ve kullanıcı her sayfa
        # yenilemesinde düşerdi. Bu yüzden çerez, sunucu onu göremediği her
        # çalıştırmada yeniden yazılır. İşlem fiyatı birkaç yüz bayt HTML'dir.
        #
        # Jeton burada GEÇERLİDİR (yukarıda güncel parolayla doğrulandı). Eskiden
        # geçersiz jeton yerine sessizce YENİ parolayla jeton üretilip çereze
        # yazılıyordu; parola değişikliğinden sonra eski oturum böylece kalıcı
        # hâle geliyordu (05.11.2026). Artık yalnız geçerli jeton yazılır.
        # Kullanım sürdükçe oturum düşmesin diye süresinin yarısı geçince
        # aynı (güncel) parolayla yenilenir.
        jeton = st.session_state.get("giris_jeton")
        yenilendi = False
        if _jeton_kalan_sn(jeton) < OTURUM_SAAT * 1800:
            jeton = _jeton_uret(parola_hash, OTURUM_SAAT * 3600)
            st.session_state["giris_jeton"] = jeton
            yenilendi = True
        if yenilendi or not _cerez_oku(CEREZ_AD):
            _cerez_yaz(jeton, OTURUM_SAAT * 3600)
        return

    # ── Çıkış yapıldıysa ──
    # Silme cikis_yap() içinde yapılamaz: orada st.rerun() hemen çağrıldığı için
    # bileşenin JS'i çalışmaz. Bu yüzden silme buraya ertelenir.
    #
    # Bayrak, çerez GERÇEKTEN silinene kadar korunur. Tek seferde tüketilseydi
    # şu olurdu (ve oldu): CookieManager.delete() kendi rerun'unu tetikleyip
    # bu çalıştırmayı yarıda keser, bayrak tükenmiş olur, sonraki turda önbellekte
    # duran eski jeton okunup oturum GERİ AÇILIRDI — yani "Çıkış" çalışmazdı.
    if st.session_state.get("giris_cikis"):
        _cerez_sil()
        if not _cerez_oku(CEREZ_AD):
            st.session_state.pop("giris_cikis", None)
            st.session_state.pop("_cm_silindi", None)
        _giris_formu(kullanici_ad, parola_hash)
        st.stop()

    # ── Sayfa yenilendiyse: çerezdeki jetonla oturumu geri getir ──
    # NOT: Bu çağrı aynı zamanda CookieManager bileşenini render eder.
    jeton = _cerez_oku(CEREZ_AD)
    if jeton and _jeton_gecerli(jeton, parola_hash):
        st.session_state["giris_ok"] = True
        st.session_state["giris_jeton"] = jeton
        st.session_state["giris_son_hareket"] = time.time()
        return

    # CookieManager değeri İLK çalıştırmada döndürmez; bir tur sonra gelir.
    # Bu turda giriş formu basılırsa kullanıcı yazmaya başlar ve bileşen
    # cevap verince form sıfırlanır. Bu yüzden bir kez kısa bekleme yapılır.
    # Bileşen hiç cevap vermezse diye elle geçiş butonu bırakıldı — kimse
    # bekleme ekranında takılı kalmasın.
    if _cm() is not None and not st.session_state.get("_cerez_beklendi"):
        st.session_state["_cerez_beklendi"] = True
        _bekleme_ekrani()
        st.stop()

    _giris_formu(kullanici_ad, parola_hash)
    st.stop()


def _bekleme_ekrani():
    """Oturum çerezi doğrulanırken gösterilen ara ekran.

    NEDEN AYRI BİR EKRAN:
    Tam sayfa yüklemesinde (lokasyon kartı, F5) çerezi okuyan bileşenin
    tarayıcıya gidip dönmesi bir tur sürer. Bu turda giriş formuna benzeyen
    bir panel gösterilirse kullanıcı OTURUMDAN ATILDIĞINI sanır — oysa oturum
    yerinde duruyordur. Bu yüzden burada form yok, alan yok: yalnızca marka ve
    "doğrulanıyor" göstergesi. Böylece geçiş, kesinti değil bekleme gibi okunur.
    """
    import streamlit as st
    _stil()
    st.markdown("""
    <style>
      .g-bekle{display:flex;flex-direction:column;align-items:center;
               justify-content:center;min-height:52vh;text-align:center;}
      .g-bekle .halka{width:34px;height:34px;margin-bottom:20px;border-radius:50%;
        border:2px solid rgba(127,127,127,0.22);border-top-color:var(--g-vurgu);
        animation:gDon 0.9s linear infinite;}
      @keyframes gDon{to{transform:rotate(360deg);}}
      .g-bekle .yazi{font-size:10px;letter-spacing:2.6px;text-transform:uppercase;
        color:var(--g-soluk) !important;margin-top:10px;}
      .g-bekle .marka{font-size:30px;font-weight:600;letter-spacing:1px;color:var(--g-yazi) !important;}
    </style>
    <div class="g-bekle">
      <div class="halka"></div>
      <div class="marka">SYNAPSE</div>
      <div class="yazi">Oturum doğrulanıyor</div>
    </div>
    """, unsafe_allow_html=True)


def _tani_ekrani(parola_hash: str):
    """?tani=1 ile açılan teşhis ekranı.

    Oturumun sayfa yenilemesinde neden düştüğünü yayın ortamında tespit etmek
    için. GİZLİ DEĞER GÖSTERMEZ — yalnızca 'var/yok' ve 'geçerli/geçersiz'
    bilgisi ile çerez ADLARI listelenir; jeton içeriği ve parola karması asla
    yazdırılmaz.
    """
    import streamlit as st
    st.markdown("### SYNAPSE — Oturum Teşhisi")

    try:
        surum = st.__version__
    except Exception:
        surum = "bilinmiyor"
    cookies_var = hasattr(st.context, "cookies")

    try:
        adlar = sorted(dict(st.context.cookies).keys())
    except Exception as e:
        adlar = []
        st.error("st.context.cookies okunamadi: %s" % e)

    # ── CookieManager durumu (asıl okuma yolu) ──
    try:
        import extra_streamlit_components as _stx
        stx_yuklendi = True
        stx_surum = getattr(_stx, "__version__", "surum bilgisi yok")
    except Exception as e:
        stx_yuklendi = False
        stx_surum = "%s: %s" % (type(e).__name__, e)

    cm = _cm()
    cm_cerezleri = "-"
    if cm is not None:
        try:
            cm_cerezleri = sorted((cm.get_all() or {}).keys())
        except Exception as e:
            cm_cerezleri = "get_all hatasi: %s" % e

    jeton = _cerez_oku(CEREZ_AD)

    st.write({
        "streamlit_surumu": surum,
        "extra_streamlit_components_yuklendi": stx_yuklendi,
        "extra_streamlit_components_surum": stx_surum,
        "CookieManager_olusturuldu": cm is not None,
        "CookieManager_hatasi": st.session_state.get("_cm_hata", "-"),
        "CookieManager_gordugu_cerezler": cm_cerezleri,
        "st.context.cookies_destekleniyor": cookies_var,
        "sunucunun_gordugu_cerez_adlari": adlar,
        "oturum_cerezi_geldi_mi": bool(jeton),
        "oturum_cerezi_gecerli_mi": bool(jeton) and _jeton_gecerli(jeton, parola_hash),
        "session_state_giris_ok": bool(st.session_state.get("giris_ok")),
    })

    st.caption(
        "Beklenen: streamlit 1.42+, destekleniyor=True ve giriş yaptıktan sonra "
        "sayfayı yenileyince listede 'synapse_oturum' görünmeli. Görünmüyorsa "
        "çerez tarayıcıya yazılamıyor demektir."
    )

    # ── TARAYICI TARAFI ÖLÇÜM ──
    # Sunucu çerezleri boş görüyorsa sorun ya yazmada ya da çerezin sunucuya
    # gönderilmemesinde. Bunu ayırmak için ölçüm bileşenin İÇİNDEN yapılır.
    st.markdown("---")
    st.markdown("**Tarayıcı tarafı** (bileşen iframe'inin gördüğü)")
    import streamlit.components.v1 as components
    components.html("""
    <div style="font-family:ui-monospace,Consolas,monospace;font-size:12px;
                color:#24324d;background:#fafaf8;border:1px solid #1e3a5f;
                border-radius:8px;padding:12px;line-height:1.75">
    <script>
      function yaz(k, v){
        document.write('<div><b style="color:#2a78d6">' + k + ':</b> ' + v + '</div>');
      }
      var adlar = document.cookie.split(';').map(function(c){
        return c.trim().split('=')[0];
      }).filter(function(x){ return x; });
      yaz('bilesen belgesinin cerez adlari', adlar.length ? adlar.join(', ') : '(bos)');
      yaz('synapse_oturum bilesende', document.cookie.indexOf('synapse_oturum=') > -1);

      var ustErisim = false, ustCerez = '(erisilemedi)';
      try{
        var d = window.parent.document;
        ustErisim = true;
        var ua = d.cookie.split(';').map(function(c){ return c.trim().split('=')[0]; })
                  .filter(function(x){ return x; });
        ustCerez = ua.length ? ua.join(', ') : '(bos)';
      }catch(e){ ustCerez = 'HATA: ' + e.name; }
      yaz('ust belgeye erisim', ustErisim);
      yaz('ust belgenin cerez adlari', ustCerez);

      var iframeIcinde = '(bilinmiyor)';
      try{ iframeIcinde = (window.parent.self !== window.parent.top); }catch(e){ iframeIcinde = 'ERISILEMEDI (capraz kaynak)'; }
      yaz('uygulama iframe icinde mi', iframeIcinde);

      try{ yaz('ust adres kaynagi', window.parent.location.origin); }
      catch(e){ yaz('ust adres kaynagi', 'ERISILEMEDI'); }

      try{ yaz('ancestorOrigins', JSON.stringify(Array.from(window.location.ancestorOrigins || []))); }
      catch(e){ yaz('ancestorOrigins', '-'); }
    </script>
    </div>
    """, height=220)
    st.info("Bu sayfa yalnızca teşhis içindir; adres satırından ?tani=1 "
            "kaldırılınca normal giriş ekranı gelir.")


def _giris_formu(kullanici_ad: str, parola_hash: str):
    """Giriş ekranını basar. (st.stop() çağırmaz — çağıran karar verir.)"""
    import streamlit as st
    import streamlit.components.v1 as components
    import tema_acik_demo
    try:
        tema = st.context.cookies.get("ck_tema")
    except Exception:
        tema = None
    _stil(tema)
    # Tema motoru (ana ekrandakiyle aynı tercih: localStorage + çerez "ck_tema")
    components.html(tema_acik_demo.betik(), height=0)
    st.markdown("<a class='g-tema' href='#' role='button' data-ck-eylem='tema'>"
                "<span class='g-t-koyu'>☀ Aydınlık</span>"
                "<span class='g-t-acik'>☾ Karanlık</span></a>", unsafe_allow_html=True)
    with st.container(key="giris_panel"):
        # Lokasyon/santral sayıları BİLİNÇLİ OLARAK gösterilmez:
        #   1) Giriş yapmamış ziyaretçiye kaç hastane izlendiği bilgisi sızar
        #   2) Giriş sayfasının her açılışında Supabase sorgusu (egress) oluşur
        # Harita ve düğüm etiketleri süstür; gerçek bir adres ya da konum taşımaz.
        st.markdown(
            "<div class='g-bas'>"
            "<div class='g-harita'></div>"
            "<svg class='g-dugumler' viewBox='0 0 466 340' aria-hidden='true'>"
            "<polyline points='301,104 337,137 357,137'/><circle cx='301' cy='104' r='4.5'/>"
            "<text x='369' y='145'>00.1</text>"
            "<polyline points='155,212 127,245 102,245'/><circle cx='155' cy='212' r='4.5'/>"
            "<text x='22' y='253'>00.1101</text>"
            "</svg>"
            "<div class='g-baslik'>HOŞ GELDİNİZ</div>"
            "<p class='g-alt'>Lütfen kullanıcı adınızı<br>ve parolanızı girin</p>"
            "</div>",
            unsafe_allow_html=True)

        kilitli, kalan = _kilitli_mi()
        if kilitli:
            st.error("Çok fazla hatalı deneme. %d saniye sonra tekrar deneyin."
                     % kalan)
        else:
            with st.form("giris_formu", clear_on_submit=False):
                ad = st.text_input("Kullanıcı adı", key="giris_ad",
                                   placeholder="Kullanıcı adını girin")
                pr = st.text_input("Parola", type="password", key="giris_pr",
                                   placeholder="Parolayı girin")
                gonder = st.form_submit_button("Giriş yap",
                                               use_container_width=True)
            if gonder:
                # Kullanıcı adı da zamanlama-güvenli karşılaştırılır
                ad_ok = hmac.compare_digest(ad.strip(), kullanici_ad)
                if ad_ok and parola_dogrula(pr, parola_hash):
                    _basari_kaydet()
                    st.session_state["giris_ok"] = True
                    st.session_state["giris_son_hareket"] = time.time()
                    # Jeton burada üretilir ama çerez BİR SONRAKİ
                    # çalıştırmada yazılır: st.rerun() hemen çağrıldığı
                    # için bileşenin JS'i çalışmaya fırsat bulamaz.
                    st.session_state["giris_jeton"] = _jeton_uret(
                        parola_hash, OTURUM_SAAT * 3600)
                    st.rerun()
                else:
                    _hata_kaydet()
                    st.error("Kullanıcı adı veya parola hatalı.")
        # Tasarımdaki alt bağlantının yeri: dahili uygulamada abonelik yok,
        # aynı satır güvenlik uyarısı olarak kullanılır.
        st.markdown("<div class='g-dip'><svg viewBox='0 0 24 24' aria-hidden='true'>"
                    "<path d='M12 2 4 5v6c0 5 3.4 9.4 8 11 4.6-1.6 8-6 8-11V5z'/></svg>"
                    "Yetkisiz erişim kayıt altına alınır</div>", unsafe_allow_html=True)


def cikis_yap():
    """Oturumu kapatır.

    Çerez BURADA silinmez — çağıran taraf hemen st.rerun() yaptığı için
    silme bileşeninin JS'i çalışmaz ve çerez kalırdı (kullanıcı anında geri
    giriş yapmış olurdu). Bunun yerine bayrak bırakılır; çerez, giriş ekranının
    basıldığı bir sonraki çalıştırmada giris_kapisi() içinde silinir.
    """
    import streamlit as st
    # _cerez_beklendi BİLEREK sıfırlanmaz: sıfırlanırsa çıkıştan sonra
    # "Oturum denetleniyor…" ekranı bir kez daha görünür. O bekleme yalnızca
    # yeni bir sayfa açılışında (session_state zaten boşken) gereklidir.
    _oturumu_dusur()
    st.session_state["giris_cikis"] = True


# ═══════════════════════════════════════════════════════════════════════════
# KOMUT SATIRI — parola karması üretici
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__" and len(sys.argv) >= 2 and sys.argv[1] == "--izleme-jetonu":
    # Yeni izleme anahtarı + linkte kullanılacak jeton üretir.
    _anahtar = sys.argv[2] if len(sys.argv) >= 3 else _secrets.token_hex(24)
    print("\nStreamlit Cloud -> Settings -> Secrets icine ekleyin:\n")
    print("[izleme]")
    print('anahtar = "%s"\n' % _anahtar)
    print("Izleyici linki (sifresiz, salt okunur):")
    print("  https://acibadem-merkez.streamlit.app/?izle=%s" % izleme_jetonu_uret(_anahtar))
    print("  Lokasyon canli izleme: ...&detay=maslak&sekme=canli\n")
    sys.exit(0)

if __name__ == "__main__":
    # Parola argüman olarak da verilebilir, ama TERCİH EDİLEN yol gizli sorudur:
    # argüman verilirse parola terminal geçmişinde (PowerShell history, bash
    # .bash_history) düz metin olarak kalır.
    if len(sys.argv) >= 2:
        parola = sys.argv[1]
        print("\n[uyari] Parola komut satirinda verildi; terminal gecmisinde "
              "kalabilir.\n        Daha guvenlisi: argumansiz calistirmak.\n")
    else:
        import getpass
        parola = getpass.getpass("Belirlemek istediginiz parola (yazarken gorunmez): ")
        tekrar = getpass.getpass("Parolayi tekrar girin: ")
        if parola != tekrar:
            print("\nHATA: Parolalar ayni degil. Tekrar deneyin.")
            sys.exit(1)
        if len(parola) < 8:
            print("\nHATA: Parola en az 8 karakter olmali.")
            sys.exit(1)

    kullanici = input("Kullanici adi [acibadem]: ").strip() or "acibadem"

    print()
    print("=" * 62)
    print("Streamlit Cloud -> Settings -> Secrets icine ASAGIDAKI 3 SATIRI")
    print("EKLEYIN. Mevcut [supabase] ve [anthropic] bolumlerini SILMEYIN.")
    print("=" * 62)
    print()
    print("[giris]")
    print('kullanici = "%s"' % kullanici)
    print('parola_hash = "%s"' % parola_hash_uret(parola))
    print()
