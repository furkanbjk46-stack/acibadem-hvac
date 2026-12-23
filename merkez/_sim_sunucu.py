# -*- coding: utf-8 -*-
"""
SIMULASYON SUNUCUSU — Supabase REST'in yerine gecen sahte servis.
=================================================================

AMAC: 21 lokasyonun tamamı entegre olmus gibi davranan bir ortam kurup
Synapse'in bakim/bildirim/oto-set/enerji analizi zincirlerini test etmek.

GUVENLIK: Bu sunucu YALNIZCA 127.0.0.1 uzerinde calisir ve veriyi bellekte
tutar. Canli Supabase'e HICBIR istek gitmez, hicbir satir yazilmaz.

KULLANIM:
    python merkez/_sim_sunucu.py            # 8099 portunda baslar
    python merkez/_sim_sunucu.py --port 9000

Portal bu adrese yonlendirildiginde (secrets: supabase.url = http://127.0.0.1:8099)
gercek kod yollari degismeden calisir.

Gonderilen komutlar ve loglar bellekte biriktirilir; su adreslerden okunabilir:
    /_sim/ozet     -> ne kadar komut/log/ayar yazildi
    /_sim/komutlar -> gonderilen tum komutlar
"""

import argparse
import json
import math
import random
import re
import sys
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

IST = timezone(timedelta(hours=3))

# ── Portaldaki HASTANELER listesiyle ayni kimlikler ────────────────────────
#
# KIMLIKLER BIREBIR AYNI OLMALI: portal, lokasyonu `lokasyon_id` ile eslestirir.
# Ilk surumde "adana_ort" yazilmisti; portaldaki karsiligi "adana_ortopedia"
# oldugu icin o hastane sunumda "KURULMADI" gorunuyordu.
#
# m2 degerleri de portaldaki HASTANELER tablosuyla ayni; boylece kWh/m2/gun
# gostergeleri hastaneler arasinda gercekci sekilde farklilasir.
# Liste tek kaynaktan: configs/hastaneler.json (hastaneler.py; Faz 1 / D3) — kimlik, kısa ad, m²
import hastaneler as _hastaneler  # noqa: E402
LOKASYONLAR = [(k, v["kisa"], int(v["m2"])) for k, v in _hastaneler.yukle().items()]

# Sehirlere gore ortalama sicaklik farki (°C). Adana/Bodrum sicak, Ankara ve
# Eskisehir karasal ve soguk. Portal artik her lokasyonun KENDI dis hava ve
# chiller set degerini listeledigi icin bu farkin veride de olmasi gerekiyor;
# aksi halde 21 hastane de ayni sicakligi gosteriyordu.
SEHIR_SICAKLIK_FARKI = {
    "adana": 4.5, "adana_ortopedia": 4.5, "bodrum": 3.5, "izmir": 2.5,
    "bursa": 0.5, "eskisehir": -3.0, "ankara": -2.5,
    "bayindir": -2.5, "kayseri": -4.5,
}

CH_NOKTALAR = ["CH1_REM_SET", "CH2_REM_SET", "CH3_REM_SET", "CH4_REM_SET", "CH5_REM_SET"]
DIG_NOKTALAR = ["GUNDUZ_KOLLEKTOR_SET", "GECE_KOLLEKTOR_SET", "A_BLOK_FCU_SET",
                "B_BLOK_FCU_SET", "ZON1_KLIMA_SANTRALI_SET", "ZON2_KLIMA_SANTRALI_SET"]

# ══════════════════════════════════════════════════════════════════════════
# SENARYOLAR — hangi lokasyonda ne olacak
# ══════════════════════════════════════════════════════════════════════════
# Lokasyonlarin hava tahmini koordinati (sunum icin sehir merkezleri).
# Gercekte her lokasyon bunu KENDI profilinden bildirir
# (hvac/deneme/configs/lokasyon_profili.json); merkez koordinat gondermez.
# Listede olmayan lokasyon Istanbul merkezine dusurulur.
SIM_KONUM = {
    "ankara": (39.9334, 32.8597), "bayindir": (39.9334, 32.8597),
    "bursa": (40.1885, 29.0610),
    "eskisehir": (39.7767, 30.5206), "izmir": (38.4237, 27.1428),
    "kayseri": (38.7312, 35.4787), "adana": (37.0000, 35.3213),
    "adana_ortopedia": (37.0000, 35.3213), "bodrum": (37.0344, 27.4305),
}
SIM_KONUM_VARSAYILAN = (41.0082, 28.9784)

SENARYO = {
    # lokasyon        : (durum,        aciklama)
    "kartal":      ("cevrimdisi",  "3 saattir ping yok"),
    "bodrum":      ("kurulmadi",   "hic kurulmamis"),
    "fulya":       ("veri_yok",    "dun icin enerji verisi yok"),
    "izmir":       ("kritik_yuk",  "chiller %96 yukte"),
    "bursa":       ("set_yuksek",  "chiller set 10.5 C"),
    "ankara":      ("ariza",       "2 arizali bilesen"),
    "kayseri":     ("bakim",       "3 bilesen bakimda"),
    "atasehir":    ("aylik_bakim", "aylik bakim isaretlenmemis"),
}


# Uretilecek gecmis. 14 ay: yillik trend grafigi ve "gecen yilin ayni ayi"
# karsilastirmasi icin bir onceki yilin ayni ayini da kapsamasi gerekir.
GECMIS_GUN = 430


def _bugun():
    return datetime.now(IST).date()


def _bol(toplam, agirliklar):
    """Toplami agirliklara gore tam sayilara boler; parcalar toplami BIREBIR verir."""
    t = sum(agirliklar) or 1
    parcalar = [int(round(toplam * a / t)) for a in agirliklar[:-1]]
    son = toplam - sum(parcalar)
    if son < 0:                       # cok kucuk toplamlarda yuvarlama tasmasi
        parcalar[0] += son
        son = 0
    return parcalar + [son]


# Karsilastirma sayfasindaki "hedef" esikleri (sunum icin ornek degerler).
# ikinci gostergenin biriminde: enerji kWh/m2/gun, dogalgaz kazan m3/m2/gun,
# su L/m2/gun, sogutma ve kojen %. Kojende hedef ALT sinirdir (uretimde yuksek iyi).
HEDEF_ESIKLERI = {"enerji": 4.20, "dogalgaz": 0.130, "su": 30.0,
                  "sogutma": 24.0, "kojen": 33.0}


def _gun_sapmasi(gun):
    """O gune ozgu hava sapmasi (-3.0 .. +3.0 °C), TUM lokasyonlarda AYNI.

    Gunun kendisinden turetilir; boylece ayni sehirdeki (hatta ayni bolgedeki)
    hastaneler ayni gunde ayni havayi gorur ve sunumda celiskili degerler
    cikmaz.
    """
    return (random.Random(gun.toordinal()).random() * 6.0) - 3.0


