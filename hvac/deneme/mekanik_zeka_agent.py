# -*- coding: utf-8 -*-
"""
MEKANİK ZEKA AGENT'I — sürüm 1 (veri ve servis kontrolleri)
==========================================================

Mekanik Zeka'yı (main_portal.py, 8005 + ahu_collector analizi + oto-set) 7/24
kontrol eder. Enerji Portal Agent'ı ile AYNI çekirdeği kullanır (enerji_agent.py:
tur, bulgu ömrü, veritabanına gönderim, döngü); yalnızca kontrolleri farklıdır.
Watchdog'un yanında ayrı süreç olarak çalışır.

    python mekanik_zeka_agent.py          → sürekli (15 dk'da bir)
    python mekanik_zeka_agent.py --tek    → tek tur, sonucu yazdır, çık

KONTROLLER
  portal_api        8005 ve /api uçları yanıt veriyor mu (health, son analiz, talimat, grafik)
  giris_qr          giriş ekranı, /hvac, /enerji geçişleri (kod adı geriye uyum için korunur;
                    saha QR'ı 26.11.2026'da kaldırıldı)
  watchdog          agent'ı başlatan watchdog hâlâ çalışıyor mu
  bakim_karti       bakım kartları yükleniyor mu, durumları geçerli mi, tek kart açılıyor mu
  ayarlar           ayarlar okunuyor mu, her ayar izin verilen aralıkta mı, Chiller/FCU ayarları
  otomatik_analiz   AHU analizi Ayarlar'daki sıklıkta mı; analiz edilen santral sayısı
  dis_hava          analiz gerçek dış havayla mı yapıldı (20 °C varsayılan değil)
  ahu_veri          santrallerden veri geliyor mu ("Veri Alınamadı" oranı)
  sensor_mantigi    sensör arızalı satır OPTİMAL sayılıyor mu (kural motoru hatası)
  tutarsiz          son analizde çıkış denetimine (değişmez kurallar) uymayan "Tutarsız" satır var mı
  ort_skor          son analiz kaydına ortalama risk skoru (Ort_Skor) yazılmış mı (günlük rapor okur)
  donmus_ahu        AHU okumaları son 4 analizde birebir aynı mı (donmuş BACnet)
  talep_uretim      canlı talep/üretim grafiğinin verisi güncel mi
  oz_test           Mekanik Zeka öz testi (kurallar, eşik–talimat tutarlılığı) geçti mi
  oto_set           son gündüz/gece geçişi uygulandı mı (YALNIZCA İZLER)
  internet          lokasyon internete çıkabiliyor mu (bilgi; yedek yollar devrede)
  arayuz            (aşama 3) arayüzün yerel dosyaları açılıyor mu; her düğmenin işlevi tanımlı mı;
                    betiğin aradığı öğeler var mı; çağrılan /api uçları sunucuda var mı; GET uçları yanıt veriyor mu
  talimat_pdf       (aşama 3) talimat rehberi geliyor mu; PDF kütüphaneleri ve DejaVu yazı tipi yükleniyor mu
                    (portal_ekran.py; yalnız GET, kaydet / rapor üret uçlarına dokunulmaz)

SINIRLAR (sürüm 1)
  * SALT OKUR. Dosya yazmaz (kendi durum dosyası hariç), süreç başlatmaz.
  * KORUMA ALANI: oto_set ve bacnet_writer yalnızca İZLENİR; agent buraya dokunmaz,
    sorun her zaman insana iş emri olarak gelir. BACnet'e YAZMAZ.

KAPATMA: configs/mekanik_zeka_agent.json → {"aktif": false}
"""
import argparse
import csv
import json
import logging
import os
import pathlib
import sys
import urllib.parse
from datetime import datetime, timedelta

import enerji_agent as C          # ortak çekirdek
from enerji_agent import Atla, bulgu

MZ = {"agent": "mekanik_zeka", "ad": "Mekanik Zeka Agent'ı", "on": "mekanik_zeka_agent"}
try:                           # Mekanik Zeka portu: ayar/portlar.json (yoksa 8005)
    import portlar as _portlar
    PORTAL = _portlar.mekanik_zeka_url()
except Exception:
    PORTAL = "http://127.0.0.1:8005"

# Gecikme sınırı Ayarlar'daki analiz sıklığından bulunur (ANALIZ_PERIYOT_DK): 30 sn BACnet
# beklemesiyle analiz uzun sürebilir → iki tur + 30 dk pay aşılırsa uyarı, iki katı kritik
ANALIZ_PAY_DK = 30
VERI_YOK_ORAN = 0.20           # "Veri Alınamadı" santral oranı
VERI_YOK_EN_AZ = 3
DONMA_DOSYA = 4                # son kaç ham okuma karşılaştırılır
DONMA_ORAN = 0.95
DONMA_EN_AZ_NOKTA = 20
OTO_PAY_DK = 30                # geçiş saatinden sonra bu kadar içinde yazılmış olmalı
VARSAYILAN_OAT = 20.0

logger = logging.getLogger("mekanik_zeka_agent")


def _json_oku(o, *yol):
    p = o.yol(*yol)
    if not os.path.exists(p):
        raise Atla("%s yok" % "/".join(yol))
    from ahu_collector import json_oku            # analiz o anda yazılıyorsa kısa süre bekler
    return json_oku(p)


