# -*- coding: utf-8 -*-
"""
SYNAPSE AGENT'I — sürüm 1 (merkez ve lokasyonların genel durumu)
================================================================

thapps'te canliizleme-agent servisinin içinde (agent_servisi.py) 15 dk'da bir
çalışır; mevcut kısıtlı ust_agent rolüyle bağlanır (veritabani/07_synapse_agent_yetkisi.sql).

KONTROLLER
  lokasyon_baglanti   her lokasyonun son sinyali (heartbeat) 10 dk'dan eski mi
  gunluk_esitleme     09:00'dan sonra her lokasyonun dünkü enerji satırı gelmiş mi (yalnız tarih)
  canli_sayac         lokasyonun canlı güç verisi akıyor mu; sayaçların çoğu bayat mı
  yama_kuyrugu        30 dk'dan uzun "bekliyor"da takılı ya da "hata" ile biten yama var mı
  komutlar            10 dk'dan uzun bekleyen ya da son 24 saatte başarısız saha komutu var mı
  hata_tekrari        bir lokasyonda aynı Synapse bağlantı hatası sürüyor mu (nedeni ve etkilenen işler)
  sertifika           sunucunun güvenlik sertifikası değişti mi, bitişi yaklaşıyor mu, doğrulanıyor mu
  surum               lokasyonlar aynı sürümde mi (bilgi)
  anahtarsiz_erisim   veritabanına anahtarsız istek reddediliyor mu (401)
  synapse_portal      Synapse'in sağlık adresi 200 mü
  sunucu              disk, bellek, servisler, gece yedeği
  enerji_aktarim      ayın 1'i 12:00'de önceki ayın Enerji aktarım dosyası var mı, eksik gün var mı
  ekran_ana           (aşama 3) ana ekran + Ayarlar çiziliyor mu; hata, boş değer, eksik düğme / sekme
  ekran_detay         (aşama 3) lokasyon detayları ve her grafik
  ekran_ozet          (aşama 3) özet karşılaştırma, her kalem ve dönem
  ekran_yonetim       (aşama 3) Yönetim / Sistem ekranı
                      Ekranları agent servisi saatte bir ayrı süreçte çizer (ekran_kontrol.py);
                      bu kontroller son turun sonucunu bulguya çevirir.

SINIRLAR
  * Yalnızca OKUR (yetkisi de yalnız okuma). Yazdığı tek şey kendi tur ve bulgu satırları
    (lokasyon_id='merkez', agent='synapse').
  * Diske YAZMAZ: servis salt okunur dosya sisteminde çalışır. Bulgu geçmişi (ilk görülme,
    görülme / açılma sayısı) veritabanındaki kendi satırlarından okunur.
"""
import json
import logging
import os
import re
import shutil
import socket
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

SURUM = "1.0"
AGENT = "synapse"
LOKASYON = "merkez"
TUR_SN = 15 * 60
IST = timezone(timedelta(hours=3))
PORTAL_SAGLIK = "https://thapps.acibadem.com.tr/canliizleme/_stcore/health"
SERVISLER = ("canliizleme", "postgrest-synapse", "canliizleme-agent", "nginx")

PING_DIKKAT_DK = 10
PING_KRITIK_DK = 60
ESITLEME_SAAT = (9, 0)              # 08:00 eşitlemesi + pay
CANLI_DIKKAT_DK = 10
BAYAT_SAYAC_DK = 15
BAYAT_SAYAC_ORAN = 0.3
YAMA_BEKLEME_DK = 30
KOMUT_BEKLEME_DK = 10
DISK_DIKKAT, DISK_KRITIK = 85, 92
BELLEK_DIKKAT_YUZDE = 10            # boş bellek bu yüzdenin altına inerse
# Kapasite (yol haritası G2): sunucu 2 çekirdek; sınır işlemci. 15 dk yük ortalaması / çekirdek
YUK_DIKKAT, YUK_KRITIK = 0.8, 1.5
YANIT_DIKKAT_SN = 3.0               # Synapse sağlık yanıtı bundan yavaşsa
YEDEK_DIKKAT_SAAT = 26
YEDEK_KLASORU = "/opt/Backup"
HATA_ARTIS = 5                      # iki tur (15 dk) arasında aynı hatadan en az bu kadar yenisi
SERTIFIKA_DIKKAT_GUN, SERTIFIKA_KRITIK_GUN = 30, 7
SERTIFIKA_YENI_GUN = 7              # bundan yeni sertifika "yeni" diye gösterilir (bilgi)
SERTIFIKA_DEGISIM_SAAT = 24         # çalışırken değişirse bu süre uyarı kalır

logger = logging.getLogger("synapse_agent")


class Atla(Exception):
    """Kontrol bu turda yapılamadı (sorun sayılmaz)."""


def bulgu(kontrol, ayirt, onem, bolum, baslik, beklenen, bulunan, tekrar_adimi="", olasi_yer="",
          denenen="—", kanit=None):
    return {"anahtar": "%s:%s" % (kontrol, ayirt), "kontrol": kontrol, "onem": onem, "bolum": bolum,
            "baslik": baslik, "beklenen": beklenen, "bulunan": bulunan, "denenen": denenen,
            "tekrar_adimi": tekrar_adimi, "olasi_yer": olasi_yer, "kanit": kanit or {}}