def _mevsim(gun):
    """0.0 = kisin en soguk gunu, 1.0 = yazin en sicak gunu.

    Zirve ~1 Agustos (yilin 213. gunu) olacak sekilde kosinus egrisi.
    """
    import math
    return (1 + math.cos(2 * math.pi * (gun.timetuple().tm_yday - 213) / 365)) / 2


def veri_uret():
    """Tum tablolarin sentetik icerigini uretir."""
    rnd = random.Random(42)          # tekrarlanabilir olsun
    bugun = _bugun()
    dun = bugun - timedelta(days=1)

    lokasyonlar, energy, kartlar, noktalar, bildirimler = [], [], [], [], []

    for lok_id, kisa, lok_m2 in LOKASYONLAR:
        senaryo = SENARYO.get(lok_id, ("normal", ""))[0]

        # ── lokasyonlar tablosu ──
        if senaryo == "kurulmadi":
            ping = None
        elif senaryo == "cevrimdisi":
            ping = (datetime.now(IST) - timedelta(hours=3)).isoformat(timespec="seconds")
        else:
            ping = datetime.now(IST).isoformat(timespec="seconds")

        ozet = {"toplam_ariza": 0, "toplam_bakim": 0, "arizali_cihazlar": []}
        if senaryo == "ariza":
            ozet = {"toplam_ariza": 2, "toplam_bakim": 0,
                    "arizali_cihazlar": [{"ad": "AHU-3 Üfleme Sensörü"}, {"ad": "AHU-7 Fan"}]}
        elif senaryo == "bakim":
            ozet = {"toplam_ariza": 0, "toplam_bakim": 3, "arizali_cihazlar": []}
        elif senaryo == "aylik_bakim":
            ozet = {"toplam_ariza": 0, "toplam_bakim": 0, "arizali_cihazlar": [],
                    "aylik_bakim": {"uyari": True, "ay": "Ağustos"}}

        # Oto-set sagligi — lokasyon her heartbeat'te bunu bildirir.
        # Sunumda cogu lokasyon normal beklemede; birkacinda gercek engel
        # gosterilir ki gostergenin ise yaradigi gorulsun.
        if senaryo != "kurulmadi":
            _oto_sonuc = {
                "cevrimdisi": ("kural_okunamadi", "Merkezdeki kural okunamıyor (ağ/izin)"),
                "veri_yok":   ("tahmin_yok", "Hava tahmini alınamadı, geçiş ertelendi"),
                "ariza":      ("yazma_hatasi", "BACnet yazma hatası"),
            }.get(senaryo, ("gecis_yok", "Bekliyor — geçiş saati değil"))
            ozet["oto"] = {
                "zaman": (ping or datetime.now(IST).isoformat(timespec="seconds")),
                "sonuc": _oto_sonuc[0], "metin": _oto_sonuc[1], "aciklama": "",
                "donem": "gunduz" if 5 <= datetime.now(IST).hour < 22 else "gece",
                "chiller_mod": "serin", "diger_mod": "sogutma",
                # Karar lokasyonda, KENDI dis havasina gore verilir; konum
                # lokasyonun profilinden gelir. "veri_yok" senaryosunda
                # profil girilmemis bir kurulum gosterilir (merkez bunu
                # "varsayilan konum" uyarisiyla yakalar).
                "konum": ({"ad": "İstanbul", "enlem": SIM_KONUM_VARSAYILAN[0],
                           "boylam": SIM_KONUM_VARSAYILAN[1],
                           "kaynak": "varsayilan"}
                          if senaryo == "veri_yok" else
                          {"ad": kisa.title(),
                           "enlem": SIM_KONUM.get(lok_id, SIM_KONUM_VARSAYILAN)[0],
                           "boylam": SIM_KONUM.get(lok_id, SIM_KONUM_VARSAYILAN)[1],
                           "kaynak": "profil"}),
                # Yururlukteki setler sahadan bildirilir (oto_set.durum_ozet);
                # sunumda da ayni yapiyi uretelim ki panel gercekte nasil
                # gorunuyorsa oyle gorunsun.
                # Lokasyonlarin cogu ayni isletme tablosunu kullanir; birkaci
                # kendi degerleriyle calisir. Panel "cogunluk + N farkli"
                # davranisini sunumda da gostersin diye bilerek ayristirildi.
                "setler": ({"chiller": 7.0,
                            "GUNDUZ_KOLLEKTOR_SET": 9.0, "GECE_KOLLEKTOR_SET": 11.0,
                            "A_BLOK_FCU_SET": 13.0, "B_BLOK_FCU_SET": 13.0,
                            "ZON1_KLIMA_SANTRALI_SET": 9.0,
                            "ZON2_KLIMA_SANTRALI_SET": 9.0,
                            # Bu iki lokasyon HENUZ GUNCELLENMEMIS saha surumunu
                            # taklit eder: tek esikli eski "dig_esik" alani.
                            # Merkez ikisini de okuyabilmeli.
                            "esikler": {"chiller_sinir": [6.0, 22.0, 25.0],
                                        "chiller_h": 2.0,
                                        "dig_esik": 14.0, "dig_h": 3.0}}
                           if lok_id in ("adana", "izmir") else
                           {"chiller": 7.5,
                            "GUNDUZ_KOLLEKTOR_SET": 10.0, "GECE_KOLLEKTOR_SET": 12.0,
                            "A_BLOK_FCU_SET": 14.0, "B_BLOK_FCU_SET": 14.0,
                            "ZON1_KLIMA_SANTRALI_SET": 10.0,
                            "ZON2_KLIMA_SANTRALI_SET": 10.0,
                            "esikler": {"chiller_sinir": [7.0, 23.0, 26.0],
                                        "chiller_h": 2.0,
                                        "dig_sinir": [15.0, 23.0], "dig_h": 3.0}}),
                # Son gecisin dayandigi dis hava (lokasyonun kendi tahmini).
                # Guneydeki hastane daha sicak referansla calisir; sunumda da
                # oyle gorunsun.
                # Yururlukteki kural (gecis saatleri). Cogu lokasyon genel
                # kuralla calisir; birkaci kendi saatini kullanir ("ozel"
                # dolu gelir) — merkez ikisini ayirt edebilmeli.
                "kural": ({"aktif": True, "gunduz_saat": 7, "gece_saat": 21,
                           "ozel": ["oto_gunduz_saat", "oto_gece_saat"]}
                          if lok_id in ("ankara", "izmir") else
                          {"aktif": True, "gunduz_saat": 5, "gece_saat": 22,
                           "ozel": []}),
                "tahmin": ({"ref": 29.4, "bugun_max": 29.4, "yarin_min": 19.8}
                           if lok_id in ("adana", "adana_ortopedia", "izmir",
                                         "bodrum") else
                           {"ref": 24.1, "bugun_max": 24.1, "yarin_min": 15.6}),
            }

        lokasyonlar.append({
            "lokasyon_id": lok_id,
            "isim": kisa,
            "durum": "online" if senaryo not in ("kurulmadi", "cevrimdisi") else "offline",
            "versiyon": "6.9",
            "ping_zamani": ping,
            "son_sync": ping,
            "bakim_ozet": json.dumps(ozet, ensure_ascii=False),
        })

        if senaryo == "kurulmadi":
            continue     # veri yok, nokta yok

        # ── lokasyon_noktalar (oto-set komutlarinin gidecegi noktalar) ──
        for n in CH_NOKTALAR + DIG_NOKTALAR:
            noktalar.append({"lokasyon": lok_id, "nokta_adi": n,
                             "gateway_ip": "10.0.0.1", "dnet": 1,
                             "mac_hex": "0A0B0C", "obj_type": 2, "obj_inst": 1})

        # ── energy_data — GECMIS_GUN gunluk gecmis ────────────────────────
        # Tuketim m2 ile olceklenir: aksi halde 5.000 m2'lik Adana Ortopedia da
        # 20.000 m2'lik Atakent de ~45.000 kWh tuketiyor gorunuyor ve
        # kWh/m2/gun gostergesi anlamsizlasiyordu (kucuk hastane 9, buyuk 2).
        # GERCEK MASLAK OLCEGI (25.10.2026): Maslak'in 09.2025-08.2026 gercek
        # ortalamasi 15.000 m2'de gunde 62 MWh (~4,1 kWh/m2/gun). Ilk surum
        # 1,3 kWh/m2/gun uretiyordu; sunumda hastaneler gercegin ucte biri
        # gorunuyordu. Hastaneler bu seviyenin %85-%115'i arasinda dagilir.
        taban = round(lok_m2 * 4.1 * (0.85 + 0.30 * rnd.random()))

        # Lokasyona ozgu katsayilar. Bunlar olmadan soğutma payi ve kojen
        # karsilama orani 21 hastanede BIREBIR AYNI cikiyor (%23,2 / %35,0)
        # ve karsilastirma sayfasi "hepsi esit" gosteriyordu.
        kat_sogutma = 0.80 + 0.40 * rnd.random()      # 0.80 - 1.20
        kat_su      = 0.75 + 0.50 * rnd.random()
        kat_kazan   = 0.80 + 0.40 * rnd.random()
        oran_kojen  = 0.28 + 0.14 * rnd.random()      # %28 - %42 karsilama

        # ── Sistem kirilimi (chiller / kule / MCC pano) ──
        # Karsilastirma sayfasinin lokasyon detay penceresi icin. Maslak'ta bu
        # kolonlar gercek sayaclardan dolu; demoda tum lokasyonlar icin uretilir.
        # AYRI rastgele uretec kullanilir: ana uretecten sayi cekilirse
        # tum mevcut tuketim degerleri kayar ve sunum verisi degisirdi.
        rk = random.Random("%s-kirilim" % lok_id)
        n_ch = 2 if lok_m2 < 8000 else 3 if lok_m2 < 12000 else 4 if lok_m2 < 16000 else 5
        n_kule = 1 if n_ch <= 2 else 2 if n_ch <= 3 else 3
        ch_agirlik = [0.7 + 0.6 * rk.random() for _ in range(n_ch)]
        kule_agirlik = [0.8 + 0.4 * rk.random() for _ in range(n_kule)]
        mcc_agirlik = [0.6 + 0.8 * rk.random() for _ in range(4)]
        # Trafo dagitim panolari (TRDP). Canlida yalnizca sayaci bagli
        # lokasyonda dolu; SUNUM icin her hastaneye ornek adet/deger uretilir.
        # Adet binaya gore degisir, degerler sebekeyi tam boler.
        n_trafo = 2 if lok_m2 < 8000 else 3 if lok_m2 < 14000 else 4 if lok_m2 < 20000 else 5
        trafo_agirlik = [0.7 + 0.6 * rk.random() for _ in range(n_trafo)]
        kule_orani = 0.08 + 0.05 * rk.random()          # kule tuketimi / chiller
        for i in range(GECMIS_GUN):
            gun = bugun - timedelta(days=i)
            if senaryo == "veri_yok" and gun == dun:
                continue                      # dun verisi bilerek eksik

            # Mevsimsellik: yaz zirvesi, kis dibi. Ilk surumde tum gunler ayni
            # seviyedeydi; yillik trend grafigi duz cikiyor ve "gecen aya gore
            # %244 artis" gibi anlamsiz karsilastirmalar uretiyordu.
            yaz = _mevsim(gun)                         # 0 = kis, 1 = yaz
            gunluk = 0.92 + 0.16 * rnd.random()        # gunden gune dalgalanma
            hafta_sonu = 0.93 if gun.weekday() >= 5 else 1.0
            # Gercek Maslak: kis ~56 MWh, temmuz ~73 MWh (yaz/kis ~1,3)
            toplam = round(taban * (0.88 + 0.26 * yaz) * gunluk * hafta_sonu)

            # Sogutma yazin artar, kazan dogalgazi kisin.
            # GERCEKCI SEVIYELER (25.10.2026, sunum oncesi): hastanede soguma
            # yazin elektrigin ~%30-38'i, kisin ~%8'i (sogutma payi).
            sogutma_pay = (0.08 + 0.24 * yaz) * kat_sogutma
            chiller = round(toplam * sogutma_pay * 0.85)
            vrf = round(toplam * sogutma_pay * 0.15)
            mcc = round(toplam * 0.15)          # gercek Maslak MCC payi ~%15
            kojen_var = lok_id in ("maslak", "izmir", "ankara")
            kojen = round(toplam * oran_kojen) if kojen_var else 0
            sebeke = toplam - kojen
            # Kazan gazi m2'ye baglidir (elektrige degil). Gercek Maslak
            # (kojenli): kisin ~0,16, yazin ~0,02 m3/m2/gun, yillik ort. 0,117.
            # Kojensiz hastanede atik isi yok, kazan ~%30 fazla yakar.
            kazan = round(lok_m2 * (0.02 + 0.17 * (1 - yaz)) * kat_kazan
                          * (1.0 if kojen_var else 1.3) * gunluk)

            # Dis hava sehre gore kayar (Adana sicak, Kayseri soguk).
            #
            # Gunluk sapma LOKASYONA gore degil GUNE gore uretilir: ayni
            # sehirdeki hastaneler ayni havayi gormeli. Ilk surumde sapma her
            # lokasyon icin bagimsiz cekiliyordu ve kart "ADANA 29.8 °C /
            # ADANA ORT. 34.8 °C" gibi ayni sehirde 5 derece fark gosteriyordu.
            dis_hava = round(6 + 24 * yaz + SEHIR_SICAKLIK_FARKI.get(lok_id, 0.0)
                             + _gun_sapmasi(gun), 1)

            # Chiller set, oto-set kuralinin ta kendisi: hava sicaksa dusuk set.
            # Boylece sunumda "sicak sehir = daha dusuk set" iliskisi gorunur.
            if dis_hava >= 26:
                ch_set = 6.5
            elif dis_hava >= 23:
                ch_set = 7.0
            elif dis_hava >= 7:
                ch_set = 7.5
            else:
                ch_set = 8.0

            ch_yuk = round((35 + 45 * yaz) + rnd.randint(-8, 8))
            if gun == dun and senaryo == "kritik_yuk":
                ch_yuk = 96
            if gun == dun and senaryo == "set_yuksek":
                ch_set = 10.5

            kule = round(chiller * kule_orani)
            satir_kirilim = {}
            for _i, _v in enumerate(_bol(chiller, ch_agirlik), 1):
                satir_kirilim["Chiller%d_kWh" % _i] = _v
            for _i, _v in enumerate(_bol(kule, kule_agirlik), 1):
                satir_kirilim["Kule%d_kWh" % _i] = _v
            for _i, _v in enumerate(_bol(mcc, mcc_agirlik), 1):
                satir_kirilim["MCC%d_kWh" % _i] = _v
            for _i, _v in enumerate(_bol(sebeke, trafo_agirlik), 1):
                satir_kirilim["TRDP%d_kWh" % _i] = _v

            energy.append({
                "lokasyon_id": lok_id,
                "Tarih": gun.isoformat(),
                "Toplam_Hastane_Tuketim_kWh": toplam,
                "Sebeke_Tuketim_kWh": sebeke,
                "Kojen_Uretim_kWh": kojen,
                "MCC_Tuketim_kWh": mcc,
                "Chiller_Tuketim_kWh": chiller,
                "Chiller_Adet": n_ch,
                "VRF_Split_Tuketim_kWh": vrf,
                "Toplam_Sogutma_Tuketim_kWh": chiller + vrf,
                # Kuleler chiller ve MCC'den AYRI sayilir; diger yuk kalan kisimdir
                "Diger_Yuk_kWh": max(0, toplam - mcc - chiller - vrf - kule),
                **satir_kirilim,
                "Kazan_Dogalgaz_m3": kazan,
                # Gaz motoru: 1 m3 gazdan ~4,0 kWh elektrik (gercek Maslak 25.383 / 6.377)
                "Kojen_Dogalgaz_m3": round(kojen / 4.0) if kojen else 0,
                # Gercek Maslak suyu ~29 L/m2/gun (kis 21, yaz 37)
                "Su_Tuketimi_m3": round(lok_m2 * (0.021 + 0.016 * yaz) * kat_su
                                        * gunluk * hafta_sonu, 1),
                "Dis_Hava_Sicakligi_C": dis_hava,
                "Chiller_Set_Temp_C": ch_set,
                "Chiller_Load_Percent": max(0, min(100, ch_yuk)),
            })

        # ── bakim_kartlari ──
        if senaryo == "ariza":
            kartlar.append({"lokasyon_id": lok_id, "cihaz": "AHU-3",
                            "kart": {"supply_sensor": "FAULTY", "notes": "sensör aralık dışı"},
                            "updated_at": datetime.now(timezone.utc).isoformat(),
                            "updated_by": "SISTEM"})
        # ── bildirimler ──
        if senaryo in ("ariza", "kritik_yuk"):
            bildirimler.append({
                "id": len(bildirimler) + 1, "lokasyon": lok_id,
                "mesaj": f"{kisa}: otomatik analiz tamamlandı — dikkat gerektiren bulgu var",
                "gonderen": "SIMULASYON", "oncelik": "yuksek", "okundu": False,
                "created_at": datetime.now(timezone.utc).isoformat(),
            })

    # Oto-set: mevcut donemin TERSI kaydedilir ki ilk kontrolde gecis tetiklensin
    saat = datetime.now(IST).hour
    simdiki = "gunduz" if 5 <= saat < 22 else "gece"
    ters = "gece" if simdiki == "gunduz" else "gunduz"

    ayarlar = [
        {"key": "oto_set_aktif", "value": "true"},
        {"key": "oto_mod_chiller", "value": "serin"},
        {"key": "oto_mod_diger", "value": "sogutma"},
        {"key": "oto_donem", "value": ters},          # ← gecisi tetikler
        {"key": "oto_gunduz_saat", "value": "5"},
        {"key": "oto_gece_saat", "value": "22"},
        {"key": "hedef_esikleri", "value": json.dumps(HEDEF_ESIKLERI)},
        {"key": "m2_degerler", "value": json.dumps({l: m for l, _, m in LOKASYONLAR})},
    ]

    # ── Oto-set gecis kayitlari ──
    # Sahada lokasyon her donem gecisinde buraya yazar; panel "son gecisler"
    # sayisini ve gecis kayitlari penceresini bundan uretir. Sunumda bos
    # kalinca pencere hic gorunmuyordu.
    oto_log = []
    _simdi = datetime.now(IST)
    for _g in range(5):
        _gun = _simdi - timedelta(days=_g)
        for _tip, _eski, _yeni, _sayi in (
                ("chiller", "sicak", "serin", 5),
                ("diger", "isitma", "sogutma", 6)):
            oto_log.append({
                "tip": _tip if _g % 2 == 0 else _tip + "_yenileme",
                "eski_mod": _eski, "yeni_mod": _yeni,
                "tahmin_ort": round(24.0 - _g * 1.4, 1),
                "komut_sayisi": _sayi,
                "lokasyonlar": "maslak",
                "created_at": _gun.replace(hour=5, minute=0, second=0,
                                           microsecond=0).isoformat(),
            })
    oto_log.sort(key=lambda k: k["created_at"], reverse=True)

    return {
        "lokasyonlar": lokasyonlar,
        "energy_data": energy,
        "bakim_kartlari": kartlar,
        "lokasyon_noktalar": noktalar,
        "bildirimler": bildirimler,
        "ayarlar": ayarlar,
        "oto_mod_log": oto_log,
        "komutlar": [],
        "canli_guc": [],          # her istekte canli_guc_tazele() doldurur
        "guncellemeler": [],
        "hvac_summary": [],
        "ai_analizler": [],
        "dis_hava_log": [],
        "lisanslar": [],
        **agent_ornek_veri(),
    }