def _periyot_dk(o):
    try:
        import ahu_collector
        return ahu_collector.analiz_periyot_dk(o.yol("configs", "hvac_settings.json"))
    except Exception:
        return 120


def _dikkat_dk(o):
    return 2 * _periyot_dk(o) + ANALIZ_PAY_DK


def _gecikme_dk(o, dk):
    """Sıklık yeni düşürüldüyse süre ayarın kaydedildiği andan sayılır (kaydeder kaydetmez sahte uyarı çıkmasın)."""
    try:
        ayar = (o.simdi() - datetime.fromtimestamp(os.path.getmtime(o.yol("configs", "hvac_settings.json")))).total_seconds() / 60
        return min(dk, ayar) if ayar >= 0 else dk
    except OSError:
        return dk


def _zaman(m):
    try:
        z = datetime.fromisoformat(str(m).replace("Z", "+00:00"))
        return z.replace(tzinfo=None) if z.tzinfo is None else z.astimezone().replace(tzinfo=None)
    except (TypeError, ValueError):
        return None


def _analiz(o):
    d = _json_oku(o, "hvac_ahu_analiz_sonuclari.json")
    satirlar = ((d.get("sonuc") or {}).get("recs_table") or {}).get("rows") or []
    return d, [r for r in satirlar if r.get("Type") != "Ameliyathane"]     # santral kontrollerinin oranları bozulmasın


# ══════════════════════════════════════════════════════════════════════════
# KONTROLLER
# ══════════════════════════════════════════════════════════════════════════
def k_portal_api(o):
    uclar = ["/api/health", "/api/last_auto_analysis", "/api/instruction-guide", "/api/uretim_tuketim_gecmis"]
    hatali = []
    for uc in uclar:
        kod, neden = o.http(o.portal_url.rstrip("/") + uc, zaman_asimi=10)
        if kod != 200 and not (uc == "/api/last_auto_analysis" and kod == 404):
            hatali.append((uc, kod, neden))
    if hatali and hatali[0][0] == "/api/health":
        o.bekle(20)                                   # workflow: bir kez yeniden dene
        kod, neden = o.http(o.portal_url.rstrip("/") + "/api/health", zaman_asimi=10)
        if kod == 200:
            hatali = hatali[1:]
    if not hatali:
        return []
    kapali = hatali[0][0] == "/api/health"
    return [bulgu(
        "portal_api", "8005" if kapali else "uclar", "kritik" if kapali else "uyari", "Portal sağlığı",
        "Mekanik Zeka (%s) yanıt vermiyor" % C._port(o.portal_url) if kapali else
        "Mekanik Zeka'da %d API ucu hata veriyor" % len(hatali),
        "HTTP 200", "; ".join("%s → %s %s" % (u, k, str(n)[:60]) for u, k, n in hatali),
        denenen="20 sn sonra yeniden denedi (portalı yeniden başlatmadı)" if kapali else "—",
        tekrar_adimi="Lokasyon PC'sinde %s%s adresini aç" % (o.portal_url.rstrip("/"), hatali[0][0]),
        olasi_yer="main_portal.py süreci; watchdog penceresi" if kapali else "main_portal.py ilgili uç")]


def k_otomatik_analiz(o):
    d, satirlar = _analiz(o)
    z = _zaman(d.get("timestamp"))
    if z is None:
        raise Atla("analiz zamanı okunamadı")
    dk = (o.simdi() - z).total_seconds() / 60
    cikti = []
    if _gecikme_dk(o, dk) > _dikkat_dk(o):
        cikti.append(bulgu(
            "otomatik_analiz", "gecikti", "kritik" if _gecikme_dk(o, dk) > 2 * _dikkat_dk(o) else "uyari", "Otomatik analiz",
            "Otomatik AHU analizi %d dakikadır çalışmadı" % dk,
            "%d dakikada bir analiz (Ayarlar)" % _periyot_dk(o), "son analiz: %s" % z.strftime("%d.%m.%Y %H:%M"),
            tekrar_adimi="Mekanik Zeka → 'Son Otomatik Analizi Göster'; cloud_sync.log içinde 'HVAC AHU analizi'",
            olasi_yer="cloud_sync.py _heartbeat_loop (hvac_son_calisma.txt), ahu_collector.hvac_analiz_calistir"))
    if not d.get("ahu_sayisi") or not satirlar:
        cikti.append(bulgu(
            "otomatik_analiz", "bos", "kritik", "Otomatik analiz",
            "Son otomatik analizde hiç santral yok", "AHU konfigürasyonundaki santraller",
            "ahu_sayisi=%s, satır=%d" % (d.get("ahu_sayisi"), len(satirlar)),
            tekrar_adimi="Mekanik Zeka analiz tablosuna bak",
            olasi_yer="ahu_nokta_konfig.json / BACnet okuması (ahu_collector)"))
    return cikti


