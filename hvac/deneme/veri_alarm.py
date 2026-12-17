# -*- coding: utf-8 -*-
"""
VERİ TOPLAMA ALARMLARI — tek kaynak
===================================

Analizörlerden (MCC / trafo / chiller / kule) veri gelmediğinde alarm üretir.
Üç yer aynı listeyi kullanır:

  * app_portal.py   → Enerji portalındaki bildirim çubuğu
  * cloud_sync.py   → heartbeat (bakim_ozet.veri_alarm) → Synapse CANLI UYARILAR
  * bildirimler     → Supabase bildirim kaydı (portalda mesaj olarak da görünür)

NEDEN AYRI MODÜL: Aynı tespiti üç yerde tekrar yazmak, birinin eşiği değişince
diğerlerinin sessizce ayrışması demekti. Tespit burada, gösterim orada.

İKİ FARKLI SORUN AYRILIR:
  bağlantı : cihaz okunamadı (Modbus bağlantı hatası) — sayaç/ağ sorunu
  veri_yok : cihaz okundu ama günlük tüketim hesaplanamadı (referans yok,
             sayaç sıfırlandı, tarih uyumsuz) — veri boş kalır

BACNET (24.10.2026 eklendi): Maslak'ta BACnet günlük okuması 20.09'dan sonra
durdu, energy_data'ya bir ay boyunca aynı değerler yazıldı ve bu modül SESSİZ
kaldı — yalnız Modbus'a bakıyordu. Artık iki BACnet alarmı da var:
  bacnet_bayat : hedefli_enerji_verileri.csv 26 saatten eski (okuma yapılmıyor) — KRİTİK
  donmus_deger : BACnet ölçümleri energy_data'da 4+ gündür birebir aynı — UYARI
  sensor_tutarsiz : dış hava / nem sensörü, lokasyonun internetten aldığı günlük
                 hava ile son 5 günün 3'ünde tutmuyor (hava_durumu.py) — UYARI

ÖNEM: Trafo ve chiller eksikse KRİTİK — şebeke ve soğutma hesabı bozulur
(27.09'daki çift sayım tam bu yüzden fark edilmemişti). MCC/kule eksikse
UYARI: kırılım eksilir ama toplam hesabı ayakta kalır.
"""

import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)
import json
import os
from datetime import datetime

from kural_kodlari import kural_metni
from kural_tanimlari import VERI_UYARI  # önem, metin ve sınırlar (kaynak: kural Excel'i)
try:  # lokasyon anahtarı (sb_kimlik.py); yoksa ortak anahtar — bugünkü davranış
    from sb_kimlik import yetki as _sb_yetki
except Exception:
    def _sb_yetki(_k):
        return "Bearer " + _k

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MODBUS_CSV = yollar.yol("analizor_guncel_veriler.csv", BASE_DIR)
BACNET_CSV = yollar.yol("hedefli_enerji_verileri.csv", BASE_DIR)
ENERGY_CSV = yollar.yol("energy_data.csv", BASE_DIR)
BACNET_BAYAT_SAAT = VERI_UYARI["BACNET_BAYAT"]["sinir"]["SAAT"]
DONMA_GUN = VERI_UYARI["DONMUS_DEGER"]["sinir"]["GUN"]
DURUM_DOSYA = yollar.yol("configs/veri_alarmlari.json", BASE_DIR)

# Cihaz adından grup: önem ve mesaj bundan belirlenir
GRUPLAR = (
    ("TRDP", "trafo", "kritik"),
    ("CHILLER", "chiller", "kritik"),
    ("KULE", "kule", "uyari"),
    ("MCC", "mcc", "uyari"),
)
GRUP_ETIKET = {"trafo": "Trafo", "chiller": "Chiller", "kule": "Soğutma kulesi",
               "mcc": "MCC panosu", "bacnet": "BACnet", "diger": "Analizör", "bms_sayac": "BMS sayacı"}


def _bms_sayac_adlari() -> set:
    try:
        import sayaclar
        return {x["ad"] for x in sayaclar.bms_sayaclar(BASE_DIR)}
    except Exception:
        return set()