def agent_ornek_veri():
    """Agent katmanları için örnek tur, bulgu ve rapor (Yönetim > Agent katmanları).

    Maslak'ın Enerji agent'ı turunu atmış, bir açık bulgusu var; üst agent bu bulgu
    için raporu henüz açmamış (sunucudaki üst agent döngüsü açar). Bir de kapanmış
    örnek rapor var. Bodrum'un agent'ı 2 saattir susuyor (çapraz kontrol örneği).
    """
    an = datetime.now(timezone.utc)
    iso = lambda dk: (an - timedelta(minutes=dk)).isoformat()
    kontroller = [{"kod": k, "ad": a, "durum": d, "mesaj": m} for k, a, d, m in (
        ("gunluk_dongu", "Günlük döngü", "gecti", ""),
        ("sayac_erisimi", "Sayaç erişimi", "gecti", ""),
        ("donmus_veri", "Donmuş veri", "gecti", ""),
        ("veri_kalitesi", "Veri kalitesi", "gecti", ""),
        ("diyagram_toplami", "Enerji diyagramı toplamları", "gecti", ""),
        ("yerel_bulut", "Yerel ↔ bulut", "gecti", ""),
        ("hava_durumu", "Hava durumu", "sorun", "09.11.2026 gününün hava verisi boş"),
        ("portal_sagligi", "Portal sağlığı", "gecti", ""))]
    turlar = [
        {"lokasyon_id": "maslak", "agent": "enerji", "tur_zamani": iso(4), "sure_sn": 3.1, "surum": "1.0",
         "ozet": {"toplam": 8, "gecti": 7, "sorun": 1, "atlandi": 0, "hata": 0}, "kontroller": kontroller},
        {"lokasyon_id": "bodrum", "agent": "enerji", "tur_zamani": iso(130), "sure_sn": 2.4, "surum": "1.0",
         "ozet": {"toplam": 8, "gecti": 8, "sorun": 0, "atlandi": 0, "hata": 0},
         "kontroller": [dict(k, durum="gecti", mesaj="") for k in kontroller]},
    ]
    bulgular = [{"id": 1, "lokasyon_id": "maslak", "agent": "enerji", "anahtar": "hava_durumu:2026-11-09",
                 "kontrol": "hava_durumu", "bolum": "Tahmin ve trend", "onem": "uyari",
                 "baslik": "09.11.2026 gününün hava verisi boş", "beklenen": "günlük hava özeti dolu",
                 "bulunan": "boş alanlar: Hava_Sicaklik_Ort_C, Hava_Nem_Ort_Yuzde · hava servisi yanıt veriyor",
                 "denenen": "hava servisini yokladı → yanıt veriyor",
                 "tekrar_adimi": "Tahmin ve trend kartlarına bak; Veri Görüntüleme'de Hava_ sütunları",
                 "olasi_yer": "data_bridge.py hava_doldur (açılışta tamamlar)", "kanit": {},
                 "durum": "acik", "ilk_gorulme": iso(300), "son_gorulme": iso(4), "gorulme_sayisi": 20,
                 "acilma_sayisi": 1, "kapanma": None}]
    raporlar = [{"id": 1, "rapor_no": "RPR-%s-001" % (an + timedelta(hours=3)).strftime("%Y-%m%d"),
                 "bulgu_id": None, "lokasyon_id": "maslak", "agent": "enerji", "tur": "ariza", "onem": "orta",
                 "durum": "kapandi", "baslik": "KOJEN-2 sayacı okunamıyor",
                 "icerik": {"agent_ad": "Enerji Portal Agent'ı", "lokasyon": "maslak", "bolum": "Sayaç erişimi",
                            "kontrol": "sayac_erisimi", "beklenen": "günlük okumada kWh değeri",
                            "bulunan": "[Baglanti Hatasi] (192.168.1.32)", "acilma": 1},
                 "olaylar": [{"zaman": iso(600), "olay": "acildi", "metin": "Enerji Portal Agent'ı bildirdi"},
                             {"zaman": iso(420), "olay": "kendiliginden",
                              "metin": "Sorun kendiliğinden geçti: agent sonraki turda görmedi."}],
                 "cozum": "Sorun kendiliğinden geçti: agent sonraki turda görmedi.",
                 "olusturma": iso(600), "guncelleme": iso(420), "kapanma": iso(420)}]
    return {"agent_turlar": turlar, "agent_bulgular": bulgular, "agent_raporlar": raporlar}