def k_dis_hava(o):
    d, _ = _analiz(o)
    try:
        oat = float(d.get("oat"))
    except (TypeError, ValueError):
        raise Atla("analizde dış hava yok")
    if abs(oat - VARSAYILAN_OAT) > 1e-9:
        return []
    return [bulgu(
        "dis_hava", "varsayilan", "uyari", "Analiz parametreleri",
        "Analiz dış hava yerine varsayılan 20 °C ile yapıldı",
        "gerçek dış hava (internet, BACnet sensörü ya da Synapse)", "20,0 °C (varsayılan)",
        tekrar_adimi="Mekanik Zeka → Analiz Parametreleri → Dış Hava Sıcaklığı",
        olasi_yer="ahu_collector._oat_yedek: internet, BACnet 'DIS HAVA' noktası ve Synapse hava_gunluk "
                  "üçü de alınamadı")]


def k_ahu_veri(o):
    _, satirlar = _analiz(o)
    if not satirlar:
        raise Atla("analiz satırı yok")
    yok = [r.get("Location") or r.get("Mahal") or "?" for r in satirlar if r.get("Rule") == "SKIP_VERI_YOK"]
    if len(yok) < VERI_YOK_EN_AZ or len(yok) / len(satirlar) < VERI_YOK_ORAN:
        return []
    return [bulgu(
        "ahu_veri", "veri_yok", "uyari", "BACnet okuma",
        "%d / %d santralden veri alınamıyor" % (len(yok), len(satirlar)),
        "santrallerin çoğundan BACnet verisi", ", ".join(yok[:8]) + ("…" if len(yok) > 8 else ""),
        tekrar_adimi="Mekanik Zeka → Analiz Dışı filtresi → 'Veri Alınamadı'",
        olasi_yer="BACnet gateway / ağ / ahu_nokta_konfig.json adresleri", kanit={"santraller": yok})]


def k_sensor_mantigi(o):
    _, satirlar = _analiz(o)
    if not satirlar:
        raise Atla("analiz satırı yok")
    # Sensör arızası iki yoldan gelir: ön koşul kapısı → ANALIZ_DISI; bakım kartında
    # FAULTY sensör (MZ-9) → SENSOR_FAULT (analiz kısıtlı sürer, önem UYARI). İkisi de
    # doğrudur; hata, satırın OPTIMAL görünmesi ya da başka bir durumla analize girmesidir.
    hatali = [r for r in satirlar
              if (r.get("SAT Status") == "SENSOR_FAULT" or "Sensör Arızası" in str(r.get("Action", "")))
              and (r.get("Status") not in ("ANALIZ_DISI", "SENSOR_FAULT") or r.get("Severity") == "OPTIMAL")]
    if not hatali:
        return []
    return [bulgu(
        "sensor_mantigi", "optimal", "kritik", "Kural motoru",
        "Sensör arızalı %d santral analiz dışına düşmüyor / optimal sayılıyor" % len(hatali),
        "sensör arızası → Analiz Dışı ya da Sensör Arızalı (kısıtlı), önem OPTİMAL değil",
        "; ".join("%s: %s / %s" % (r.get("Location"), r.get("Status"), r.get("Severity")) for r in hatali[:4]),
        tekrar_adimi="Mekanik Zeka → Analiz Dışı filtresi; ilgili santral satırı",
        olasi_yer="main_portal.py analiz kapısı (ANALIZ_DISI ataması), kural_denetim.py")]


def k_tutarsiz(o):
    # Çıkış denetimi (kural_denetim.py) her satırı değişmez kurallardan geçirir; uymayan satır
    # sonucu değiştirilmeden "Tutarsız" işaretlenir. Kural mantığı Excel'den geldiği için
    # (Koşullar sayfası, 22.12.2026) gerçek veride çıkan çelişki burada görünür.
    _, satirlar = _analiz(o)
    if not satirlar:
        raise Atla("analiz satırı yok")
    if not any("Denetim" in r for r in satirlar):
        raise Atla("analiz sonucunda denetim alanı yok (eski sürüm)")
    tutarsiz = [r for r in satirlar if str(r.get("Denetim") or "").strip()]
    if not tutarsiz:
        return []
    kodlar = sorted({p.split(":")[0].strip() for r in tutarsiz for p in str(r["Denetim"]).split(" | ") if p.strip()})
    return [bulgu(
        "tutarsiz", "satir", "uyari", "Kural motoru",
        "Son analizde %d santral sonucu değişmez kurallara uymuyor (Tutarsız)" % len(tutarsiz),
        "her sonuç çıkış denetiminden geçer", "; ".join(
            "%s: %s" % (r.get("Name") or r.get("Location") or "?", str(r["Denetim"])[:120]) for r in tutarsiz[:4]),
        tekrar_adimi="Mekanik Zeka → Tutarsız filtresi",
        olasi_yer="kural Excel'i Koşullar sayfası / kosul_motoru.py / ahu_oncelik.py; denetim kodları: %s"
                  % ", ".join(kodlar[:8]),
        kanit={"santraller": [r.get("Name") for r in tutarsiz][:30], "kodlar": kodlar})]


def _kayit_kodu_zamani():
    """Ort_Skor'u yazan kodun kurulduğu an: ondan önce yazılmış satırda sütun boş olur (hata değil)."""
    try:
        return datetime.fromtimestamp(os.path.getmtime(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), "monthly_report", "hvac_history.py")))
    except OSError:
        return None


