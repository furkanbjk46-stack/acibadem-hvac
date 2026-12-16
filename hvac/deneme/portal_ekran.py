# -*- coding: utf-8 -*-
"""
PORTAL EKRAN KONTROLÜ — Enerji Portal ve Mekanik Zeka agent'ları, aşama 3 (sürüm 1: yalnız izler)
================================================================================================

ENERJİ PORTALI (app_portal.py, Streamlit)
  Agent, saatte bir portalı AYRI bir Python sürecinde, tarayıcı olmadan (Streamlit AppTest)
  çizer. Bir çizim 8 sekmenin hepsini oluşturur. Aranan: program hatası, kırmızı hata kutusu,
  görünür boş değer (nan / None), eksik sekme. Ayrıca:
    veri_girisi  "Veri Girişi"nde dün seçilince forma gelen değerler = energy_data.csv satırı
    diyagram     diyagramda önceki gün
    dashboard    önceki ay ve karşılaştırma yılı
    rapor        PDF Rapor (önceki ay, özel aralık), Veri Görüntüleme (son 7 gün), Aylık Birleşik Rapor
    tahmin       tahmin yılları, "Soğutma (chiller)" hedefi
  Çocuk süreç SALT OKUNUR: veri klasörüne her yazma, her POST / PATCH / PUT / DELETE ve bulut
  eşitlemesi engellenir (yalnız geçici klasöre yazılabilir). Hiçbir düğmeye basılmaz; yalnız
  tarih / ay / yıl / hedef seçimleri değiştirilir.

MEKANİK ZEKA (main_portal.py + static/index.html)
  Arayüz tek HTML + JavaScript; tarayıcısız denetlenir (her turda, birkaç saniye):
    arayuz       sayfanın yerel dosyaları açılıyor mu; her düğmenin (onclick) çağırdığı işlev
                 tanımlı mı; betiğin aradığı öğeler (getElementById) sayfada var mı; arayüzün
                 çağırdığı her /api ucunun sunucuda karşılığı var mı; okuma uçları yanıt veriyor mu
    talimat_pdf  talimat rehberi geliyor mu (Türkçe karakter); PDF kütüphanesi, tablo eki ve
                 DejaVu yazı tipi yükleniyor ve PDF'te kullanılıyor mu
  Yalnız GET çağrılır; kaydet / gönder / rapor üret uçlarına dokunulmaz.

    python portal_ekran.py --enerji      → Enerji ekran turu, sonucu yazdır
    python portal_ekran.py --cocuk DİZİN → (iç kullanım) çocuk süreç
"""
import html
import json
import os
import re
import subprocess
import sys
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TUR_SN = 60 * 60                  # Enerji ekran turu saatte bir
SURE_SINIRI_SN = 25 * 60          # arka planda çalışır; yavaş lokasyon PC'sine pay (14.19'da 10 dk yetmedi)
CIZIM_SINIRI_SN = 240
BAYRAK = "ENERJI_EKRAN_KONTROL"
ISARET = "EKRAN_SONUC "
TOLERANS = 0.5                    # veri girişi karşılaştırması

# Veri Girişi formu → energy_data.csv (app_portal._set_ss ile aynı eşleşme; test doğrular)
FORM_ALANLARI = (
    ("entry_sebeke", "Sebeke_Tuketim_kWh"), ("entry_kojen1", "Kojen1_kWh"), ("entry_kojen2", "Kojen2_kWh"),
    ("entry_kojen3", "Kojen3_kWh"), ("entry_kojen4", "Kojen4_kWh"), ("entry_trdp1", "TRDP1_kWh"),
    ("entry_trdp2", "TRDP2_kWh"), ("entry_trdp3", "TRDP3_kWh"), ("entry_trdp4", "TRDP4_kWh"),
    ("entry_su", "Su_Tuketimi_m3"), ("entry_kazan_gaz", "Kazan_Dogalgaz_m3"),
    ("entry_kojen_gaz", "Kojen_Dogalgaz_m3"), ("entry_ch_kwh", "Chiller_Tuketim_kWh"),
    ("entry_mcc_kwh", "MCC_Tuketim_kWh"), ("entry_ch_set", "Chiller_Set_Temp_C"))
GM_HEDEFLERI = {"toplam": "Toplam tüketim", "sogutma": "Soğutma (chiller)"}  # app_portal _TH_HEDEF (test doğrular)
SEKMELER = ("Enerji Diyagramı", "Veri Girişi & Excel", "Dashboard & Karşılaştırma", "PDF Rapor",
            "Veri Görüntüleme", "Aylık Birleşik Rapor", "Tahmin & Trend", "Lokasyon Donanımı")
GRUPLAR = {"genel": "Genel (tüm sekmeler, bildirim çubuğu)", "veri_girisi": "Veri girişi",
           "diyagram": "Enerji diyagramı", "dashboard": "Dashboard ve karşılaştırma",
           "rapor": "Raporlar ve veri görüntüleme", "tahmin": "Tahmin ve trend"}

# ══════════════════════════════════════════════════════════════════════════
# DENETİM (saf; merkez/ekran_kontrol.py ile aynı kurallar)
# ══════════════════════════════════════════════════════════════════════════
_BLOK = re.compile(r"<(style|script)\b.*?</\1\s*>", re.S | re.I)
_YORUM = re.compile(r"<!--.*?-->", re.S)
_ETIKET = re.compile(r"<[^>]*>")
BOS_DEGER = re.compile(r"(?<![\w.\-])(nan|NaN|None|undefined|null|inf)(?![\w.\-])")


def gorunur_metin(metin):
    m = _YORUM.sub(" ", _BLOK.sub(" ", str(metin or "")))
    return html.unescape(_ETIKET.sub(" ", m))


def _kisa(metin, n=160):
    m = " ".join(str(metin or "").split())
    return m if len(m) <= n else m[:n - 1] + "…"