def _onem(kural) -> str:
    return "kritik" if VERI_UYARI[kural]["onem"] == "CRITICAL" else "uyari"


def _grup(cihaz_adi: str, bms_adlari=()):
    if cihaz_adi in bms_adlari:                 # BMS'ten okunan sayaç (su, gaz, ısı, elektrik)
        return "bms_sayac", "uyari"
    ad = (cihaz_adi or "").upper()
    for onek, grup, onem in GRUPLAR:
        if onek in ad:
            return grup, onem
    return "diger", "uyari"


def csv_durumlari(yol: str = None) -> dict:
    """analizor_guncel_veriler.csv → {cihaz: durum metni}.

    data_collector her turda bu dosyayı yeniden yazar; okunamayan cihaz için
    Durum alanına "[Baglanti Hatasi]" yazar.
    """
    import csv as _csv
    yol = yol or MODBUS_CSV
    cikti = {}
    if not os.path.exists(yol):
        return cikti
    try:
        with open(yol, newline="", encoding="utf-8") as f:
            for satir in _csv.DictReader(f):
                ad = (satir.get("Cihaz_Adi") or "").strip()
                if ad:
                    cikti[ad] = (satir.get("Durum") or "").strip()
    except Exception:
        pass
    return cikti


def alarm_uret(analizorler, csv_durum, daily_kwh, tarih=None) -> list:
    """Alarm listesi döner: [{tur, grup, onem, cihazlar, mesaj}].

    analizorler : data_collector.ANALYZERS (ad listesi de olabilir)
    csv_durum   : csv_durumlari() çıktısı
    daily_kwh   : data_bridge.calc_daily_kwh() çıktısı (None/False olabilir)
    """
    adlar = [a["name"] if isinstance(a, dict) else str(a) for a in (analizorler or [])]
    gunluk = daily_kwh if isinstance(daily_kwh, dict) else {}

    baglanti, veri_yok = {}, {}
    bms_adlari = _bms_sayac_adlari()
    for ad in adlar:
        durum = csv_durum.get(ad)
        grup, onem = _grup(ad, bms_adlari)
        if durum is None or "hata" in durum.lower():
            # Hiç okunamadı ya da bağlantı hatası
            baglanti.setdefault((grup, onem), []).append(ad)
            continue
        deger = gunluk.get(ad)
        if deger is None or deger == "":
            # Okundu ama günlük fark üretilemedi
            veri_yok.setdefault((grup, onem), []).append(ad)

    tarih = tarih or datetime.now().strftime("%Y-%m-%d")
    alarmlar = []
    for tur, sozluk, kural in (("baglanti", baglanti, "SAYAC_BAGLANTI"), ("veri_yok", veri_yok, "SAYAC_VERI_YOK")):
        if not VERI_UYARI[kural]["etkin"]:
            continue
        for (grup, onem), cihazlar in sorted(sozluk.items()):
            cihazlar = sorted(cihazlar)
            gorunen = ", ".join(cihazlar[:4]) + ("…" if len(cihazlar) > 4 else "")
            etiket = GRUP_ETIKET.get(grup, "Analizör")
            alarmlar.append({
                "tur": tur,
                "grup": grup,
                "onem": onem,
                "tarih": tarih,
                "cihazlar": cihazlar,
                "mesaj": (kural_metni("SAYAC_BAGLANTI", "mesaj", grup=etiket, cihazlar=gorunen) if tur == "baglanti"
                          else kural_metni("SAYAC_VERI_YOK", "mesaj", grup=etiket, cihazlar=gorunen)),
            })
    # Kritikler önce
    alarmlar.sort(key=lambda a: (a["onem"] != "kritik", a["tur"], a["grup"]))
    return alarmlar