def k_ort_skor(o):
    yol = o.yol("hvac_analysis_history.csv")
    if not os.path.exists(yol):
        raise Atla("analiz geçmişi yok")
    with open(yol, newline="", encoding="utf-8-sig") as f:
        okuyucu = csv.DictReader(f)
        son = None
        for son in okuyucu:
            pass
        sutunlar = okuyucu.fieldnames or []
    if son is None:
        raise Atla("analiz geçmişi boş")
    zaman = _zaman(son.get("Analiz_Zamani"))
    kurulum = _kayit_kodu_zamani()
    if zaman is not None and kurulum is not None and zaman < kurulum:
        raise Atla("son kayıt, Ort_Skor'u yazan koddan önce")
    if "Ort_Skor" in sutunlar and str(son.get("Ort_Skor") or "").strip():
        return []
    try:
        analiz = int(float(son.get("Kritik_Sorun_Adet") or 0)) + int(float(son.get("Uyari_Adet") or 0)) \
            + int(float(son.get("Optimal_Adet") or 0))
    except ValueError:
        analiz = 0
    if analiz == 0:
        return []                       # analiz edilen santral yoksa ortalama da yoktur
    return [bulgu(
        "ort_skor", "bos", "uyari", "Raporlar",
        "Son analiz kaydına ortalama risk skoru yazılmamış",
        "her analizde Ort_Skor sütunu dolu (günlük rapor buradan okur)",
        "%s: %s" % (son.get("Analiz_Zamani") or "?", "sütun yok" if "Ort_Skor" not in sutunlar else "boş"),
        tekrar_adimi="hvac_analysis_history.csv son satır, Ort_Skor sütunu",
        olasi_yer="monthly_report/hvac_history.py (ortalama_skor / kayıt)")]