VERI = veri_uret()
KILIT = threading.Lock()


# Maslak'taki 27 analizorun tamami (21.10.2026). Tabanlar gercek 19 gunluk
# kWh toplamlarinin saate bolunmesiyle secildi. KOJEN / DOGALGAZ / SU
# sayaclari sahada CANLI OKUNMUYOR; asagidakiler yalnizca SUNUM icindir.
MASLAK_CANLI_TABAN = {
    "TRDP-1": 878.0, "TRDP-2": 702.0, "TRDP-3": 327.0, "TRDP-4": 499.0,
    "CHILLER-1": 109.0, "CHILLER-2": 0.0, "CHILLER-3": 72.0,
    "CHILLER-4": 0.6, "CHILLER-5": 10.0,
    "KULE-1": 15.6, "KULE-2": 4.3, "KULE-3": 3.9,
    "MCC-1": 106.0, "MCC-2": 49.0, "MCC-3": 11.0, "MCC-4": 13.0,
    "MCC-5": 5.0, "MCC-6": 64.0, "MCC-7": 27.0,
    "2BK-MCC-D01": 16.5, "2BK-MCC-D02": 7.4,
    "4BK-MCC-E01": 19.2, "4BK-MCC-E02": 33.4, "4BK-MCC-F01": 20.5,
    "CK-MCC-D01": 20.7, "CK-MCC-E01": 32.6, "CK-MCC-F01": 15.9,
    # Gercek Maslak: gunde ~46.000 kWh kojen, dort makineden ikisi calisir
    "KOJEN-1": 960.0, "KOJEN-2": 945.0, "KOJEN-3": 0.0, "KOJEN-4": 0.0,
    # Gaz: kazan ve kojen girisleri AYRI sayac (18.11.2026, sunum): ozet kartlari
    # "Kojen Dogalgaz" ve "Kazan Dogalgaz" kalemlerini ayri gosterir. Tabanlar
    # yalniz grup ici oran icin; toplam gunluk kayda olceklenir.
    "DOGALGAZ-KAZAN": 210.0,  # m3/h
    "DOGALGAZ-KOJEN": 260.0,  # m3/h
    "SU-ANA": 12.5,          # m3/h
}

