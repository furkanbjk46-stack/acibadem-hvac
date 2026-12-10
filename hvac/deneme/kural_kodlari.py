# -*- coding: utf-8 -*-
"""Sahanın gördüğü Türkçe kural kodları ve parametre adları (10.12.2026).

Program içinde kural kodları ve ayar anahtarları DEĞİŞMEZ (geçmiş analizler, alarm
sayaçları, Synapse ve lokasyonların ayar dosyaları bu adlarla dolu). Ekranda,
talimat penceresinde, Excel'de ve raporlarda yalnızca buradaki Türkçe karşılıklar
gösterilir. Kaynak: Mekanik_Zeka_Kurallari.xlsx (saha şikâyetleri üzerine Furkan Köse
tarafından düzenlendi). Burada olmayan bir kod olduğu gibi gösterilir.

Bu modül ağır bir şey içe aktarmaz: main_portal, raporlar ve testler kullanır.
"""

# İç kod → ekranda görünen kod
GORUNEN_KOD = {
    # 1. Analiz dışı / ön kontrol
    "FAN_BASMIYOR": "FAN_CALISMIYOR",
    "LOKAL_CALISMA": "MANUEL_CALISMA",
    "SKIP_STOP": "ANALIZ_DISI_KAPALI",
    "SKIP_SENSOR_ARIZA": "ANALIZ_DISI_SENSOR_ARIZASI",
    "SKIP_BASINC_SENSOR_ARIZA": "ANALIZ_DISI_BASINC_SENSORU",
    "SKIP_VERI_YOK": "ANALIZ_DISI_VERI_YOK",
    "TAKILI_SENSOR": "TAKILI_SENSOR",
    "MAINTENANCE": "BAKIMDA",
    "SENSOR_FAULT": "SENSOR_ARIZALI",
    "MISSING_DATA": "VERI_HATASI",
    "VERI_EKSIK": "VERI_EKSIK",
    "STANDBY": "BEKLEMEDE",
    "AMBIGUOUS": "MOD_BELIRSIZ",
    # 2. Hedef ΔT bandı
    "IN_BAND": "HEDEF_BANTTA",
    "NORMAL": "NORMAL",
    "BAND_LOW": "ΔT_HEDEF_ALTINDA",
    "BAND_HIGH": "ΔT_HEDEF_USTUNDE",
    "LOW_DT": "DUSUK_ΔT",
    "HIGH_DT": "YUKSEK_ΔT",
    # 3. Üfleme sıcaklığı
    "NOT_COOLING": "SOĞUTMUYOR",
    "NOT_HEATING": "ISITMIYOR",
    "TERS_DT": "TERS_ΔT",
    "SAT_LOW": "UFLEME_SICAKLIĞI_DUSUK",
    "SAT_HIGH": "UFLEME_SICAKLIĞI_YUKSEK",
    "SAT_WARNING": "UFLEME_SICAKLIK_UYARISI",
    # 4. Verim / vana
    "SIMUL_HEAT_COOL": "ES_ZAMANLI_VANA_ORANI",
    "COOL_EFF_LOW": "SOĞUTMA_ETKISI_DUSUK",
    "HEAT_EFF_LOW": "ISITMA_ETKISI_DUSUK",
    "LOW_FLOW_DETECTED": "DUSUK_DEBI",
    "LOW_DT_SYNDROME": "DUSUK_ΔT_SORUNU",
    "AIR_DT_LOW_COOL": "HAVA_ΔT_DUSUK (Soğutma)",
    # 5. Konfor
    "COMFORT_CAPACITY_FAULT": "KONFOR_SAĞLANAMIYOR_KAPASITE_YETERSIZ",
    "COMFORT_CONTROL_FAULT": "KONFOR_SAĞLANAMIYOR",
    "COMFORT_OVERRIDE": "KONFOR_ONCELIKLI",
    "INSUFFICIENT_CAPACITY": "YETERSIZ_KAPASITE",
    # 6. Chiller
    "CHILLER_BYPASS": "CHILLER_BYPASS",
    "CHILLER_LOW_DT": "CHILLER_ΔT_DUSUK",
    "SEASONAL_CHILLER_TRANSITION": "MEVSIMSEL_CHILLER_GECIS_UYARISI",
}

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
PARAMETRE_ADI = {
    "TARGET_AIR_DT_AHU_COOL": "AHU_SOĞUTMA_HAVA_DT_HEDEFI",
    "TARGET_AIR_DT_AHU_HEAT": "AHU_ISITMA_HAVA_DT_HEDEFI",
    "VALVE_THRESHOLD": "VANA_ESIĞI",
    "TARGET_DT_CHILLER": "CHILLER_HEDEF_DT",
    "TARGET_DT_FCU": "FCU_HEDEF_DT",
    "TARGET_DT_COLLECTOR": "KOLLEKTOR_HEDEF_DT",
    "TARGET_DT_HEAT_EXCHANGER": "KAZAN_ESANJOR_HEDEF_DT",
    "TARGET_DT_HEAT": "ISITMA_HEDEF_DT",
    "TARGET_DT_DEFAULT": "DEFAULT_HEDEF_DT",
    "TOLERANCE_NORMAL": "HEDEF_DT_TOLERANSI",
    "SAT_COOLING_MIN": "SOĞUTMA_MIN_UFLEME",
    "SAT_COOLING_MAX": "SOĞUTMA_MAX_UFLEME",
    "SAT_HEATING_MIN": "ISITMA_MIN_UFLEME",
    "SAT_HEATING_MAX": "ISITMA_MAX_UFLEME",
    "SAT_TOLERANS": "UFLEME_TOLERANS",
    "HEAT_SAT_LOW_THRESHOLD": "ISITMADA_UFLEME_SOGUK_ESIĞI",
    "HIGH_VALVE_THRESHOLD": "VANA_TAM_ACIK_ESIĞI",
    "VALVE_SIMUL_THRESHOLD": "ES_ZAMANLI_VANA_ESIĞI",
    "LOW_DT_THRESHOLD": "DUSUK_DT_ESIĞI",
    "APPROACH_MAX": "YAKLASIM_MAX",
    "CHILLER_BYPASS_DT": "CHILLER_BYPASS_DT",
    "CHILLER_LOW_DT_THRESHOLD": "CHILLER_DUSUK_DT_ESIĞI",
    "COMFORT_DEPARTURE": "KONFOR_SAPMA",
    "COMFORT_CRITICAL_DEPARTURE": "KONFOR_KRITIK_SAPMA",
    "COMFORT_CAPACITY_VALVE": "COMFORT_CAPACITY_VANA",
    "OAT_BIAS_MAX": "DISHAVA_BIAS_MAX",
    "PRESSURE_RUN_MIN_PA": "BASINC_RUN_MIN_PA",
    "PRESSURE_FAULT_MAX_PA": "BASINC_FAULT_MAX_PA",
    "SENSOR_VALID_MIN_C": "SENSOR_SINIR_MIN_C",
    "SENSOR_VALID_MAX_C": "SENSOR_SINIR_MAX_C",
    "TAKILI_OKUMA": "TAKILI_OKUMA",
    "DEBOUNCE_OKUMA": "ARDISIK_OKUMA",
    "DUZELME_OKUMA": "DUZELME_OKUMA",
    "MANUAL_SUPPRESS_HOURS": "ELLE_SUSTURMA_SAATI",
    "SKIP_ESKALASYON_GUN": "ANALIZ_DISI_ESKALASYON_GUN",
}


def gorunen(kod):
    """İç kural kodunun ekranda görünen Türkçe karşılığı (bilinmiyorsa kodun kendisi)."""
    if kod is None:
        return ""
    k = str(kod).strip()
    return GORUNEN_KOD.get(k, k)


def durum_adi(deger):
    """Önem / SAT durumu değerinin Türkçe karşılığı (bilinmiyorsa değerin kendisi)."""
    if deger is None:
        return ""
    d = str(deger).strip()
    return DURUM_ADI.get(d, d)


def parametre_adi(anahtar):
    """Ayar anahtarının Türkçe adı (bilinmiyorsa anahtarın kendisi)."""
    return PARAMETRE_ADI.get(anahtar, anahtar)