def k_donmus_ahu(o):
    klasor = o.yol("ahu_okuma_gecmis")
    if not os.path.isdir(klasor):
        raise Atla("ahu_okuma_gecmis yok")
    dosyalar = sorted(f for f in os.listdir(klasor) if f.startswith("ahu_bacnet_") and f.endswith(".csv"))
    # 5 dk'lık analizde ardışık okumalar birbirine çok yakın: en az 10 dk arayla seçilir
    adim = max(1, -(-10 // _periyot_dk(o)))
    dosyalar = dosyalar[::-1][::adim][:DONMA_DOSYA][::-1]
    if len(dosyalar) < DONMA_DOSYA:
        raise Atla("karşılaştırılacak %d okuma yok" % DONMA_DOSYA)
    okumalar = []
    for f in dosyalar:
        with open(os.path.join(klasor, f), newline="", encoding="utf-8") as fh:
            okumalar.append({(r.get("AHU_Adi"), r.get("Nokta_Tipi")): r.get("Deger")
                             for r in csv.DictReader(fh) if (r.get("Deger") or "").strip() not in ("", "None")})
    ortak = set(okumalar[0]).intersection(*okumalar[1:])
    if len(ortak) < DONMA_EN_AZ_NOKTA:
        raise Atla("karşılaştırılacak nokta az (%d)" % len(ortak))
    ayni = [k for k in ortak if len({ok[k] for ok in okumalar}) == 1]
    oran = len(ayni) / len(ortak)
    if oran < DONMA_ORAN:
        return []
    return [bulgu(
        "donmus_ahu", "son_okumalar", "kritik", "BACnet okuma",
        "AHU okumaları donmuş: son %d okumada noktaların %%%d'i birebir aynı" % (DONMA_DOSYA, oran * 100),
        "okumalar her analizde değişir", "%d / %d nokta aynı (%s → %s)"
        % (len(ayni), len(ortak), dosyalar[0][11:24], dosyalar[-1][11:24]),
        tekrar_adimi="ahu_okuma_gecmis klasöründeki son dosyaları karşılaştır",
        olasi_yer="BACnet gateway yanıtı / ahu_collector okuma önbelleği")]


def k_talep_uretim(o):
    g = _json_oku(o, "configs", "uretim_tuketim_gecmis.json")
    if not g:
        raise Atla("grafik geçmişi boş")
    z = _zaman(g[-1].get("timestamp"))
    if z is None:
        raise Atla("grafik zamanı okunamadı")
    dk = (o.simdi() - z).total_seconds() / 60
    if _gecikme_dk(o, dk) <= _dikkat_dk(o):
        return []
    return [bulgu(
        "talep_uretim", "bayat", "uyari", "Talep / üretim grafiği",
        "Canlı talep/üretim grafiği %d dakikadır güncellenmiyor" % dk,
        "her analizde (%d dk) yeni nokta" % _periyot_dk(o), "son nokta: %s" % z.strftime("%d.%m.%Y %H:%M"),
        tekrar_adimi="Mekanik Zeka → Üretilen / Talep Edilen Soğutma grafiği",
        olasi_yer="ahu_collector.gecmis_kaydet (analiz çalışmıyor olabilir)")]


def k_oz_test(o):
    d = _json_oku(o, "configs", "oz_test_sonuc.json")
    if d.get("durum") == "GECTI":
        # Lokasyona özgü eşik normaldir: yalnız BİLGİ (alarm değil)
        fark = d.get("ayar_farki") or []
        if not fark:
            return []
        return [bulgu(
            "oz_test", "ayar_farki", "bilgi", "Kurallar ve talimatlar",
            "Lokasyonda değiştirilen kural ayarları var (%d)" % len(fark),
            "kod varsayılan eşikleri",
            ", ".join("%s %s→%s" % (a.get("ad"), a.get("varsayilan"), a.get("lokasyon")) for a in fark[:6]),
            tekrar_adimi="Mekanik Zeka → Ayarlar",
            olasi_yer="configs/hvac_settings.json (lokasyon ayarı; değiştirilmesi gerekmez)",
            kanit={"ayar_farki": fark[:30]})]
    kalan = d.get("kalan_dosyalar") or [t.get("dosya") for t in d.get("testler", []) if t.get("durum") != "GECTI"]
    return [bulgu(
        "oz_test", "kaldi", "kritik", "Kurallar ve talimatlar",
        "Mekanik Zeka öz testi kaldı (%s/%s)" % (d.get("gecen", "?"), d.get("toplam", "?")),
        "bütün kural / eşik / talimat testleri geçer", "kalan: %s" % (", ".join(map(str, kalan[:6])) or "?"),
        tekrar_adimi="Lokasyon PC'sinde: python oz_test.py",
        olasi_yer="kalan test dosyasının denetlediği kural (main_portal.py / kural_denetim.py)",
        kanit={"kalan": kalan})]


def _oto_kural(o):
    """Synapse'teki oto-set kuralı (lokasyona özel anahtar varsa o). (aktif, gündüz, gece) ya da None."""
    if not o.bulut:
        return None
    kod, metin = o.http("%s/rest/v1/ayarlar?key=like.oto_*&select=key,value" % o.bulut["url"],
                        basliklar=C._bulut_baslik(o), zaman_asimi=15)
    if kod != 200:
        return None
    ayar = {r.get("key"): r.get("value") for r in json.loads(metin)}
    lok = o.bulut["lokasyon_id"]

    def al(k):
        return ayar.get("%s_%s" % (k, lok), ayar.get(k))
    try:
        return (str(al("oto_set_aktif")).strip().lower() == "true",
                int(float(al("oto_gunduz_saat"))), int(float(al("oto_gece_saat"))))
    except (TypeError, ValueError):
        return None


def k_oto_set(o):
    kural = _oto_kural(o)
    if kural is None:
        raise Atla("oto-set kuralı okunamadı (Synapse)")
    aktif, gunduz, gece = kural
    if not aktif:
        raise Atla("oto-set kapalı (merkez ayarı)")
    d = _json_oku(o, "configs", "oto_set_durum.json")
    simdi = o.simdi()
    # Son geçiş anı: bugünün ve dünün gündüz/gece saatlerinden, şimdiden pay kadar önce olan en yenisi
    adaylar = []
    for g in (0, 1):
        gun = (simdi - timedelta(days=g)).replace(minute=0, second=0, microsecond=0)
        adaylar += [(gun.replace(hour=gunduz), "gündüz"), (gun.replace(hour=gece), "gece")]
    gecmis = [a for a in adaylar if a[0] <= simdi - timedelta(minutes=OTO_PAY_DK)]
    if not gecmis:
        return []
    son_gecis, donem = max(gecmis)
    yazim = _zaman(d.get("zaman"))
    if yazim is not None and yazim >= son_gecis - timedelta(minutes=5):
        return []
    return [bulgu(
        "oto_set", "gecis", "kritik", "Koruma alanı · oto-set",
        "Oto-set son geçişi uygulamadı (%s %s)" % (son_gecis.strftime("%d.%m %H:%M"), donem),
        "%s geçişinde setler yazılır" % son_gecis.strftime("%d.%m %H:%M"),
        "son set yazımı: %s · kayıtlı dönem: %s"
        % (yazim.strftime("%d.%m.%Y %H:%M") if yazim else "hiç", d.get("donem", "?")),
        denenen="yalnızca izler (koruma alanı: agent oto-set'e dokunmaz)",
        tekrar_adimi="cloud_sync.log içinde 'oto_set' satırları (ör. 'tahmin alınamadı, geçiş ertelendi')",
        olasi_yer="oto_set.tahmin_al (internet yoksa geçiş ertelenir), oto_set kuralı; DÜZELTME İNSAN ONAYIYLA")]


def k_internet(o):
    kod, neden = o.http("https://api.open-meteo.com/v1/forecast?latitude=41&longitude=29"
                        "&current=temperature_2m&forecast_days=1", zaman_asimi=6)
    if kod == 200:
        return []
    return [bulgu(
        "internet", "yok", "bilgi", "Ağ",
        "Lokasyon internete çıkamıyor (yedek yollar devrede)", "Open-Meteo yanıt verir",
        "yanıt: %s %s" % (kod, str(neden)[:80]),
        tekrar_adimi="Lokasyon PC'sinde tarayıcıda https://api.open-meteo.com adresini aç",
        olasi_yer="hastane ağı / güvenlik duvarı; hava, dış hava ve sayfa kaynakları yedek yollardan geliyor")]


def _json(o, uc):
    """8005'ten JSON okur: (kod, veri | None)."""
    kod, metin = o.http(o.portal_url.rstrip("/") + uc, zaman_asimi=10)
    if kod != 200:
        return kod, None
    try:
        return kod, json.loads(metin)
    except ValueError:
        return kod, None


def k_giris(o):
    """Portal giriş ekranı ve HVAC / Enerji geçişleri açılıyor mu.
    (Yönlendirmeler izlenir: /hvac → arayüz, /enerji → 8501.) Saha QR bağlantısı
    (/bakim/…, /api/qr-config) 26.11.2026'da kaldırıldı; kod adı "giris_qr" Synapse'teki
    geçmiş kayıtlarla uyum için aynı kalır."""
    taban = o.portal_url.rstrip("/")
    kod, metin = o.http(taban + "/", zaman_asimi=10)
    if kod is None:
        raise Atla("Mekanik Zeka yanıt vermiyor (portal_api kontrolüne bakın)")
    sorun = []
    if kod != 200:
        sorun.append("giriş ekranı (/) → HTTP %s" % kod)
    elif "/hvac" not in metin or "/enerji" not in metin:
        sorun.append("giriş ekranında HVAC / Enerji bağlantısı yok")
    for uc, ad in (("/hvac", "HVAC arayüzü"), ("/enerji", "Enerji portalına geçiş")):
        k, m = o.http(taban + uc, zaman_asimi=15)
        if k != 200:
            sorun.append("%s (%s) → HTTP %s %s" % (ad, uc, k, str(m)[:40] if k is None else ""))
    if not sorun:
        return []
    return [bulgu(
        "giris_qr", "giris", "uyari", "Giriş ekranı",
        "Giriş ekranında %d sorun" % len(sorun), "giriş ekranı, /hvac, /enerji açılır",
        "; ".join(sorun),
        tekrar_adimi="Lokasyon PC'sinde " + o.portal_url.rstrip("/") + "/ aç, HVAC ve Enerji düğmelerine bas",
        olasi_yer="main_portal.py portal_home / hvac_entry / enerji_entry")]


def _surec_canli(pid):
    """Windows'ta süreç yaşıyor mu (OpenProcess + WaitForSingleObject); diğerlerinde os.kill(pid, 0)."""
    if os.name == "nt":
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x00100000 | 0x1000, False, pid)     # SYNCHRONIZE | QUERY_LIMITED
        if not h:
            return False
        try:
            return k32.WaitForSingleObject(h, 0) == 0x102          # WAIT_TIMEOUT → çalışıyor
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def k_watchdog(o):
    """Bu agent'ı watchdog başlatır; watchdog'un kendisi hâlâ ayakta mı (ölürse portallar
    düştüğünde kimse yeniden başlatmaz). Agent elle başlatıldıysa atlanır."""
    if os.environ.get("HVAC_WATCHDOG") != "1" and not getattr(o, "watchdog_pid", None):
        raise Atla("agent watchdog'dan başlatılmamış (elle çalıştırma)")
    pid = getattr(o, "watchdog_pid", None) or os.getppid()
    canli = getattr(o, "surec_canli", None) or _surec_canli
    if canli(pid):
        return []
    return [bulgu(
        "watchdog", "surec", "kritik", "Watchdog",
        "Watchdog çalışmıyor (PID %s)" % pid, "portal_watchdog.py çalışır, düşen portalı yeniden başlatır",
        "watchdog süreci yok; portallar düşerse kendiliğinden kalkmaz",
        tekrar_adimi="Lokasyon PC'sinde watchdog penceresi açık mı; görev yöneticisinde python portal_watchdog.py",
        olasi_yer="watchdog penceresi kapatıldı ya da çöktü (BASLAT.bat ile yeniden başlatın)")]


def k_bakim_karti(o):
    kod, d = _json(o, "/api/maintenance")
    if kod is None:
        raise Atla("Mekanik Zeka yanıt vermiyor (portal_api kontrolüne bakın)")
    if kod != 200 or not (d or {}).get("success"):
        return [bulgu("bakim_karti", "api", "uyari", "Bakım kartları", "Bakım kartları yüklenemiyor",
                      "/api/maintenance → success", "HTTP %s" % kod,
                      tekrar_adimi="Mekanik Zeka → Bakım Kartları",
                      olasi_yer="main_portal.py load_maintenance_cards (bakım kartı JSON dosyası bozuk olabilir)")]
    kartlar = (d.get("data") or {}).get("cards") or {}
    gecerli, bilesen = set(d.get("statuses") or []), d.get("components") or []
    bozuk = ["%s/%s=%s" % (c, b, (k or {}).get(b)) for c, k in sorted(kartlar.items()) for b in bilesen
             if (k or {}).get(b) is not None and (k or {}).get(b) not in gecerli]
    cikti = []
    if bozuk:
        cikti.append(bulgu(
            "bakim_karti", "durum", "uyari", "Bakım kartları",
            "%d bakım kartı alanında geçersiz durum" % len(bozuk), "durum: " + "/".join(sorted(gecerli)),
            ", ".join(bozuk[:6]), tekrar_adimi="Mekanik Zeka → Bakım Kartları",
            olasi_yer="bakım kartı JSON dosyası elle düzenlenmiş ya da eski biçimde"))
    if kartlar:
        ilk = sorted(kartlar)[0]
        k, tek = _json(o, "/api/maintenance/" + urllib.parse.quote(ilk, safe=""))
        if k != 200 or not (tek or {}).get("success"):
            cikti.append(bulgu(
                "bakim_karti", "tek", "uyari", "Bakım kartları", "Tek cihazın bakım kartı açılmıyor (%s)" % ilk,
                "HTTP 200", "HTTP %s" % k, tekrar_adimi="Mekanik Zeka → Bakım Kartları → %s" % ilk,
                olasi_yer="main_portal.py get_equipment_maintenance"))
    return cikti


def k_ayarlar(o):
    kod, d = _json(o, "/api/settings")
    if kod is None:
        raise Atla("Mekanik Zeka yanıt vermiyor (portal_api kontrolüne bakın)")
    cikti = []
    if kod != 200 or not (d or {}).get("success"):
        cikti.append(bulgu("ayarlar", "api", "uyari", "Ayarlar", "Mekanik Zeka ayarları okunamıyor",
                           "/api/settings → success", "HTTP %s" % kod, tekrar_adimi="Mekanik Zeka → Ayarlar",
                           olasi_yer="main_portal.py get_settings / ayar dosyası"))
    else:
        disari = []
        for ad, (alt, ust) in sorted((d.get("limits") or {}).items()):
            v = (d.get("settings") or {}).get(ad)
            if isinstance(v, (int, float)) and not alt <= v <= ust:
                disari.append("%s=%s (%s–%s)" % (ad, v, alt, ust))
        if disari:
            cikti.append(bulgu(
                "ayarlar", "sinir", "uyari", "Ayarlar", "%d Mekanik Zeka ayarı izin verilen aralık dışında" % len(disari),
                "her ayar CONFIG_LIMITS içinde", ", ".join(disari[:6]),
                tekrar_adimi="Mekanik Zeka → Ayarlar (bu değerle Kaydet reddedilir)",
                olasi_yer="ayar dosyası elle düzenlenmiş ya da sınırlar sonradan daraltılmış"))
    try:                                   # BACnet nokta dosyasının iki kopyası ayrışmış mı (N2)
        import ayar_yollari
        if ayar_yollari.nokta_konfig_ayrisik(o.dizin):
            gecerli = os.path.relpath(ayar_yollari.nokta_konfig_yolu(o.dizin), o.dizin)
            cikti.append(bulgu(
                "ayarlar", "nokta_kopya", "bilgi", "Ayarlar", "BACnet nokta dosyasının iki kopyası farklı",
                "tek nokta dosyası", "geçerli olan (en son düzenlenen): %s" % gecerli,
                tekrar_adimi="ahu_nokta_konfig.json ile configs/ahu_nokta_konfig.json'u karşılaştır",
                olasi_yer="eski kopya elle düzenlenmiş olabilir; programlar en son düzenleneni kullanır"))
    except ImportError:
        pass
    kod, d = _json(o, "/api/chiller_fcu_ayarlari")
    if kod != 200 or not (d or {}).get("success"):
        cikti.append(bulgu("ayarlar", "chiller_fcu", "uyari", "Ayarlar", "Chiller/FCU kapasite ayarları okunamıyor",
                           "/api/chiller_fcu_ayarlari → success", "HTTP %s" % kod,
                           tekrar_adimi="Mekanik Zeka → Ayarlar → Chiller/FCU",
                           olasi_yer="main_portal.py get_chiller_fcu_ayarlari"))
    return cikti


# ══════════════════════════════════════════════════════════════════════════
# AŞAMA 3 — ARAYÜZ (tarayıcısız; yalnız GET, hiçbir şey kaydedilmez / üretilmez)
# ══════════════════════════════════════════════════════════════════════════
def _sayfa(o):
    """(index.html metni, yerel betiklerin metni, {yerel dosya: (kod, bayt)}) — 8005 üzerinden."""
    import portal_ekran as P
    taban = o.portal_url.rstrip("/")
    kod, sayfa = o.http(taban + "/static/index.html", zaman_asimi=15)
    if kod is None:
        raise Atla("Mekanik Zeka yanıt vermiyor (portal_api kontrolüne bakın)")
    if kod != 200 or not sayfa:
        return kod, None, "", {}
    betik, kaynak = [], {}
    for k in P.yerel_kaynaklar(sayfa):
        yol = k if k.startswith("/") else "/static/" + k.lstrip("./")
        kk, metin = o.http(taban + yol.split("?")[0], zaman_asimi=20)
        kaynak[yol] = (kk, len(metin or ""))
        if kk == 200 and yol.endswith(".js") and "vendor/" not in yol and len(metin or "") < 3_000_000:
            betik.append(metin)
    return kod, sayfa, "\n".join(betik), kaynak


def k_arayuz(o):
    """Mekanik Zeka arayüzünün düğmeleri, öğeleri, yerel dosyaları ve API uçları."""
    import portal_ekran as P
    kod, sayfa, betik, kaynak = _sayfa(o)
    taban = o.portal_url.rstrip("/")
    if sayfa is None:
        return [bulgu("arayuz", "sayfa", "kritik", "Arayüz", "Mekanik Zeka arayüzü açılmıyor",
                      "/static/index.html → HTTP 200", "HTTP %s" % kod,
                      tekrar_adimi="Lokasyon PC'sinde %s/hvac aç" % taban,
                      olasi_yer="static/index.html eksik (main_portal.py başlangıçta kopyalar)")]
    cikti = []
    acilmayan = ["%s → %s" % (y, k) for y, (k, _) in sorted(kaynak.items()) if k != 200]
    if acilmayan:
        cikti.append(bulgu("arayuz", "dosya", "uyari", "Arayüz",
                           "Arayüzün %d yerel dosyası açılmıyor" % len(acilmayan),
                           "sayfanın yüklediği her yerel dosya HTTP 200", ", ".join(acilmayan[:8]),
                           tekrar_adimi="Tarayıcıda F12 → Ağ sekmesi, kırmızı satırlar",
                           olasi_yer="static/ klasörü (yama eksik dosya bırakmış olabilir)"))
    try:
        rota = P.rotalar(pathlib.Path(o.yol("main_portal.py")).read_text(encoding="utf-8"))
    except OSError:
        rota = []
    sorun, _ = P.arayuz_denetle(sayfa, betik, rota) if rota else (
        [s for s in P.arayuz_denetle(sayfa, betik, [("GET", "/")])[0] if s[0] != "uc_yok"], [])
    yer = {"islev_yok": "static/index.html (onclick'teki işlev adı betikte yok / yeniden adlandırılmış)",
           "oge_yok": "static/index.html (getElementById ile aranan id sayfada yok)",
           "uc_yok": "static/index.html ↔ main_portal.py (arayüzün çağırdığı uç sunucuda tanımlı değil)"}
    for ayirt, onem, baslik, bulunan in sorun:
        cikti.append(bulgu("arayuz", ayirt, onem, "Arayüz", baslik, "eksik yok", bulunan,
                           denenen="sayfa ve betikler tarayıcısız incelendi",
                           tekrar_adimi="Mekanik Zeka arayüzünde ilgili düğme; F12 → Konsol hatası",
                           olasi_yer=yer.get(ayirt, "static/index.html")))
    yanitsiz = []
    for uc in P.okuma_uclari(rota):
        k, _ = o.http(taban + uc, zaman_asimi=20)
        if k != 200 and not (k == 404 and uc in P.OKUMA_404_OLAGAN):
            yanitsiz.append("%s → %s" % (uc, k))
    if yanitsiz:
        cikti.append(bulgu("arayuz", "okuma_ucu", "uyari", "Arayüz",
                           "%d okuma ucu yanıt vermiyor" % len(yanitsiz), "her GET ucu HTTP 200",
                           ", ".join(yanitsiz[:8]), denenen="yalnız GET çağrıldı",
                           tekrar_adimi="Tarayıcıda %s<uç> aç" % taban, olasi_yer="main_portal.py ilgili uç"))
    return cikti


def k_talimat_pdf(o):
    """Talimat penceresinin verisi ve PDF üretiminin kütüphaneleri / Türkçe yazı tipi."""
    import portal_ekran as P
    kod, sayfa, _, kaynak = _sayfa(o)
    if sayfa is None:
        raise Atla("arayüz açılmıyor (arayuz kontrolüne bakın)")
    rk, rehber = _json(o, "/api/instruction-guide")
    return [bulgu("talimat_pdf", ayirt, onem, "Talimat ve PDF", baslik, "talimat dolu, PDF Türkçe yazı tipiyle",
                  bulunan, tekrar_adimi="Mekanik Zeka → Talimat penceresi → PDF indir (Türkçe harfler doğru mu)",
                  olasi_yer="main_portal.py INSTRUCTION_GUIDE / static/vendor, fonts_dejavu_b64.js")
            for ayirt, onem, baslik, bulunan in P.talimat_pdf_denetle(sayfa, rk, rehber, kaynak)]


KONTROLLER = [
    ("portal_api", "API uçları (8005)", k_portal_api),
    ("giris_qr", "Giriş ekranı", k_giris),
    ("watchdog", "Watchdog", k_watchdog),
    ("bakim_karti", "Bakım kartları", k_bakim_karti),
    ("ayarlar", "Ayarlar", k_ayarlar),
    ("otomatik_analiz", "Otomatik analiz", k_otomatik_analiz),
    ("dis_hava", "Dış hava kaynağı", k_dis_hava),
    ("ahu_veri", "AHU verisi", k_ahu_veri),
    ("sensor_mantigi", "Sensör arızası mantığı", k_sensor_mantigi),
    ("tutarsiz", "Tutarsız sonuçlar", k_tutarsiz),
    ("ort_skor", "Ortalama skor kaydı", k_ort_skor),
    ("donmus_ahu", "Donmuş AHU okuması", k_donmus_ahu),
    ("talep_uretim", "Talep / üretim grafiği", k_talep_uretim),
    ("oz_test", "Öz test", k_oz_test),
    ("oto_set", "Oto-set geçişi", k_oto_set),
    ("internet", "İnternet erişimi", k_internet),
    ("arayuz", "Arayüz düğmeleri ve uçları", k_arayuz),
    ("talimat_pdf", "Talimat ve PDF", k_talimat_pdf),
]


def ortam(**ek):
    return C.Ortam(kim=MZ, portal_url=PORTAL, **ek)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [MZ-AGENT] %(message)s")
    p = argparse.ArgumentParser(description=MZ["ad"])
    p.add_argument("--tek", action="store_true", help="tek tur çalıştır ve sonucu yazdır")
    if p.parse_args().tek:
        logging.getLogger().setLevel(logging.WARNING)
        C.yazdir(C.tur(ortam(), KONTROLLER), MZ["ad"])
    else:
        C.dongu(MZ, KONTROLLER, {"portal_url": PORTAL})