def zaman(m, saat_dilimsiz=IST):
    """ISO metin → İstanbul saatli datetime. Saat dilimsiz değer (ping_zamani) İstanbul kabul edilir."""
    if not m:
        return None
    try:
        z = datetime.fromisoformat(str(m).replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return (z if z.tzinfo else z.replace(tzinfo=saat_dilimsiz)).astimezone(IST)


def tr(z):
    return z.strftime("%d.%m %H:%M") if z else "hiç"


# ══════════════════════════════════════════════════════════════════════════
# ORTAM — veritabanı, saat, sunucu. Testler sahteleriyle değiştirir.
# ══════════════════════════════════════════════════════════════════════════
class Ortam:
    def __init__(self, url, key, simdi=None, http=None, sunucu=None):
        self.taban = url.rstrip("/") + "/rest/v1/"
        self.key = key
        self._simdi = simdi
        self.http = http or self._http
        self.sunucu = sunucu or Sunucu()

    def simdi(self):
        return (self._simdi or datetime.now(timezone.utc)).astimezone(IST)

    def _http(self, url, yontem="GET", govde=None, ek=None, anahtarsiz=False, zaman_asimi=20):
        h = {} if anahtarsiz else {"apikey": self.key, "Authorization": "Bearer " + self.key}
        h["Content-Type"] = "application/json"
        h.update(ek or {})
        istek = urllib.request.Request(url, method=yontem, headers=h,
                                       data=json.dumps(govde, ensure_ascii=False).encode("utf-8")
                                       if govde is not None else None)
        try:
            with urllib.request.urlopen(istek, timeout=zaman_asimi) as c:
                metin = c.read().decode("utf-8")
                try:
                    return c.status, (json.loads(metin) if metin.strip() else None)
                except ValueError:
                    return c.status, metin[:300]              # sağlık adresi düz metin döner ("ok")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")[:300]
        except Exception as e:
            return None, str(getattr(e, "reason", e))

    def oku(self, yol):
        kod, veri = self.http(self.taban + yol)
        if kod != 200:
            raise Atla("okunamadı: %s (%s)" % (yol.split("?")[0], kod))
        return veri or []


class Sunucu:
    """Yetkisiz bir kullanıcının da görebildiği sunucu bilgileri (sudo yok)."""

    def disk(self):
        d = shutil.disk_usage("/")
        return d.used, d.total, d.free

    def bellek(self):
        degerler = {}
        with open("/proc/meminfo", encoding="ascii") as f:
            for satir in f:
                ad, _, deger = satir.partition(":")
                degerler[ad] = int(deger.split()[0])
        return degerler["MemAvailable"], degerler["MemTotal"]

    def yuk(self):
        """(15 dk yük ortalaması, çekirdek sayısı) — Linux; başka sistemde OSError / AttributeError."""
        return os.getloadavg()[2], os.cpu_count() or 1

    def servis(self, ad):
        r = subprocess.run(["systemctl", "is-active", ad], capture_output=True, text=True, timeout=10)
        return r.stdout.strip() or r.stderr.strip()

    def sertifika(self):
        """Sunucu sertifikası. Önce lokasyon programlarının kullandığı kök listesiyle (certifi)
        doğrulanır: lokasyonda çalışmayacak bir sertifika burada da hata verir."""
        ad = urllib.parse.urlsplit(PORTAL_SAGLIK).hostname
        try:
            import certifi
            baglam = ssl.create_default_context(cafile=certifi.where())
        except ImportError:
            baglam = ssl.create_default_context()
        with socket.create_connection((ad, 443), timeout=10) as s, baglam.wrap_socket(s, server_hostname=ad) as t:
            c = t.getpeercert()
        an = lambda k: datetime.fromtimestamp(ssl.cert_time_to_seconds(c[k]), IST)  # noqa: E731
        return {"baslangic": an("notBefore"), "bitis": an("notAfter"), "seri": c.get("serialNumber"),
                "veren": dict(x[0] for x in c.get("issuer", ())).get("commonName", "")}

    def yedekler(self):
        import sql_durumu
        return sql_durumu.yedekler(YEDEK_KLASORU)

    def enerji_aktarim(self, simdi):
        """[(ayirt, onem, baslik, ayrinti)] ya da klasör yoksa None (enerji_aktarim.uyarilar)."""
        import enerji_aktarim
        return enerji_aktarim.uyarilar(simdi=simdi)

    def ekran_kontrol(self):
        """Bu süreçteki son ekran turunun sonucu (ekran_kontrol.son); hiç çalışmadıysa None."""
        import ekran_kontrol
        return ekran_kontrol.son()


# ══════════════════════════════════════════════════════════════════════════
# KONTROLLER
# ══════════════════════════════════════════════════════════════════════════
def k_lokasyon_baglanti(o):
    loklar = o.oku("lokasyonlar?select=lokasyon_id,isim,ping_zamani")
    if not loklar:
        raise Atla("kayıtlı lokasyon yok")
    cikti = []
    for l in loklar:
        z = zaman(l.get("ping_zamani"))
        dk = (o.simdi() - z).total_seconds() / 60 if z else None
        if dk is None or dk > PING_DIKKAT_DK:
            cikti.append(bulgu(
                "lokasyon_baglanti", l["lokasyon_id"],
                "kritik" if dk is None or dk > PING_KRITIK_DK else "uyari", "Harita",
                "%s çevrimdışı (son sinyal %s)" % (l.get("isim") or l["lokasyon_id"], tr(z)),
                "son sinyal ≤ %d dk önce" % PING_DIKKAT_DK,
                "son sinyal: %s" % ("hiç" if dk is None else "%d dk önce" % dk),
                tekrar_adimi="Synapse haritası / Yönetim → Lokasyon bağlantısı",
                olasi_yer="lokasyon PC'si kapalı, HVAC penceresi kapatıldı ya da ağ (cloud_sync heartbeat)"))
    return cikti


def k_gunluk_esitleme(o):
    simdi = o.simdi()
    if (simdi.hour, simdi.minute) < ESITLEME_SAAT:
        raise Atla("08:00 eşitlemesi için henüz erken")
    dun = (simdi - timedelta(days=1)).date().isoformat()
    loklar = [l["lokasyon_id"] for l in o.oku("lokasyonlar?select=lokasyon_id")]
    satir = o.oku('energy_data?select=lokasyon_id,Tarih&Tarih=gte.%s' % (simdi - timedelta(days=7)).date().isoformat())
    son = {}
    for r in satir:
        son[r["lokasyon_id"]] = max(son.get(r["lokasyon_id"], ""), str(r.get("Tarih"))[:10])
    cikti = []
    for lok in loklar:
        if son.get(lok, "") < dun:
            cikti.append(bulgu(
                "gunluk_esitleme", lok, "uyari", "Lokasyon eşitlemesi",
                "%s: dünün (%s) enerji satırı Synapse'e gelmedi" % (lok, dun),
                "08:00 eşitlemesiyle dünün satırı", "son gün: %s" % (son.get(lok) or "son 7 günde yok"),
                tekrar_adimi="Synapse → lokasyon detayı → günlük tablo",
                olasi_yer="lokasyonda data_bridge (00:05) ya da cloud_sync (08:00); Enerji agent'ının bulgularına bakın"))
    return cikti


def k_canli_sayac(o):
    satir = o.oku("canli_guc?select=lokasyon_id,cihaz,olcum_zamani")
    if not satir:
        raise Atla("canlı güç verisi yok")
    lok = {}
    for r in satir:
        lok.setdefault(r["lokasyon_id"], []).append((r.get("cihaz"), zaman(r.get("olcum_zamani"))))
    simdi, cikti = o.simdi(), []
    for ad, cihazlar in sorted(lok.items()):
        zamanlar = [z for _, z in cihazlar if z]
        en_yeni = max(zamanlar) if zamanlar else None
        if en_yeni is None or (simdi - en_yeni).total_seconds() / 60 > CANLI_DIKKAT_DK:
            cikti.append(bulgu(
                "canli_sayac", "%s:akis" % ad, "uyari", "Canlı izleme",
                "%s canlı güç verisi akmıyor (son ölçüm %s)" % (ad, tr(en_yeni)),
                "dakikalık canlı ölçüm", "son ölçüm: %s" % tr(en_yeni),
                tekrar_adimi="Synapse → lokasyon detayı → Canlı",
                olasi_yer="lokasyonda canli_guc.py / Modbus okuma / cloud_sync"))
            continue
        bayat = sorted(c for c, z in cihazlar if not z or (simdi - z).total_seconds() / 60 > BAYAT_SAYAC_DK)
        if bayat and len(bayat) / len(cihazlar) >= BAYAT_SAYAC_ORAN:
            cikti.append(bulgu(
                "canli_sayac", "%s:bayat" % ad, "uyari", "Canlı izleme",
                "%s: %d / %d canlı sayaç %d dk'dan eski" % (ad, len(bayat), len(cihazlar), BAYAT_SAYAC_DK),
                "sayaçların çoğu güncel", ", ".join(bayat[:8]) + ("…" if len(bayat) > 8 else ""),
                tekrar_adimi="Synapse → lokasyon detayı → Canlı (bayat sayaç notları)",
                olasi_yer="ilgili sayaçların ağ bağlantısı / Modbus adresleri", kanit={"sayaclar": bayat}))
    return cikti


def k_yama_kuyrugu(o):
    simdi = o.simdi()
    satir = o.oku("guncellemeler?select=id,versiyon,hedef,durum,created_at&durum=in.(bekliyor,hata)"
                  "&order=created_at.desc&limit=50")
    cikti = []
    # "all" yamaları lokasyon başına uygulanır (yama_uygulamalari, 12.11.2026): satır bütün
    # lokasyonlar uygulayana kadar 'bekliyor' kalır. Hangi lokasyonun eksik / hatalı olduğu buradan.
    all_id = [str(y["id"]) for y in satir if y.get("hedef") == "all" and y.get("durum") == "bekliyor"]
    uyg, loklar = {}, []
    if all_id:
        try:
            for u in o.oku("yama_uygulamalari?select=yama_id,lokasyon_id,durum&yama_id=in.(%s)" % ",".join(all_id)):
                uyg.setdefault(str(u.get("yama_id")), {})[u.get("lokasyon_id")] = u.get("durum")
            loklar = sorted(l["lokasyon_id"] for l in o.oku("lokasyonlar?select=lokasyon_id"))
        except Atla:
            pass                                    # tablo henüz yok / okunamadı: eski davranış
    for y in satir:
        z = zaman(y.get("created_at"))
        u = uyg.get(str(y["id"]), {})
        hatali = sorted(l for l, d in u.items() if d == "hata")
        if hatali:
            cikti.append(bulgu(
                "yama_kuyrugu", "hata:%s" % y["id"], "kritik", "Yama kuyruğu",
                "Yama %s (all) %s lokasyonunda hata ile bitti" % (y.get("versiyon"), ", ".join(hatali)),
                "her lokasyonda tamamlandı", "hata: %s" % ", ".join(hatali),
                tekrar_adimi="Lokasyonda cloud_sync.log içinde yamanın dosya satırları",
                olasi_yer="lokasyonda dosya yazma izni / disk; cloud_sync.check_and_apply_update"))
            continue
        if y.get("durum") == "hata":
            cikti.append(bulgu(
                "yama_kuyrugu", "hata:%s" % y["id"], "kritik", "Yama kuyruğu",
                "Yama %s (%s) lokasyonda hata ile bitti" % (y.get("versiyon"), y.get("hedef")),
                "durum = tamamlandı", "durum = hata (%s)" % tr(z),
                tekrar_adimi="Lokasyonda cloud_sync.log içinde yamanın dosya satırları",
                olasi_yer="lokasyonda dosya yazma izni / disk; cloud_sync.check_and_apply_update"))
        elif z and (simdi - z).total_seconds() / 60 > YAMA_BEKLEME_DK:
            eksik = [l for l in loklar if l not in u] if y.get("hedef") == "all" and loklar else []
            cikti.append(bulgu(
                "yama_kuyrugu", "bekliyor:%s" % y["id"], "uyari", "Yama kuyruğu",
                "Yama %s (%s) %d dakikadır bekliyor" % (y.get("versiyon"), y.get("hedef"),
                                                       (simdi - z).total_seconds() / 60)
                + (" — almayan: %s" % ", ".join(eksik) if eksik else ""),
                "lokasyon 2 dk içinde alır", "gönderildi: %s, hâlâ 'bekliyor'" % tr(z)
                + ("; uygulayan: %s" % (", ".join(sorted(u)) or "yok") if y.get("hedef") == "all" and loklar else ""),
                tekrar_adimi="Yönetim → Yama kuyruğu",
                olasi_yer="hedef lokasyon çevrimdışı ya da cloud_sync güncelleme kontrolü çalışmıyor"))
    return cikti


# Lokasyonun YAPISINI değiştiren ayar dosyaları: değişirse merkez bilsin (Faz 1 / K1)
KRITIK_AYARLAR = ("sayaclar.json", "bacnet_esleme.json", "bacnet_noktalari.json", "geri_okuma.json",
                  "lokasyon_profili.json", "bacnet_okuma_sablonu.xlsx")
AYAR_PENCERE_SA = 24


def k_ayar_degisikligi(o):
    """Son 24 saatte lokasyonlarda değişen kritik ayarlar (bilgi — iş emri açmaz, ekranda görünür)."""
    sinir = (o.simdi() - timedelta(hours=AYAR_PENCERE_SA)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    satir = o.oku("ayar_degisiklikleri?select=lokasyon_id,zaman,dosya,alan,kullanici&zaman=gte.%s"
                  "&order=zaman.desc&limit=1000" % sinir)
    grup = {}
    for r in satir:
        if r.get("dosya") in KRITIK_AYARLAR:
            grup.setdefault(r.get("lokasyon_id"), []).append(r)
    cikti = []
    for lok, liste in sorted(grup.items()):
        dosyalar = sorted({r["dosya"] for r in liste})
        kim = sorted({r.get("kullanici") for r in liste if r.get("kullanici")})
        cikti.append(bulgu(
            "ayar_degisikligi", lok, "bilgi", "Lokasyon ayarları",
            "%s: kritik ayar değişti (%s)" % (lok, ", ".join(dosyalar)),
            "değişiklik merkezde görülür", "%d alan, son: %s%s" % (
                len(liste), tr(zaman(liste[0].get("zaman"))), (" · " + ", ".join(kim)) if kim else ""),
            tekrar_adimi="Synapse → Yönetim → Lokasyon ayar değişiklikleri",
            olasi_yer="lokasyondaki teknik ekip; sayaç / BACnet listesi değiştiyse ilk günlük satırı kontrol edin",
            kanit={"dosyalar": dosyalar, "alanlar": [r.get("alan") for r in liste[:20]]}))
    return cikti


def k_komutlar(o):
    simdi = o.simdi()
    sinir = (simdi - timedelta(hours=24)).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    satir = o.oku("komutlar?select=id,lokasyon,nokta_adi,durum,created_at,executed_at&created_at=gte.%s"
                  "&order=created_at.desc&limit=500" % sinir)
    cikti = []
    bekleyen = [k for k in satir if k.get("durum") == "bekliyor" and zaman(k.get("created_at"))
                and (simdi - zaman(k.get("created_at"))).total_seconds() / 60 > KOMUT_BEKLEME_DK]
    if bekleyen:
        cikti.append(bulgu(
            "komutlar", "bekleyen", "uyari", "Uzaktan kontrol",
            "%d saha komutu %d dk'dan uzun süredir bekliyor" % (len(bekleyen), KOMUT_BEKLEME_DK),
            "lokasyon komutu 1 dk içinde uygular",
            "; ".join("%s %s (%s)" % (k.get("lokasyon"), k.get("nokta_adi"), tr(zaman(k.get("created_at"))))
                      for k in bekleyen[:4]),
            tekrar_adimi="Ayarlar → Uzaktan Kontrol → Son komutlar",
            olasi_yer="lokasyon çevrimdışı ya da cloud_sync komut döngüsü (bacnet_writer)"))
    basarisiz = [k for k in satir if k.get("durum") in ("hata", "dogrulanamadi", "suresi_doldu")]
    if basarisiz:
        cikti.append(bulgu(
            "komutlar", "basarisiz", "uyari", "Uzaktan kontrol",
            "Son 24 saatte %d saha komutu başarısız" % len(basarisiz), "komutlar 'tamamlandı'",
            "; ".join("%s %s → %s" % (k.get("lokasyon"), k.get("nokta_adi"), k.get("durum")) for k in basarisiz[:4]),
            tekrar_adimi="Ayarlar → Uzaktan Kontrol → Son komutlar",
            olasi_yer="BACnet erişimi / nokta adresi; oto-set ya da elle gönderim"))
    return cikti


# Servis çalıştığı sürece turlar arasında hatırlananlar (diske yazılmaz; yeniden başlayınca sıfırlanır)
_HAFIZA = {}

# (desen, kod, neden, olası yer) — hata_ozeti şablonlarındaki bağlantı hataları
HATA_NEDENLERI = (
    (re.compile(r"CERTIFICATE_VERIFY|certificate (verify|has expired)", re.I), "sertifika",
     "sunucunun güvenlik sertifikası doğrulanamıyor",
     "sunucu sertifikası yenilendi ya da lokasyonda kök sertifika eksik (hvac/deneme/yollar.py sertifika_hazirla)"),
    (re.compile(r"getaddrinfo", re.I), "dns", "sunucunun adı çözülemiyor (DNS)", "lokasyonun ağ / DNS ayarı"),
    (re.compile(r"HTTP Error|Bad Gateway|Unauthorized|Forbidden", re.I), "http", "sunucu isteği hatayla yanıtlıyor",
     "postgrest-synapse / nginx ya da lokasyon anahtarı ve yetkisi"),
    (re.compile(r"timed out|zaman aşımı|belli bir süre içinde yanıt", re.I), "zaman_asimi", "sunucu zamanında yanıt vermiyor",
     "lokasyon ağı, güvenlik duvarı ya da sunucu yükü"),
    (re.compile(r"WinError|refused|reset by peer|disconnected|\bSSL\b", re.I), "baglanti", "bağlantı kuruluyor ama kesiliyor",
     "lokasyon ağı / güvenlik duvarı ya da nginx"),
)
# Synapse'e bağlanan işler: (mesajın başı, ekranda görünen ad). Cihaz ve internet hataları bilerek yok.
HATA_ISLERI = (
    ("oto_set: Merkezdeki kural", "oto-set"), ("oto_set Synapse", "oto-set hava tahmini"),
    ("komutlari_isle", "saha komutları"), ("Komut güncelleme", "saha komutları"),
    ("Canlı güç taşınamadı", "canlı güç"), ("Heartbeat", "çevrimiçi sinyali"),
    ("Güncelleme kontrol", "yama alma"), ("Enerji senkron", "günlük enerji verisi"),
    ("HVAC senkron", "santral verisi"), ("Bakım kartı senkron", "bakım kartları"),
    ("Ayar kaydı", "ayar kaydı"), ("Kojen çalışma saati gönder", "kojen çalışma saati"),
    ("Sayaç endeksi gönder", "sayaç endeksi"), ("sayac_gunluk", "günlük sayaç verisi"),
    ("Hata özeti gönder", "hata özeti"), ("Aylık birleşik rapor gönder", "aylık rapor"),
    ("Bildirim gönder", "analiz bildirimi"), ("Hava durumu Synapse", "hava durumu yedeği"),
)


def _hata_coz(sablon):
    """Şablon → (iş, neden kodu) ya da None (Synapse bağlantı hatası değil)."""
    isim = next((ad for bas, ad in HATA_ISLERI if str(sablon or "").startswith(bas)), None)
    kod = next((k for desen, k, _, _ in HATA_NEDENLERI if desen.search(str(sablon or ""))), None)
    return (isim, kod) if isim and kod else None


def k_hata_tekrari(o):
    """Aynı bağlantı hatası turdan tura artıyorsa: nedeni ve etkilenen işlerle TEK bulgu.

    Günlük adet toplamdır; hatanın sürdüğü iki tur arasındaki artıştan anlaşılır. Bağlantı kopup
    düzelince birikmiş hatalar topluca gelir, bu yüzden kalıcı olmayan nedenlerde iki tur üst üste
    artış aranır. Sertifika hatası kendiliğinden geçmez: ilk artışta açılır."""
    simdi = o.simdi()
    satir = []
    for r in o.oku("lokasyon_hatalari?select=lokasyon_id,gun,anahtar,sablon,adet,ilk,son,ornek&gun=gte.%s"
                   % (simdi - timedelta(days=1)).date().isoformat()):
        coz = _hata_coz(r.get("sablon"))
        if coz:
            satir.append((dict(r, adet=r.get("adet") or 0), coz[0], coz[1]))
    adet = {(r["lokasyon_id"], str(r["gun"]), r["anahtar"]): r["adet"] for r, _, _ in satir}
    onceki, seri = _HAFIZA.get("hata"), _HAFIZA.get("hata_seri", {})
    _HAFIZA["hata"] = adet
    grup = {}
    for r, isim, kod in satir:
        # ilk / son lokasyonun yerel saatidir (tabloda +00 görünür): saat dilimi atılıp İstanbul kabul edilir
        r = dict(r, ilk=zaman(str(r.get("ilk") or "")[:19]), son=zaman(str(r.get("son") or "")[:19]))
        artis = r["adet"] - (onceki or {}).get((r["lokasyon_id"], str(r["gun"]), r["anahtar"]), 0)
        grup.setdefault((r["lokasyon_id"], kod), []).append((artis, isim, r))
    if onceki is None:
        # Servis yeni başladı: artış bilinmiyor. Son yarım saatte görülenler sürüyor olabilir.
        _HAFIZA["hata_seri"] = {k: 1 for k, l in grup.items()
                                if any(r["son"] and simdi - r["son"] <= timedelta(minutes=30) for _, _, r in l)}
        if grup:
            raise Atla("ilk tur: hataların sürüp sürmediği sonraki turda belli olur")
        return []
    _HAFIZA["hata_seri"] = {k: seri.get(k, 0) + 1 for k, l in grup.items() if max(a for a, _, _ in l) >= HATA_ARTIS}
    cikti = []
    for (lok, kod), n in sorted(_HAFIZA["hata_seri"].items()):
        if n < (1 if kod == "sertifika" else 2):
            continue
        _, _, neden, yer = next(x for x in HATA_NEDENLERI if x[1] == kod)
        suren = [(a, i, r) for a, i, r in grup[(lok, kod)] if a > 0]
        isler = sorted({i for _, i, _ in suren})
        ilk = min((r["ilk"] for _, _, r in suren if r["ilk"]), default=None)
        son = max((r for _, _, r in suren), key=lambda r: r["son"] or simdi.replace(year=2000))
        cikti.append(bulgu(
            "hata_tekrari", "%s:%s" % (lok, kod), "kritik" if kod == "sertifika" else "uyari", "Lokasyon eşitlemesi",
            "%s: %s, %s çalışmıyor" % (lok, neden, ", ".join(isler)),
            "lokasyon programları Synapse'e hatasız bağlanır",
            "%d hata (ilk %s, son %s): %s" % (sum(r["adet"] for _, _, r in suren), tr(ilk), tr(son["son"]),
                                              str(son.get("ornek") or son.get("sablon"))[:200]),
            tekrar_adimi="Lokasyonda cloud_sync.log; aynı saatte öteki lokasyonlarda da var mı",
            olasi_yer=yer, kanit={"neden": kod, "isler": isler, "son_turdaki_artis": sum(a for a, _, _ in suren)}))
    return cikti


def k_sertifika(o):
    fn = getattr(o.sunucu, "sertifika", None)
    if fn is None:
        raise Atla("sertifika okunamıyor")
    ortak = {"tekrar_adimi": "Tarayıcıda thapps.acibadem.com.tr → kilit simgesi → sertifika",
             "olasi_yer": "sunucunun sertifikası (BT / sistem yöneticisi)"}
    try:
        s = fn()
    except ssl.SSLCertVerificationError as e:
        return [bulgu("sertifika", "dogrulama", "kritik", "Güvenlik", "Sunucunun güvenlik sertifikası doğrulanamıyor",
                      "sertifika geçerli ve bilinen bir köke bağlı",
                      "%s — lokasyon programları da bağlanamayabilir" % (getattr(e, "verify_message", "") or e), **ortak)]
    except OSError as e:
        raise Atla("sunucuya bağlanılamadı: %s" % e)
    simdi, cikti = o.simdi(), []
    kalan = (s["bitis"] - simdi).total_seconds() / 86400
    if kalan <= SERTIFIKA_DIKKAT_GUN:
        cikti.append(bulgu(
            "sertifika", "bitis", "kritik" if kalan <= SERTIFIKA_KRITIK_GUN else "uyari", "Güvenlik",
            "Sunucunun güvenlik sertifikası %d gün sonra bitiyor" % kalan, "bitişten önce yenilenir",
            "bitiş: %s" % s["bitis"].strftime("%d.%m.%Y %H:%M"), **ortak))
    h = _HAFIZA.setdefault("sertifika", {"seri": s["seri"], "degisim": None})
    if h["seri"] != s["seri"]:
        h.update(seri=s["seri"], degisim=simdi)
    degisti = h["degisim"] and simdi - h["degisim"] <= timedelta(hours=SERTIFIKA_DEGISIM_SAAT)
    if degisti or simdi - s["baslangic"] <= timedelta(days=SERTIFIKA_YENI_GUN):
        cikti.append(bulgu(
            "sertifika", "degisti", "uyari" if degisti else "bilgi", "Güvenlik",
            "Sunucunun güvenlik sertifikası yenilendi, lokasyonların bağlantısını kontrol edin" if degisti
            else "Sunucunun güvenlik sertifikası yeni", "lokasyon programları yeni sertifikayla da bağlanır",
            "veren: %s, geçerlilik: %s – %s" % (s["veren"], s["baslangic"].strftime("%d.%m.%Y"),
                                                s["bitis"].strftime("%d.%m.%Y")), **ortak))
    return cikti


def k_surum(o):
    loklar = [l for l in o.oku("lokasyonlar?select=lokasyon_id,versiyon") if l.get("versiyon")]
    if len(loklar) < 2:
        raise Atla("karşılaştırılacak 2 lokasyon yok")
    surumler = {}
    for l in loklar:
        surumler.setdefault(str(l["versiyon"]), []).append(l["lokasyon_id"])
    if len(surumler) == 1:
        return []
    return [bulgu(
        "surum", "fark", "bilgi", "Yama kuyruğu", "Lokasyonlar farklı sürümde",
        "tüm lokasyonlar aynı sürümde", "; ".join("%s: %s" % (v, ", ".join(sorted(l)))
                                                  for v, l in sorted(surumler.items())),
        tekrar_adimi="Yönetim → Lokasyonlar", olasi_yer="yama yalnız bazı lokasyonlara gönderildi")]


def k_anahtarsiz_erisim(o):
    kod, _ = o.http(o.taban + "energy_data?select=lokasyon_id&limit=1", anahtarsiz=True, zaman_asimi=10)
    if kod in (401, 403):
        return []
    if kod is None:
        raise Atla("veritabanına ulaşılamadı")
    return [bulgu(
        "anahtarsiz_erisim", "energy_data", "kritik", "Güvenlik",
        "Veritabanı anahtarsız isteğe yanıt veriyor (HTTP %s)" % kod, "HTTP 401 (anahtarsız erişim kapalı)",
        "HTTP %s" % kod, tekrar_adimi="Anahtarsız: GET /synapse-db/rest/v1/energy_data",
        olasi_yer="PostgREST db-anon-role ayarı / nginx (yönetici)")]


def k_synapse_portal(o):
    _bas = time.monotonic()
    kod, neden = o.http(PORTAL_SAGLIK, anahtarsiz=True, zaman_asimi=15)
    sure = time.monotonic() - _bas
    if kod == 200:
        if sure > YANIT_DIKKAT_SN:
            return [bulgu(
                "synapse_portal", "yavas", "uyari", "Ana sayfa",
                "Synapse yavaş yanıt veriyor (%.1f sn)" % sure, "< %.0f sn" % YANIT_DIKKAT_SN, "%.1f sn" % sure,
                tekrar_adimi="Yönetim > Sunucu: işlemci yükü; canliizlemectl errors",
                olasi_yer="sunucu yükü (2 çekirdek) — sürerse Alp Bey'den çekirdek artırımı",
                kanit={"sure_sn": round(sure, 2)})]
        return []
    return [bulgu(
        "synapse_portal", "saglik", "kritik", "Ana sayfa",
        "Synapse portalı yanıt vermiyor (HTTP %s)" % kod, "HTTP 200", "%s %s" % (kod, str(neden)[:80]),
        tekrar_adimi="https://thapps.acibadem.com.tr/canliizleme/ adresini aç",
        olasi_yer="canliizleme.service (canliizlemectl status / errors)")]


def k_sunucu(o):
    s, cikti = o.sunucu, []
    try:
        kul, top, bos = s.disk()
        oran = kul / top * 100
        if oran >= DISK_DIKKAT:
            cikti.append(bulgu(
                "sunucu", "disk", "kritik" if oran >= DISK_KRITIK else "uyari", "Yerel sunucu",
                "Sunucu diski %%%d dolu" % oran, "< %%%d" % DISK_DIKKAT, "%.1f GB boş" % (bos / 1024 ** 3),
                olasi_yer="büyüyen loglar / yedekler (yönetici)"))
    except OSError:
        pass
    try:
        bos, top = s.bellek()
        if bos / top * 100 < BELLEK_DIKKAT_YUZDE:
            cikti.append(bulgu(
                "sunucu", "bellek", "uyari", "Yerel sunucu",
                "Sunucuda boş bellek %%%d" % (bos / top * 100), "≥ %%%d" % BELLEK_DIKKAT_YUZDE,
                "%d MB boş" % (bos // 1024), olasi_yer="bellek tüketen süreç (yönetici)"))
    except (OSError, KeyError, ValueError):
        pass
    try:
        yuk, cekirdek = s.yuk()
        oran = yuk / max(cekirdek, 1)
        if oran >= YUK_DIKKAT:
            cikti.append(bulgu(
                "sunucu", "islemci", "kritik" if oran >= YUK_KRITIK else "uyari", "Yerel sunucu",
                "Sunucu işlemci yükü yüksek (15 dk ort. %.2f, %d çekirdek)" % (yuk, cekirdek),
                "çekirdek başına < %.1f" % YUK_DIKKAT, "çekirdek başına %.2f" % oran,
                olasi_yer="Synapse kullanıcı sayısı / lokasyon sayısı arttı — sürerse Alp Bey'den çekirdek artırımı",
                kanit={"yuk15": round(yuk, 2), "cekirdek": cekirdek}))
    except Exception:
        pass
    for ad in SERVISLER:
        try:
            d = s.servis(ad)
        except Exception as e:
            d = "okunamadı: %s" % e
        if d != "active":
            cikti.append(bulgu(
                "sunucu", "servis:%s" % ad, "kritik", "Yerel sunucu",
                "%s servisi çalışmıyor (%s)" % (ad, d), "active", d,
                tekrar_adimi="canliizlemectl status / agent-status", olasi_yer="%s.service (yönetici)" % ad))
    yed = s.yedekler()
    if yed is not None:
        if not yed:
            cikti.append(bulgu("sunucu", "yedek", "bilgi", "Yerel sunucu", "Gece yedeği görülemedi",
                               "synapse_db_*.dump", "%s boş ya da okunamadı" % YEDEK_KLASORU,
                               olasi_yer="/opt/Backup/Backup_Synapse.sh (yönetici)"))
        else:
            saat = (o.simdi() - yed[0]["zaman"]).total_seconds() / 3600
            if saat > YEDEK_DIKKAT_SAAT:
                cikti.append(bulgu(
                    "sunucu", "yedek", "kritik" if saat > 2 * YEDEK_DIKKAT_SAAT else "uyari", "Yerel sunucu",
                    "Son gece yedeği %d saat önce" % saat, "her gece 01:30", yed[0]["ad"],
                    olasi_yer="/opt/Backup/Backup_Synapse.sh, cron (yönetici)"))
    return cikti


def k_enerji_aktarim(o):
    fn = getattr(o.sunucu, "enerji_aktarim", None)
    if fn is None:
        raise Atla("aktarım okunamıyor")
    liste = fn(o.simdi())
    if liste is None:
        raise Atla("aktarım klasörü yok")
    return [bulgu("enerji_aktarim", ayirt, onem, "Enerji aktarımı", baslik,
                  "her ayın 1'i 10:00'da önceki ayın tam dosyası", ayrinti,
                  tekrar_adimi="Ayarlar → 💾 Veri → Enerji aktarımı",
                  olasi_yer="canliizleme-agent (agent-logs) / lokasyonun günlük eşitlemesi")
            for ayirt, onem, baslik, ayrinti in liste]


EKRAN_BAYAT_SN = 3 * 60 * 60          # ekran_kontrol.BAYAT_SN ile aynı (saatte bir tur + pay)
EKRAN_OLASI_YER = {"ana": "merkez/app_merkez.py (ana ekran, Ayarlar)",
                   "detay": "merkez/pages/lokasyon_detay.py",
                   "ozet": "merkez/pages/ozet_karsilastirma.py",
                   "yonetim": "merkez/pages/yonetim.py"}
GRUP_BOLUM = {"ana": "Ana sayfa", "detay": "Lokasyon detayı", "ozet": "Özet karşılaştırma", "yonetim": "Yönetim"}


def _ekran(o, grup):
    fn = getattr(o.sunucu, "ekran_kontrol", None)
    s = fn() if fn else None
    if s is None:
        raise Atla("ekran turu bu süreçte çalışmıyor ya da ilk tur bekleniyor")
    yas = (o.simdi() - (zaman(s.get("zaman")) or o.simdi())).total_seconds()
    sorun = s.get("hata") or (yas > EKRAN_BAYAT_SN and "son ekran turu %d saat önce" % (yas // 3600))
    if sorun:
        if grup != "ana":
            raise Atla("ekran turu tamamlanamadı")
        return [bulgu("ekran_ana", "tur", "uyari", "Ekran kontrolü", "Ekran kontrolü tamamlanamadı",
                      "saatte bir tam tur", str(sorun)[:300],
                      tekrar_adimi="canliizlemectl agent-logs (Ekran kontrolü satırları)",
                      olasi_yer="merkez/ekran_kontrol.py / canliizleme-agent")]
    ekranlar = [e for e in s.get("ekranlar") or [] if e.get("grup") == grup]
    if not ekranlar:
        raise Atla("bu turda bu ekran çizilmedi")
    return [bulgu("ekran_" + grup, x["ayirt"], x["onem"], GRUP_BOLUM.get(grup, "Ekran"), x["baslik"],
                  "ekran hatasız çizilir, değerler dolu, düğmeler yerinde", x["bulunan"],
                  tekrar_adimi="Synapse'te '%s' ekranını aç" % e["ad"], olasi_yer=EKRAN_OLASI_YER.get(grup, ""),
                  kanit={"ekran": e["kod"], "tur": s.get("zaman")})
            for e in ekranlar for x in e.get("sorunlar") or []]


def k_ekran_ana(o):
    return _ekran(o, "ana")


def k_ekran_detay(o):
    return _ekran(o, "detay")


def k_ekran_ozet(o):
    return _ekran(o, "ozet")


def k_ekran_yonetim(o):
    return _ekran(o, "yonetim")


KONTROLLER = [
    ("lokasyon_baglanti", "Lokasyon bağlantısı", k_lokasyon_baglanti),
    ("gunluk_esitleme", "Lokasyon eşitlemesi", k_gunluk_esitleme),
    ("canli_sayac", "Canlı sayaçlar", k_canli_sayac),
    ("yama_kuyrugu", "Yama kuyruğu", k_yama_kuyrugu),
    ("komutlar", "Saha komutları", k_komutlar),
    ("ayar_degisikligi", "Lokasyon ayar değişiklikleri", k_ayar_degisikligi),
    ("hata_tekrari", "Lokasyon bağlantı hataları", k_hata_tekrari),
    ("sertifika", "Sunucu sertifikası", k_sertifika),
    ("surum", "Lokasyon sürümleri", k_surum),
    ("anahtarsiz_erisim", "Anahtarsız erişim", k_anahtarsiz_erisim),
    ("synapse_portal", "Synapse portalı", k_synapse_portal),
    ("sunucu", "Yerel sunucu", k_sunucu),
    ("enerji_aktarim", "Enerji aktarımı", k_enerji_aktarim),
    ("ekran_ana", "Ekran: ana sayfa ve Ayarlar", k_ekran_ana),
    ("ekran_detay", "Ekran: lokasyon detayları", k_ekran_detay),
    ("ekran_ozet", "Ekran: özet karşılaştırma", k_ekran_ozet),
    ("ekran_yonetim", "Ekran: Yönetim", k_ekran_yonetim),
]


# ══════════════════════════════════════════════════════════════════════════
# TUR — bulgu geçmişi veritabanındaki kendi satırlarından (diske yazılmaz)
# ══════════════════════════════════════════════════════════════════════════
def tur(o, kontroller=None):
    bas = time.monotonic()
    an = o.simdi().astimezone(timezone.utc).isoformat(timespec="seconds")
    sonuclar, bulunan, calisan = [], {}, set()
    for kod, ad, fn in (kontroller or KONTROLLER):
        try:
            liste = fn(o)
            calisan.add(kod)
            for b in liste:
                bulunan[b["anahtar"]] = b
            sonuclar.append({"kod": kod, "ad": ad, "durum": "sorun" if liste else "gecti",
                             "mesaj": (liste[0]["baslik"] + (" (+%d)" % (len(liste) - 1) if len(liste) > 1 else ""))
                             if liste else ""})
        except Atla as e:
            sonuclar.append({"kod": kod, "ad": ad, "durum": "atlandi", "mesaj": str(e)})
        except Exception as e:
            logger.exception("Synapse kontrol hatası: %s", kod)
            sonuclar.append({"kod": kod, "ad": ad, "durum": "hata", "mesaj": "%s: %s" % (type(e).__name__, e)})

    onceki = {r["anahtar"]: r for r in o.oku(
        "agent_bulgular?select=anahtar,kontrol,durum,ilk_gorulme,gorulme_sayisi,acilma_sayisi"
        "&lokasyon_id=eq.%s&agent=eq.%s" % (LOKASYON, AGENT))}
    yazilacak = []
    for anahtar, b in bulunan.items():
        r = onceki.get(anahtar)
        if r and r.get("durum") == "acik":
            ilk, gorulme, acilma = r.get("ilk_gorulme"), (r.get("gorulme_sayisi") or 1) + 1, r.get("acilma_sayisi") or 1
        else:
            ilk, gorulme, acilma = an, 1, ((r.get("acilma_sayisi") or 1) + 1) if r else 1
        yazilacak.append(dict(b, lokasyon_id=LOKASYON, agent=AGENT, durum="acik", ilk_gorulme=ilk,
                              son_gorulme=an, gorulme_sayisi=gorulme, acilma_sayisi=acilma, kapanma=None))
    hatalar = []
    if yazilacak:
        kod, m = o.http(o.taban + "agent_bulgular?on_conflict=lokasyon_id,agent,anahtar", "POST", yazilacak,
                        {"Prefer": "resolution=merge-duplicates,return=minimal"})
        if kod not in (200, 201, 204):
            hatalar.append("bulgu: %s %s" % (kod, str(m)[:100]))
    kapanan = [a for a, r in onceki.items()
               if r.get("durum") == "acik" and a not in bulunan and r.get("kontrol") in calisan]
    for a in kapanan:
        kod, m = o.http(o.taban + "agent_bulgular?lokasyon_id=eq.%s&agent=eq.%s&anahtar=eq.%s"
                        % (LOKASYON, AGENT, urllib.parse.quote(a, safe="")), "PATCH",
                        {"durum": "kapandi", "kapanma": an}, {"Prefer": "return=minimal"})
        if kod not in (200, 204):
            hatalar.append("kapanış: %s" % kod)
    ozet = {"toplam": len(sonuclar), "gecti": sum(s["durum"] == "gecti" for s in sonuclar),
            "sorun": sum(s["durum"] == "sorun" for s in sonuclar),
            "atlandi": sum(s["durum"] == "atlandi" for s in sonuclar),
            "hata": sum(s["durum"] == "hata" for s in sonuclar), "acik_bulgu": len(bulunan)}
    kod, m = o.http(o.taban + "agent_turlar?on_conflict=lokasyon_id,agent", "POST",
                    {"lokasyon_id": LOKASYON, "agent": AGENT, "tur_zamani": an,
                     "sure_sn": round(time.monotonic() - bas, 2), "surum": SURUM, "ozet": ozet,
                     "kontroller": sonuclar},
                    {"Prefer": "resolution=merge-duplicates,return=minimal"})
    if kod not in (200, 201, 204):
        hatalar.append("tur: %s %s" % (kod, str(m)[:100]))
    return {"zaman": an, "ozet": ozet, "kontroller": sonuclar, "bulgular": list(bulunan.values()),
            "kapananlar": kapanan, "gonderim": "gönderildi" if not hatalar else "; ".join(hatalar)}