# Gunduz profilinin gun ortalamasi: gunluk kWh/24 tabanini bununla bolunce
# canli degerlerin gun toplami gunluk kayitla tutarli kalir.
_GUNDUZ_ORT = 0.55 + 0.45 / math.pi


def _canli_tabanlari():
    """SUNUM: her calisan lokasyon icin sayac -> taban (kW, gaz/su m3/h).

    Her lokasyon kendi son gunluk kaydindan turetilir (TRDPn_kWh,
    ChillerN_kWh, KuleN_kWh, MCCN_kWh, kojen, gaz, su / 24); boylece kart,
    harita, karsilastirma ve gunluk tablo ayni hastane icin ayni buyuklugu
    gosterir. Maslak gercek sayac ADLARINI ve aralarindaki ORANLARI korur,
    toplamlari yine kendi gunluk kaydina olceklenir.
    Kurulmamis (Bodrum) ve cevrimdisi (Kartal) lokasyon canli veri vermez.
    """
    son = {}
    for r in VERI["energy_data"]:
        if r["Tarih"] > son.get(r["lokasyon_id"], {}).get("Tarih", ""):
            son[r["lokasyon_id"]] = r
    tabanlar = {}
    for lok_id, _kisa, _m2 in LOKASYONLAR:
        if lok_id not in son:
            continue
        if SENARYO.get(lok_id, ("normal", ""))[0] in ("kurulmadi", "cevrimdisi"):
            continue
        r = son[lok_id]
        if lok_id == "maslak":
            tabanlar[lok_id] = _maslak_olcekle(r)
            continue
        t = {}
        for onek, ad in (("TRDP%d_kWh", "TRDP-%d"), ("Chiller%d_kWh", "CHILLER-%d"),
                         ("Kule%d_kWh", "KULE-%d"), ("MCC%d_kWh", "MCC-%d")):
            i = 1
            while (onek % i) in r:
                t[ad % i] = float(r[onek % i] or 0) / 24.0
                i += 1
        kojen = float(r.get("Kojen_Uretim_kWh") or 0) / 24.0
        if kojen > 0:
            t["KOJEN-1"], t["KOJEN-2"] = kojen * 0.55, kojen * 0.45
        # Kazan ve kojen gaz girisleri ayri sayac (kojen gazi yalniz kojeni olan yerde)
        t["DOGALGAZ-KAZAN"] = float(r.get("Kazan_Dogalgaz_m3") or 0) / 24.0
        if float(r.get("Kojen_Dogalgaz_m3") or 0) > 0:
            t["DOGALGAZ-KOJEN"] = float(r.get("Kojen_Dogalgaz_m3") or 0) / 24.0
        t["SU-ANA"] = float(r.get("Su_Tuketimi_m3") or 0) / 24.0
        # EDAS giris sayaci (02.11.2026): gunluk sebeke tuketimi / 24
        t["SEBEKE"] = float(r.get("Sebeke_Tuketim_kWh") or 0) / 24.0
        tabanlar[lok_id] = t
    return tabanlar


