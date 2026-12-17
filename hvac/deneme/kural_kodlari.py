# -*- coding: utf-8 -*-
"""Sahanın gördüğü Türkçe kural kodları ve parametre adları (10.12.2026).

Program içinde kural kodları ve ayar anahtarları DEĞİŞMEZ (geçmiş analizler, alarm
sayaçları, Synapse ve lokasyonların ayar dosyaları bu adlarla dolu). Ekranda,
talimat penceresinde, Excel'de ve raporlarda yalnızca buradaki Türkçe karşılıklar
gösterilir. Kaynak: Mekanik_Zeka_Kurallari.xlsx → kural_tanimlari.py (elle düzenlenmez). Burada olmayan bir kod olduğu gibi gösterilir.

Bu modül ağır bir şey içe aktarmaz: main_portal, raporlar ve testler kullanır.
"""
import kural_tanimlari

# Kaldırılan kurallar: yeni analizde çıkmaz, geçmiş kayıtlarda ve bu ayın alarm raporunda görünür
KALDIRILAN = {"LOW_DT_SYNDROME": ("DUSUK_ΔT_SORUNU", "Düşük ΔT Sendromu")}

# İç kod → ekranda görünen kod
GORUNEN_KOD = {**{k: v[0] for k, v in KALDIRILAN.items()}, **kural_tanimlari.GORUNEN_KOD}

# Önem ve SAT durumu → ekranda görünen Türkçe metin (analiz tablosu "Durum" ve "SAT Durum")
DURUM_ADI = {
    "CRITICAL": "KRİTİK",
    "WARNING": "UYARI",
    "OPTIMAL": "OPTİMAL",
    "NO DATA": "VERİ YOK",
    "VALVE LOW": "VANA DÜŞÜK",
    "VALVE_LOW": "VANA DÜŞÜK",
    "KISMI_YUK": "KISMİ YÜK",
    "CHECK REQUIRED": "KONTROL GEREKLİ",
    "NOT HEATING": "ISITMIYOR",
    "NOT_HEATING": "ISITMIYOR",
    "NOT COOLING": "SOĞUTMUYOR",
    "NOT_COOLING": "SOĞUTMUYOR",
    "INSUFFICIENT HEATING": "ISITMA YETERSİZ",
    "INSUFFICIENT COOLING": "SOĞUTMA YETERSİZ",
    "STANDBY": "BEKLEMEDE",
    "MAINTENANCE": "BAKIMDA",
    "SENSOR_FAULT": "SENSÖR ARIZALI",
    "SAT_LOW": "UFLEME_SICAKLIĞI_DUSUK",
    "SAT_HIGH": "UFLEME_SICAKLIĞI_YUKSEK",
    "SAT_WARNING": "UFLEME_SICAKLIK_UYARISI",
}

# Ayar anahtarı → Excel'de / Ayarlar ekranında görünen ad (anahtar dosyada aynı kalır)
PARAMETRE_ADI = kural_tanimlari.PARAMETRE_ADI


def gorunen(kod):
    """İç kural kodunun ekranda görünen Türkçe karşılığı (bilinmiyorsa kodun kendisi)."""
    if kod is None:
        return ""
    k = str(kod).strip()
    return GORUNEN_KOD.get(k, k)


def kural_metni(kod, alan, **degerler):
    """Alışkanlık kuralı ya da veri uyarısının Excel'deki metni; {alan} yerleri degerler'le dolar."""
    tablo = kural_tanimlari.ALISKANLIK if kod in kural_tanimlari.ALISKANLIK else kural_tanimlari.VERI_UYARI
    return tablo[kod][alan].format(**degerler)


def durum_adi(deger):
    """Önem / SAT durumu değerinin Türkçe karşılığı (bilinmiyorsa değerin kendisi)."""
    if deger is None:
        return ""
    d = str(deger).strip()
    return DURUM_ADI.get(d, d)


def parametre_adi(anahtar):
    """Ayar anahtarının Türkçe adı (bilinmiyorsa anahtarın kendisi)."""
    return PARAMETRE_ADI.get(anahtar, anahtar)
