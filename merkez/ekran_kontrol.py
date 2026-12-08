# -*- coding: utf-8 -*-
"""
EKRAN KONTROLÜ — Synapse agent'ı aşama 3 (ekranlar ve düğmeler)
===============================================================

Synapse ekranlarını tarayıcı olmadan, Streamlit'in kendi test aracıyla (AppTest)
yönetici oturumunda çizer; hata, kırmızı hata kutusu, boş değer ("nan", "None"),
eksik düğme ve eksik sekme arar.

İki taraf:
  * Ana süreç (agent_servisi.py, yalnız stdlib): saatte bir `calistir()` bu dosyayı
    AYRI bir Python sürecinde `--cocuk` ile başlatır ve sonucu bellekte tutar (`son()`).
    Synapse agent'ı (synapse_agent.k_ekran_*) bu sonucu bulguya çevirir.
  * Çocuk süreç (streamlit gerekir): app_merkez.py'yi Synapse'in kendi ayarıyla
    (secrets.toml / .env) çizer.

EKRANLAR
  ana       ana ekran (çark, kartlar, uyarılar, OTO SET, harita) + Ayarlar sekmeleri;
            hiçbir lokasyon kurulu görünmüyorsa (veri okunamadı) kritik
  detay     kurulu her lokasyonun detayı + grafik seçimindeki her grafik;
            kurulmamış bir lokasyonun boş detayı
  ozet      özet karşılaştırmanın her kalemi × her dönem
  yonetim   Yönetim / Sistem ekranı

SINIRLAR (sürüm 1: yalnız izler)
  * Çocuk süreç SYNAPSE_EKRAN_KONTROL=1 ile çalışır: veritabanına giden HER yazma
    salt_okuma.py'de engellenir; yapay zekâ analizi başlatılmaz.
  * Yalnız okuyan seçimler değiştirilir (lokasyon, grafik, dönem). Kaydet / sil /
    gönder / komut / OTO SET düğmelerine BASILMAZ; yalnız var mı diye bakılır.

    python ekran_kontrol.py          → bir tur, sonucu yazdır
    python ekran_kontrol.py --cocuk  → (iç kullanım) çocuk süreç
"""
import html
import json
import os
import re
import subprocess
import sys
import threading
import time
from datetime import datetime, timezone

BURASI = os.path.dirname(os.path.abspath(__file__))
APP = os.path.join(BURASI, "app_merkez.py")
ENV_DOSYASI = os.path.join(os.path.dirname(BURASI), ".env")   # canliizleme.service'in EnvironmentFile'ı

BAYRAK = "SYNAPSE_EKRAN_KONTROL"      # salt_okuma.EKRAN_KONTROL_BAYRAGI ile aynı (testler doğrular)
TUR_SN = 60 * 60                      # saatte bir
SURE_SINIRI_SN = 20 * 60              # bir turun tamamı
CIZIM_SINIRI_SN = 240                 # tek ekran çizimi (AppTest)
BAYAT_SN = 3 * 60 * 60                # son tur bundan eskiyse "çalışmıyor"
ISARET = "EKRAN_SONUC "               # çocuğun JSON satırı (uygulamanın kendi çıktısından ayrılsın)

GRUPLAR = {"ana": "Ana sayfa", "detay": "Lokasyon detayı", "ozet": "Özet karşılaştırma",
           "yonetim": "Yönetim"}
OZET_METRIKLERI = ("enerji", "dogalgaz", "sogutma", "su", "kojen")   # app_merkez.OZET_METRIKLERI
AYAR_SEKMELERI = ("🔗 Bağlantı", "📦 Güncellemeler", "🏥 Hastaneler", "📐 Alan (m²)", "📢 Mesaj Gönder",
                  "🎛️ Uzaktan Kontrol", "💾 Veri")
YONETIM_SEKME_SAYISI = 5

# ══════════════════════════════════════════════════════════════════════════
# ANA SÜREÇ (stdlib)
# ══════════════════════════════════════════════════════════════════════════
_kilit = threading.Lock()
_son = None