def denetle(kod, ad, istisnalar=(), hata_kutulari=(), metinler=(), sekmeler=None, beklenen_sekmeler=()):
    s = []
    if istisnalar:
        s.append({"ayirt": kod + ":istisna", "onem": "kritik", "baslik": "%s: ekran hata veriyor" % ad,
                  "bulunan": _kisa(" | ".join(str(x) for x in istisnalar), 300)})
    if hata_kutulari:
        s.append({"ayirt": kod + ":hata_kutusu", "onem": "uyari", "baslik": "%s: ekranda hata kutusu" % ad,
                  "bulunan": _kisa(" | ".join(gorunur_metin(x) for x in hata_kutulari), 300)})
    bos = []
    for m in metinler:
        for satir in gorunur_metin(m).splitlines():
            if BOS_DEGER.search(satir) and "boş değer" not in satir:   # agent'ın kendi bulgusu değil
                bos.append(_kisa(satir, 80))
    if bos:
        s.append({"ayirt": kod + ":bos_deger", "onem": "uyari",
                  "baslik": "%s: ekranda boş değer (%s)" % (ad, BOS_DEGER.search(bos[0]).group(1)),
                  "bulunan": _kisa(" | ".join(dict.fromkeys(bos)), 300)})
    if sekmeler is not None:
        yok = [t for t in beklenen_sekmeler if t not in sekmeler]
        if yok:
            s.append({"ayirt": kod + ":sekme_yok", "onem": "uyari", "baslik": "%s: sekme eksik" % ad,
                      "bulunan": ", ".join(yok)})
    return s


def tekrarsiz(temel, cesit):
    """Başka bir seçimle çizim: temel çizimde zaten olan sorunu (aynı tür, aynı bulunan) tekrar saymaz."""
    if cesit.get("atla"):                            # test aracı çizemedi: atlandı olarak kalır
        return cesit
    var = {(x["ayirt"].rsplit(":", 1)[-1], x["bulunan"]) for x in temel.get("sorunlar") or []}
    cesit["sorunlar"] = [x for x in cesit.get("sorunlar") or []
                         if (x["ayirt"].rsplit(":", 1)[-1], x["bulunan"]) not in var]
    cesit["durum"] = "sorun" if cesit["sorunlar"] else "gecti"
    return cesit


def form_farklari(form, satir, tolerans=TOLERANS):
    """form: {anahtar: değer}, satir: {sütun: değer} → ["Şebeke: formda 1, dosyada 2", ...].
    Dosyada boş (NaN / None) olan alan karşılaştırılmaz (form varsayılanı gösterir)."""
    fark = []
    for anahtar, sutun in FORM_ALANLARI:
        if anahtar not in form or sutun not in satir:
            continue
        d = satir[sutun]
        try:
            d = float(d)
        except (TypeError, ValueError):
            continue
        if d != d:                                   # NaN
            continue
        f = form[anahtar]
        try:
            f = float(f)
        except (TypeError, ValueError):
            f = None
        if f is None or abs(f - d) > tolerans:
            fark.append("%s: formda %s, dosyada %s" % (sutun, f, round(d, 2)))
    return fark


# ══════════════════════════════════════════════════════════════════════════
# ENERJİ — ana süreç (agent; yalnız stdlib)
# ══════════════════════════════════════════════════════════════════════════
_son = {}


def _sonuc_satiri(cikti):
    for satir in reversed((cikti or "").splitlines()):
        if satir.startswith(ISARET):
            try:
                return json.loads(satir[len(ISARET):])
            except ValueError:
                return None
    return None


ILERLEME = "ENERJI_EKRAN_ILERLEME"   # çocuk her ekranı ve yavaş ağ bağlantısını bu dosyaya satır satır yazar
YAVAS_AG_SN = 2.0


def ilerleme_oku(yol):
    """Çocuğun ilerleme dosyası → (biten ekranlar, takıldığı ekran adı | None, yavaş ağ özeti [metin])."""
    ekranlar, baslayan, ag = [], None, {}
    try:
        with open(yol, encoding="utf-8") as f:
            satirlar = f.read().splitlines()
    except OSError:
        satirlar = []
    for s in satirlar:
        try:
            k = json.loads(s)
        except ValueError:
            continue
        if k.get("t") == "basla":
            baslayan = k.get("ad")
        elif k.get("t") == "ekran":
            k.pop("t", None)
            ekranlar.append(k)
            baslayan = None
        elif k.get("t") == "ag":
            a = ag.setdefault(k.get("hedef", "?"), {"kez": 0, "sn": 0.0, "hata": ""})
            a["kez"] += 1
            a["sn"] += float(k.get("sure") or 0)
            a["hata"] = k.get("hata") or a["hata"]
    yavas = ["%s (%d kez, %.0f sn%s)" % (h, a["kez"], a["sn"], ", " + a["hata"] if a["hata"] else "")
             for h, a in sorted(ag.items(), key=lambda x: -x[1]["sn"])]
    return ekranlar, baslayan, yavas


def takilma_oku(yol):
    """İlerleme dosyasındaki yığın bekçisi kayıtları → (son takılma yerleri [metin], çocuk kapatıldı mı)."""
    yerler, kapandi = [], False
    try:
        with open(yol, encoding="utf-8") as f:
            satirlar = f.read().splitlines()
    except OSError:
        satirlar = []
    for s in satirlar:
        try:
            k = json.loads(s)
        except ValueError:
            continue
        if k.get("t") == "yigin":
            yerler = list(k.get("yerler") or []) or ["(kendi kodumuzda değil: Streamlit / kütüphane içinde)"]
        elif k.get("t") == "cikis":
            kapandi = True
    return yerler, kapandi


