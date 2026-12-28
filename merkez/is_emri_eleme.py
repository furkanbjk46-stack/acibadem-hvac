# -*- coding: utf-8 -*-
"""
İŞ EMRİ ELEMESİ — agent sürüm 2, aşama 2 (22.12.2026)
=====================================================

Açık iş emrinin kime gideceğine karar verir. Saf fonksiyonlardır: veritabanına yazmaz,
kod düzeltmez, yama göndermez. Üst agent'ın raporlarından her seferinde yeniden hesaplanır.

  HEDEF     NE ZAMAN
  size      saha / bağlantı arızası, insan onayı isteyen alan, kilitli iş emri, tanınmayan kontrol
  izle      kod arızası ama henüz yeni (BEKLEME_SAAT dolmadı), gözlemde ya da lokasyon çevrimdışı
  claude    kod arızası, BEKLEME_SAAT'tir sürüyor ya da tekrarlıyor (kök neden işi)
  suruyor   üzerinde çalışılıyor ya da yaması doğrulanıyor

Yeni agent kontrolü eklenince SINIF'a da yazılmalı (test denetler); yazılmazsa "size" gider.
"""
from datetime import timedelta

BEKLEME_SAAT = 2               # kod arızası bu kadar sürmeden Claude'a gitmez
GRUP_DK = 5                    # aynı agent'tan bu aralıkta açılanlar büyük olasılıkla aynı hatadır
GRUP_EN_AZ = 3

SAHA, INSAN, KOD = "saha", "insan", "kod"
# Anahtar: "kontrol" ya da daha özel olarak "kontrol:ayırt" (özel olan kazanır)
SINIF = {
    # Saha, bağlantı, süreç: kod değişikliği çözmez
    "sayac_erisimi": SAHA, "donmus_veri": SAHA, "donmus_ahu": SAHA, "ahu_veri": SAHA, "gunluk_dongu": SAHA,
    "lokasyon_baglanti": SAHA, "gunluk_esitleme": SAHA, "canli_sayac": SAHA, "komutlar": SAHA,
    "hata_tekrari": SAHA,
    "internet": SAHA, "dis_hava": SAHA, "hava_durumu": SAHA, "yerel_bulut:erisim": SAHA, "watchdog": SAHA,
    "portal_sagligi": SAHA, "portal_api": SAHA, "synapse_portal": SAHA, "sunucu": SAHA,
    # İnsan onayı: oto-set, kural motoru, ayar, veri düzeltmesi, güvenlik, yama
    "oto_set": INSAN, "sensor_mantigi": INSAN, "tutarsiz": INSAN, "oz_test": INSAN, "ayarlar": INSAN,
    "ayar_degisikligi": INSAN, "veri_kalitesi": INSAN, "kapsam": INSAN, "surum": INSAN,
    "anahtarsiz_erisim": INSAN, "yama_kuyrugu": INSAN, "sertifika": INSAN,
    "portal_sagligi:esitleme_hatasi": INSAN,           # cloud_sync.py: yamayı alan program, otomatik değişmez
    # Program hatası
    "portal_api:uclar": KOD, "yerel_bulut": KOD,
    "diyagram_toplami": KOD, "portal_tutarliligi": KOD, "otomatik_analiz": KOD, "talep_uretim": KOD,
    "ort_skor": KOD, "giris_qr": KOD, "bakim_karti": KOD, "arayuz": KOD, "talimat_pdf": KOD,
    "enerji_aktarim": KOD, "ekran_genel": KOD, "ekran_veri_girisi": KOD, "ekran_diyagram": KOD,
    "ekran_dashboard": KOD, "ekran_rapor": KOD, "ekran_tahmin": KOD, "ekran_ana": KOD, "ekran_detay": KOD,
    "ekran_ozet": KOD, "ekran_yonetim": KOD,
}
SINIF_METIN = {SAHA: "saha / bağlantı arızası", INSAN: "sizin onayınızı isteyen alan", KOD: "program hatası"}
HEDEF_METIN = {"size": "Size", "izle": "İzleniyor", "claude": "Claude'a uygun", "suruyor": "Sürüyor"}
# Bunlardan biri açıkken aynı lokasyonun kod arızaları büyük olasılıkla onun sonucudur
KESINTI = {"lokasyon_baglanti", "watchdog", "portal_sagligi:8501", "portal_api:8005"}


def _ic(r):
    return r.get("icerik") or {}


