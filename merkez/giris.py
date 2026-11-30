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

# Giriş ekranı renkleri ("Enerji Canlı İzleme" tasarımı, 30.11.2026). Varsayılan KOYU
# tema (çark ekranının varsayılanıyla aynı); aydınlık tema html.ck-acik-tema sınıfıyla
# gelir (tema_acik_demo motoru, localStorage "ck_tema"). Tercih ana ekranla ortaktır.
_KOYU = """
  --g-zemin:#0b1120;
  --g-ortam:radial-gradient(circle at 22% 48%, rgba(16,185,129,0.18) 0%, transparent 48%),
    radial-gradient(circle at 82% 18%, rgba(56,189,248,0.08) 0%, transparent 40%),
    linear-gradient(135deg, #090e1a 0%, #111827 100%);
  --g-kart:rgba(17,24,39,0.84); --g-kart-kenar:rgba(51,65,85,0.72);
  --g-kart-golge:0 24px 60px -20px rgba(0,0,0,0.6), 0 2px 12px -2px rgba(0,0,0,0.35);
  --g-yazi:#ffffff; --g-soluk:#94a3b8; --g-etiket:#cbd5e1; --g-ayirac:rgba(51,65,85,0.7);
  --g-vurgu:#10b981; --g-vurgu-yazi:#34d399;
  --g-cizgi-sonuk:rgba(100,116,139,0.25); --g-cizgi-aktif:#10b981;
  --g-halka:radial-gradient(circle, rgba(17,24,39,0.94) 0%, rgba(15,23,42,0.85) 68%, rgba(15,23,42,0.6) 100%);
  --g-halka-golge:0 0 0 1px rgba(51,65,85,0.7), 0 18px 45px -12px rgba(0,0,0,0.5), 0 0 65px rgba(16,185,129,0.16);
  --g-halka-ic:rgba(51,65,85,0.6); --g-nokta-sonuk:#475569;
  --g-hap:rgba(30,41,59,0.9); --g-hap-kenar:#334155; --g-hap-yazi:#cbd5e1;
  --g-alan:rgba(15,23,42,0.8); --g-alan-kenar:#334155; --g-alan-yazi:#ffffff; --g-ipucu:#64748b;
  --g-dugme:#0f9d76; --g-dugme-ust:#0d8262; --g-dugme-golge:0 4px 10px -2px rgba(6,78,59,0.30);
  --g-dok-ust:#1e293b; --g-tema-ikon:#fbbf24;
  --g-sekme-zemin:rgba(30,41,59,0.8); --g-sekme-kenar:rgba(51,65,85,0.8); --g-sekme-aktif:#0f172a;
  --g-demo-zemin:#1e293b; --g-sso-ik-zemin:rgba(16,185,129,0.15); --g-sso-ik:#34d399;
"""
_ACIK = """
  --g-zemin:#f2f6f9;
  --g-ortam:radial-gradient(circle at 22% 48%, rgba(16,185,129,0.14) 0%, transparent 46%),
    radial-gradient(circle at 82% 18%, rgba(59,130,246,0.06) 0%, transparent 40%),
    linear-gradient(135deg, #f5f8fb 0%, #ebf1f6 100%);
  --g-kart:rgba(255,255,255,0.86); --g-kart-kenar:#dce5ee;
  --g-kart-golge:0 20px 50px -20px rgba(15,23,42,0.12), 0 2px 10px -2px rgba(15,23,42,0.04);
  --g-yazi:#1b234d; --g-soluk:#64748b; --g-etiket:#334155; --g-ayirac:rgba(226,232,240,0.7);
  --g-vurgu:#0f9d76; --g-vurgu-yazi:#047857;
  --g-cizgi-sonuk:rgba(148,163,184,0.32); --g-cizgi-aktif:#0f9d76;
  --g-halka:radial-gradient(circle, rgba(255,255,255,0.94) 0%, rgba(244,248,251,0.85) 68%, rgba(255,255,255,0.6) 100%);
  --g-halka-golge:0 0 0 1px rgba(226,232,240,0.9), 0 18px 45px -12px rgba(15,23,42,0.08), 0 0 60px rgba(16,185,129,0.12);
  --g-halka-ic:rgba(226,232,240,0.8); --g-nokta-sonuk:#cbd5e1;
  --g-hap:rgba(241,245,249,0.9); --g-hap-kenar:rgba(226,232,240,0.8); --g-hap-yazi:#475569;
  --g-alan:rgba(255,255,255,0.9); --g-alan-kenar:#e2e8f0; --g-alan-yazi:#0f172a; --g-ipucu:#94a3b8;
  --g-dugme:#1b234d; --g-dugme-ust:#263266; --g-dugme-golge:0 4px 10px -2px rgba(27,35,77,0.15);
  --g-dok-ust:#f1f5f9; --g-tema-ikon:#1b234d;
  --g-sekme-zemin:rgba(241,245,249,0.9); --g-sekme-kenar:rgba(226,232,240,0.8); --g-sekme-aktif:#ffffff;
  --g-demo-zemin:#f1f5f9; --g-sso-ik-zemin:rgba(27,35,77,0.10); --g-sso-ik:#1b234d;
"""

# Alan simgeleri (kullanıcı / kilit) — iki temada aynı gri (#94a3b8)
_IKON_KULLANICI = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' "
                   "fill='none' stroke='%2394a3b8' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E"
                   "%3Ccircle cx='12' cy='8' r='5'/%3E%3Cpath d='M20 21a8 8 0 0 0-16 0'/%3E%3C/svg%3E")
_IKON_KILIT = ("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' "
               "fill='none' stroke='%2394a3b8' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E"
               "%3Crect width='18' height='11' x='3' y='11' rx='2'/%3E%3Cpath d='M7 11V7a5 5 0 0 1 10 0v4'/%3E%3C/svg%3E")

_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');
html{__KOYU__}
html.ck-acik-tema{__ACIK__}
__ON_TEMA__
.stApp, .stApp *{ font-family:Inter,system-ui,-apple-system,"Segoe UI",sans-serif; }
body, .stApp{ -webkit-font-smoothing:antialiased; }
html, body{ background:var(--g-zemin) !important; }
[data-testid="stAppViewContainer"], .stApp{ background:var(--g-ortam) !important; background-attachment:fixed !important; }
[data-testid="stHeader"]{ background:transparent !important; }
[data-testid="stDecoration"], [data-testid="stToolbar"],
[data-testid="stSidebarCollapsedControl"], [data-testid="InputInstructions"]{ display:none !important; }
footer, #MainMenu{ visibility:hidden; }
.block-container{ max-width:1152px !important; padding:20px 24px 24px !important; position:relative; z-index:1; }

/* Arka plan ağ eğrileri (SCADA) */
.g-ag{ position:fixed; inset:0; pointer-events:none; z-index:0; overflow:hidden; }
.g-ag svg{ width:100%; height:100%; opacity:.9; }
.g-akis{ stroke-dasharray:6 10; animation:gAkis 2.6s linear infinite; }
@keyframes gAkis{ to{ stroke-dashoffset:-48; } }

/* Üst durum çubuğu */
.g-ust-bar{ display:flex; align-items:center; justify-content:space-between; gap:12px; margin-bottom:8px; }
.g-ust-sol{ display:flex; align-items:center; gap:10px; }
.g-canli{ position:relative; display:inline-flex; width:10px; height:10px; }
.g-canli::before{ content:""; position:absolute; inset:0; border-radius:50%; background:#34d399; opacity:.75;
  animation:gPing 1s cubic-bezier(0,0,.2,1) infinite; }