def _maslak_olcekle(r):
    """Maslak'in gercek sayac listesi, gruplari kendi gunluk kaydina olcekli.

    Gercek tabanlar (gunde ~100 MWh) ornek verideki 15.000 m2'lik Maslak'tan
    (~20 MWh) cok buyuk; olceklenmeden kart W/m2'si diger hastanelerin iki
    kati cikiyor, canli deger ile gunluk tablo celisiyordu.
    """
    gruplar = {
        "TRDP-": float(r.get("Sebeke_Tuketim_kWh") or 0),
        "CHILLER-": float(r.get("Chiller_Tuketim_kWh") or 0),
        "KULE-": float(sum(v for k, v in r.items() if k.startswith("Kule") and isinstance(v, (int, float)))),
        ("MCC-", "2BK-", "4BK-", "CK-"): float(r.get("MCC_Tuketim_kWh") or 0),
        "KOJEN-": float(r.get("Kojen_Uretim_kWh") or 0),
        "DOGALGAZ-KAZAN": float(r.get("Kazan_Dogalgaz_m3") or 0),
        "DOGALGAZ-KOJEN": float(r.get("Kojen_Dogalgaz_m3") or 0),
        "SU-": float(r.get("Su_Tuketimi_m3") or 0),
    }
    t = {}
    for onek, gunluk in gruplar.items():
        adlar = [a for a in MASLAK_CANLI_TABAN if a.startswith(onek)]
        top = sum(MASLAK_CANLI_TABAN[a] for a in adlar) or 1.0
        for a in adlar:
            t[a] = MASLAK_CANLI_TABAN[a] / top * gunluk / 24.0
    # EDAS giris sayaci (02.11.2026): gunluk kayittaki sebeke tuketimi / 24
    t["SEBEKE"] = float(r.get("Sebeke_Tuketim_kWh") or 0) / 24.0
    return t


_CANLI_TABAN = {}


def canli_guc_tazele(simdi=None):
    """Canli sayac degerlerini HER ISTEKTE yeniden uretir (SADECE SUNUM).

    NEDEN HER ISTEKTE: panel birkac saniyede bir soruyor; deger sabit kalirsa
    sunumda "canli" oldugu anlasilmaz. Degerler gercekci bir bantta yavasca
    salinir (saat + kucuk gurultu), sayac ani sicramaz.

    Sunum icin calisan butun lokasyonlar canli gorunur; gercek sistemde
    yalnizca sayaci bagli lokasyon (Maslak, elektrik) yazar. Bu sunucu
    127.0.0.1'de bellekte calisir, canli Supabase'e dokunmaz.
    """
    simdi = simdi or datetime.now(IST)
    if not _CANLI_TABAN:
        _CANLI_TABAN.update(_canli_tabanlari())
    t = simdi.hour + simdi.minute / 60.0
    # Gunduz yuku yuksek, gece dusuk (gercek trafo profiline benzer)
    gunduz = 0.55 + 0.45 * max(0.0, math.sin((t - 6) / 24 * 2 * math.pi))
    zaman = simdi.isoformat(timespec="seconds")
    ts = simdi.timestamp()
    satirlar = []
    # Tabanlar gunluk/24 (saatlik ortalama); profil ortalamasi 1 olacak sekilde
    profil = gunduz / _GUNDUZ_ORT
    for lok_id, taban in _CANLI_TABAN.items():
        for ad, tb in taban.items():
            # Ekran SANIYEDE BIR soruyor: deger her saniye kipirdamali ama
            # sicramamali. Uc farkli periyotlu (9, 2.7, 1.1 sn) yumusak dalga;
            # faz sayac+lokasyon adindan, 19 hastane ayni anda inip cikmasin.
            f = (sum(map(ord, ad + lok_id)) % 100) / 100.0 * 2 * math.pi
            salinim = (0.025 * math.sin(ts / 9.0 + f) + 0.012 * math.sin(ts / 2.7 + 2 * f)
                       + 0.006 * math.sin(ts / 1.1 + 3 * f))
            # Kojen ve su gun icinde pek degismez; gaz ve elektrik profile uyar
            p = 1.0 if ad.startswith(("KOJEN", "SU-")) else profil
            kw = 0.0 if tb <= 0 else tb * p * (1.0 + salinim)
            satirlar.append({
                "lokasyon_id": lok_id,
                "cihaz": ad,
                "kw": round(kw, 1),
                "yontem": "register",
                "aciklama": None,
                "olcum_zamani": zaman,
            })
    with KILIT:
        VERI["canli_guc"] = satirlar