def bacnet_alarmlari(simdi=None, bacnet_csv=None, energy_csv=None, tarih=None) -> list:
    """BACnet zinciri: dosya bayat mı, değerler donmuş mu. Modbus alarmlarından bağımsız."""
    import csv as _csv
    simdi = simdi or datetime.now()
    tarih = tarih or simdi.strftime("%Y-%m-%d")
    bacnet_csv, energy_csv = bacnet_csv or BACNET_CSV, energy_csv or ENERGY_CSV
    alarmlar = []
    try:
        son = None
        if os.path.exists(bacnet_csv):
            with open(bacnet_csv, newline="", encoding="utf-8") as f:
                zamanlar = [r.get("Timestamp", "") for r in _csv.DictReader(f) if r.get("Timestamp")]
            if zamanlar:
                son = datetime.strptime(max(zamanlar), "%Y-%m-%d %H:%M:%S")
        if VERI_UYARI["BACNET_BAYAT"]["etkin"] and (
                son is None or (simdi - son).total_seconds() / 3600 > BACNET_BAYAT_SAAT):
            ne_zaman = son.strftime("%d.%m.%Y %H:%M") if son else "hiç"
            alarmlar.append({"tur": "bacnet_bayat", "grup": "bacnet", "onem": _onem("BACNET_BAYAT"), "tarih": tarih,
                             "cihazlar": ["BACnet okuması"],
                             "mesaj": kural_metni("BACNET_BAYAT", "mesaj", son_okuma=ne_zaman)})
    except Exception:
        pass
    try:
        if VERI_UYARI["DONMUS_DEGER"]["etkin"] and os.path.exists(energy_csv):
            with open(energy_csv, newline="", encoding="utf-8") as f:
                satir = list(_csv.DictReader(f))[-max(30, DONMA_GUN):]
            donmus = []
            # Ondalıklı ÖLÇÜMLER: günlerce birebir aynı kalmaları olanaksız.
            # (Chiller set / cihaz adedi bilerek yok — sabit kalmaları normal.)
            import bacnet_esleme as _be   # ısıtma hatları: ayar/bacnet_esleme.json
            for c in ["Dis_Hava_Sicakligi_C", "Chiller_Load_Percent"] + _be.hat_sutunlari(None, ("isitma",)):
                v = [r.get(c, "") for r in satir if r.get(c, "") not in ("", None)]
                if len(v) >= DONMA_GUN and len(set(v[-DONMA_GUN:])) == 1:
                    n = 0
                    for x in reversed(v):
                        if x != v[-1]:
                            break
                        n += 1
                    donmus.append((c, n, v[-1]))
            if donmus:
                en = max(donmus, key=lambda d: d[1])
                alarmlar.append({"tur": "donmus_deger", "grup": "bacnet", "onem": _onem("DONMUS_DEGER"), "tarih": tarih,
                                 "cihazlar": [d[0] for d in donmus],
                                 "mesaj": kural_metni("DONMUS_DEGER", "mesaj", nokta=en[0], gun=en[1], deger=en[2])})
    except Exception:
        pass
    return alarmlar