def enerji_calistir(dizin=BASE_DIR, zaman_asimi=SURE_SINIRI_SN, python=None):
    import tempfile
    fd, iz_yolu = tempfile.mkstemp(prefix="enerji_ekran_", suffix=".jsonl")
    os.close(fd)
    ortam = dict(os.environ, HVAC_WATCHDOG="1", PYTHONDONTWRITEBYTECODE="1", PYTHONIOENCODING="utf-8")
    ortam[BAYRAK] = "1"
    ortam[ILERLEME] = iz_yolu
    bas = time.monotonic()
    try:
        r = subprocess.run([python or sys.executable, os.path.abspath(__file__), "--cocuk", dizin], cwd=dizin,
                           env=ortam, capture_output=True, text=True, encoding="utf-8", errors="replace",
                           timeout=zaman_asimi, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        sonuc = _sonuc_satiri(r.stdout)
        if sonuc is None:
            iz = (r.stderr or r.stdout or "").strip().splitlines()
            sonuc = {"hata": "çocuk süreç sonuç vermedi (çıkış %s): %s"
                             % (r.returncode, " | ".join(iz[-3:])[-300:] or "çıktı yok")}
    except subprocess.TimeoutExpired:
        sonuc = {"hata": "ekran turu %d dk içinde bitmedi" % (zaman_asimi // 60)}
    except Exception as e:
        sonuc = {"hata": "çocuk süreç başlatılamadı: %s: %s" % (type(e).__name__, e)}
    biten, takilan, yavas = ilerleme_oku(iz_yolu)
    yerler, kapandi = takilma_oku(iz_yolu)
    try:
        os.remove(iz_yolu)
    except OSError:
        pass
    if kapandi and not sonuc.get("ekranlar"):
        sonuc = {"hata": "bir ekran %d dk'yı geçti, takıldığı için tur kesildi" % (CIKIS_SN // 60)}
    if sonuc.get("hata") and not sonuc.get("ekranlar"):
        # yarım kalan tur: biten ekranların sonucu yine kullanılır; nerede takıldığı hataya yazılır
        sonuc["ekranlar"] = biten
        ek = ["%d ekran çizildi" % len(biten)]
        if takilan:
            ek.append("takıldığı ekran: %s" % takilan)
        if yerler:
            ek.append("takıldığı yer: " + "; ".join(yerler[:2]))
        if biten:
            en = max(biten, key=lambda e: e.get("sure_sn") or 0)
            ek.append("en yavaş: %s %.0f sn" % (en.get("ad"), en.get("sure_sn") or 0))
        if yavas:
            ek.append("yavaş / yanıtsız ağ: " + "; ".join(yavas[:3]))
        sonuc["hata"] += " — " + " · ".join(ek)
    sonuc["yavas_ag"] = yavas[:5]
    sonuc["takilma"] = yerler[:6]
    sonuc.setdefault("ekranlar", [])
    sonuc["zaman_sn"] = time.time()
    sonuc["sure_sn"] = round(time.monotonic() - bas, 1)
    return sonuc


_calisan = {}


def enerji_sonucu(dizin=BASE_DIR, simdi=None, calistir=None, arka=True):
    """Bu süreçteki son Enerji ekran turu; TUR_SN'den eskiyse (ya da hiç yoksa) yenisini başlatır.

    arka=True (agent): tur ARKA PLANDA çalışır, agent'ın 15 dk'lık turu beklemez; o sırada bir önceki
    sonuç döner, hiç sonuç yoksa {"atla": ...}. (14.19'da tur, yavaş lokasyon PC'sinde 10 dk sürüp
    agent turunu da bekletiyordu.)"""
    simdi = simdi if simdi is not None else time.time()
    s = _son.get(dizin)
    eski = s is None or simdi - s.get("zaman_sn", 0) >= TUR_SN
    if not arka:
        if eski:
            s = _son[dizin] = (calistir or enerji_calistir)(dizin)
        return s
    import threading
    is_ = _calisan.get(dizin)
    if eski and not (is_ and is_.is_alive()):
        def _calis():
            _son[dizin] = (calistir or enerji_calistir)(dizin)
        is_ = _calisan[dizin] = threading.Thread(target=_calis, name="enerji_ekran", daemon=True)
        is_.start()
    return _son.get(dizin) or {"atla": "ekran turu sürüyor (ilk sonuç bekleniyor)", "ekranlar": []}


def ozet(sonuc):
    if sonuc.get("atla"):
        return "atlandı: %s" % sonuc["atla"]
    if sonuc.get("hata"):
        return "tamamlanamadı: %s" % sonuc["hata"]
    ek = sonuc.get("ekranlar") or []
    sorunlu = [e["kod"] for e in ek if e.get("sorunlar")]
    atlanan = sum(1 for e in ek if e.get("atla"))
    return "%d ekran, %d sorunlu%s%s" % (len(ek), len(sorunlu), (" (%s)" % ", ".join(sorunlu[:5])) if sorunlu else "",
                                         (", %d atlandı (test aracı)" % atlanan) if atlanan else "")


# ══════════════════════════════════════════════════════════════════════════
# ENERJİ — çocuk süreç (streamlit; salt okunur)
# ══════════════════════════════════════════════════════════════════════════
class YazmaEngellendi(OSError):
    """PermissionError DEĞİL: Windows'ta tempfile.mkstemp PermissionError'u "kilitli dosya" sayıp başka adla
    yeniden dener; eski Python'da (TMP_MAX ≈ 2 milyar) bu sonsuz döngüydü — Maslak'ta portal açılışta
    _atomik_csv_yaz → mkstemp'te takılıp ekran turu hiç bitmiyordu (08.12.2026, 14.21 teşhisi)."""
    pass


_engellenen = []


def kum_havuzu(izinli_kokler):
    """Bu süreçte veri klasörüne yazmayı ve ağa yazmayı engeller (yalnız izinli köklere yazılır)."""
    import builtins
    import io
    import shutil
    import urllib.request

    kokler = [os.path.normcase(os.path.abspath(k)) for k in izinli_kokler]

    def izinli(yol):
        try:
            p = os.path.normcase(os.path.abspath(os.fspath(yol)))
        except TypeError:
            return True                              # dosya tanıtıcısı (int) / bellek
        return any(p == k or p.startswith(k + os.sep) for k in kokler)

    def engelle(ne, yol=""):
        if len(_engellenen) < 50:
            _engellenen.append("%s %s" % (ne, yol))
        raise YazmaEngellendi("ekran kontrolü salt okunur — %s engellendi: %s" % (ne, yol))

    asil_open = builtins.open

    def _open(dosya, mode="r", *a, **k):
        if any(c in mode for c in "wax+") and not izinli(dosya):
            engelle("yazma", dosya)
        return asil_open(dosya, mode, *a, **k)

    builtins.open = io.open = _open
    asil_os_open = os.open
    _YAZ = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_APPEND | os.O_TRUNC

    bos_aygit = os.path.normcase(os.devnull)

    def _os_open(yol, bayraklar, *a, **k):        # tempfile.mkstemp dahil
        # os.devnull serbest: subprocess(stderr=DEVNULL) onu O_RDWR açar. Engellenince lisans.py
        # anakart UUID'sini okuyamıyor, ağ kartı adresiyle lisans talebi bırakıyordu (08.12.2026, Maslak)
        if isinstance(yol, str) and os.path.normcase(yol) == bos_aygit:
            return asil_os_open(yol, bayraklar, *a, **k)
        if bayraklar & _YAZ and not izinli(yol):
            engelle("yazma", yol)
        return asil_os_open(yol, bayraklar, *a, **k)
    os.open = _os_open
    for ad in ("replace", "rename", "remove", "unlink", "rmdir", "makedirs", "mkdir"):
        asil = getattr(os, ad)

        def sar(*a, _asil=asil, _ad=ad, **k):
            if _ad in ("makedirs", "mkdir") and a and os.path.isdir(a[0]):
                return _asil(*a, **k)                # var olan klasör: yazma yok
            for y in a[:2]:
                if isinstance(y, (str, bytes, os.PathLike)) and not izinli(y):
                    engelle(_ad, y)
            return _asil(*a, **k)
        setattr(os, ad, sar)
    for ad in ("rmtree", "move", "copy", "copy2", "copyfile", "copytree"):
        asil = getattr(shutil, ad)

        def sar2(*a, _asil=asil, _ad=ad, **k):
            hedef = a[-1] if _ad in ("move", "copy", "copy2", "copyfile", "copytree") and len(a) > 1 else (a[0] if a else "")
            if not izinli(hedef):
                engelle(_ad, hedef)
            return _asil(*a, **k)
        setattr(shutil, ad, sar2)

    asil_urlopen = urllib.request.urlopen

    def _urlopen(istek, *a, **k):
        metod = istek.get_method().upper() if isinstance(istek, urllib.request.Request) else (
            "POST" if (k.get("data") if "data" in k else (a[0] if a else None)) is not None else "GET")
        if metod not in ("GET", "HEAD"):
            engelle(metod, getattr(istek, "full_url", istek))
        return asil_urlopen(istek, *a, **k)
    urllib.request.urlopen = _urlopen
    try:
        import requests

        asil_istek = requests.Session.request

        def _istek(self, metod, url, *a, **k):
            if str(metod).upper() not in ("GET", "HEAD", "OPTIONS"):
                engelle(str(metod).upper(), url)
            return asil_istek(self, metod, url, *a, **k)
        requests.Session.request = _istek
    except ImportError:
        pass
    try:                                             # supabase / postgrest istemcisi httpx kullanır
        import httpx

        for sinif in (httpx.Client, httpx.AsyncClient):
            asil_gonder = sinif.send

            def _gonder(self, istek, *a, _asil=asil_gonder, **k):
                if str(istek.method).upper() not in ("GET", "HEAD", "OPTIONS"):
                    engelle(str(istek.method).upper(), istek.url)
                return _asil(self, istek, *a, **k)
            sinif.send = _gonder
    except ImportError:
        pass


def _oku(at):
    metin = [m.value for m in at.markdown] + [c.value for c in at.caption]
    metin += ["%s %s" % (getattr(m, "label", ""), getattr(m, "value", "")) for m in at.metric]
    try:     # Enerji Diyagramı çerçeve içinde çizilir; metinleri belgesinden alınır
        import enerji_diyagrami_gorunum as _dg
        metin += [x for c in at.get("iframe") for x in _dg.metinler(getattr(c.proto, "srcdoc", ""))]
    except Exception:
        pass
    return {"istisnalar": [getattr(e, "value", e) for e in at.exception],
            "hata_kutulari": [e.value for e in at.error], "metinler": metin,
            "sekmeler": [t.label for t in at.tabs]}


def _iz(kayit):
    """İlerleme dosyasına bir satır (geçici klasörde; kum havuzu izin verir)."""
    yol = os.environ.get(ILERLEME)
    if not yol:
        return
    try:
        with open(yol, "a", encoding="utf-8") as f:
            f.write(json.dumps(kayit, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass


def ag_izi(esik=YAVAS_AG_SN, en_cok=200):
    """Bu süreçte esik'ten uzun süren ya da hata veren ad çözme / bağlantıyı ilerleme dosyasına yazar."""
    import socket
    sayac = [0]

    def kaydet(hedef, bas, hata):
        sure = time.monotonic() - bas
        if (sure >= esik or hata) and sayac[0] < en_cok:
            sayac[0] += 1
            _iz({"t": "ag", "hedef": hedef, "sure": round(sure, 1), "hata": hata})

    asil_ad = socket.getaddrinfo

    def _ad(host, port, *a, **k):
        bas, hata = time.monotonic(), ""
        try:
            return asil_ad(host, port, *a, **k)
        except Exception as e:
            hata = type(e).__name__
            raise
        finally:
            kaydet("%s:%s (ad çözme)" % (host, port), bas, hata)
    socket.getaddrinfo = _ad
    asil_baglan = socket.socket.connect

    def _baglan(self, adres):
        bas, hata = time.monotonic(), ""
        try:
            return asil_baglan(self, adres)
        except (BlockingIOError, InterruptedError):
            raise                                    # engellemeyen soket: olağan, iz değil
        except Exception as e:
            hata = type(e).__name__
            raise
        finally:
            kaydet("%s:%s" % tuple(adres[:2]) if isinstance(adres, tuple) else str(adres), bas, hata)
    socket.socket.connect = _baglan


AG_SURE_SINIRI_SN = 60               # çocukta süre sınırı olmayan soket bu kadar bekler, sonra hata verir
YIGIN_SN = CIZIM_SINIRI_SN + 30      # bir ekran bu kadar sürerse iş parçacıklarının yığını yazılır
CIKIS_SN = CIZIM_SINIRI_SN + 120     # bu kadar sürerse çocuk kapanır (tur 25 dk boşuna beklemesin)
_su_an = {}


def yigin_ozeti(cerceveler, dizinler, haric=()):
    """{iş parçacığı kimliği: çerçeve} → ["app_portal.py:812 fonk → socket.py:720 recv", ...].
    Yalnız kodu dizinler altındaki dosyalardan geçen iş parçacıkları; her biri için son kendi satırımız ve
    beklediği en alt çağrı."""
    import traceback
    kokler = [os.path.normcase(os.path.abspath(d)) + os.sep for d in dizinler]
    cikti = []
    for kimlik, cerceve in cerceveler.items():
        if kimlik in haric:
            continue
        yigin = traceback.extract_stack(cerceve)
        bizim = [f for f in yigin if os.path.normcase(os.path.abspath(f.filename)).startswith(tuple(kokler))
                 and os.path.basename(f.filename) != "portal_ekran.py"]
        if not bizim:
            continue
        son, alt = bizim[-1], yigin[-1]
        m = "%s:%d %s" % (os.path.basename(son.filename), son.lineno, son.name)
        if alt is not son:
            m += " → %s:%d %s" % (os.path.basename(alt.filename), alt.lineno, alt.name)
        cikti.append(m)
    return cikti


def yigin_bekcisi(dizinler, yigin_sn=None, cikis_sn=None, aralik=5, cikis=None):
    """Çocukta: bir ekran yigin_sn'yi aşarsa takıldığı yeri ilerleme dosyasına yazar, cikis_sn'yi aşarsa
    süreci kapatır. (AppTest'in kendi süre sınırı takılan betiği durduramıyor: request_stop + join betik
    bir sonraki st çağrısına gelene dek bekler — 08.12.2026 Maslak'ta 25 dk, 0 ekran.)"""
    import threading
    yigin_sn = YIGIN_SN if yigin_sn is None else yigin_sn
    cikis_sn = CIKIS_SN if cikis_sn is None else cikis_sn

    def _bekle():
        yazilan = None
        while True:
            time.sleep(aralik)
            s = dict(_su_an)
            if not s:
                continue
            sure = time.monotonic() - s["bas"]
            if sure >= yigin_sn and yazilan != s["bas"]:
                yazilan = s["bas"]
                _iz({"t": "yigin", "kod": s["kod"], "ad": s["ad"], "sure": round(sure),
                     "yerler": yigin_ozeti(sys._current_frames(), dizinler, haric=(threading.get_ident(),))[:6]})
            if sure >= cikis_sn:
                _iz({"t": "cikis", "ad": s["ad"], "sure": round(sure)})
                (cikis or os._exit)(3)
                return
    threading.Thread(target=_bekle, name="yigin_bekcisi", daemon=True).start()


def apptest_uyum():
    """Eski Streamlit AppTest'i için: tanımadığı bir öğeyi (ör. indirme düğmesi) widget sanıp durumunu okurken
    'AttributeError: _widget_state' ile düşüyordu — seçim değiştirilen her yeniden çizim (Maslak 08-10.12.2026,
    10 ekran). Asıl yöntem önce denenir; yalnız bu hata olursa durumu okunabilen widget'larla devam edilir."""
    try:
        from streamlit.testing.v1 import element_tree as et
        from streamlit.proto.WidgetStates_pb2 import WidgetStates
    except Exception:
        return False
    yamandi = False
    for ad in ("ElementTree", "Block"):
        sinif = getattr(et, ad, None)
        asil = sinif.__dict__.get("get_widget_states") if sinif is not None else None
        if asil is None or getattr(asil, "_uyum", False):
            continue

        def get_widget_states(self, _asil=asil):
            try:
                return _asil(self)
            except AttributeError as e:
                if "_widget_state" not in str(e):
                    raise
            ws = WidgetStates()
            for node in self:
                try:
                    w = node._widget_state
                except AttributeError:
                    if isinstance(node, et.Widget):  # gerçek seçim kutusu okunamadı: sessizce atlanırsa seçim
                        raise                        # uygulanmadan "geçti" görünür (diyagram, 08-16.12.2026)
                    continue                         # tanınmayan öğe: atlanır
                if w is not None:
                    ws.widgets.append(w)
            return ws
        get_widget_states._uyum = True
        setattr(sinif, "get_widget_states", get_widget_states)
        yamandi = True
    return yamandi


def arac_hatasi(e):
    """Hata Streamlit'in ekran test aracının İÇİNDEN mi geliyor (portaldan değil)? Süre aşımı hariç —
    yavaş ekran gerçek bulgudur."""
    import traceback
    if "timed out" in str(e):
        return False
    try:
        son = traceback.extract_tb(e.__traceback__)[-1].filename.replace("\\", "/")
    except (IndexError, AttributeError):
        return False
    return "/streamlit/testing/" in son or "/google/protobuf/" in son


def surumler():
    try:
        import streamlit
        st_surum = streamlit.__version__
    except Exception:
        st_surum = "?"
    return "Streamlit %s · Python %s" % (st_surum, sys.version.split()[0])


def _ekran(cikti, grup, kod, ad, is_, sekmeler=False):
    bas = time.monotonic()
    at = None
    atla = None
    _iz({"t": "basla", "kod": kod, "ad": ad})
    _su_an.update(kod=kod, ad=ad, bas=bas)
    try:
        at = is_()
        p = _oku(at)
        if not sekmeler:
            p["sekmeler"] = None
        sorunlar = denetle(kod, ad, beklenen_sekmeler=SEKMELER if sekmeler else (), **p)
    except Exception as e:
        sorunlar = []
        if arac_hatasi(e):                           # portalın değil test aracının hatası: bulgu değil
            atla = _kisa("ekran testi aracı bu ekranı çizemedi (%s): %s: %s" % (surumler(), type(e).__name__, e), 300)
        else:
            sorunlar = [{"ayirt": kod + ":cizilemedi", "onem": "kritik", "baslik": "%s: ekran çizilemedi" % ad,
                         "bulunan": _kisa("%s: %s" % (type(e).__name__, e), 300)}]
    _su_an.clear()
    cikti.append({"grup": grup, "kod": kod, "ad": ad,
                  "durum": "atlandi" if atla else ("sorun" if sorunlar else "gecti"),
                  "sure_sn": round(time.monotonic() - bas, 1), "sorunlar": sorunlar})
    if atla:
        cikti[-1]["atla"] = atla
    _iz(dict(cikti[-1], t="ekran"))
    return at


def _degistir(cikti, temel, at, grup, kod, ad, tur, anahtar, deger):
    """Yalnız okuyan bir seçimi değiştirip yeniden çizer (düğmeye basılmaz)."""
    def _is():
        w = getattr(at, tur)(key=anahtar)
        eski = w.value
        w.set_value(deger)
        try:
            return at.run()
        except Exception:
            w.set_value(eski)                        # kalan değer sonraki ekranları da düşürmesin
            raise
    _ekran(cikti, grup, kod, ad, _is)
    tekrarsiz(temel, cikti[-1])


def _secenek(at, tur, anahtar):
    try:
        return getattr(at, tur)(key=anahtar)
    except KeyError:
        return None


# Seçim kutusunun görünen yazısından ham değeri. Eski Streamlit test aracı ham değer ister: yazı verilince portalın
# format_func'ı "str - int" ile düşüyordu (Maslak 08-16.12.2026, 9 ekran); yenisi ikisini de kabul eder.
def _gun(s, i):
    from datetime import date
    g, a, y = s.options[i].split(".")
    return date(int(y), int(a), int(g))


_AY = lambda s, i: i + 1
_YIL = lambda s, i: int(s.options[i])
HAM_DEGER = {
    "ed_tarih": _gun,
    "dash_month_select": _AY, "pdf_month_select": _AY, "monthly_report_month": _AY,
    "dash_cmp_year_select": _YIL, "forecast_year_select": _YIL,
}


def baska_secenekler(s, anahtar):
    """Seçili olan dışındaki seçenekler: [(görünen yazı, ham değer), ...] (listedeki sırayla)."""
    return [(x, HAM_DEGER[anahtar](s, i)) for i, x in enumerate(s.options) if i != s.index]


def tur_cocuk(dizin):
    from datetime import date, timedelta
    import tempfile
    import pandas as pd
    try:
        from streamlit.testing.v1 import AppTest
    except ImportError as e:                         # eski streamlit: ekran kontrolü atlanır
        return {"atla": "bu PC'deki Streamlit ekran testi desteklemiyor (%s)" % e}

    kum_havuzu([tempfile.gettempdir()])
    ag_izi()
    import socket
    socket.setdefaulttimeout(AG_SURE_SINIRI_SN)      # yanıtsız bağlantı ekranı sonsuza dek bekletmesin
    yigin_bekcisi([dizin, BASE_DIR], aralik=min(5, max(0.2, CIZIM_SINIRI_SN / 20)))
    apptest_uyum()
    try:
        import hata_ozeti                            # uyarı özeti dosyası bu süreçte tutulmaz
        hata_ozeti.kur = lambda *a, **k: None
    except Exception:
        pass
    app = os.path.join(dizin, "app_portal.py")

    def ciz():
        return AppTest.from_file(app, default_timeout=CIZIM_SINIRI_SN).run()

    cikti = []
    at = _ekran(cikti, "genel", "genel", "Enerji portalı", ciz, sekmeler=True)
    if at is None or at.exception:
        return {"ekranlar": cikti, "engellenen": _engellenen[:10], "surum": surumler()}
    temel = cikti[-1]
    dun = date.today() - timedelta(days=1)

    # ── veri girişi: dün (ya da dosyadaki son gün) seçilince forma gelen değerler ──
    try:
        from location_manager import get_manager
        df = pd.read_csv(get_manager().get_data_path("energy_data.csv"))
        df["_t"] = pd.to_datetime(df["Tarih"], errors="coerce").dt.date
        gunler = df[df["_t"] <= dun]
        satir = gunler.sort_values("_t").iloc[-1] if not gunler.empty else None
    except Exception as e:
        satir = None
        cikti.append({"grup": "veri_girisi", "kod": "veri_girisi", "ad": "Veri girişi", "durum": "sorun",
                      "sure_sn": 0, "sorunlar": [{"ayirt": "veri_girisi:dosya", "onem": "uyari",
                                                  "baslik": "Veri girişi: energy_data.csv okunamadı",
                                                  "bulunan": _kisa("%s: %s" % (type(e).__name__, e))}]})
    if satir is not None and _secenek(at, "date_input", "entry_tarih") is not None:
        gun = satir["_t"]
        ad = "Veri girişi (%s)" % gun.strftime("%d.%m.%Y")
        at2 = ciz()
        _degistir(cikti, temel, at2, "veri_girisi", "veri_girisi", ad, "date_input", "entry_tarih", gun)
        try:
            form = {n.key: n.value for n in at2.number_input if n.key}
            cikti[-1]["karsilastirilan"] = sum(1 for k, _ in FORM_ALANLARI if k in form)
            fark = form_farklari(form, satir.to_dict())
            if not cikti[-1]["karsilastirilan"]:
                fark = ["formda hiçbir tüketim alanı yok (%s)" % ", ".join(k for k, _ in FORM_ALANLARI[:3])]
        except Exception as e:
            fark = ["form okunamadı: %s" % e]
        if fark:
            cikti[-1]["sorunlar"].append({"ayirt": "veri_girisi:deger", "onem": "uyari",
                                          "baslik": "Veri girişi: seçilen günün değerleri dosyayla tutmuyor",
                                          "bulunan": _kisa("; ".join(fark), 300)})
            cikti[-1]["durum"] = "sorun"

    # ── diyagram: önceki gün ──
    s = _secenek(at, "selectbox", "ed_tarih")
    if s is not None and len(s.options) > 1:
        _degistir(cikti, temel, at, "diyagram", "diyagram:onceki", "Enerji diyagramı (önceki gün)",
                  "selectbox", "ed_tarih", HAM_DEGER["ed_tarih"](s, 1))

    # ── dashboard: önceki ay, karşılaştırma yılı ──
    for anahtar, ad in (("dash_month_select", "Dashboard (önceki ay)"),
                        ("dash_cmp_year_select", "Karşılaştırma (başka yıl)")):
        s = _secenek(at, "selectbox", anahtar)
        if s is not None:
            digerleri = baska_secenekler(s, anahtar)
            if digerleri:
                _degistir(cikti, temel, at, "dashboard", "dashboard:" + anahtar, ad, "selectbox", anahtar,
                          digerleri[-1 if anahtar == "dash_month_select" else 0][1])

    # ── raporlar ──
    for tur, anahtar, ad, sec in (
            ("selectbox", "pdf_month_select", "PDF rapor (başka ay)", None),
            ("radio", "pdf_mode_radio", "PDF rapor (özel tarih aralığı)", "Özel Tarih Aralığı"),
            ("selectbox", "monthly_report_month", "Aylık birleşik rapor (başka ay)", None)):
        s = _secenek(at, tur, anahtar)
        if s is None:
            continue
        if tur == "radio":
            deger = sec if sec in (s.options or []) else next((x for x in s.options if x != s.value), None)
        else:
            deger = next((h for _, h in baska_secenekler(s, anahtar)), None)
        if deger is not None and deger != s.value:
            _degistir(cikti, temel, at, "rapor", "rapor:" + anahtar, ad, tur, anahtar, deger)
    if _secenek(at, "date_input", "view_start_date") is not None:
        _degistir(cikti, temel, at, "rapor", "rapor:veri_goruntuleme", "Veri görüntüleme (son 7 gün)",
                  "date_input", "view_start_date", dun - timedelta(days=6))

    # ── tahmin ──
    s = _secenek(at, "selectbox", "forecast_year_select")
    if s is not None:
        for y, ham in baska_secenekler(s, "forecast_year_select")[:2]:
            _degistir(cikti, temel, at, "tahmin", "tahmin:yil=%s" % y, "Tahmin ve trend (%s)" % y,
                      "selectbox", "forecast_year_select", ham)
    s = _secenek(at, "radio", "gm_hedef")
    if s is not None:                                # seçenekler biçimli; değer ham anahtar
        for h in [x for x in GM_HEDEFLERI if x != s.value]:
            _degistir(cikti, temel, at, "tahmin", "tahmin:hedef=" + h, "Tahmin ve trend (%s)" % GM_HEDEFLERI[h],
                      "radio", "gm_hedef", h)

    # Portal her açılışta energy_data.csv'yi yeniden yazar (load_data); bu olağan, bulgu değil — günlüğe gider
    return {"ekranlar": cikti, "engellenen": list(dict.fromkeys(_engellenen))[:10], "surum": surumler()}


def _cocuk_main(dizin):
    os.environ[BAYRAK] = "1"
    os.environ["HVAC_WATCHDOG"] = "1"
    os.chdir(dizin)
    sys.path.insert(0, dizin)
    import logging
    logging.disable(logging.WARNING)
    try:
        sonuc = tur_cocuk(dizin)
    except Exception as e:
        sonuc = {"hata": "%s: %s" % (type(e).__name__, e)}
    sys.stdout.write("\n" + ISARET + json.dumps(sonuc, ensure_ascii=False, default=str) + "\n")
    sys.stdout.flush()


# ══════════════════════════════════════════════════════════════════════════
# MEKANİK ZEKA — arayüz denetimi (saf; HTTP dışarıdan verilir)
# ══════════════════════════════════════════════════════════════════════════
_ROTA = re.compile(r'@app\.(get|post|put|delete|patch)\(\s*"([^"]+)"')
_API = re.compile(r"""['"`](/api/[A-Za-z0-9_\-/]+)""")
_ONCLICK = re.compile(r'\bon(?:click|change|input|submit)\s*=\s*"\s*(?:return\s+)?(?:await\s+)?([A-Za-z_$][\w$]*)\s*\(')
_IDARA = re.compile(r"""getElementById\(\s*['"]([^'"]+)['"]\s*\)""")
_ID = re.compile(r"""\bid\s*[=:]\s*\\?['"]([^'"\\]+)\\?['"]|\.id\s*=\s*['"]([^'"]+)['"]""")
_KAYNAK = re.compile(r"""<(?:script|link)\b[^>]*(?:src|href)\s*=\s*['"]([^'"]+)['"]""", re.I)
OKUMA_UCLARI_ATLA = ("/download", "/pdf", "/generate")   # dosya üretir / indirir — çağrılmaz
OKUMA_404_OLAGAN = ("/api/last_auto_analysis",)


def rotalar(main_portal_kaynak):
    """[(yöntem, yol)] — main_portal.py'deki FastAPI rotaları."""
    return [(m.upper(), y) for m, y in _ROTA.findall(main_portal_kaynak)]


def _rota_var(uc, rota_listesi):
    for _, yol in rota_listesi:
        kalip = "^" + re.sub(r"\{[^}]+\}", "[^/]+", yol) + "$"
        if re.match(kalip, uc) or yol.startswith(uc.rstrip("/") + "/") or yol == uc:
            return True
    return False


def arayuz_denetle(sayfa, betikler, rota_listesi):
    """sayfa: index.html metni; betikler: yerel .js dosyalarının metni (birleşik).
    → (sorunlar [(ayirt, onem, baslik, bulunan)], api_uclari)"""
    tum = sayfa + "\n" + betikler
    sorun = []
    tanimli = set(re.findall(r"\bfunction\s+([A-Za-z_$][\w$]*)\s*\(", tum))
    tanimli |= set(re.findall(r"\b(?:window\.)?([A-Za-z_$][\w$]*)\s*=\s*(?:async\s+)?(?:function\b|\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>)", tum))
    yerlesik = {"alert", "confirm", "event", "this", "location", "history", "window", "document", "print"}
    eksik_islev = sorted({f for f in _ONCLICK.findall(sayfa) if f not in tanimli and f not in yerlesik})
    if eksik_islev:
        sorun.append(("islev_yok", "uyari", "Mekanik Zeka: %d düğmenin işlevi tanımlı değil" % len(eksik_islev),
                      ", ".join(eksik_islev[:10])))
    idler = {a or b for a, b in _ID.findall(tum)}
    eksik_id = sorted({i for i in _IDARA.findall(tum) if i not in idler})
    if eksik_id:
        sorun.append(("oge_yok", "uyari", "Mekanik Zeka: betiğin aradığı %d öğe sayfada yok" % len(eksik_id),
                      ", ".join(eksik_id[:12])))
    uclar = sorted(set(_API.findall(tum)))
    rotasiz = [u for u in uclar if not _rota_var(u, rota_listesi)]
    if rotasiz:
        sorun.append(("uc_yok", "uyari", "Mekanik Zeka: arayüzün çağırdığı %d API ucu sunucuda yok" % len(rotasiz),
                      ", ".join(rotasiz)))
    return sorun, uclar


def okuma_uclari(rota_listesi):
    """Parametresiz, yan etkisiz GET uçları (dosya üreten / indiren hariç)."""
    return sorted({y for m, y in rota_listesi if m == "GET" and y.startswith("/api/") and "{" not in y
                   and not any(x in y for x in OKUMA_UCLARI_ATLA)})


def yerel_kaynaklar(sayfa):
    """Sayfanın yüklediği yerel dosyalar (dış adresler hariç)."""
    return sorted({k for k in _KAYNAK.findall(sayfa) if not re.match(r"^(https?:)?//|^data:", k)})


TURKCE = re.compile("[çğıöşüÇĞİÖŞÜ]")


def talimat_pdf_denetle(sayfa, rehber_kod, rehber, kaynak_kodlari):
    """→ [(ayirt, onem, baslik, bulunan)]. kaynak_kodlari: {yerel dosya: (HTTP kodu, bayt)}."""
    s = []
    metin = json.dumps(rehber, ensure_ascii=False) if rehber is not None else ""
    if rehber_kod != 200 or not rehber:
        s.append(("rehber", "uyari", "Talimat rehberi gelmiyor", "/api/instruction-guide → HTTP %s" % rehber_kod))
    elif not TURKCE.search(metin):
        s.append(("rehber_turkce", "uyari", "Talimat rehberinde Türkçe karakter yok (bozuk kodlama?)", metin[:120]))
    for ad, en_az in (("jspdf.umd.min.js", 50_000), ("jspdf.plugin.autotable", 10_000),
                      ("fonts_dejavu_b64.js", 100_000)):
        yol = next((k for k in kaynak_kodlari if ad in k), None)
        if yol is None:
            s.append(("pdf_kutuphane:" + ad, "uyari", "PDF için %s sayfada yüklenmiyor" % ad, "script etiketi yok"))
        elif kaynak_kodlari[yol][0] != 200 or kaynak_kodlari[yol][1] < en_az:
            s.append(("pdf_kutuphane:" + ad, "uyari", "PDF için %s açılmıyor" % ad,
                      "%s → HTTP %s, %s bayt" % (yol, kaynak_kodlari[yol][0], kaynak_kodlari[yol][1])))
    if not re.search(r"addFont\([^)]*['\"]DejaVu['\"]", sayfa):
        s.append(("pdf_yazitipi", "uyari", "PDF Türkçe yazı tipi (DejaVu) kullanılmıyor",
                  "index.html'de addFont(..., 'DejaVu', ...) yok"))
    return s


if __name__ == "__main__":
    if "--cocuk" in sys.argv:
        _cocuk_main(sys.argv[sys.argv.index("--cocuk") + 1])
    elif "--enerji" in sys.argv:
        if hasattr(sys.stdout, "reconfigure"):
            sys.stdout.reconfigure(encoding="utf-8")
        s = enerji_calistir()
        print(ozet(s), "· %.0f sn" % s["sure_sn"])
        for e in s["ekranlar"]:
            print("%-6s %-45s %5.1f sn %s%s" % (e["durum"], e["ad"][:45], e["sure_sn"],
                                              "[%s alan] " % e["karsilastirilan"] if "karsilastirilan" in e else "",
                                              "; ".join(x["baslik"] + ": " + x["bulunan"] for x in e["sorunlar"])))