def ping_tazele(simdi=None):
    """Lokasyon ping'lerini SENARYOYA gore su ana gore yeniden hesaplar.

    NEDEN: Portal, ping'i 10 dakikadan eski lokasyonu CEVRIMDISI sayar.
    Ilk surumde ping sunucu acildiginda BIR KEZ uretiliyordu; demo 10 dk'dan
    uzun acik kalinca butun hastaneler cevrimdisina dusuyordu (sunumda
    "hepsi kapali" gorunuyordu). Artik her `lokasyonlar` isteginde:
      normal / diger senaryolar -> 30 sn once  (CEVRIMICI)
      cevrimdisi (Kartal)       -> 3 saat once (CEVRIMDISI)
      kurulmadi (Bodrum)        -> yok         (KURULMADI)
    """
    simdi = simdi or datetime.now(IST)
    with KILIT:
        for r in VERI["lokasyonlar"]:
            senaryo = SENARYO.get(r["lokasyon_id"], ("normal", ""))[0]
            if senaryo == "kurulmadi":
                ping = None
            elif senaryo == "cevrimdisi":
                ping = (simdi - timedelta(hours=3)).isoformat(timespec="seconds")
            else:
                ping = (simdi - timedelta(seconds=30)).isoformat(timespec="seconds")
            r["ping_zamani"] = ping
            r["son_sync"] = ping
SAYAC = {"komut": 0, "log": 0, "ayar_yazma": 0, "istek": 0}
YOL_SAYAC = {}


# ══════════════════════════════════════════════════════════════════════════
# Mini PostgREST
# ══════════════════════════════════════════════════════════════════════════
def _filtre_uygula(satirlar, sorgu):
    """key=eq.x, lokasyon=in.(a,b), Tarih=gte.x gibi filtreleri uygular."""
    sonuc = satirlar
    for alan, degerler in sorgu.items():
        if alan in ("select", "order", "limit", "offset"):
            continue
        ifade = degerler[0]
        if "." not in ifade:
            continue
        op, _, deger = ifade.partition(".")
        if op == "eq":
            sonuc = [r for r in sonuc if str(r.get(alan)) == deger]
        elif op == "neq":
            sonuc = [r for r in sonuc if str(r.get(alan)) != deger]
        elif op == "in":
            liste = [x.strip().strip('"') for x in deger.strip("()").split(",")]
            sonuc = [r for r in sonuc if str(r.get(alan)) in liste]
        elif op == "gte":
            sonuc = [r for r in sonuc if str(r.get(alan)) >= deger]
        elif op == "lte":
            sonuc = [r for r in sonuc if str(r.get(alan)) <= deger]
        elif op == "gt":
            sonuc = [r for r in sonuc if str(r.get(alan)) > deger]
        elif op == "lt":
            sonuc = [r for r in sonuc if str(r.get(alan)) < deger]
        elif op == "like":
            onek = deger.rstrip("*%")
            sonuc = [r for r in sonuc if str(r.get(alan)).startswith(onek)]
    return sonuc


def _sirala(satirlar, sorgu):
    if "order" not in sorgu:
        return satirlar
    ifade = sorgu["order"][0]
    alan = ifade.split(".")[0]
    ters = "desc" in ifade
    try:
        return sorted(satirlar, key=lambda r: (r.get(alan) is None, r.get(alan)), reverse=ters)
    except TypeError:
        return satirlar