def _anahtar(r):
    """"kontrol:ayırt" — eski iş emirlerinde anahtar yoktur, yalnız kontrol adı kullanılır."""
    return ":".join(str(_ic(r).get("anahtar") or _ic(r).get("kontrol") or "").split(":")[:2])


def sinif(r):
    """saha | insan | kod | None (tanınmayan kontrol)."""
    a = _anahtar(r)
    return SINIF.get(a) or SINIF.get(a.split(":")[0])


def acilis(r):
    from ust_agent import zaman
    return zaman(_ic(r).get("acilis") or r.get("olusturma"))


def _lokasyon(r):
    """İş emrinin lokasyonu; synapse agent'ında lokasyon anahtarın ikinci parçasıdır."""
    a = str(_ic(r).get("anahtar") or "").split(":")
    if a[0] == "lokasyon_baglanti" and len(a) > 1:
        return a[1]
    return r.get("lokasyon_id")


def _kesinti(r):
    a = _anahtar(r)
    return bool(_ic(r).get("capraz")) or a in KESINTI or a.split(":")[0] in KESINTI


def yonlendir(r, aciklar, an):
    """(hedef, neden) — aciklar: bütün açık iş emirleri (bağlantı kesintisine bakmak için)."""
    ic = _ic(r)
    if ic.get("kilit"):
        return "size", "%s düzeltme tutmadı, iş emri kilitli" % ic.get("deneme", 2)
    if ic.get("capraz"):
        return "size", "agent ya da portal çalışmıyor"
    s = sinif(r)
    if s != KOD:
        return "size", SINIF_METIN.get(s, "tanınmayan kontrol")
    if r.get("durum") == "dogrulaniyor" and ic.get("gozlem_baslangic"):
        return "izle", "sorun şu an görülmüyor, gözlemde"
    if r.get("durum") in ("duzeltiliyor", "dogrulaniyor"):
        return "suruyor", "düzeltiliyor" if r["durum"] == "duzeltiliyor" else "yama doğrulanıyor"
    if any(_kesinti(x) and x is not r and _lokasyon(x) == _lokasyon(r)
           and not _ic(x).get("gozlem_baslangic") for x in aciklar):
        return "izle", "lokasyonda bağlantı / portal kesintisi var, önce o geçmeli"
    if ic.get("tekrarlayan"):
        return "claude", "%s. kez açıldı, kök neden aranmalı" % ic.get("acilma")
    z = acilis(r)
    if z is None or an - z < timedelta(hours=BEKLEME_SAAT):
        return "izle", "yeni açıldı, %d saat sürerse incelenir" % BEKLEME_SAAT
    return "claude", "%d saattir sürüyor" % ((an - z).total_seconds() // 3600)


def gruplar(raporlar):
    """{rapor id: [aynı anda açılan iş emirlerinin id'leri]} — yalnız GRUP_EN_AZ ve üstü."""
    kume = {}
    for r in raporlar:
        if sinif(r) == KOD and acilis(r) is not None:
            kume.setdefault((r.get("agent"), r.get("lokasyon_id")), []).append(r)
    cikti = {}
    for satirlar in kume.values():
        satirlar.sort(key=acilis)
        grup = []
        for r in satirlar + [None]:
            if r is not None and (not grup or acilis(r) - acilis(grup[0]) <= timedelta(minutes=GRUP_DK)):
                grup.append(r)
                continue
            if len(grup) >= GRUP_EN_AZ:
                for x in grup:
                    cikti[x["id"]] = [y["id"] for y in grup]
            grup = [r]
    return cikti


def is_kuyrugu(raporlar, an):
    """Claude'a uygun işler, sırayla (önce yüksek önem, sonra eski). Aynı anda açılanlar TEK iştir.

    Dönüş: [{"raporlar": [id...], "neden": metin}]"""
    aciklar = [r for r in raporlar if r.get("durum") != "kapandi"]
    uygun = {r["id"]: yonlendir(r, aciklar, an) for r in aciklar}
    grup = gruplar(aciklar)
    sira = sorted((r for r in aciklar if uygun[r["id"]][0] == "claude"),
                  key=lambda r: ({"yuksek": 0, "orta": 1}.get(r.get("onem"), 2), str(acilis(r))))
    isler, alinan = [], set()
    for r in sira:
        if r["id"] in alinan:
            continue
        idler = [i for i in grup.get(r["id"], [r["id"]]) if uygun[i][0] == "claude"]
        alinan.update(idler)
        isler.append({"raporlar": idler, "neden": uygun[r["id"]][1]})
    return isler