def sensor_tutarlilik_alarmlari(energy_csv=None, tarih=None) -> list:
    """Bina sensörü ↔ lokasyonun internetten aldığı hava: uzun süre tutmuyorsa UYARI.

    Sensör 07:05 ANLIK değerdir, internet günlük özettir; bu yüzden kıyas
    günün en düşük–en yüksek aralığına pay bırakarak yapılır; nemde günlük
    ortalamaya bakılır. Son günlerin çoğunda tutmazsa sensör arızası / yanlış
    nokta / donma şüphesi bildirilir (gün sayıları ve pay: kural Excel'i).
    """
    import csv as _csv
    energy_csv = energy_csv or ENERGY_CSV
    tarih = tarih or datetime.now().strftime("%Y-%m-%d")
    if not os.path.exists(energy_csv):
        return []
    try:
        with open(energy_csv, newline="", encoding="utf-8") as f:
            satir = list(_csv.DictReader(f))
    except Exception:
        return []

    def sayi(r, k):
        try:
            return float(r.get(k, ""))
        except (TypeError, ValueError):
            return None

    alarmlar = []
    sic_tutmayan, nem_tutmayan = [], []
    sic_satir = satir[-VERI_UYARI["SENSOR_SICAKLIK"]["sinir"]["GUN"]:]
    nem_satir = satir[-VERI_UYARI["SENSOR_NEM"]["sinir"]["GUN"]:]
    sic_pay, nem_pay = VERI_UYARI["SENSOR_SICAKLIK"]["sinir"]["PAY"], VERI_UYARI["SENSOR_NEM"]["sinir"]["PAY"]
    for r in sic_satir:
        s, mn, mx = sayi(r, "Dis_Hava_Sicakligi_C"), sayi(r, "Hava_Sicaklik_Min_C"), sayi(r, "Hava_Sicaklik_Max_C")
        if None not in (s, mn, mx) and not (mn - sic_pay <= s <= mx + sic_pay):
            sic_tutmayan.append("%s: sensör %.1f, internet %.1f–%.1f" % (r.get("Tarih"), s, mn, mx))
    for r in nem_satir:
        n, no = sayi(r, "Dis_Hava_Nem_Yuzde"), sayi(r, "Hava_Nem_Ort_Yuzde")
        if None not in (n, no) and abs(n - no) > nem_pay:
            nem_tutmayan.append("%s: sensör %%%.0f, internet %%%.0f" % (r.get("Tarih"), n, no))
    if VERI_UYARI["SENSOR_SICAKLIK"]["etkin"] and (
            len(sic_tutmayan) >= max(1, VERI_UYARI["SENSOR_SICAKLIK"]["sinir"]["TUTMAYAN_GUN"])):
        alarmlar.append({"tur": "sensor_tutarsiz", "grup": "bacnet", "onem": _onem("SENSOR_SICAKLIK"), "tarih": tarih,
                         "cihazlar": ["Dis_Hava_Sicakligi_C"],
                         "mesaj": kural_metni("SENSOR_SICAKLIK", "mesaj", tutmayan=len(sic_tutmayan),
                                              gun=len(sic_satir), son=sic_tutmayan[-1])})
    if VERI_UYARI["SENSOR_NEM"]["etkin"] and (
            len(nem_tutmayan) >= max(1, VERI_UYARI["SENSOR_NEM"]["sinir"]["TUTMAYAN_GUN"])):
        alarmlar.append({"tur": "sensor_tutarsiz", "grup": "bacnet", "onem": _onem("SENSOR_NEM"), "tarih": tarih,
                         "cihazlar": ["Dis_Hava_Nem_Yuzde"],
                         "mesaj": kural_metni("SENSOR_NEM", "mesaj", tutmayan=len(nem_tutmayan),
                                              gun=len(nem_satir), son=nem_tutmayan[-1])})
    return alarmlar


def ozet(alarmlar) -> dict:
    """Heartbeat'e konacak KÜÇÜK özet (bakim_ozet JSONB'si şişmesin)."""
    alarmlar = alarmlar or []
    return {
        "toplam": len(alarmlar),
        "kritik": sum(1 for a in alarmlar if a.get("onem") == "kritik"),
        "baglanti": sorted({c for a in alarmlar if a.get("tur") == "baglanti"
                            for c in a.get("cihazlar", [])})[:8],
        "veri_yok": sorted({c for a in alarmlar if a.get("tur") == "veri_yok"
                            for c in a.get("cihazlar", [])})[:8],
        "mesajlar": [a["mesaj"] for a in alarmlar[:4]],
        "zaman": datetime.now().isoformat(timespec="seconds"),
    }


def kaydet(alarmlar) -> dict:
    """Alarmları configs/veri_alarmlari.json'a yazar ve özeti döner."""
    veri = {"alarmlar": alarmlar or [], "ozet": ozet(alarmlar)}
    try:
        os.makedirs(os.path.dirname(DURUM_DOSYA), exist_ok=True)
        gecici = DURUM_DOSYA + ".tmp"
        with open(gecici, "w", encoding="utf-8") as f:
            json.dump(veri, f, ensure_ascii=False, indent=2)
        os.replace(gecici, DURUM_DOSYA)
    except Exception:
        pass
    return veri["ozet"]


def oku() -> dict:
    """Son kaydedilen alarm durumu. Dosya yoksa boş yapı döner."""
    try:
        with open(DURUM_DOSYA, encoding="utf-8") as f:
            veri = json.load(f)
        if isinstance(veri, dict):
            veri.setdefault("alarmlar", [])
            veri.setdefault("ozet", ozet(veri["alarmlar"]))
            return veri
    except Exception:
        pass
    return {"alarmlar": [], "ozet": ozet([])}