def son():
    """Son turun sonucu (bu süreçte hiç çalışmadıysa None)."""
    with _kilit:
        return json.loads(json.dumps(_son)) if _son is not None else None


def _kaydet(sonuc):
    global _son
    with _kilit:
        _son = sonuc


def _sonuc_satiri(cikti):
    for satir in reversed((cikti or "").splitlines()):
        if satir.startswith(ISARET):
            try:
                return json.loads(satir[len(ISARET):])
            except ValueError:
                return None
    return None


def calistir(zaman_asimi=SURE_SINIRI_SN, python=None, ek_ortam=None):
    """Çocuk süreci başlatır, sonucu saklar ve döner.

    {"zaman", "sure_sn", "hata" (yalnız tur tamamlanamadıysa), "ekranlar": [
        {"grup", "kod", "ad", "durum": gecti|sorun, "sure_sn", "sorunlar": [
            {"ayirt", "onem", "baslik", "bulunan"}]}]}
    """
    ortam = dict(os.environ)
    ortam.update(ek_ortam or {})
    ortam[BAYRAK] = "1"
    ortam.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    ortam.setdefault("PYTHONIOENCODING", "utf-8")
    bas = time.monotonic()
    try:
        r = subprocess.run([python or sys.executable, os.path.abspath(__file__), "--cocuk"], cwd=BURASI,
                           env=ortam, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=zaman_asimi)
        sonuc = _sonuc_satiri(r.stdout)
        if sonuc is None:
            iz = (r.stderr or r.stdout or "").strip().splitlines()
            sonuc = {"hata": "çocuk süreç sonuç vermedi (çıkış %s): %s"
                             % (r.returncode, " | ".join(iz[-3:])[-300:] or "çıktı yok")}
    except subprocess.TimeoutExpired:
        sonuc = {"hata": "tur %d dk içinde bitmedi" % (zaman_asimi // 60)}
    except Exception as e:
        sonuc = {"hata": "çocuk süreç başlatılamadı: %s: %s" % (type(e).__name__, e)}
    sonuc.setdefault("ekranlar", [])
    sonuc["zaman"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sonuc["sure_sn"] = round(time.monotonic() - bas, 1)
    _kaydet(sonuc)
    return sonuc


def ozet(sonuc):
    """Log satırı: '12 ekran, 1 sorunlu (detay:maslak)' / 'tamamlanamadı: …'."""
    if sonuc.get("hata"):
        return "tamamlanamadı: %s" % sonuc["hata"]
    ek = sonuc.get("ekranlar") or []
    sorunlu = [e["kod"] for e in ek if e.get("sorunlar")]
    return "%d ekran, %d sorunlu%s" % (len(ek), len(sorunlu), (" (%s)" % ", ".join(sorunlu[:5])) if sorunlu else "")


# ══════════════════════════════════════════════════════════════════════════
# DENETİM (saf; testler sahte ekranla çağırır)
# ══════════════════════════════════════════════════════════════════════════
_BLOK = re.compile(r"<(style|script)\b.*?</\1\s*>", re.S | re.I)
_YORUM = re.compile(r"<!--.*?-->", re.S)
_ETIKET = re.compile(r"<[^>]*>")
BOS_DEGER = re.compile(r"(?<![\w.\-])(nan|NaN|None|undefined|null|inf)(?![\w.\-])")


def gorunur_metin(metin):
    """Markdown / HTML → kullanıcının gördüğü düz metin (stil, betik, etiket ve öznitelik yok)."""
    m = _YORUM.sub(" ", _BLOK.sub(" ", str(metin or "")))
    return html.unescape(_ETIKET.sub(" ", m))


def _kisa(metin, n=160):
    m = " ".join(str(metin or "").split())
    return m if len(m) <= n else m[:n - 1] + "…"


def denetle(kod, ad, istisnalar=(), hata_kutulari=(), metinler=(), dugmeler=None, beklenen_dugmeler=(),
            sekmeler=None, beklenen_sekmeler=()):
    """Bir ekranın çizim sonucunu sorun listesine çevirir.

    dugmeler: {anahtar: devre_disi_mi}; sekmeler: [etiket]. None → o denetim yapılmaz."""
    s = []
    if istisnalar:
        s.append({"ayirt": kod + ":istisna", "onem": "kritik", "baslik": "%s ekranı hata veriyor" % ad,
                  "bulunan": _kisa(" | ".join(str(x) for x in istisnalar), 300)})
    if hata_kutulari:
        s.append({"ayirt": kod + ":hata_kutusu", "onem": "uyari",
                  "baslik": "%s ekranında hata kutusu" % ad,
                  "bulunan": _kisa(" | ".join(gorunur_metin(x) for x in hata_kutulari), 300)})
    bos = []
    for m in metinler:
        for satir in gorunur_metin(m).splitlines():
            # "boş değer" geçen satır agent'ın kendi bulgusunun uyarı listesindeki yansımasıdır, sayılmaz
            if BOS_DEGER.search(satir) and "boş değer" not in satir:
                bos.append(_kisa(satir, 80))
    if bos:
        s.append({"ayirt": kod + ":bos_deger", "onem": "uyari",
                  "baslik": "%s ekranında boş değer (%s)" % (ad, BOS_DEGER.search(bos[0]).group(1)),
                  "bulunan": _kisa(" | ".join(dict.fromkeys(bos)), 300)})
    if dugmeler is not None:
        yok = [d for d in beklenen_dugmeler if d not in dugmeler]
        kapali = [d for d in beklenen_dugmeler if dugmeler.get(d)]
        if yok:
            s.append({"ayirt": kod + ":dugme_yok", "onem": "uyari",
                      "baslik": "%s ekranında düğme eksik (%d)" % (ad, len(yok)), "bulunan": ", ".join(yok)})
        if kapali:
            s.append({"ayirt": kod + ":dugme_kapali", "onem": "uyari",
                      "baslik": "%s ekranında düğme devre dışı (%d)" % (ad, len(kapali)),
                      "bulunan": ", ".join(kapali)})
    if sekmeler is not None:
        yok = [t for t in beklenen_sekmeler if t not in sekmeler]
        if yok:
            s.append({"ayirt": kod + ":sekme_yok", "onem": "uyari",
                      "baslik": "%s ekranında sekme eksik (%d)" % (ad, len(yok)), "bulunan": ", ".join(yok)})
    return s


def tekrarsiz(temel, cesit):
    """Aynı ekranın başka bir seçimle çizimi (grafik / dönem): temel çizimde zaten olan sorunu
    (aynı tür, aynı bulunan) tekrar saymaz — tek bir boş kart 14 grafik görünümünde 14 bulgu açmasın."""
    var = {(x["ayirt"].rsplit(":", 1)[-1], x["bulunan"]) for x in temel.get("sorunlar") or []}
    cesit["sorunlar"] = [x for x in cesit.get("sorunlar") or []
                         if (x["ayirt"].rsplit(":", 1)[-1], x["bulunan"]) not in var]
    cesit["durum"] = "sorun" if cesit["sorunlar"] else "gecti"
    return cesit


def cark_durumlari(markdownlar):
    """Çark sahnesinin data-veri JSON'undan {lokasyon_id: on|off|yok}; bulunamazsa {}."""
    for m in markdownlar:
        b = re.search(r'class="ck-sahne"[^>]*data-veri="([^"]*)"|data-veri="([^"]*)"[^>]*class="ck-sahne"', m)
        if not b:
            continue
        try:
            veri = json.loads(html.unescape(b.group(1) or b.group(2)))
            return {l: (v or {}).get("durum") for l, v in (veri.get("lok") or {}).items()}
        except (ValueError, AttributeError):
            return {}
    return {}


# ══════════════════════════════════════════════════════════════════════════
# ÇOCUK SÜREÇ (streamlit)
# ══════════════════════════════════════════════════════════════════════════
def _env_yukle(yol=ENV_DOSYASI):
    """canliizleme.service'in .env'i okunabiliyorsa değişkenleri ekler (var olanı ezmez)."""
    try:
        with open(yol, encoding="utf-8") as f:
            for satir in f:
                satir = satir.strip()
                if not satir or satir.startswith("#") or "=" not in satir:
                    continue
                ad, _, deger = satir.partition("=")
                ad = ad.strip().removeprefix("export ").strip()
                os.environ.setdefault(ad, deger.strip().strip('"').strip("'"))
    except OSError:
        pass


class _Cizici:
    def __init__(self, app=APP):
        from streamlit.testing.v1 import AppTest
        import giris
        self.AppTest, self.giris, self.app = AppTest, giris, app
        _, self.ph = giris._ayarlar()
        if not self.ph:
            raise RuntimeError("giriş ayarı (parola özeti) okunamadı — secrets.toml / .env")

    def ciz(self, durum=None):
        at = self.AppTest.from_file(self.app, default_timeout=CIZIM_SINIRI_SN)
        at.session_state["giris_ok"] = True
        at.session_state["giris_jeton"] = self.giris._jeton_uret(self.ph, 3600)
        at.session_state["giris_son_hareket"] = time.time()
        for k, v in (durum or {}).items():
            at.session_state[k] = v
        return at.run()


def _oku(at):
    """AppTest sonucundan denetle()'nin istediği parçalar."""
    metin = [m.value for m in at.markdown] + [c.value for c in at.caption]
    metin += ["%s %s" % (getattr(m, "label", ""), getattr(m, "value", "")) for m in at.metric]
    return {"istisnalar": [getattr(e, "value", e) for e in at.exception],
            "hata_kutulari": [e.value for e in at.error],
            "metinler": metin,
            "dugmeler": {b.key: bool(getattr(b, "disabled", False)) for b in at.button if b.key},
            "sekmeler": [t.label for t in at.tabs]}


def _ekran(cikti, grup, kod, ad, is_, **beklenen):
    """is_() → AppTest; sonucu denetler ve cikti listesine ekler. AppTest'i döner (ya da None)."""
    bas = time.monotonic()
    at = None
    try:
        at = is_()
        p = _oku(at)
        if "beklenen_sekmeler" not in beklenen:
            p["sekmeler"] = None
        sorunlar = denetle(kod, ad, **p, **beklenen)
    except Exception as e:
        sorunlar = [{"ayirt": kod + ":cizilemedi", "onem": "kritik", "baslik": "%s ekranı çizilemedi" % ad,
                     "bulunan": _kisa("%s: %s" % (type(e).__name__, e), 300)}]
    cikti.append({"grup": grup, "kod": kod, "ad": ad, "durum": "sorun" if sorunlar else "gecti",
                  "sure_sn": round(time.monotonic() - bas, 1), "sorunlar": sorunlar})
    return at


def tur_cocuk(app=APP):
    import hastaneler
    hst = hastaneler.yukle()
    adlar = {l: (h.get("kisa") or h.get("isim") or l) for l, h in hst.items()}
    c = _Cizici(app)
    cikti = []

    # ── ana ekran + Ayarlar ──
    at = _ekran(cikti, "ana", "ana", "Ana sayfa", lambda: c.ciz(),
                beklenen_dugmeler=("yonetim_btn", "cikis_btn") + tuple("gizli_detay_%s" % l for l in hst),
                beklenen_sekmeler=AYAR_SEKMELERI)
    durumlar = cark_durumlari([m.value for m in at.markdown]) if at is not None else {}
    kurulu = [l for l in hst if durumlar.get(l) in ("on", "off")] if durumlar else list(hst)[:1]
    if durumlar and not kurulu:
        # veri okunamayınca ana ekran hatasız ama boş çizilir: her lokasyon "kurulmadı"
        cikti[0]["sorunlar"].append({"ayirt": "ana:lokasyon_yok", "onem": "kritik",
                                     "baslik": "Ana ekranda hiçbir lokasyon kurulu görünmüyor",
                                     "bulunan": "%d lokasyonun hepsi 'kurulmadı' (veritabanı okunamıyor olabilir)"
                                                % len(durumlar)})
        cikti[0]["durum"] = "sorun"
    kurulmamis = [l for l in hst if durumlar.get(l) == "yok"][:1]

    # ── lokasyon detayları ──
    for lok in kurulu:
        ad = "%s detayı" % adlar[lok]
        at = _ekran(cikti, "detay", "detay:%s" % lok, ad, lambda: c.ciz({"detay_lokasyon": lok}),
                    beklenen_dugmeler=("detay_geri",))
        try:
            secim = at.selectbox(key="grafik_sec") if at is not None and not at.exception else None
        except KeyError:
            secim = None
            cikti[-1]["sorunlar"].append({"ayirt": "detay:%s:grafik_yok" % lok, "onem": "uyari",
                                          "baslik": "%s: grafik seçimi yok" % ad, "bulunan": "grafik_sec"})
            cikti[-1]["durum"] = "sorun"
        if secim is None:
            continue
        ilk = secim.value
        temel = cikti[-1]
        for g in [x for x in secim.options if x != ilk]:
            def _g(at=at, g=g):
                at.selectbox(key="grafik_sec").set_value(g)
                return at.run()
            _ekran(cikti, "detay", "detay:%s:grafik=%s" % (lok, g), "%s · %s grafiği" % (ad, g), _g)
            tekrarsiz(temel, cikti[-1])
    for lok in kurulmamis:
        _ekran(cikti, "detay", "detay:kurulmamis", "Kurulmamış lokasyon (%s) detayı" % adlar[lok],
               lambda: c.ciz({"detay_lokasyon": lok}), beklenen_dugmeler=("detay_geri",))

    # ── özet karşılaştırma ──
    for k in OZET_METRIKLERI:
        at = _ekran(cikti, "ozet", "ozet:%s" % k, "Özet karşılaştırma · %s" % k,
                    lambda: c.ciz({"detay_ozet": k}), beklenen_dugmeler=("ozet_karsilastirma_geri",))
        if at is None or at.exception:
            continue
        try:
            radyo = at.radio(key="ozet_donem")
        except KeyError:
            continue
        ilk = radyo.value
        temel = cikti[-1]
        for d in [x for x in radyo.options if x != ilk]:
            def _d(at=at, d=d):
                at.radio(key="ozet_donem").set_value(d)
                return at.run()
            _ekran(cikti, "ozet", "ozet:%s:%s" % (k, d), "Özet karşılaştırma · %s · %s" % (k, d), _d)
            tekrarsiz(temel, cikti[-1])

    # ── yönetim ──
    at = _ekran(cikti, "yonetim", "yonetim", "Yönetim", lambda: c.ciz({"yonetim": True}),
                beklenen_dugmeler=("yonetim_geri", "yonetim_yenile"))
    if at is not None and not at.exception and len(at.tabs) < YONETIM_SEKME_SAYISI:
        cikti[-1]["sorunlar"].append({"ayirt": "yonetim:sekme_yok", "onem": "uyari",
                                      "baslik": "Yönetim ekranında sekme eksik",
                                      "bulunan": "%d / %d sekme" % (len(at.tabs), YONETIM_SEKME_SAYISI)})
        cikti[-1]["durum"] = "sorun"
    return {"ekranlar": cikti}


def _cocuk_main():
    os.environ[BAYRAK] = "1"
    _env_yukle()
    import logging
    logging.disable(logging.WARNING)                  # "No runtime found" vb. çıktıyı boğmasın
    sys.path.insert(0, BURASI)
    try:
        sonuc = tur_cocuk()
    except Exception as e:
        sonuc = {"hata": "%s: %s" % (type(e).__name__, e)}
    sys.stdout.write("\n" + ISARET + json.dumps(sonuc, ensure_ascii=False) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    if "--cocuk" in sys.argv:
        _cocuk_main()
    else:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        s = calistir()
        print(ozet(s), "· %.0f sn" % s["sure_sn"])
        for e in s["ekranlar"]:
            print("%-6s %-50s %5.1f sn %s" % (e["durum"], e["ad"][:50], e["sure_sn"],
                                              "; ".join(x["baslik"] + ": " + x["bulunan"] for x in e["sorunlar"])))
        raise SystemExit(1 if s.get("hata") else 0)