class Islek(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass                                    # sessiz

    def _yaz(self, govde, kod=200):
        veri = json.dumps(govde, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(veri)))
        self.send_header("Content-Range", "0-%d/*" % max(0, len(govde) - 1)
                         if isinstance(govde, list) else "0-0/*")
        self.end_headers()
        self.wfile.write(veri)

    def _tablo(self):
        yol = urlparse(self.path).path
        if yol.startswith("/rest/v1/"):
            return yol[len("/rest/v1/"):]
        return None

    def do_GET(self):
        with KILIT:
            SAYAC["istek"] += 1
        yol = urlparse(self.path).path
        sorgu = parse_qs(urlparse(self.path).query)
        if not yol.startswith("/_sim/"):
            with KILIT:
                anahtar = self.path[:120] + " | Range=" + str(self.headers.get("Range"))
                YOL_SAYAC[anahtar] = YOL_SAYAC.get(anahtar, 0) + 1

        if yol == "/_sim/ozet":
            return self._yaz({"sayaclar": SAYAC,
                              "komut_sayisi": len(VERI["komutlar"]),
                              "log_sayisi": len(VERI["oto_mod_log"]),
                              "lokasyon_sayisi": len(VERI["lokasyonlar"]),
                              "enerji_satiri": len(VERI["energy_data"])})
        if yol == "/_sim/komutlar":
            return self._yaz(VERI["komutlar"])
        if yol == "/_sim/yollar":
            # Hangi sorgu kac kez atildi? Sayfalama dongusu gibi bir yerde
            # takilma olup olmadigini teshis etmek icin.
            return self._yaz(sorted(YOL_SAYAC.items(), key=lambda x: -x[1])[:25])

        tablo = self._tablo()
        if tablo is None or tablo not in VERI:
            return self._yaz([], 200)

        if tablo == "lokasyonlar":
            ping_tazele()
        if tablo == "canli_guc":
            canli_guc_tazele()

        satirlar = _sirala(_filtre_uygula(VERI[tablo], sorgu), sorgu)

        # ── SAYFALAMA — SONSUZ DONGU TUZAGI ───────────────────────────────
        # supabase-py'nin .range(a, b) cagrisi sunucuya `offset` ve `limit`
        # SORGU PARAMETRESI olarak gelir (Range basligi olarak degil).
        # Ilk surum `offset`i yok sayiyordu: portal 2. sayfayi istedigine
        # inaniyor ama yine ILK 1000 satiri aliyordu. Gelen satir sayisi hep
        # sayfa boyuna esit oldugu icin "son sayfa" kosulu hic saglanmiyor,
        # dongu sonsuza kadar donuyordu. 430 gunluk veriye gecilince sayfa
        # hic acilmaz oldu (sunum makinesinde kilitlenme demekti); 40 gunluk
        # veride tek sayfaya sigdigi icin hata gorunmuyordu.
        try:
            ofset = int(sorgu["offset"][0]) if "offset" in sorgu else 0
        except (ValueError, IndexError):
            ofset = 0
        try:
            adet = int(sorgu["limit"][0]) if "limit" in sorgu else None
        except (ValueError, IndexError):
            adet = None
        satirlar = satirlar[ofset:] if adet is None else satirlar[ofset:ofset + adet]

        # Range basligi — bazi istemciler sayfalamayi boyle yapar.
        # "0-999" ve "items=0-999" bicimlerinin ikisi de kabul edilir.
        aralik = self.headers.get("Range")
        if aralik and "offset" not in sorgu:
            eslesme = re.search(r"(\d+)\s*-\s*(\d+)", aralik)
            if eslesme:
                bas, son = int(eslesme.group(1)), int(eslesme.group(2))
                satirlar = satirlar[bas:son + 1]
        return self._yaz(satirlar)

    def _govde_oku(self):
        uzunluk = int(self.headers.get("Content-Length") or 0)
        if not uzunluk:
            return None
        try:
            return json.loads(self.rfile.read(uzunluk).decode("utf-8"))
        except Exception:
            return None

    def _sql_durumu(self):
        """synapse_sql_durumu() RPC taklidi (Yönetim > SQL (canlı) sekmesi)."""
        adaylar = ("created_at", "olcum_zamani", "timestamp", "updated_at", "son_sync", "Tarih")
        tablolar = []
        for ad, satirlar in sorted(VERI.items()):
            if not isinstance(satirlar, list) or "/" in ad:
                continue
            ornek = satirlar[0] if satirlar and isinstance(satirlar[0], dict) else {}
            zs = next((a for a in adaylar if a in ornek), None)
            son = max((str(r.get(zs)) for r in satirlar if r.get(zs)), default=None) if zs else None
            tablolar.append({"tablo": ad, "satir": len(satirlar), "olu_satir": 0,
                             "eklenen": len(satirlar), "guncellenen": 0, "silinen": 0,
                             "son_vacuum": None, "son_analyze": None, "rls": True,
                             "politika": 4, "sutun": len(ornek), "zaman_sutunu": zs,
                             "son_kayit": son})
        ed = VERI.get("energy_data") or [{}]
        return {"olculme": datetime.now(timezone.utc).isoformat(),
                "surum": "16.15 (simülasyon)",
                "baslangic": (datetime.now(timezone.utc) - timedelta(days=3, hours=2)).isoformat(),
                "saat_dilimi": "UTC", "veritabani_bayt": 12 * 1024 ** 2,
                "baglantilar": [{"kullanici": "authenticator", "uygulama": "PostgREST 16.5", "adet": 3}],
                "bekleyen_kilit": 0,
                "istatistik": {"commit": SAYAC["istek"], "rollback": 0, "kilitlenme": 0,
                               "gecici_dosya_bayt": 0, "sifirlanma": None},
                "tablolar": tablolar,
                "energy_data_sutunlari": [{"ad": k, "tur": "real"} for k in ed[0].keys()],
                "sema_gecmisi": [{"dosya": "001_sql_durumu_olcumu.sql",
                                  "ozet": "Yönetim sayfası canlı SQL durumu (simülasyon)",
                                  "uygulayan": "canliizlemedev",
                                  "uygulandi": datetime.now(timezone.utc).isoformat()}]}

    def do_POST(self):
        tablo = self._tablo()
        if tablo == "rpc/synapse_sql_durumu":
            self._govde_oku()
            return self._yaz(self._sql_durumu())
        govde = self._govde_oku()
        if tablo is None or govde is None:
            return self._yaz([], 200)
        kayitlar = govde if isinstance(govde, list) else [govde]
        with KILIT:
            VERI.setdefault(tablo, [])
            # UPSERT davranisi — gercek Supabase'de bu tablolarin birincil
            # anahtari var ve Prefer: resolution=merge-duplicates ile UZERINE
            # YAZILIR. Mock bunu taklit etmezse ayni cihaz icin mukerrer satir
            # olusur ve test yaniltici sonuc verir.
            ANAHTAR = {
                "agent_turlar": ("lokasyon_id", "agent"),
                "aylik_raporlar": ("lokasyon_id", "donem"),
                "aylik_ozetler": ("lokasyon_id", "donem"),
                "ayarlar": ("key",),
                "bakim_kartlari": ("lokasyon_id", "cihaz"),
                "lokasyonlar": ("lokasyon_id",),
            }
            if tablo in ANAHTAR:
                alanlar = ANAHTAR[tablo]
                for k in kayitlar:
                    esles = [r for r in VERI[tablo]
                             if all(r.get(a) == k.get(a) for a in alanlar)]
                    if esles:
                        esles[0].update(k)
                    else:
                        VERI[tablo].append(k)
                if tablo == "ayarlar":
                    SAYAC["ayar_yazma"] += len(kayitlar)
            else:
                for k in kayitlar:
                    k.setdefault("created_at", datetime.now(timezone.utc).isoformat())
                    if tablo == "agent_raporlar":     # kimlik sütunu taklidi
                        k.setdefault("id", max([r.get("id", 0) for r in VERI[tablo]] or [0]) + 1)
                VERI[tablo].extend(kayitlar)
                if tablo == "komutlar":
                    SAYAC["komut"] += len(kayitlar)
                if tablo == "oto_mod_log":
                    SAYAC["log"] += len(kayitlar)
        return self._yaz(kayitlar, 201)

    def do_PATCH(self):
        tablo = self._tablo()
        sorgu = parse_qs(urlparse(self.path).query)
        govde = self._govde_oku() or {}
        with KILIT:
            hedef = _filtre_uygula(VERI.get(tablo, []), sorgu)
            for r in hedef:
                r.update(govde)
        return self._yaz(hedef)

    def do_DELETE(self):
        tablo = self._tablo()
        sorgu = parse_qs(urlparse(self.path).query)
        with KILIT:
            silinecek = _filtre_uygula(VERI.get(tablo, []), sorgu)
            VERI[tablo] = [r for r in VERI.get(tablo, []) if r not in silinecek]
        return self._yaz([])


_SUNUCU = {"adres": None}


def sunucu_baslat(port: int = 8099) -> str:
    """Sunucuyu ARKA PLAN THREAD'inde baslatir ve adresini doner.

    Portalin kendi surecinden cagrilmak icindir: boylece sunum makinesinde
    ayrica Python calistirmaya gerek kalmaz, uygulama kendi verisini kendi
    servis eder. Yalnizca 127.0.0.1'e baglanir.

    TEKRAR CAGRILABILIR: Ana sayfa ve lokasyon detay sayfasi ayni surecte
    calisir ve ikisi de bu fonksiyonu cagirir. Ikinci cagrida yeni sunucu
    acilmaz; zaten calisan sunucunun adresi doner. (Aksi halde "port zaten
    kullanimda" hatasi aliniyordu.)
    """
    if _SUNUCU["adres"]:
        return _SUNUCU["adres"]
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), Islek)
        threading.Thread(target=srv.serve_forever, daemon=True,
                         name="sim-sunucu").start()
    except OSError:
        # Port dolu: ayni surecte baska bir modul kopyasi ya da SUNUM_BASLAT
        # ile ayri bir sunucu calisiyor olabilir. Adresi yine de kullaniriz.
        pass
    _SUNUCU["adres"] = "http://127.0.0.1:%d" % port
    return _SUNUCU["adres"]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--port", type=int, default=8099)
    a = p.parse_args()
    print("SIMULASYON SUNUCUSU — http://127.0.0.1:%d" % a.port)
    print("  lokasyon : %d" % len(VERI["lokasyonlar"]))
    print("  enerji   : %d satir" % len(VERI["energy_data"]))
    print("  nokta    : %d" % len(VERI["lokasyon_noktalar"]))
    print("  senaryo  : %s" % ", ".join("%s=%s" % (k, v[0]) for k, v in SENARYO.items()))
    print("  CANLI SUPABASE'E HICBIR ISTEK GITMEZ.")
    ThreadingHTTPServer(("127.0.0.1", a.port), Islek).serve_forever()


if __name__ == "__main__":
    main()