def son_ozet() -> dict:
    """cloud_sync heartbeat için: yalnızca özet (alarm yoksa boş sözlük)."""
    o = oku().get("ozet") or {}
    return o if o.get("toplam") else {}


def _imza(alarmlar) -> str:
    """Aynı alarm için günde bir kez bildirim: tarih + cihaz listesi."""
    parcalar = ["%s:%s:%s" % (a.get("tarih", ""), a.get("tur"), ",".join(a.get("cihazlar", [])))
                for a in (alarmlar or [])]
    return "|".join(sorted(parcalar))


def bildirim_gonder(sb_url, sb_key, lokasyon_id, alarmlar, _imza_dosya=None) -> bool:
    """Supabase `bildirimler` tablosuna tek bir kayıt atar.

    Aynı alarm tekrar tekrar bildirilmez: imza değişmedikçe sessiz kalır
    (veri toplama her gün çalışır, aynı arızalı sayaç her gün yeni bildirim
    üretirse mesaj kutusu kullanılamaz hale gelir).
    """
    import urllib.request
    if not (alarmlar and sb_url and sb_key):
        return False
    imza_dosya = _imza_dosya or yollar.yol("configs/veri_alarm_imza.txt", BASE_DIR)
    yeni = _imza(alarmlar)
    try:
        with open(imza_dosya, encoding="utf-8") as f:
            if f.read().strip() == yeni:
                return False            # aynı durum, tekrar bildirme
    except Exception:
        pass

    kritik = [a for a in alarmlar if a.get("onem") == "kritik"]
    mesaj = ("⚠️ Veri toplama alarmı — %d uyarı%s\n" % (len(alarmlar),
             (", %d KRİTİK" % len(kritik)) if kritik else "")
             + "\n".join("• " + a["mesaj"] for a in alarmlar[:6]))
    if kritik:
        mesaj += "\nKritik: trafo/chiller verisi eksikken şebeke ve soğutma hesabı eksik kalır."

    veri = json.dumps({
        "lokasyon": lokasyon_id,
        "mesaj": mesaj,
        "gonderen": "Veri Toplama",
        "oncelik": "yuksek" if kritik else "normal",
        "okundu": False,
    }).encode("utf-8")
    try:
        istek = urllib.request.Request(
            sb_url.rstrip("/") + "/rest/v1/bildirimler", data=veri,
            headers={"apikey": sb_key, "Authorization": _sb_yetki(sb_key),
                     "Content-Type": "application/json", "Prefer": "return=minimal"},
            method="POST")
        urllib.request.urlopen(istek, timeout=8)
    except Exception:
        return False
    try:
        os.makedirs(os.path.dirname(imza_dosya), exist_ok=True)
        with open(imza_dosya, "w", encoding="utf-8") as f:
            f.write(yeni)
    except Exception:
        pass
    return True


def kontrol_et(daily_kwh, tarih=None, sb_url=None, sb_key=None, lokasyon_id=None) -> dict:
    """Tek çağrı: tespit + kaydet + (varsa) bildir. Özet döner.

    data_bridge.run_daily_snapshot() sonunda çağrılır.
    """
    try:
        import data_collector as dc
        analizorler = list(dc.ANALYZERS)
    except Exception:
        analizorler = []
    analizorler += sorted(_bms_sayac_adlari())  # BMS sayaçları da aynı okuma dosyasında (23:59)
    alarmlar = alarm_uret(analizorler, csv_durumlari(), daily_kwh, tarih)
    alarmlar = sorted(alarmlar + bacnet_alarmlari(tarih=tarih) + sensor_tutarlilik_alarmlari(tarih=tarih),
                      key=lambda a: (a["onem"] != "kritik", a["tur"], a["grup"]))
    o = kaydet(alarmlar)
    if alarmlar and sb_url and sb_key and lokasyon_id:
        bildirim_gonder(sb_url, sb_key, lokasyon_id, alarmlar)
    return o
