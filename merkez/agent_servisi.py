# -*- coding: utf-8 -*-
"""
AGENT SERVİSİ — üst agent + hava besleyici, Synapse'ten BAĞIMSIZ süreç (thapps)
==============================================================================

Yönetici systemd servisi olarak kurar (belgeler/sunucu_talepleri/UST_AGENT_SERVIS_TALEBI.md):

    WorkingDirectory=/opt/canliizleme_app/merkez
    EnvironmentFile=/etc/canliizleme/ust_agent.env     # SYNAPSE_URL, SYNAPSE_AGENT_KEY
                                                       # (isteğe bağlı: SMTP_HOST, EPOSTA_GONDEREN, EPOSTA_BILDIRIM)
    ExecStart=/opt/canliizleme_app/venv/bin/python agent_servisi.py

Yedi iş parçacığı çalıştırır:
  * üst agent (ust_agent.py)        her 120 sn: bulgu → iş emri, takip, kapatma
  * Synapse agent'ı (synapse_agent.py) her 15 dk: merkez ve lokasyonların genel durumu
  * aylık rapor agent'ı (aylik_rapor_agent.py) her 10 dk: lokasyonların gönderdiği birleşik rapor →
    sorunlar, önceki aya göre takip ve lokasyon özeti (iş emri açmaz)
  * hava besleyici (hava_besleyici.py) her 3 saat: lokasyonların günlük havası
  * enerji aktarımı (enerji_aktarim.py) her 30 dk: ayın 1'i 10:00'da önceki ayın şebeke /
    kojen dosyası → Enerji Yönetim portalı (ENERJI_AKTARIM_KLASOR)
  * ekran kontrolü (ekran_kontrol.py) her 60 dk: Synapse ekranlarını AYRI bir süreçte
    (Synapse'in kendi ayarıyla, salt okunur) çizer; sonucu Synapse agent'ı bulguya çevirir
  * e-posta bildirimi (eposta_bildirim.py) her 5 dk: 60 dk sinyal vermeyen lokasyon için bir kez
    "çevrim dışı", geri gelince bir kez "tekrar çevrim içi" e-postası (kurum SMTP'si; alıcı Synapse → Yönetim → Bildirimler)

Bu servis çalışırken merkez portalının içindeki yedek kopyalar kendiliğinden
devre dışı kalır (tur satırındaki "kaynak": "servis" işaretine bakarlar);
servis durursa ~5 dk içinde merkez yedeği devreye girer.

Disk: yalnız enerji aktarım klasörüne yazar (ReadWritePaths). Log: stdout (journald). Bağımlılık: yalnızca stdlib.

    python agent_servisi.py          → sürekli
    python agent_servisi.py --tek    → her işten bir tur, sonucu yazdır, çık
                                       (ekran kontrolü dakikalar sürer: python ekran_kontrol.py)
"""
import json
import logging
import os
import sys
import threading
import time

BURASI = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, BURASI)
import hastaneler  # noqa: E402
import hava_besleyici  # noqa: E402
import synapse_agent  # noqa: E402
import ust_agent  # noqa: E402
import enerji_aktarim  # noqa: E402
import ekran_kontrol  # noqa: E402
import aylik_rapor_agent  # noqa: E402
import eposta_bildirim  # noqa: E402

logger = logging.getLogger("agent_servisi")


def koordinatlar():
    """{lokasyon_id: (enlem, boylam)} — tek kaynak configs/hastaneler.json (hastaneler.py; Faz 1 / D3)."""
    return hastaneler.koordinatlar()


def ayarlar():
    url = os.environ.get("SYNAPSE_URL", "").strip()
    key = os.environ.get("SYNAPSE_AGENT_KEY", "").strip()
    if not url or not key:
        sys.exit("SYNAPSE_URL ve SYNAPSE_AGENT_KEY ortam değişkenleri gerekli (EnvironmentFile).")
    return url, key


def hava_dongu(url, key, koor):
    while True:
        try:
            logger.info("Hava besleyici: %s", hava_besleyici.tur(url, key, koor))
        except Exception as e:
            logger.warning("Hava besleyici turu tamamlanamadı: %s: %s", type(e).__name__, e)
        time.sleep(hava_besleyici.ARALIK_SN)


def synapse_dongu(url, key, ilk_bekleme=60):
    time.sleep(ilk_bekleme)                       # servis açılışında üst agent ile çakışmasın
    while True:
        try:
            s = synapse_agent.tur(synapse_agent.Ortam(url, key))
            logger.info("Synapse agent'ı: %s · %s", s["ozet"], s["gonderim"])
        except Exception as e:
            logger.warning("Synapse agent turu tamamlanamadı: %s: %s", type(e).__name__, e)
        time.sleep(synapse_agent.TUR_SN)