.g-canli::after{ content:""; position:relative; width:10px; height:10px; border-radius:50%; background:#10b981; }
@keyframes gPing{ 75%,100%{ transform:scale(2); opacity:0; } }
html body .g-ust-bar .g-ad{ font-size:12px; font-weight:600; letter-spacing:.14em; text-transform:uppercase; color:var(--g-soluk) !important; }
html body .g-ust-bar .g-nokta-ayir{ color:var(--g-nokta-sonuk) !important; }
html body .g-ust-bar .g-saat{ font-size:12px; font-weight:500; color:var(--g-soluk) !important; font-variant-numeric:tabular-nums; }
html body .g-cevrim{ display:inline-flex; align-items:center; gap:6px; padding:4px 10px; border-radius:999px;
  font-size:11px; font-weight:600; background:rgba(16,185,129,0.10); color:var(--g-vurgu-yazi) !important;
  border:1px solid rgba(16,185,129,0.20); }
.g-cevrim i{ width:6px; height:6px; border-radius:50%; background:#10b981; display:inline-block; }

/* Sahne: iki sütun, dikey ortalı */
.st-key-giris_sahne{ min-height:calc(100vh - 200px); display:flex; justify-content:center; }
.st-key-giris_sahne > div{ width:100%; }
.st-key-giris_sahne [data-testid="stHorizontalBlock"]{ align-items:center !important; gap:40px !important; }

/* Sol: halkalı marka göbeği */
.g-sol{ display:flex; flex-direction:column; align-items:center; text-align:center; }
.g-hub{ position:relative; width:320px; height:320px; border-radius:50%; display:flex; flex-direction:column;
  align-items:center; justify-content:center; padding:24px; background:var(--g-halka); box-shadow:var(--g-halka-golge); }
/* Portal ana ekranındaki logo dairesiyle aynı hareket (ana_ekran_cark_demo .ck-disk):
   dönen yörüngeler + üstlerinde gezen noktalar, süzülen GM rozeti, dışa yayılan yeşil halkalar */
.g-hub .yr{ position:absolute; border-radius:50%; border:1px dashed var(--g-halka-ic); pointer-events:none;
  will-change:transform; animation:gDon 70s linear infinite; }
.g-hub .yr.y1{ inset:21%; border-color:rgba(16,185,129,0.28); }
.g-hub .yr.y2{ inset:12%; border-style:solid; border-color:rgba(16,185,129,0.15); animation-duration:100s; animation-direction:reverse; }
.g-hub .yr.y3{ inset:3%; border-color:rgba(59,130,246,0.25); animation-duration:140s; }
.g-hub .yr > i{ position:absolute; top:-4px; left:calc(50% - 4px); width:8px; height:8px; border-radius:50%;
  background:#10b981; box-shadow:0 0 10px rgba(16,185,129,0.8); }
.g-hub .yr.y2 > i{ top:auto; bottom:-4px; background:#3b82f6; box-shadow:0 0 10px rgba(59,130,246,0.8); }
@keyframes gDon{ to{ transform:rotate(360deg); } }
html body .g-hub .g-hub-ad{ font-size:16px; font-weight:700; letter-spacing:.26em; color:var(--g-yazi) !important; line-height:1.25; }
html body .g-hub .g-hub-alt{ font-size:10px; font-weight:600; letter-spacing:.24em; color:var(--g-soluk) !important; margin-top:2px; }
.g-logo{ position:relative; margin-top:16px; width:96px; height:96px; border-radius:20%; display:flex; align-items:center;
  justify-content:center; background:#1f2559; border:2.5px solid rgba(12,163,12,0.55); z-index:1;
  box-shadow:0 2px 6px rgba(19,50,115,0.35), 0 0 22px rgba(12,163,12,0.45), 0 0 70px 6px rgba(12,163,12,0.14);
  animation:gGmSuz 3s ease-in-out infinite; }
.g-logo::before, .g-logo::after{ content:""; position:absolute; left:50%; top:50%; width:112%; height:112%; border-radius:50%;
  border:2px solid #0ca30c; pointer-events:none; transform:translate(-50%,-50%) scale(.6); opacity:0;
  animation:gGmHalka 2.4s ease-out infinite; }
.g-logo::after{ animation-delay:1.2s; }
.g-logo svg{ width:78%; height:78%; overflow:visible; }
@keyframes gGmHalka{ 0%{ transform:translate(-50%,-50%) scale(.6); opacity:.85; } 100%{ transform:translate(-50%,-50%) scale(1.55); opacity:0; } }
@keyframes gGmSuz{ 0%,100%{ transform:translateY(0); filter:drop-shadow(0 0 0 rgba(12,163,12,0)); }
  50%{ transform:translateY(-3px); filter:drop-shadow(0 0 11px rgba(12,163,12,0.67)); } }
@media (prefers-reduced-motion: reduce){ .g-hub .yr, .g-logo, .g-logo::before, .g-logo::after{ animation:none !important; } }
html body .g-hub .g-hap{ margin-top:20px; padding:2px 12px; border-radius:6px; background:var(--g-hap); border:1px solid var(--g-hap-kenar);
  font-size:11px; font-weight:500; color:var(--g-hap-yazi) !important; z-index:1; }
html body .g-hub .g-lejant{ margin-top:6px; display:flex; gap:12px; font-size:11px; font-weight:600; color:var(--g-soluk) !important; z-index:1; }
html body .g-hub .g-lejant span{ display:flex; align-items:center; gap:4px; color:var(--g-soluk) !important; }
.g-lejant i{ width:8px; height:8px; border-radius:50%; display:inline-block; }

/* Göbeğin altındaki üç küçük kart */
.g-mini3{ margin-top:28px; display:grid; grid-template-columns:repeat(3,1fr); gap:12px; width:100%; max-width:448px; }
.g-cam{ background:var(--g-kart); border:1px solid var(--g-kart-kenar); box-shadow:var(--g-kart-golge);
  backdrop-filter:blur(18px); -webkit-backdrop-filter:blur(18px); }
.g-mini{ border-radius:12px; padding:10px 12px; text-align:left; }
html body .g-mini .b{ display:flex; align-items:center; gap:6px; font-size:11px; font-weight:500; color:var(--g-soluk) !important; }
.g-mini .b svg{ width:14px; height:14px; flex:none; }
html body .g-mini .d{ margin-top:4px; font-size:14px; font-weight:700; color:var(--g-yazi) !important; }

/* Sağ: cam giriş kartı */
.st-key-giris_panel{ max-width:448px !important; width:100% !important; margin-left:auto !important;
  background:var(--g-kart) !important; border:1px solid var(--g-kart-kenar) !important; box-shadow:var(--g-kart-golge) !important;
  backdrop-filter:blur(18px); -webkit-backdrop-filter:blur(18px);
  border-radius:16px !important; padding:32px !important; position:relative; overflow:hidden; }
.st-key-giris_panel [data-testid="stVerticalBlock"]{ gap:0 !important; }
.st-key-giris_panel [data-testid="stForm"]{ border:none !important; padding:0 !important; background:transparent !important; }
.st-key-giris_panel::before{ content:""; position:absolute; top:0; left:0; right:0; height:4px; z-index:1;
  background:linear-gradient(90deg,#1b234d,#10b981,#2dd4bf); }
.g-kart-bas{ display:flex; align-items:flex-start; justify-content:space-between; gap:12px; margin-bottom:24px; }
html body .st-key-giris_panel .g-kart-baslik{ margin:0; font-size:24px; font-weight:700; letter-spacing:-.025em; color:var(--g-yazi) !important; line-height:1.3; }
html body .st-key-giris_panel .g-kart-alt{ margin:4px 0 0; font-size:14px; color:var(--g-soluk) !important; line-height:1.45; }
html body .st-key-giris_panel .g-rozet{ flex:none; padding:4px 10px; border-radius:6px; font-size:10px; font-weight:700;
  letter-spacing:.05em; text-transform:uppercase; background:rgba(16,185,129,0.12); color:var(--g-vurgu-yazi) !important;
  border:1px solid rgba(16,185,129,0.25); }

/* Alanlar */
.st-key-giris_panel [data-testid="stTextInput"]{ margin-bottom:16px; }
.st-key-giris_panel [data-testid="stTextInput"] label{ margin:0 0 6px 0 !important; min-height:0 !important; }
html body .st-key-giris_panel [data-testid="stTextInput"] label p{ font-size:12px !important; font-weight:600 !important; color:var(--g-etiket) !important; }
.st-key-giris_panel [data-testid="stTextInputRootElement"],
.st-key-giris_panel [data-testid="stTextInput"] [data-baseweb="input"]{
  background-color:var(--g-alan) !important; border:1px solid var(--g-alan-kenar) !important; border-radius:12px !important;
  overflow:hidden; min-height:44px; background-repeat:no-repeat !important; background-position:14px center !important;
  background-size:16px 16px !important; transition:border-color .15s ease, box-shadow .15s ease; }
.st-key-giris_panel .st-key-giris_ad [data-testid="stTextInputRootElement"]{ background-image:url("__IKON_KULLANICI__") !important; }
.st-key-giris_panel .st-key-giris_pr [data-testid="stTextInputRootElement"]{ background-image:url("__IKON_KILIT__") !important; }
.st-key-giris_panel [data-testid="stTextInputRootElement"]:focus-within{
  border-color:#10b981 !important; box-shadow:0 0 0 2px rgba(16,185,129,0.2) !important; }
.st-key-giris_panel [data-testid="stTextInput"] [data-baseweb="base-input"],
.st-key-giris_panel [data-testid="stTextInput"] input{ background:transparent !important; border:none !important; }
.st-key-giris_panel [data-testid="stTextInput"] input{ color:var(--g-alan-yazi) !important; -webkit-text-fill-color:var(--g-alan-yazi) !important;
  font-size:14px !important; padding:10px 16px 10px 40px !important; }
.st-key-giris_panel [data-testid="stTextInput"] input::placeholder{ color:var(--g-ipucu) !important; -webkit-text-fill-color:var(--g-ipucu) !important; opacity:1; }
html body .st-key-giris_panel [data-testid="stTextInput"] button,
html body .st-key-giris_panel [data-testid="stTextInput"] button span,
html body .st-key-giris_panel [data-testid="stTextInput"] button svg{ background:transparent !important; border:none !important;
  color:var(--g-ipucu) !important; fill:var(--g-ipucu) !important; }
.st-key-giris_panel input:-webkit-autofill{ -webkit-box-shadow:0 0 0 60px #0f172a inset !important; -webkit-text-fill-color:var(--g-alan-yazi) !important; }
html.ck-acik-tema .st-key-giris_panel input:-webkit-autofill{ -webkit-box-shadow:0 0 0 60px #ffffff inset !important; }

/* Giriş düğmesi */
.st-key-giris_panel [data-testid="stFormSubmitButton"]{ margin-top:8px; }
.st-key-giris_panel [data-testid="stFormSubmitButton"] button{ width:100% !important; min-height:42px !important; border-radius:12px !important;
  border:none !important; background:var(--g-dugme) !important; box-shadow:var(--g-dugme-golge) !important;
  transition:background-color .15s ease, transform .1s ease !important; }
.st-key-giris_panel [data-testid="stFormSubmitButton"] button:hover{ background:var(--g-dugme-ust) !important; }
.st-key-giris_panel [data-testid="stFormSubmitButton"] button:active{ transform:scale(.99); }
html body .st-key-giris_panel [data-testid="stFormSubmitButton"] button p{ color:#ffffff !important; font-size:14px !important; font-weight:600 !important; }
.st-key-giris_panel [data-testid="stFormSubmitButton"] button p::after{ content:"→"; margin-left:8px; font-weight:600; }
.st-key-giris_panel [data-testid="stAlert"]{ border-radius:12px; margin-top:12px; }

/* Kart altlığı */
.g-kart-dip{ margin-top:24px; padding-top:16px; border-top:1px solid var(--g-ayirac); display:flex; align-items:center; justify-content:space-between; }
html body .st-key-giris_panel .g-kart-dip, html body .st-key-giris_panel .g-kart-dip span{ font-size:11px; color:var(--g-soluk) !important; }
.g-kart-dip span{ display:flex; align-items:center; gap:6px; }
.g-kart-dip svg{ width:14px; height:14px; }

/* Kurulum ekranı (giriş bilgisi tanımlı değilken) */
html body .st-key-giris_panel .g-ust{ color:var(--g-soluk) !important; font-size:12px; letter-spacing:2px; text-transform:uppercase; }
html body .st-key-giris_panel .g-mrk{ color:var(--g-yazi) !important; font-weight:700; font-size:32px; margin:6px 0 4px; }
html body .st-key-giris_panel .g-alt{ color:var(--g-soluk) !important; margin:0 0 12px; }

a.g-tema svg{ color:var(--g-tema-ikon); }
.g-tema .g-t-acik{ display:none !important; }
html.ck-acik-tema .g-tema .g-t-acik{ display:inline-flex !important; }
html.ck-acik-tema .g-tema .g-t-koyu{ display:none !important; }

.g-cevrim-yok{ background:rgba(245,158,11,0.10) !important; color:#d97706 !important; border-color:rgba(245,158,11,0.25) !important; }
.g-cevrim-yok i{ background:#f59e0b !important; }

/* Sekmeler: Kurumsal Hesap / SSO */
.st-key-giris_sekme{ margin-bottom:8px; }
.st-key-giris_sekme [data-testid="stButtonGroup"]{ width:100%; }
.st-key-giris_sekme [data-testid="stButtonGroup"] > div{ display:grid !important; grid-template-columns:1fr 1fr; gap:0 !important;
  padding:4px; border-radius:12px; background:var(--g-sekme-zemin); border:1px solid var(--g-sekme-kenar); width:100%; }
.st-key-giris_sekme button{ border:none !important; background:transparent !important; border-radius:8px !important;
  min-height:36px !important; box-shadow:none !important; width:100% !important; margin:0 !important; }
html body .st-key-giris_sekme button p{ font-size:14px !important; font-weight:600 !important; color:var(--g-soluk) !important; }
.st-key-giris_sekme button[aria-checked="true"]{ background:var(--g-sekme-aktif) !important;
  box-shadow:0 1px 3px rgba(15,23,42,0.10) !important; }
html body .st-key-giris_sekme button[aria-checked="true"] p{ color:var(--g-yazi) !important; }

/* Form içindeki satır (onay kutusu + demo): sahne sütun kuralları buraya uygulanmaz */
html body .st-key-giris_panel [data-testid="stHorizontalBlock"]{ gap:8px !important; flex-wrap:nowrap !important;
  flex-direction:row !important; align-items:center !important; }
html body .st-key-giris_panel [data-testid="stColumn"]{ width:auto !important; flex:1 1 0 !important; min-width:0 !important; }

/* Görünmez öğeler (stil, tema/dok betikleri) akışta boşluk bırakmasın */
.block-container [data-testid="stElementContainer"]:has(iframe[height="0"]),
.block-container [data-testid="stElementContainer"]:has(style):not(:has(.g-ust-bar)):not(:has(.g-sol)):not(:has(.g-kart-bas)):not(:has(.g-bekle)){
  position:absolute !important; width:0 !important; height:0 !important; overflow:hidden !important; }
.st-key-giris_sekme button:hover p{ color:var(--g-yazi) !important; }

/* SSO bilgi kutusu */
.g-sso{ display:flex; gap:12px; align-items:flex-start; padding:16px; border-radius:12px; background:var(--g-sekme-zemin);
  border:1px solid var(--g-sekme-kenar); }
.g-sso-ik{ width:36px; height:36px; border-radius:8px; flex:none; display:flex; align-items:center; justify-content:center;
  background:var(--g-sso-ik-zemin); color:var(--g-sso-ik); }
.g-sso-ik svg{ width:20px; height:20px; }
html body .st-key-giris_panel .g-sso-bas{ font-size:14px; font-weight:600; color:var(--g-yazi) !important; }
html body .st-key-giris_panel .g-sso p, html body .st-key-giris_panel .g-sso b{ font-size:12px; line-height:1.6; margin:4px 0 0;
  color:var(--g-soluk) !important; }
html body .st-key-giris_panel .g-sso b{ color:var(--g-etiket) !important; }

/* "Şifremi unuttum?" — şifre etiketinin sağında */
.st-key-giris_panel [data-testid="stElementContainer"]:has(.g-unuttum){ position:relative; height:0; margin:0 !important; z-index:3; overflow:visible; }
.st-key-giris_panel [data-testid="stMarkdownContainer"]:has(.g-unuttum){ height:0; overflow:visible; }
.g-unuttum{ position:absolute; right:0; top:0; text-align:right; }
html body .g-unuttum summary{ list-style:none; cursor:pointer; font-size:12px; font-weight:500; color:var(--g-vurgu) !important; }
.g-unuttum summary::-webkit-details-marker{ display:none; }
.g-unuttum summary:hover{ text-decoration:underline; }
html body .g-unuttum div{ position:absolute; right:0; top:22px; width:260px; padding:10px 12px; border-radius:10px; text-align:left;
  background:var(--g-kart); border:1px solid var(--g-kart-kenar); box-shadow:var(--g-kart-golge);
  backdrop-filter:blur(18px); font-size:12px; line-height:1.5; color:var(--g-etiket) !important; }

/* Oturumu açık tut + Demo Bilgileri Doldur */
.st-key-giris_panel [data-testid="stForm"] [data-testid="stHorizontalBlock"]{ margin:2px 0 14px; }
html body .st-key-giris_kalici label p, html body .st-key-giris_kalici label div{ font-size:12px !important; color:var(--g-etiket) !important; }
.st-key-giris_kalici label > span:first-child{ border-radius:4px !important; width:16px !important; height:16px !important; }
.st-key-giris_kalici label:has(input:checked) > div:has(svg){ background-color:#0f9d76 !important; border-color:#0f9d76 !important; border-radius:4px !important; }
.st-key-giris_panel .st-key-giris_demo{ display:flex; justify-content:flex-end; width:auto !important; }
.st-key-giris_panel [data-testid="stColumn"]:has(.st-key-giris_demo) [data-testid="stVerticalBlock"]{ align-items:flex-end !important; }
.st-key-giris_panel [data-testid="stFormSubmitButton"].st-key-giris_demo,
.st-key-giris_panel .st-key-giris_demo [data-testid="stFormSubmitButton"]{ margin-top:0 !important; display:flex; justify-content:flex-end; }
html body .st-key-giris_panel .st-key-giris_demo button{ width:auto !important; min-height:0 !important; padding:4px 10px !important;
  border-radius:8px !important; background:var(--g-demo-zemin) !important; border:1px solid var(--g-sekme-kenar) !important;
  box-shadow:none !important; }
html body .st-key-giris_panel .st-key-giris_demo button p{ font-size:11px !important; font-weight:500 !important; color:var(--g-etiket) !important; }
html body .st-key-giris_panel .st-key-giris_demo button p::after{ content:none !important; }
html body .st-key-giris_panel .st-key-giris_demo button:hover{ background:rgba(16,185,129,0.10) !important; }
html body .st-key-giris_panel .st-key-giris_demo button:hover p{ color:var(--g-vurgu-yazi) !important; }
.st-key-giris_panel [data-testid="stColumn"]:has(.g-demo-gec) [data-testid="stVerticalBlock"]{ align-items:flex-end !important; }
.st-key-giris_panel .g-demo-gec-sar{ display:flex; justify-content:flex-end; }
html body .st-key-giris_panel a.g-demo-gec{ display:inline-block; padding:4px 10px; border-radius:8px; background:var(--g-demo-zemin);
  border:1px solid var(--g-sekme-kenar); font-size:11px; font-weight:500; line-height:1.6; color:var(--g-etiket) !important;
  text-decoration:none !important; white-space:nowrap; cursor:pointer; }
html body .st-key-giris_panel a.g-demo-gec:hover{ background:rgba(16,185,129,0.10); color:var(--g-vurgu-yazi) !important; }

/* Alt dok (sayfa akışında, en altta) */
.g-dok-sar{ display:flex; justify-content:center; margin-top:28px; }
.g-dok{ border-radius:16px; padding:6px 8px; display:flex; align-items:center; gap:6px; }
html body a.g-dok-dg{ display:inline-flex; align-items:center; gap:6px; padding:6px 12px; border-radius:12px; font-size:12px; font-weight:500;
  text-decoration:none !important; cursor:pointer; color:var(--g-etiket) !important; }
html body a.g-dok-dg span{ color:var(--g-etiket) !important; display:inline-flex; align-items:center; gap:6px; }
html body a.g-dok-dg:hover{ background:var(--g-dok-ust); }
a.g-dok-dg svg{ width:14px; height:14px; }
html body .g-dok .g-gecikme{ font-size:10px !important; font-weight:600; padding:1px 6px; border-radius:4px;
  background:rgba(16,185,129,0.10); color:var(--g-vurgu-yazi) !important; font-variant-numeric:tabular-nums; }
.g-dok-ayir{ width:1px; height:16px; background:var(--g-ayirac); display:inline-block; }

/* Sunucu / Destek pencereleri (betik üst belgeye ekler) */
.g-modal{ position:fixed; inset:0; z-index:100000; display:flex; align-items:center; justify-content:center; padding:16px;
  background:rgba(2,6,23,0.45); backdrop-filter:blur(4px); -webkit-backdrop-filter:blur(4px); }
.g-modal-kart{ width:100%; max-width:384px; border-radius:16px; padding:24px; animation:gGir .24s ease-out; }
@keyframes gGir{ from{ opacity:0; transform:translateY(6px); } to{ opacity:1; transform:none; } }
.g-modal-bas{ display:flex; align-items:center; justify-content:space-between; margin-bottom:12px; }
.g-modal-bb{ display:flex; align-items:center; gap:8px; }
.g-modal-ik{ width:32px; height:32px; border-radius:8px; display:flex; align-items:center; justify-content:center;
  background:rgba(16,185,129,0.12); color:var(--g-vurgu); }
.g-modal-ik svg{ width:16px; height:16px; }
html body .g-modal b{ font-size:14px; font-weight:700; color:var(--g-yazi) !important; }
html body .g-modal a.g-modal-x{ color:var(--g-soluk) !important; text-decoration:none !important; font-size:14px; padding:2px 6px; border-radius:8px; }
html body .g-modal-govde, html body .g-modal-govde p, html body .g-modal-govde span{ font-size:13px; line-height:1.6; color:var(--g-etiket) !important; }
.g-modal-govde p{ margin:0 0 10px; }
.g-modal-sat{ display:flex; justify-content:space-between; gap:12px; padding:7px 0; border-bottom:1px solid var(--g-ayirac); }
.g-modal-sat:last-child{ border-bottom:none; }
html body .g-modal-sat b{ font-size:13px; font-weight:600; font-variant-numeric:tabular-nums; }
html body .g-modal-sat b.y{ color:var(--g-vurgu-yazi) !important; }
.g-modal-alt{ margin-top:20px; display:flex; justify-content:flex-end; }
html body a.g-modal-tamam{ padding:8px 16px; border-radius:12px; font-size:12px; font-weight:600; text-decoration:none !important;
  background:var(--g-dugme); color:#ffffff !important; }
html body a.g-modal-tamam:hover{ background:var(--g-dugme-ust); }

/* Geniş ekran: içerik ortada dar kalmasın, sayfaya yayılsın (hatlar _DOK_BETIK'te yeniden çizilir) */
@media (min-width: 1500px){
  .block-container{ max-width:min(1680px, 90vw) !important; }
  .st-key-giris_sahne [data-testid="stHorizontalBlock"]{ gap:80px !important; }
  .g-hub{ width:380px; height:380px; }
  .g-logo{ width:112px; height:112px; }
  html body .g-hub .g-hub-ad{ font-size:18px; }
  html body .g-hub .g-lejant{ font-size:12px; }
  .g-mini3{ max-width:520px; }
  .st-key-giris_panel{ max-width:500px !important; }
}

/* Kısa pencere (ekran ölçeği %125, küçük dizüstü): sahne ve dok tek ekrana sığsın diye
   bütün içerik orantılı küçülür; doğal yükseklik ≈ 740 px */
@media (min-width: 901px) and (max-height: 800px){ .block-container{ zoom:.9; } }
@media (min-width: 901px) and (max-height: 720px){ .block-container{ zoom:.82; padding-top:12px !important; } }
@media (min-width: 901px) and (max-height: 640px){ .block-container{ zoom:.74; } }

@media (max-width: 900px){
  .block-container{ padding:16px 16px 24px !important; }
  .st-key-giris_sahne{ min-height:0; }
  .st-key-giris_sahne [data-testid="stHorizontalBlock"]{ flex-direction:column !important; gap:32px !important; }
  .st-key-giris_sahne [data-testid="stColumn"]{ width:100% !important; flex:1 1 100% !important; }
  .st-key-giris_panel{ margin:0 auto !important; padding:24px !important; }
  .g-hub{ width:256px; height:256px; }
  .g-logo{ width:80px; height:80px; }
  html body .g-hub .g-lejant{ gap:8px; font-size:10px; }
  .g-mini .d{ font-size:12px !important; }
  html body .st-key-giris_panel .g-kart-baslik{ font-size:20px; }
  .g-ust-bar .g-cevrim{ display:none; }
  html body .st-key-giris_sekme button p{ font-size:12px !important; }
  html body a.g-dok-dg{ padding:6px 8px; }
  .g-ag{ display:none; }
}
</style>
"""


def _stil(tema: str = None):
    """Giriş ekranı stili. `tema`: ck_tema çerezi ("acik"/"koyu"/None). Tema betiği
    çalışana dek (html.ck-tema-hazir yokken) çerezdeki tema kullanılır; böylece aydınlık
    seçen kullanıcı sayfa açılırken bir an koyu ekran görmez."""
    import streamlit as st
    if tema is None:
        try:
            tema = st.context.cookies.get("ck_tema")
        except Exception:
            tema = None
    on_tema = ("html:not(.ck-tema-hazir){%s}" % _ACIK) if tema == "acik" else ""
    css = (_CSS.replace("__KOYU__", _KOYU).replace("__ACIK__", _ACIK).replace("__ON_TEMA__", on_tema)
           .replace("__IKON_KULLANICI__", _IKON_KULLANICI).replace("__IKON_KILIT__", _IKON_KILIT))
    st.markdown(css, unsafe_allow_html=True)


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


# Giriş ekranındaki lokasyon sayıları için çağrılabilir: dict {"toplam", "aktif",
# "hata", "bekleme"} ya da None döner. app_merkez bağlantı kurulunca atar
# (bkz. app_merkez._giris_ozeti); atanmamışsa sayılar gösterilmez.
OZET_KAYNAGI = None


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
        # "Oturumu açık tut" işaretsiz giriş: kalıcı çerez yazılmaz, oturum yalnız
        # bu tarayıcı sekmesinde sürer (sayfa yenilenince giriş yeniden istenir).
        if st.session_state.get("oturum_kalici") is False:
            return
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


def _ik(govde: str, renk: str = "currentColor") -> str:
    """Satır içi çizgi simgesi (lucide çizimleri; dışarıdan betik yüklenmez)."""
    return ("<svg viewBox='0 0 24 24' fill='none' stroke='%s' stroke-width='2' "
            "stroke-linecap='round' stroke-linejoin='round' aria-hidden='true'>%s</svg>" % (renk, govde))


_IK_SIMSEK = "<path d='M4 14a1 1 0 0 1-.78-1.63l9.9-10.2a.5.5 0 0 1 .86.46l-1.92 6.02A1 1 0 0 0 13 10h7a1 1 0 0 1 .78 1.63l-9.9 10.2a.5.5 0 0 1-.86-.46l1.92-6.02A1 1 0 0 0 11 14z'/>"
_IK_KAR = ("<path d='M2 12h20M12 2v20'/><path d='m20 16-4-4 4-4M4 8l4 4-4 4M16 4l-4 4-4-4M8 20l4-4 4 4'/>")
_IK_KALKAN = "<path d='M20 13c0 5-3.5 7.5-7.66 8.95a1 1 0 0 1-.67-.01C7.5 20.5 4 18 4 13V6a1 1 0 0 1 1-1c2 0 4.5-1.2 6.24-2.72a1.17 1.17 0 0 1 1.52 0C14.51 3.81 17 5 19 5a1 1 0 0 1 1 1z'/>"
_IK_KALKAN_TIK = _IK_KALKAN + "<path d='m9 12 2 2 4-4'/>"
_IK_GUNES = ("<circle cx='12' cy='12' r='4'/><path d='M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41"
             "M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41'/>")
_IK_AY = "<path d='M12 3a6 6 0 0 0 9 9 9 9 0 1 1-9-9Z'/>"

# Arka plandaki ağ eğrileri: göbekten (sol) karta (sağ) akan telemetri hatları
_AG_SVG = (
    "<div class='g-ag' aria-hidden='true'><svg viewBox='0 0 1440 900' preserveAspectRatio='xMidYMid slice' fill='none'>"
    # data-dy: hattın kartta bittiği yerin göbek merkezine uzaklığı (1440×900 tasarımında),
    # data-c: ikinci kontrol noktasının yatay oranı. _DOK_BETIK bunlarla hatları gerçek göbek
    # ve kart konumuna göre yeniden çizer (geniş ekranda kart sağa kaydığında kopmasın).
    "<path data-dy='-260' data-c='.41' d='M 380 450 C 560 450, 560 190, 820 190' stroke='var(--g-cizgi-sonuk)' stroke-width='1.4'/>"
    "<path data-dy='-140' data-c='.45' d='M 380 450 C 560 450, 580 310, 820 310' stroke='var(--g-cizgi-sonuk)' stroke-width='1.4'/>"
    "<path data-dy='140' data-c='.45' d='M 380 450 C 560 450, 580 590, 820 590' stroke='var(--g-cizgi-sonuk)' stroke-width='1.4'/>"
    "<path data-dy='270' data-c='.41' d='M 380 450 C 560 450, 560 720, 820 720' stroke='var(--g-cizgi-sonuk)' stroke-width='1.4'/>"
    "<path data-dy='0' data-c='.48' d='M 380 450 C 570 450, 590 450, 820 450' stroke='var(--g-cizgi-aktif)' stroke-opacity='0.35' stroke-width='2'/>"
    "<path class='g-akis' data-dy='0' data-c='.48' d='M 380 450 C 570 450, 590 450, 820 450' stroke='var(--g-cizgi-aktif)' stroke-width='2'/>"
    "<path data-dy='-80' data-c='.5' d='M 380 450 C 560 450, 600 370, 820 370' stroke='var(--g-cizgi-aktif)' stroke-opacity='0.22' stroke-width='1.5'/>"
    "<circle data-dy='0' cx='820' cy='450' r='4' fill='var(--g-cizgi-aktif)' fill-opacity='0.7'/>"
    "<circle data-dy='-80' cx='820' cy='370' r='3' fill='var(--g-cizgi-aktif)' fill-opacity='0.45'/>"
    "<circle data-dy='-260' cx='820' cy='190' r='2.5' fill='var(--g-cizgi-sonuk)'/>"
    "<circle data-dy='270' cx='820' cy='720' r='2.5' fill='var(--g-cizgi-sonuk)'/>"
    "</svg></div>")


_IK_SUNUCU = ("<rect width='20' height='8' x='2' y='2' rx='2'/><rect width='20' height='8' x='2' y='14' rx='2'/>"
              "<path d='M6 6h.01M6 18h.01'/>")
_IK_YARDIM = "<circle cx='12' cy='12' r='10'/><path d='M9.09 9a3 3 0 0 1 5.83 1c0 2-3 3-3 3M12 17h.01'/>"
_IK_BINA = ("<path d='M6 22V4a2 2 0 0 1 2-2h8a2 2 0 0 1 2 2v18Z'/><path d='M6 12H4a2 2 0 0 0-2 2v6a2 2 0 0 0 2 2h2"
            "M18 9h2a2 2 0 0 1 2 2v9a2 2 0 0 1-2 2h-2M10 6h4M10 10h4M10 14h4M10 18h4'/>")

# Portal ana ekranındaki Genel Müdürlük rozetinin A'sı (ana_ekran_cark_demo.GM_A ile aynı):
# beyaz A, üstünden geçen ışık, kenarında dolaşan açık mavi çizgi
_GM_A = "M17.8 83L50.1 17L82.3 83L73.4 83L50.1 35.5L26.9 83Z"
_GM_A_SVG = (
    "<svg viewBox='0 0 100 100' aria-label='Acıbadem' role='img'>"
    "<defs><clipPath id='gAKes'><path d='" + _GM_A + "'/></clipPath>"
    "<linearGradient id='gIsik' x1='0' x2='1' y1='0' y2='0'>"
    "<stop offset='0' stop-color='#7dd3fc' stop-opacity='0'/>"
    "<stop offset='.5' stop-color='#e0f2fe' stop-opacity='.95'/>"
    "<stop offset='1' stop-color='#7dd3fc' stop-opacity='0'/></linearGradient></defs>"
    "<path d='" + _GM_A + "' fill='#ffffff'/>"
    "<g clip-path='url(#gAKes)'><rect x='-40' y='0' width='34' height='100' fill='url(#gIsik)' transform='skewX(-18)'>"
    "<animateTransform attributeName='transform' type='translate' additive='sum' values='0 0;150 0;150 0' "
    "keyTimes='0;.55;1' dur='3.2s' repeatCount='indefinite'/></rect></g>"
    "<path d='" + _GM_A + "' fill='none' stroke='#7dd3fc' stroke-width='2' stroke-linejoin='round' "
    "pathLength='300' stroke-dasharray='46 254'><animate attributeName='stroke-dashoffset' "
    "from='0' to='-300' dur='4s' repeatCount='indefinite'/></path></svg>")

# Alt doktaki Sunucu / Destek pencereleri ve canlı saat. Betik ÜST belgeye <script>
# olarak eklenir (iframe her çizimde yenilenir; dinleyici ona bağlı kalırsa ölür).
# Gecikme gerçek ölçümdür: _stcore/health isteğinin gidiş-dönüş süresi.
_DOK_BETIK = r"""
(function(){
  var W = window, D = document;
  function adayYollar(){
    var u = [];
    try { u.push(new URL('./_stcore/health', D.baseURI).href); } catch(e) {}
    try { var p = location.pathname.split('/').filter(Boolean); if (p.length) { u.push(location.origin + '/' + p[0] + '/_stcore/health'); } } catch(e) {}
    u.push(location.origin + '/_stcore/health');
    return u;
  }
  W.__gOlc = function(){
    var yollar = adayYollar(), i = 0;
    function dene(){
      if (i >= yollar.length) { W.__gSaglik = {ok:false}; yaz(); return; }
      var t0 = performance.now(), y = yollar[i++];
      fetch(y, {cache:'no-store', credentials:'same-origin'}).then(function(r){
        if (!r.ok) { dene(); return; }
        W.__gSaglik = {ok:true, ms:Math.max(1, Math.round(performance.now() - t0))}; yaz();
      }).catch(dene);
    }
    dene();
  };
  function yaz(){
    var s = W.__gSaglik || {};
    D.querySelectorAll('.g-gecikme').forEach(function(e){ e.textContent = s.ok ? (s.ms + 'ms') : '—'; });
  }
  function saat(){
    var n = new Date(), p = function(x){ return String(x).padStart(2,'0'); };
    var m = p(n.getDate()) + '.' + p(n.getMonth()+1) + '.' + n.getFullYear() + ' ' + p(n.getHours()) + ':' + p(n.getMinutes());
    D.querySelectorAll('.g-saat').forEach(function(e){ e.textContent = m; });
  }
  // Ağ hatlarını göbek merkezinden kartın sol kenarına gerçek konumlarla çizer
  W.__gHat = function(){
    var svg = D.querySelector('.g-ag svg'), hub = D.querySelector('.g-hub'), kart = D.querySelector('.st-key-giris_panel');
    if (!svg || !hub || !kart) { return; }
    var s = svg.getBoundingClientRect(), h = hub.getBoundingClientRect(), k = kart.getBoundingClientRect();
    if (!s.width || !h.width || !k.width || k.left <= h.right) { return; }
    svg.setAttribute('viewBox', '0 0 ' + s.width + ' ' + s.height);
    svg.setAttribute('preserveAspectRatio', 'none');
    var hx = h.left + h.width / 2 - s.left, hy = h.top + h.height / 2 - s.top, kx = k.left - s.left;
    var olc = k.height / 560, dx = kx - hx, r = function(v){ return Math.round(v * 10) / 10; };
    svg.querySelectorAll('path[data-dy]').forEach(function(p){
      var y = hy + parseFloat(p.getAttribute('data-dy')) * olc, c2 = parseFloat(p.getAttribute('data-c'));
      p.setAttribute('d', 'M ' + r(hx) + ' ' + r(hy) + ' C ' + r(hx + dx * .41) + ' ' + r(hy) + ', '
        + r(hx + dx * c2) + ' ' + r(y) + ', ' + r(kx) + ' ' + r(y));
    });
    svg.querySelectorAll('circle[data-dy]').forEach(function(c){
      c.setAttribute('cx', r(kx)); c.setAttribute('cy', r(hy + parseFloat(c.getAttribute('data-dy')) * olc));
    });
  };
  W.__gYenile = function(){ yaz(); saat(); W.__gHat(); setTimeout(W.__gHat, 400); };
  if (W.__gDokKurulu) { return; }
  W.__gDokKurulu = true;
  W.addEventListener('resize', function(){ W.__gHat(); });
  [300, 1000, 2500].forEach(function(ms){ setTimeout(W.__gHat, ms); });
  setInterval(saat, 15000);
  setInterval(W.__gOlc, 30000);
  function kapat(){ var m = D.getElementById('g-modal'); if (m) { m.remove(); } }
  function ac(baslik, ikon, govde){
    kapat();
    var m = D.createElement('div'); m.id = 'g-modal'; m.className = 'g-modal';
    m.innerHTML = '<div class="g-modal-kart g-cam"><div class="g-modal-bas"><div class="g-modal-bb"><span class="g-modal-ik">' + ikon
      + '</span><b>' + baslik + '</b></div><a href="#" class="g-modal-x" data-g-kapat="1" aria-label="Kapat">✕</a></div>'
      + '<div class="g-modal-govde">' + govde + '</div><div class="g-modal-alt"><a href="#" class="g-modal-tamam" data-g-kapat="1">Tamam</a></div></div>';
    D.body.appendChild(m);
  }
  D.addEventListener('click', function(e){
    var k = e.target.closest && e.target.closest('[data-g-kapat]');
    if (k || (e.target && e.target.id === 'g-modal')) { e.preventDefault(); kapat(); return; }
    var b = e.target.closest && e.target.closest('[data-g-eylem]');
    if (!b) { return; }
    e.preventDefault();
    var dok = D.querySelector('.g-dok');
    if (b.getAttribute('data-g-eylem') === 'sunucu') {
      var s = W.__gSaglik || {}, ak = dok ? dok.getAttribute('data-aktif') : '', tp = dok ? dok.getAttribute('data-toplam') : '';
      var sat = function(a, b, yesil){ return '<div class="g-modal-sat"><span>' + a + '</span><b' + (yesil ? ' class="y"' : '') + '>' + b + '</b></div>'; };
      ac('Sunucu Durumu', dok.getAttribute('data-ik-sunucu'),
        sat('Synapse sunucusu', s.ok ? 'Çevrimiçi' : 'Yanıt yok', s.ok)
        + sat('Gecikme (bu tarayıcıdan)', s.ok ? s.ms + ' ms' : '—')
        + (tp ? sat('Aktif lokasyon', ak + ' / ' + tp) : '')
        + sat('Bağlantı', 'TLS 1.3 · AES-256'));
      W.__gOlc();
    } else if (b.getAttribute('data-g-eylem') === 'destek') {
      ac('Teknik Destek ve Yetkilendirme', dok.getAttribute('data-ik-destek'),
        '<p>Synapse’e erişim yetkiniz yoksa ya da yeni bir lokasyon tanımlanması gerekiyorsa '
        + 'Teknik Hizmetler ekibiyle iletişime geçin.</p>'
        + '<p>Şifrenizi unuttuysanız aynı ekip yeni şifre tanımlar.</p>');
    } else if (b.getAttribute('data-g-eylem') === 'demo') {
      // Tanımlı PC'de demo başlatıcısını çalıştırır; tanımsız bilgisayarda hiçbir şey olmaz
      var f = D.createElement('iframe'); f.style.display = 'none'; f.src = 'synapsedemo:ac';
      D.body.appendChild(f); setTimeout(function(){ f.remove(); }, 3000);
      ac('Demo Sunucusu', dok.getAttribute('data-ik-sunucu'),
        '<p>Demo sunucusu başlatılıyor; hazır olunca yeni sekmede <b>localhost:8507</b> açılır '
        + '(ilk açılış birkaç saniye sürebilir).</p>'
        + '<p>Tarayıcı izin isterse <b>Aç</b> deyin. Hiçbir şey olmazsa demo başlatıcısı bu '
        + 'bilgisayarda tanımlı değildir; demo yalnız geliştirme bilgisayarında açılır.</p>');
    }
  }, true);
  W.__gOlc();
})();
"""


def _dok_betigi() -> str:
    import json
    return ("<script>(function(){var d=window.parent.document,w=window.parent;"
            "if(!w.__gDokKurulu){var s=d.createElement('script');s.textContent=%s;d.head.appendChild(s);}"
            "else if(w.__gYenile){w.__gYenile();}})();</script>" % json.dumps(_DOK_BETIK))


def _giris_formu(kullanici_ad: str, parola_hash: str):
    """Giriş ekranını basar. (st.stop() çağırmaz — çağıran karar verir.)"""
    import html as _html
    import os
    import streamlit as st
    import streamlit.components.v1 as components
    import tema_acik_demo
    from datetime import datetime
    try:
        tema = st.context.cookies.get("ck_tema")
    except Exception:
        tema = None
    _stil(tema)
    # Tema motoru (ana ekrandakiyle aynı tercih: localStorage + çerez "ck_tema")
    components.html(tema_acik_demo.betik(), height=0)
    components.html(_dok_betigi(), height=0)
    try:
        from zoneinfo import ZoneInfo
        saat = datetime.now(ZoneInfo("Europe/Istanbul")).strftime("%d.%m.%Y %H:%M")
    except Exception:
        saat = datetime.now().strftime("%d.%m.%Y %H:%M")

    # Lokasyon sayıları (yalnız sayı; ad yok). Kaynak yoksa/okunamazsa gösterilmez.
    oz = None
    if callable(OZET_KAYNAGI):
        try:
            oz = OZET_KAYNAGI()
        except Exception:
            oz = None
    if oz:
        ag = ("<span class='g-cevrim'><i></i>SCADA AĞI ÇEVRİMİÇİ</span>" if oz.get("aktif")
              else "<span class='g-cevrim g-cevrim-yok'><i></i>SCADA AĞI BAĞLANTISIZ</span>")
    else:
        ag = "<span class='g-cevrim'><i></i>SİSTEM ÇEVRİMİÇİ</span>"

    st.markdown(
        _AG_SVG
        + "<div class='g-ust-bar'><div class='g-ust-sol'><span class='g-canli'></span>"
          "<span class='g-ad'>Enerji Canlı İzleme</span><span class='g-nokta-ayir'>·</span>"
          "<span class='g-saat'>%s</span></div>%s</div>" % (saat, ag),
        unsafe_allow_html=True)
    dok_html = (
        "<div class='g-dok-sar'><div class='g-dok g-cam' data-aktif='%s' data-toplam='%s' data-ik-sunucu=\"%s\" data-ik-destek=\"%s\">"
          % ((oz or {}).get("aktif", ""), (oz or {}).get("toplam", ""),
             _html.escape(_ik(_IK_SUNUCU, "#10b981"), quote=True), _html.escape(_ik(_IK_YARDIM, "#0ea5e9"), quote=True))
        + "<a class='g-dok-dg' href='#' role='button' data-g-eylem='sunucu'>" + _ik(_IK_SUNUCU, "#10b981")
        + "<span>Sunucu</span><span class='g-gecikme'>—</span></a><i class='g-dok-ayir'></i>"
        + "<a class='g-tema g-dok-dg' href='#' role='button' data-ck-eylem='tema'>"
          "<span class='g-t-koyu'>" + _ik(_IK_GUNES) + "Aydınlık</span>"
          "<span class='g-t-acik'>" + _ik(_IK_AY) + "Karanlık</span></a><i class='g-dok-ayir'></i>"
        + "<a class='g-dok-dg' href='#' role='button' data-g-eylem='destek'>" + _ik(_IK_YARDIM, "#0ea5e9")
        + "<span>Destek</span></a></div></div>")

    with st.container(key="giris_sahne"):
        sol, sag = st.columns([1, 1], gap="large")
        with sol:
            if oz:
                hap = "%d lokasyon" % oz["toplam"]
                # Portal ana ekranıyla aynı anlam: yeşil çevrimiçi, kırmızı ping eski,
                # gri hiç ping kaydı yok (canli_izleme.baglanti_durumu)
                lejant = ("<span><i style='background:#10b981'></i>%d aktif</span>"
                          "<span><i style='background:#f43f5e'></i>%d çevrimdışı</span>"
                          "<span><i style='background:#94a3b8'></i>%d kurulmadı</span>"
                          % (oz["aktif"], oz["hata"], oz["bekleme"]))
            else:
                hap = "Synapse · Operasyonel Zeka"
                lejant = ("<span><i style='background:#10b981'></i>izleme</span>"
                          "<span><i style='background:#3b82f6'></i>analiz</span>"
                          "<span><i style='background:#94a3b8'></i>tasarruf</span>")
            st.markdown(
                "<div class='g-sol'><div class='g-hub'>"
                "<div class='yr y3'><i></i></div><div class='yr y2'><i></i></div><div class='yr y1'></div>"
                "<div style='z-index:1'><div class='g-hub-ad'>ACIBADEM</div>"
                "<div class='g-hub-alt'>SAĞLIK GRUBU</div></div>"
                "<div class='g-logo'>" + _GM_A_SVG + "</div>"
                "<div class='g-hap'>" + hap + "</div>"
                "<div class='g-lejant'>" + lejant + "</div>"
                "</div>"
                "<div class='g-mini3'>"
                "<div class='g-mini g-cam'><div class='b'>" + _ik(_IK_SIMSEK, "#f59e0b") + "Anlık İzleme</div>"
                "<div class='d'>Şebeke + Kojen</div></div>"
                "<div class='g-mini g-cam'><div class='b'>" + _ik(_IK_KAR, "#0ea5e9") + "Soğutma</div>"
                "<div class='d'>OTO SET Aktif</div></div>"
                "<div class='g-mini g-cam'><div class='b'>" + _ik(_IK_KALKAN_TIK, "#10b981") + "Güvenlik</div>"
                "<div class='d'>Yetkili Erişim</div></div>"
                "</div></div>",
                unsafe_allow_html=True)

        with sag:
            with st.container(key="giris_panel"):
                st.markdown(
                    "<div class='g-kart-bas'><div><div class='g-kart-baslik'>Sisteme Giriş</div>"
                    "<p class='g-kart-alt'>Enerji yönetimi ve canlı sayaç paneline erişin.</p></div>"
                    "<span class='g-rozet'>Çevrimiçi</span></div>",
                    unsafe_allow_html=True)

                sekme = st.segmented_control(
                    "Giriş yöntemi", ["Kurumsal Hesap", "SSO / Kurumsal Ağ"], default="Kurumsal Hesap",
                    key="giris_sekme", label_visibility="collapsed", width="stretch")

                if sekme == "SSO / Kurumsal Ağ":
                    # SSO bu portalda tanımlı değil: sekme dürüstçe bunu söyler
                    st.markdown(
                        "<div class='g-sso'><div class='g-sso-ik'>" + _ik(_IK_BINA) + "</div><div>"
                        "<div class='g-sso-bas'>Acıbadem Active Directory (SSO)</div>"
                        "<p>Kurumsal tek oturum açma bu portal için henüz tanımlı değil. "
                        "<b>Kurumsal Hesap</b> sekmesinden kullanıcı adı ve şifrenizle giriş yapın.</p>"
                        "</div></div>", unsafe_allow_html=True)
                else:
                    kilitli, kalan = _kilitli_mi()
                    if kilitli:
                        st.error("Çok fazla hatalı deneme. %d saniye sonra tekrar deneyin."
                                 % kalan)
                    else:
                        demo_mu = os.environ.get("SYNAPSE_DEMO") == "1" and bool(os.environ.get("SYNAPSE_DEMO_PAROLA"))
                        if st.session_state.pop("_giris_demo_doldur", False) and demo_mu:
                            st.session_state["giris_ad"] = kullanici_ad
                            st.session_state["giris_pr"] = os.environ.get("SYNAPSE_DEMO_PAROLA", "")
                        with st.form("giris_formu", clear_on_submit=False):
                            ad = st.text_input("Kullanıcı adı", key="giris_ad",
                                               placeholder="kullanıcı adınız")
                            # "Şifremi unuttum?" etiket satırının sağında; tıklayınca
                            # kısa not açılır (sıfırlama akışı yok, yönetici tanımlar)
                            st.markdown(
                                "<details class='g-unuttum'><summary>Şifremi unuttum?</summary>"
                                "<div>Şifre sıfırlama bu portalda yok. Yeni şifre için Teknik Hizmetler "
                                "ekibine başvurun.</div></details>", unsafe_allow_html=True)
                            pr = st.text_input("Şifre", type="password", key="giris_pr",
                                               placeholder="••••••••")
                            c1, c2 = st.columns([1, 1], vertical_alignment="center")
                            with c1:
                                kalici = st.checkbox("Oturumu açık tut", value=True, key="giris_kalici")
                            with c2:
                                if demo_mu:
                                    demo = st.form_submit_button("Demo Bilgileri Doldur", key="giris_demo")
                                else:
                                    # Bu PC'de synapsedemo: bağlantısı araclar/demo_baslatici.py'ye
                                    # gider: demoyu başlatır ve localhost:8507'yi açar
                                    demo = False
                                    st.markdown(
                                        "<div class='g-demo-gec-sar'><a class='g-demo-gec' href='#' "
                                        "role='button' data-g-eylem='demo'>Demo Sunucusuna Geç</a></div>",
                                        unsafe_allow_html=True)
                            gonder = st.form_submit_button("Sisteme Giriş Yap",
                                                           use_container_width=True)
                        if demo:
                            st.session_state["_giris_demo_doldur"] = True
                            st.rerun()
                        elif gonder:
                            # Kullanıcı adı da zamanlama-güvenli karşılaştırılır
                            ad_ok = hmac.compare_digest(ad.strip(), kullanici_ad)
                            if ad_ok and parola_dogrula(pr, parola_hash):
                                _basari_kaydet()
                                st.session_state["giris_ok"] = True
                                st.session_state["giris_son_hareket"] = time.time()
                                # Widget durumu form çizilmeyince silinir; tercih ayrı saklanır
                                st.session_state["oturum_kalici"] = bool(kalici)
                                # Jeton burada üretilir ama çerez BİR SONRAKİ
                                # çalıştırmada yazılır: st.rerun() hemen çağrıldığı
                                # için bileşenin JS'i çalışmaya fırsat bulamaz.
                                st.session_state["giris_jeton"] = _jeton_uret(
                                    parola_hash, OTURUM_SAAT * 3600)
                                st.rerun()
                            else:
                                _hata_kaydet()
                                st.error("Kullanıcı adı veya şifre hatalı.")
                st.markdown(
                    "<div class='g-kart-dip'><span>" + _ik(_IK_KALKAN, "#10b981") + "256-bit TLS Şifreli</span>"
                    "<span>Synapse v14 · Yetkili Personel</span></div>",
                    unsafe_allow_html=True)
    # Alt dok: Sunucu (gerçek gecikme) · tema · Destek — tasarımdaki gibi sayfanın altında
    st.markdown(dok_html, unsafe_allow_html=True)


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