def aylik_rapor_dongu(db, ilk_bekleme=150):
    time.sleep(ilk_bekleme)
    onceki_hata = None
    while True:
        try:
            s = aylik_rapor_agent.tur(db)
            if s["hazirlanan"]:
                logger.info("Aylık rapor agent'ı özet hazırladı: %s", ", ".join(s["hazirlanan"]))
            hata = "; ".join(s["hata"])
        except Exception as e:
            hata = "%s: %s" % (type(e).__name__, e)
        if hata and hata != onceki_hata:              # aynı hata her 10 dk'da bir yazılmasın
            logger.warning("Aylık rapor agent turu tamamlanamadı: %s", hata)
        onceki_hata = hata
        time.sleep(aylik_rapor_agent.TUR_SN)


def aktarim_dongu(url, key, ilk_bekleme=120):
    time.sleep(ilk_bekleme)
    onceki = None
    while True:
        try:
            s = enerji_aktarim.tur(url, key)
            # boş tur ve aynı "klasör yok" sonucu her 30 dk'da bir yazılmasın
            if s.get("yazilan") or s.get("hata") or s != onceki:
                logger.info("Enerji aktarımı: %s", s)
            onceki = s
        except Exception as e:
            logger.warning("Enerji aktarım turu tamamlanamadı: %s: %s", type(e).__name__, e)
        time.sleep(enerji_aktarim.TUR_SN)


def ekran_dongu(ilk_bekleme=300):
    time.sleep(ilk_bekleme)                       # açılışta diğer işlerle çakışmasın
    onceki = None
    while True:
        try:
            s = ekran_kontrol.calistir()
            o = ekran_kontrol.ozet(s)
            if o != onceki or s.get("hata"):          # aynı sonuç her saat yazılmasın
                logger.info("Ekran kontrolü: %s (%.0f sn)", o, s["sure_sn"])
            onceki = o
        except Exception as e:
            logger.warning("Ekran kontrolü turu tamamlanamadı: %s: %s", type(e).__name__, e)
        time.sleep(ekran_kontrol.TUR_SN)


def bildirim_dongu(db, ilk_bekleme=90):
    time.sleep(ilk_bekleme)
    if eposta_bildirim.ayarlar() is None:
        logger.info("E-posta bildirimi kapalı (EPOSTA_BILDIRIM=kapali)")
    onceki_hata = None
    while True:
        try:
            s = eposta_bildirim.tur(db)
            for g in s["gonderilen"]:
                logger.info("E-posta bildirimi: %s", g)
            if s["hata"] and s["hata"] != onceki_hata:  # aynı SMTP hatası her 5 dk'da bir yazılmasın
                logger.warning("E-posta bildirimi gönderilemedi: %s", s["hata"])
            onceki_hata = s["hata"]
        except Exception as e:
            logger.warning("E-posta bildirim turu tamamlanamadı: %s: %s", type(e).__name__, e)
        time.sleep(eposta_bildirim.TUR_SN)


def main():
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
                        stream=sys.stdout)
    url, key = ayarlar()
    koor = koordinatlar()
    db = ust_agent.Db(url, key)
    if "--tek" in sys.argv:
        print(json.dumps({"ust_agent": ust_agent.tur(db, kaynak="servis"),
                          "synapse": synapse_agent.tur(synapse_agent.Ortam(url, key)),
                          "aylik_rapor": aylik_rapor_agent.tur(db),
                          "hava": hava_besleyici.tur(url, key, koor),
                          "enerji_aktarim": enerji_aktarim.tur(url, key)}, ensure_ascii=False, indent=1,
                         default=str))
        return
    logger.info("Agent servisi başladı (üst agent her %d sn, Synapse agent'ı her %d sn, hava her %d sn)",
                ust_agent.TUR_SN, synapse_agent.TUR_SN, hava_besleyici.ARALIK_SN)
    threading.Thread(target=hava_dongu, args=(url, key, koor), name="hava", daemon=True).start()
    threading.Thread(target=synapse_dongu, args=(url, key), name="synapse", daemon=True).start()
    threading.Thread(target=aktarim_dongu, args=(url, key), name="enerji_aktarim", daemon=True).start()
    threading.Thread(target=aylik_rapor_dongu, args=(db,), name="aylik_rapor", daemon=True).start()
    threading.Thread(target=ekran_dongu, name="ekran_kontrol", daemon=True).start()
    threading.Thread(target=bildirim_dongu, args=(db,), name="eposta_bildirim", daemon=True).start()
    while True:                                   # üst agent ana iş parçacığında
        try:
            s = ust_agent.tur(db, kaynak="servis")
            if s["acilan"] or s["guncellenen"]:
                logger.info("Üst agent turu: %d iş emri açıldı, %d güncellendi", len(s["acilan"]), s["guncellenen"])
        except Exception as e:
            logger.warning("Üst agent turu tamamlanamadı: %s: %s", type(e).__name__, e)
        time.sleep(ust_agent.TUR_SN)


if __name__ == "__main__":
    main()
