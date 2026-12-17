
import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)
import sys
if hasattr(sys.stdout, 'reconfigure'):
    sys.stdout.reconfigure(encoding='utf-8')
if hasattr(sys.stderr, 'reconfigure'):
    sys.stderr.reconfigure(encoding='utf-8')

from fastapi import FastAPI, UploadFile, File, Form, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
import csv, io, os, re, datetime, uuid, logging, json, shutil
import pandas as pd
from typing import Optional, Dict, Any, List, Tuple
from dataclasses import dataclass, asdict
from enum import Enum

# Saha tecrübesi kuralları
from rules.temperature_cascade import check_field_experience_rules
from rules.location_config import get_location_config
from kural_kodlari import gorunen as _gorunen_kod, durum_adi as _durum_adi  # sahanın gördüğü Türkçe kural kodu (10.12.2026)


# ================ KONFİGÜRASYON ================
class EngineVersion(Enum):
    V1 = "v1"
    V2 = "v2"

class EquipmentType(Enum):
    AHU = "AHU"
    CHILLER = "CHILLER"
    FCU = "FCU"
    COLLECTOR = "COLLECTOR"
    HEAT_EXCHANGER = "HEAT_EXCHANGER"
    OTHER = "OTHER"

class StatusSeverity(Enum):
    CRITICAL = "CRITICAL"
    WARNING = "WARNING"
    OPTIMAL = "OPTIMAL"
    MISSING_DATA = "MISSING_DATA"

# Konfigürasyon değerleri
CONFIG = {
    "APP_TITLE": "HVAC ΔT Öneri Motoru — Engine v2",
    
    # Hedef ΔT değerleri
    # S7: eski çift anahtar "TARGET_DT_AHU" KALDIRILDI (5/10 karışıklığının köküydü).
    # AHU soğutma hedefi artık DİNAMİK (emiş − 16.5, 4-8 bandı); bu anahtar yalnız
    # emiş verisi yokken fallback'tir ve CONFIG_LIMITS ile 4-8 aralığına zorlanır.
    "TARGET_AIR_DT_AHU_COOL": 5.0,  # 10.12.2026: 6→5 (kural listesi) — AHU hava ΔT fallback (Return-SAT, soğutma) — dinamik hedef esas
    "TARGET_AIR_DT_AHU_HEAT": 10.0, # AHU hava ΔT hedefi (SAT-Return, ısıtma)
    "VALVE_THRESHOLD": 30.0,        # AHU vana minimum analiz eşiği (%) — 10.12.2026: 40→30 (kural listesi)
    "TARGET_DT_CHILLER": 5.0,
    "TARGET_DT_COLLECTOR": 10.0,
    "TARGET_DT_HEAT_EXCHANGER": 10.0,  # 10.12.2026: 8→10 (kural listesi)
    "TARGET_DT_DEFAULT": 5.0,
    "TARGET_DT_HEAT": 15.0,  # Gerçekçi ısıtma devresi ΔT eşiği (eski 25.0)

    # Toleranslar
    "TOLERANCE_CRITICAL": 2.0,  # vana tam açıkken ΔT hedefin bu kadar altına inerse "düşük ΔT sorunu"
    "TOLERANCE_NORMAL": 5.0,  # standart bant toleransı ±5°C (doküman ile eşit — G-2)
    
    # SAT analiz eşikleri
    "SAT_COOLING_MIN": 15.0,  # Soğutma için minimum SAT
    "SAT_COOLING_MAX": 18.0,  # Soğutma için maksimum SAT
    "SAT_HEATING_MIN": 27.0,  # Isıtma için minimum SAT
    "SAT_HEATING_MAX": 30.0,  # Isıtma için maksimum SAT
    "COMFORT_DEPARTURE": 3.0,
    # Konfor sapması derecelendirmesi: bu değerin ÜSTÜNDEKİ sapma "optimizasyon
    # ertelendi" diye geçiştirilmez, KRİTİK kurala döner. Vana bu eşik ve üstünde
    # açıksa kapasite yetersiz; altındaysa kontrol/set sorunu.
    "COMFORT_CRITICAL_DEPARTURE": 6.0,
    "COMFORT_CAPACITY_VALVE": 90.0,

    # Skorlama parametreleri
    "SCORE_DEPARTURE_WEIGHT": 1.5,
    "SCORE_LOW_DT_BONUS": 4.0,
    "SCORE_COMFORT_PENALTY": 2.0,
    "SCORE_CRITICAL_THRESHOLD": 7.0,
    
    # Approach analizi
    "APPROACH_MAX": 10.0,  # COOL_EFF_LOW tetik eşiği (Supply-Inlet approach). 7.0'dan 10.0'a yükseltildi - false positive azaltmak için
    
    # Low ΔT sendromu eşikleri
    "LOW_DT_THRESHOLD": 3.0,
    "HIGH_VALVE_THRESHOLD": 90,
    "VALVE_SIMUL_THRESHOLD": 5,
    
    # Chiller teşhis eşikleri
    "CHILLER_BYPASS_DT": 1.0,
    "CHILLER_LOW_DT_THRESHOLD": 3.0,
    "SAT_TOLERANS": 3.0,  # SAT min/max eşiklerinde ± tolerans — 10.12.2026: 1→3 (kural listesi)

    # OAT bias (soğuk havada hedef ΔT düşer, sıcak havada artar — AHU için)
    "OAT_BIAS_MAX": 2.0,
    
    # Plant collector patterns
    "PLANT_COLLECTOR_PATTERNS": ["ana", "main", "header", "kollekt", "collector", "primary", "primer"],
    
    # Bina bilgileri
    "BUILDING_AREA_M2": 0,  # Hastane toplam alan (m²) - 0 ise m² bazlı metrikler gösterilmez
    
    # Birim fiyat / TL maliyet KALDIRILDI (28.10.2026): portal ve raporlar
    # yalnız kWh / m³ üzerinden çalışır, hiçbir yerde TL gösterilmez.

    # Otomatik AHU analizinin sıklığı (dakika, 5 ve katları). cloud_sync her dakika okur:
    # yeniden başlatma gerekmez (16.12.2026'ya kadar kodda sabit 120 idi).
    "ANALIZ_PERIYOT_DK": 120,

    # Rapor zamanlayıcı ayarları
    "DAILY_REPORT_HOUR": 17,      # Günlük rapor saati (0-23)
    "DAILY_REPORT_MINUTE": 0,     # Günlük rapor dakikası (0-59)
    "MONTHLY_REPORT_DAY": 5,      # Aylık rapor günü (1-28)
    "MONTHLY_REPORT_HOUR": 17,    # Aylık rapor saati (0-23)

    # SAĞLAMLAŞTIRMA F5 — ön koşul kapısı eşikleri
    "PRESSURE_RUN_MIN_PA": 20.0,      # üstü = fan çalışıyor
    "PRESSURE_FAULT_MAX_PA": 1500.0,  # üstü = basınç sensörü arızası (QBM2030 saturasyon)
    "SENSOR_VALID_MIN_C": 1.0,        # üfleme/emiş geçerli alt sınır (0 = tipik arıza)
    "SENSOR_VALID_MAX_C": 50.0,       # geçerli üst sınır (100 = tipik arıza)
    "MANUAL_SUPPRESS_HOURS": 24,      # elle OK'a çekme = bu kadar saat susturma
    # Emiş (iç ortam dönüş havası) bu aralığın dışında VE setten konfor kritik sapmasından
    # uzaksa değer inandırıcı sayılmaz: emişe dayanan teşhis üretilmez (16.12.2026).
    "EMIS_MAKUL_MIN_C": 10.0,
    "EMIS_MAKUL_MAX_C": 35.0,
    "DEBOUNCE_OKUMA": 2,              # kapı durumu değişimi için ardışık aynı okuma
    "DUZELME_OKUMA": 3,               # sensör 'düzeldi' için ardışık geçerli okuma
    "TAKILI_OKUMA": 12,               # takılı sensör şüphesi (~6 saat)
    "SKIP_ESKALASYON_GUN": 2,         # 10.12.2026: 7→2 (kural listesi) — bu kadar gün analiz dışı → rapor üstüne eskalasyon
}

# ═══════════ SAĞLAMLAŞTIRMA F5 — CONFIG GOVERNANCE ═══════════
# Aralık dışı config değeri uygulamayı AÇTIRMAZ (fail-fast) — "5 mi 10 mu"
# sınıfı sessiz bozulmalar bir daha yaşanmasın. Aynı doğrulama ayar kaydetme
# yolunda da çalışır (UI'dan geçersiz değer anında reddedilir).
CONFIG_LIMITS = {
    "ANALIZ_PERIYOT_DK": (5, 240),
    "TARGET_AIR_DT_AHU_COOL": (4.0, 8.0),
    "TARGET_DT_CHILLER": (2.0, 7.0),
    "SAT_COOLING_MIN": (12.0, 17.0), "SAT_COOLING_MAX": (16.0, 20.0),
    "COMFORT_DEPARTURE": (1.0, 6.0), "OAT_BIAS_MAX": (0.0, 3.0),
    "PRESSURE_RUN_MIN_PA": (10.0, 100.0), "PRESSURE_FAULT_MAX_PA": (1000.0, 3000.0),
    "SENSOR_VALID_MIN_C": (0.5, 5.0), "SENSOR_VALID_MAX_C": (45.0, 60.0),
    "MANUAL_SUPPRESS_HOURS": (1, 72),
    # Eşzamanlı ısıtma+soğutma eşiği (17.10.2026'da koddan ayara bağlandı).
    # Çok düşük: sızdıran vana bile alarm üretir. Çok yüksek: gerçek
    # eşzamanlılık gözden kaçar.
    "VALVE_SIMUL_THRESHOLD": (1.0, 20.0),
}

def config_dogrula(cfg: dict) -> list:
    """Config değerlerini CONFIG_LIMITS'e göre doğrular; hata listesi döner (boş=geçerli)."""
    hatalar = []
    for anahtar, (alt, ust) in CONFIG_LIMITS.items():
        if anahtar not in cfg:
            continue
        try:
            v = float(cfg[anahtar])
        except (TypeError, ValueError):
            hatalar.append(f"{anahtar}: sayısal değil ({cfg[anahtar]!r})")
            continue
        if not (alt <= v <= ust):
            hatalar.append(f"{anahtar}: {v} aralık dışı (izin: {alt}-{ust})")
    try:
        if float(cfg.get("ANALIZ_PERIYOT_DK", 120)) % 5:
            hatalar.append("ANALIZ_PERIYOT_DK: 5 dakika ve katları olmalı (ör. 5, 10, 15, 30, 60, 120)")
    except (TypeError, ValueError):
        pass                                  # sayısal değil: yukarıda bildirildi
    # Çapraz kontrol: fallback hedef + bias, tipik emişle (24) ulaşılabilir olmalı
    try:
        if (float(cfg.get("TARGET_AIR_DT_AHU_COOL", 5)) + float(cfg.get("OAT_BIAS_MAX", 2))
                > 24.0 - float(cfg.get("SAT_COOLING_MIN", 15))):
            hatalar.append(
                "ÇAPRAZ: TARGET_AIR_DT_AHU_COOL + OAT_BIAS_MAX > 24 − SAT_COOLING_MIN "
                "— hedef tipik emişle ulaşılamaz, SAT bandıyla fiziksel çelişki")
    except (TypeError, ValueError):
        pass
    # Eski anahtar tespiti (S7): TARGET_DT_AHU artık yasak
    if "TARGET_DT_AHU" in cfg:
        hatalar.append("TARGET_DT_AHU: KALDIRILDI — hvac_settings.json'dan silin "
                       "(AHU hedefi artık dinamik; fallback: TARGET_AIR_DT_AHU_COOL)")
    return hatalar

# ================ AYAR YÖNETİMİ ================
# Eski hardcoded yollar — geriye uyumluluk için tutuluyor
# Yeni kod _get_settings_file() / _get_maintenance_file() kullanmalı
SETTINGS_FILE = yollar.yol("configs/hvac_settings.json", os.path.dirname(__file__))
MAINTENANCE_FILE = yollar.yol("configs/maintenance_cards.json", os.path.dirname(__file__))
DEFAULT_CONFIG = CONFIG.copy()  # Varsayılan ayarları sakla

AHU_SAT_LIMITLERI_FILE = yollar.yol("configs/ahu_sat_limitleri.json", os.path.dirname(__file__))

# Çıkış denetimi (değişmez kurallar) — testlerle ortak kaynak
import kural_denetim
DENETIM_SAYACI = {"kontrol": 0, "ihlal": 0}
AHU_NOKTA_KONFIG_FILE = yollar.yol("configs/ahu_nokta_konfig.json", os.path.dirname(__file__))

_NOKTA_SETI_CACHE = {"mtime": None, "veri": {}}

def _nokta_var(location: str, name: str) -> dict:
    """Santralde hangi nokta tiplerinin TANIMLI olduğunu döndürür (kapı katmanı için).
    {'basinc': bool, 'sat': bool, 'return': bool, 'start': bool}
    Konfig dosyası değişirse cache otomatik yenilenir."""
    try:
        # Okuma (ahu_collector) ile AYNI dosya: iki kopyadan en son düzenlenen (ayar_yollari, 12.11.2026)
        try:
            import ayar_yollari
            _yol = ayar_yollari.nokta_konfig_yolu()
        except Exception:
            _yol = AHU_NOKTA_KONFIG_FILE
        mt = (_yol, os.path.getmtime(_yol))
        if _NOKTA_SETI_CACHE["mtime"] != mt:
            with open(_yol, "r", encoding="utf-8") as f:
                konfig = json.load(f)
            veri = {}
            for p in konfig:
                k = (p.get("lokasyon", ""), p.get("ahu_adi", ""))
                s = veri.setdefault(k, {"basinc": False, "sat": False, "return": False, "start": False,
                                        "sogutma": False, "isitma": False})
                t = p.get("nokta_tipi", "")
                if t.startswith("Basınç"):
                    s["basinc"] = True
                elif t.startswith("SAT"):
                    s["sat"] = True
                elif t.startswith("Return"):
                    s["return"] = True
                elif t == "Start/Stop":
                    s["start"] = True
                elif t.startswith("Cool Valve"):
                    s["sogutma"] = True
                elif t.startswith("Heat Valve"):
                    s["isitma"] = True
            _NOKTA_SETI_CACHE["mtime"] = mt
            _NOKTA_SETI_CACHE["veri"] = veri
        return _NOKTA_SETI_CACHE["veri"].get(
            (location, name), {"basinc": False, "sat": True, "return": True, "start": False,
                "sogutma": True, "isitma": True})
    except Exception:
        return {"basinc": False, "sat": True, "return": True, "start": False,
                "sogutma": True, "isitma": True}
AHU_TASARIM_KAPASITE_FILE = yollar.yol("configs/ahu_tasarim_kapasiteleri.json", os.path.dirname(__file__))
AHU_TASARIM_ISITMA_KAPASITE_FILE = yollar.yol("configs/ahu_tasarim_isitma_kapasiteleri.json", os.path.dirname(__file__))
CHILLER_FCU_AYARLAR_FILE = yollar.yol("configs/chiller_fcu_ayarlari.json", os.path.dirname(__file__))

def _ahu_sat_limit(location: str, name: str, tip: str):
    """Verilen AHU için tanımlı özel SAT limitini döndürür (yoksa None).
    tip: 'cooling' veya 'heating'."""
    try:
        with open(AHU_SAT_LIMITLERI_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data.get(location, {}).get(name, {}).get(tip)
    except Exception:
        return None

def _ahu_ufleme_araligi(location: str, name: str, mode: str):
    """Santralin o moddaki üfleme aralığı: (alt, üst, tolerans). Ayarlar ekranı + santrale özel
    limit (soğutmada üst sınırın, ısıtmada alt sınırın yerine geçer) — motordaki SAT kontrolüyle aynı."""
    if "HEAT" in (mode or "").upper():
        alt, ust = CONFIG["SAT_HEATING_MIN"], CONFIG["SAT_HEATING_MAX"]
        ozel = _ahu_sat_limit(location, name, "heating")
        if ozel is not None:
            alt = ozel
            ust = max(ust, alt)
    else:
        alt, ust = CONFIG["SAT_COOLING_MIN"], CONFIG["SAT_COOLING_MAX"]
        ozel = _ahu_sat_limit(location, name, "cooling")
        if ozel is not None:
            ust = ozel
            alt = min(alt, ust)
    return alt, ust, CONFIG["SAT_TOLERANS"]

def _get_settings_file(location_id: str = None) -> str:
    """Ayar dosyası yolunu döndür."""
    return yollar.yol("configs/hvac_settings.json", os.path.dirname(__file__))

def _get_maintenance_file(location_id: str = None) -> str:
    """Bakım kartı dosyası yolunu döndür."""
    return yollar.yol("configs/maintenance_cards.json", os.path.dirname(__file__))

# ================ BAKIM KARTI YÖNETİMİ ================
MAINTENANCE_COMPONENTS = [
    "heating_valve_body", "heating_valve_signal",
    "cooling_valve_body", "cooling_valve_signal",
    "supply_sensor", "return_sensor", "pressure_sensor"
]
MAINTENANCE_STATUSES = ["OK", "FAULTY", "MAINTENANCE", "N/A"]
MAINTENANCE_LABELS = {
    "heating_valve_body": "Isıtma Vanası Gövde",
    "heating_valve_signal": "Isıtma Vanası 0-10V",
    "cooling_valve_body": "Soğutma Vanası Gövde",
    "cooling_valve_signal": "Soğutma Vanası 0-10V",
    "supply_sensor": "Üfleme Sensör",
    "return_sensor": "Emiş Sensör"
}

def load_maintenance_cards() -> dict:
    """Bakım kartlarını JSON dosyasından yükle."""
    try:
        if os.path.exists(MAINTENANCE_FILE):
            with open(MAINTENANCE_FILE, 'r', encoding='utf-8') as f:
                return json.load(f)
    except Exception as e:
        print(f"Bakım kartı yükleme hatası: {e}")
    return {"last_updated": None, "updated_by": None, "cards": {}}

def save_maintenance_cards(data: dict) -> bool:
    """Bakım kartlarını JSON dosyasına kaydet."""
    try:
        os.makedirs(os.path.dirname(MAINTENANCE_FILE), exist_ok=True)
        with open(MAINTENANCE_FILE, 'w', encoding='utf-8') as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        print(f"Bakım kartı kaydetme hatası: {e}")
        return False

def kart_key(location: str, equipment_name: str) -> str:
    """Bakım kartı KANONİK anahtarı: 'LOKASYON AD' (lokasyon-nitelikli, BÜYÜK harf).
    Aynı santral adı birden çok lokasyonda olabildiği için (örn. Ahu-6 hem MAS-1 hem
    MAS-2) kart anahtarı DAİMA lokasyonla nitelenir. Böylece sistemin otomatik işareti
    ile operatörün elle açtığı kart AYNI karta düşer (mükerrer 'Ahu-6' kartı önlenir)."""
    name = (equipment_name or "").strip()
    loc = (location or "").strip()
    return (f"{loc} {name}".strip()).upper()

def get_maintenance_card(equipment_name: str, location: str = None) -> dict:
    """Tek bir cihazın bakım kartını getir. Yoksa tüm bileşenler OK döner.
    Anahtar lokasyon-nitelikli aranır ('MAS-1 AHU-6'); bulunamazsa geriye-dönük
    uyumluluk için eski ad-yalnız anahtarlara ('AHU-6' / ham ad) düşülür."""
    data = load_maintenance_cards()
    cards = data.get("cards", {}) or {}
    aranacak = []
    if location:
        aranacak.append(kart_key(location, equipment_name))
    # Geriye-dönük: eski ad-yalnız kartlar (büyük harf ve ham) + lokasyonsuz kanonik
    aranacak.extend([(equipment_name or "").strip().upper(), equipment_name])
    for k in aranacak:
        if k and k in cards:
            return cards[k]
    return {comp: "OK" for comp in MAINTENANCE_COMPONENTS}

def get_maintenance_notes(equipment_name: str, location: str = None) -> list:
    """Arızalı/bakımdaki bileşenler için analiz notları üret."""
    card = get_maintenance_card(equipment_name, location)
    notes = []
    for comp in MAINTENANCE_COMPONENTS:
        status = card.get(comp, "OK")
        label = MAINTENANCE_LABELS.get(comp, comp)
        if status == "FAULTY":
            notes.append(f"🔴 {label}: ARIZALI - Bu bileşenle ilgili veriler güvenilmez")
        elif status == "MAINTENANCE":
            notes.append(f"🟡 {label}: BAKIMDA")
    return notes

def load_settings_from_file():
    """JSON dosyasından ayarları yükle. F5: doğrulamadan geçemeyen config
    uygulamayı AÇTIRMAZ (fail-fast) — hangi anahtarın neden reddedildiği yazılır."""
    global CONFIG
    saved_settings = {}
    # Öz test (oz_test.py) motoru KOD VARSAYILANLARIYLA sınar: lokasyona özgü
    # eşikler normaldir ve test hatası sayılmaz; farkları oz_test ayrıca bilgi
    # olarak raporlar (30.11.2026). Bu ortam değişkeni yalnız test alt
    # süreçlerinde verilir — portalın kendisi her zaman dosyadaki ayarla çalışır.
    if os.environ.get("MZ_OZ_TEST_VARSAYILAN") == "1":
        return
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, 'r', encoding='utf-8') as f:
                saved_settings = json.load(f)
                # Sadece mevcut CONFIG anahtarlarını güncelle
                for key in saved_settings:
                    if key in CONFIG:
                        CONFIG[key] = saved_settings[key]
            logging.debug(f"Ayarlar yüklendi: {SETTINGS_FILE}")
    except Exception as e:
        logging.warning(f"Ayarlar yüklenirken hata: {e}")

    # F5 fail-fast: birleşik config (dosyadaki fazla anahtarlar dahil) doğrulanır
    _hatalar = config_dogrula({**CONFIG, **saved_settings})
    if _hatalar:
        _msg = "CONFIG DOĞRULAMA HATASI — uygulama başlatılmadı:\n  - " + "\n  - ".join(_hatalar)
        logging.critical(_msg)
        raise SystemExit(_msg)

def save_settings_to_file(new_settings: dict):
    """Ayarları JSON dosyasına kaydet. F5: geçersiz değer kaydedilmeden reddedilir."""
    global CONFIG
    try:
        # F5: kaydetme yolunda da aynı doğrulama (UI'dan 10 girilirse anında ret)
        _aday = {**CONFIG, **new_settings}
        _hatalar = config_dogrula(_aday)
        if _hatalar:
            logging.error("Ayar kaydetme REDDEDİLDİ: " + " | ".join(_hatalar))
            return {"success": False, "errors": _hatalar}

        # Zamanlayıcı anahtarları değişti mi kontrol et
        timer_keys = {"DAILY_REPORT_HOUR", "DAILY_REPORT_MINUTE", "MONTHLY_REPORT_DAY", "MONTHLY_REPORT_HOUR"}
        timer_changed = any(
            key in new_settings and float(new_settings[key]) != float(CONFIG.get(key, 0))
            for key in timer_keys
            if key in new_settings
        )
        
        # CONFIG'i güncelle
        for key, value in new_settings.items():
            if key in CONFIG:
                CONFIG[key] = value
        
        # Dosyaya kaydet
        os.makedirs(os.path.dirname(SETTINGS_FILE), exist_ok=True)
        with open(SETTINGS_FILE, 'w', encoding='utf-8') as f:
            json.dump({k: v for k, v in CONFIG.items() if not isinstance(v, list)}, f, indent=2, ensure_ascii=False)
        logging.info(f"Ayarlar kaydedildi: {SETTINGS_FILE}")
        
        # Zamanlayıcı ayarları değiştiyse yeniden zamanla
        if timer_changed:
            logging.info(f"Zamanlayıcı ayarları değişti, yeniden zamanlama yapılacak...")
            _resched_fn = globals().get("_reschedule_all_timers")
            if _resched_fn and callable(_resched_fn):
                try:
                    _resched_fn()
                    logging.info("Zamanlayıcılar başarıyla yeniden zamanlandı.")
                except Exception as e:
                    logging.error(f"Zamanlayıcı yeniden başlatma hatası: {e}")
            else:
                logging.warning("_reschedule_all_timers henüz tanımlı değil")
        
        return True
    except Exception as e:
        logging.error(f"Ayarlar kaydedilirken hata: {e}")
        return False

def reset_settings_to_default():
    """Ayarları varsayılana döndür."""
    global CONFIG
    CONFIG = DEFAULT_CONFIG.copy()
    save_settings_to_file(CONFIG)
    return True

# Başlangıçta ayarları yükle
load_settings_from_file()

# ================ OPERATÖR TALİMAT REHBERİ ================
INSTRUCTION_GUIDE = {
    "NOT_COOLING": {
        "severity": "CRITICAL",
        "score": 9.0,
        "title": "Üfleme Soğutmuyor",
        "description": "Soğutma modunda üfleme sıcaklığı (SAT) hedefin belirgin üstünde. AHU tetiği: SAT > soğutma üst sınırı (varsayılan 18°C) + tolerans ve soğutma vanası en az tam açık eşiğinde (varsayılan %90). Sistem soğutma yapamıyor.",
        "steps": [
            "Üfleme sıcaklığını kontrol edin - oda sıcaklığından düşük olmalı",
            "Soğutma vanası açık mı kontrol edin",
            "Su sıcaklığını kontrol edin - yeterince soğuk mu?",
            "Chiller çalışıyor mu kontrol edin",
            "Coil temiz mi kontrol edin",
            "Fan çalışıyor mu ve yeterli devirde mi?",
            "Setpoint'leri kontrol edin - çok yüksek olabilir"
        ],
        "causes": [
            "Soğutma vanası kapalı",
            "Chiller çalışmıyor",
            "Su sıcaklığı çok yüksek",
            "Coil kirli",
            "Fan arızası",
            "Setpoint çok yüksek"
        ]
    },
    "NOT_HEATING": {
        "severity": "CRITICAL",
        "score": 9.0,
        "title": "Üfleme Isıtmıyor",
        "description": "Isıtma modunda üfleme sıcaklığı (SAT) hedefin belirgin altında. AHU tetiği: SAT < ısıtma alt sınırı (varsayılan 27°C) − tolerans ve ısıtma vanası en az tam açık eşiğinde (varsayılan %90). Sistem ısıtma yapamıyor.",
        "steps": [
            "Üfleme sıcaklığını kontrol edin - oda sıcaklığından yüksek olmalı",
            "Isıtma vanası açık mı kontrol edin",
            "Su sıcaklığını kontrol edin - yeterince sıcak mı?",
            "Kazan/ısıtıcı çalışıyor mu kontrol edin",
            "Coil temiz mi kontrol edin",
            "Fan çalışıyor mu ve yeterli devirde mi?",
            "Setpoint'leri kontrol edin - çok düşük olabilir"
        ],
        "causes": [
            "Isıtma vanası kapalı",
            "Kazan çalışmıyor",
            "Su sıcaklığı çok düşük",
            "Coil kirli veya havası var",
            "Fan arızası",
            "Setpoint çok düşük"
        ]
    },
    "SIMUL_HEAT_COOL": {
        "severity": "CRITICAL",
        "score": 10.0,
        "title": "Eşzamanlı Isıtma + Soğutma",
        "description": "Soğutma ve ısıtma vanaları aynı anda açık (her ikisi de ≥5%). Bu enerji israfı ve kontrol sistemi arızasıdır.",
        "steps": [
            "BMS kontrol panelinde ekipmanın modunu kontrol edin",
            "Soğutma veya ısıtma modlarından birini devre dışı bırakın",
            "Otomasyon programını kontrol edin - mod geçişi hatası olabilir",
            "Vana aktüatörlerini manuel test edin - sıkışma olabilir",
            "Sensör kalibrasyonunu kontrol edin"
        ],
        "causes": [
            "BMS programlama hatası",
            "Mod geçiş arızası (yaz/kış)",
            "Vana aktüatörü arızası",
            "Oda termostatı arızası"
        ]
    },
    "CHILLER_BYPASS": {
        "severity": "CRITICAL",
        "score": 9.0,
        "title": "Chiller Bypass / Arıza",
        "description": "Chiller ΔT < 1.0°C. Chiller çalışıyor gibi görünüyor ama su soğutmuyor.",
        "steps": [
            "Chiller bypass vanasını kontrol edin - kapalı olmalı",
            "Kompresör çalışıyor mu? Akım değerlerini okuyun",
            "Evaporatör giriş/çıkış sıcaklıklarını manuel termometre ile doğrulayın",
            "Chiller alarm panelini kontrol edin",
            "Soğutucu gaz basınçlarını kontrol edin",
            "Gerekirse chilleri durdurun ve yedek chillera geçin"
        ],
        "causes": [
            "Bypass vanası açık kalmış",
            "Kompresör arızası",
            "Soğutucu gaz kaçağı",
            "Evaporatör tıkanıklığı",
            "Sensör arızası"
        ]
    },
    "HEAT_EFF_LOW": {
        "severity": "CRITICAL",
        "score": 7.0,
        "title": "Isıtma Etkisi Düşük",
        "description": "Isıtma vanası çok açık (≥90%) ama üfleme havası soğuk (santralin ısıtma alt sınırı − SAT toleransının altında).",
        "steps": [
            "AHU SAT setpoint'i yükseltin (örn. 30-35°C)",
            "Kolektör/Transfer gidiş setpoint'i yükseltin",
            "Kazan setpoint'i yükseltin",
            "Kazan çalışıyor mu ve hedef sıcaklıkta mı kontrol edin",
            "Isıtma suyu sıcaklığını manuel termometre ile doğrulayın",
            "Isıtma vanası gerçekten açık mı? Manuel kontrol edin",
            "Coil'de hava olabilir - havalandırın",
            "Pompa debisini kontrol edin"
        ],
        "causes": [
            "Setpoint'ler çok düşük ayarlanmış",
            "Kazan arızası veya düşük sıcaklık",
            "Isıtma vanası arızası",
            "Coil'de hava",
            "Düşük debi"
        ],
        "setpoint_chain": "Kazan (70-80°C) → Kolektör (50-60°C) → AHU SAT (30-35°C) → Oda (20-22°C)"
    },
    "COOL_EFF_LOW": {
        "severity": "CRITICAL",
        "score": 7.0,
        "title": "Soğutma Etkisi Düşük",
        "description": "Soğutma vanası çok açık (≥90%) ama üfleme havası sıcak (approach >10°C).",
        "steps": [
            "AHU SAT setpoint'i düşürün (örn. 12-14°C)",
            "Kolektör/Transfer gidiş setpoint'i düşürün",
            "Chiller setpoint'i düşürün (örn. 6-7°C)",
            "Chiller çalışıyor mu ve hedef sıcaklıkta mı kontrol edin",
            "Soğutma suyu sıcaklığını manuel termometre ile doğrulayın",
            "Soğutma vanası gerçekten açık mı? Manuel kontrol edin",
            "Coil kirli olabilir - temizlik planlayın",
            "Pompa debisini kontrol edin"
        ],
        "causes": [
            "Setpoint'ler çok yüksek ayarlanmış",
            "Chiller yetersiz kapasitede",
            "Soğutma vanası arızası",
            "Coil kirliliği",
            "Düşük debi"
        ],
        "setpoint_chain": "Chiller (6-7°C) → Kolektör (8-10°C) → AHU SAT (12-14°C) → Oda (22-24°C)"
    },
    "CHILLER_LOW_DT": {
        "severity": "WARNING",
        "score": 6.0,
        "title": "Düşük ΔT Sendromu (Chiller)",
        "description": "Chiller ΔT < 3.0°C. Chiller çalışıyor ama verimli değil.",
        "steps": [
            "Chiller yükünü kontrol edin - çok düşük yükte çalışıyor olabilir",
            "Primer pompa debisini azaltın (VFD varsa)",
            "Bypass vanası kısmen açık olabilir - kontrol edin",
            "Chiller setpoint'i kontrol edin",
            "Evaporatör temizliği gerekebilir",
            "Birden fazla chiller varsa, bir tanesini kapatın"
        ],
        "causes": [
            "Aşırı debi (over-pumping)",
            "Kısmi bypass",
            "Düşük yük",
            "Evaporatör kirliliği"
        ]
    },
    "LOW_DT_SYNDROME": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "Düşük ΔT Sendromu",
        "description": "İlgili vana tam açık ama hava ΔT'si (üfleme–emiş) hem düşük ΔT eşiğinin hem de hedefin altında. Serpantin ısı aktaramıyor. ΔT hedefteyse bu uyarı verilmez.",
        "steps": [
            "Coil kirliliğini kontrol edin - temizlik gerekebilir",
            "Bypass vanası kısmen açık olabilir",
            "Sensörleri kontrol edin - yanlış okuma olabilir",
            "Debiyi azaltmayı deneyin (balans vanası veya VFD)",
            "Hava filtreleri tıkalı olabilir - değiştirin",
            "Fan devri düşük olabilir - kontrol edin"
        ],
        "causes": [
            "Coil kirliliği",
            "Bypass vanası açık",
            "Sensör hatası",
            "Aşırı debi",
            "Hava tarafı problemi"
        ]
    },
    "COMFORT_OVERRIDE": {
        "severity": "WARNING",
        "score": 4.0,
        "title": "Konfor Öncelikli",
        "description": "Oda sıcaklığı setpoint'ten çok uzak (>3°C). Konfor öncelikli, enerji optimizasyonu bekleyebilir.",
        "steps": [
            "Önce konforu sağlayın - ΔT optimizasyonu şimdilik bekleyebilir",
            "Oda setpoint'i gerçekçi mi kontrol edin",
            "Oda sensörü doğru mu? Manuel termometre ile karşılaştırın",
            "Sistem kapasitesi yeterli mi?",
            "Dış hava sıcaklığı aşırı mı?",
            "Konfor sağlandıktan sonra ΔT optimizasyonuna dönün"
        ],
        "causes": [
            "Yetersiz kapasite",
            "Aşırı yük (çok sıcak/soğuk hava)",
            "Setpoint çok agresif",
            "Sensör hatası"
        ]
    },
    "AIR_DT_LOW_COOL": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "Hava ΔT Düşük (Soğutma)",
        "description": "Soğutma vanası çok açık (≥%90) ama hava ΔT <3.0°C. Hava yeterince soğumuyor.",
        "steps": [
            "AHU SAT setpoint'i ve sensörlerini kontrol edin",
            "Return ve supply hava sensörlerini kalibre edin",
            "Su tarafı setpoint zincirini kontrol edin",
            "Hava filtreleri tıkalı olabilir",
            "Fan devri düşük olabilir",
            "Coil kirliliğini kontrol edin"
        ],
        "causes": [
            "Sensör hatası",
            "Setpoint problemleri",
            "Hava tarafı tıkanıklık",
            "Coil kirliliği"
        ]
    },
    "BAND_LOW": {
        "severity": "WARNING",
        "score": 3.0,
        "title": "ΔT Hedef Altında",
        "description": "ΔT hedefin altında. Çok fazla su akıyor, verimlilik düşük.",
        "steps": [
            "Pompa VFD'si varsa devri azaltın",
            "Balans vanasını kısmen kapatın",
            "Bypass vanasını kısmen açın (varsa)",
            "Setpoint'leri kontrol edin - çok düşük olabilir",
            "Birden fazla pompa varsa birini kapatın"
        ],
        "causes": [
            "Aşırı debi",
            "Setpoint'ler çok düşük",
            "Düşük yük"
        ]
    },
    "BAND_HIGH": {
        "severity": "WARNING",
        "score": 3.0,
        "title": "ΔT Hedef Üstünde",
        "description": "ΔT hedefin üstünde. Yeterince su akmıyor.",
        "steps": [
            "Pompa VFD'si varsa devri artırın",
            "Balans vanasını daha fazla açın",
            "Bypass vanasını kapatın (varsa)",
            "Filtre tıkanıklığını kontrol edin",
            "Pompa kapasitesi yeterli mi kontrol edin",
            "Ek pompa devreye alın (varsa)"
        ],
        "causes": [
            "Yetersiz debi",
            "Filtre tıkanıklığı",
            "Pompa kapasitesi yetersiz",
            "Balans vanası çok kapalı"
        ]
    },
    "IN_BAND": {
        "severity": "OPTIMAL",
        "score": 0.0,
        "title": "Normal Çalışma",
        "description": "Ekipman hedef band içinde çalışıyor. Müdahale gerekmez.",
        "steps": [
            "Sistem normal çalışıyor",
            "Rutin bakım planına devam edin",
            "Trend verilerini izlemeye devam edin"
        ],
        "causes": []
    },
    "MISSING_DATA": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "Veri Eksik",
        "description": "ΔT hesaplanamadı. Önem cihazın durumuna göre değişir: cihaz ÇALIŞIYORKEN (start=1, kanal basıncı var veya vana açık) veri gelmemesi KRİTİK'tir (skor 7.5); cihaz kapalı/boştayken UYARI'dır (skor 5.0) çünkü veri olmaması beklenen durumdur.",
        "steps": [
            "Gidiş ve dönüş sıcaklık sensörlerini kontrol edin",
            "BMS'de sensör bağlantılarını doğrulayın",
            "Sensör kalibrasyonunu kontrol edin",
            "Veri toplama sistemini kontrol edin",
            "Sensör arızası varsa değiştirin"
        ],
        "causes": [
            "Sensör arızası",
            "Bağlantı kopukluğu",
            "BMS iletişim hatası",
            "Veri toplama sistemi arızası"
        ]
    },
    "NORMAL": {
        "severity": "OPTIMAL",
        "score": 0.0,
        "title": "Normal Çalışma",
        "description": "Sistem normal parametreler içinde çalışıyor.",
        "steps": [
            "Sistem normal çalışıyor, müdahale gerekmiyor",
            "Rutin bakım planına devam edin",
            "Trend verilerini izlemeye devam edin"
        ],
        "causes": []
    },
    "HIGH_DT": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "Yüksek ΔT",
        "description": "ΔT hedefin üstünde. Bu kural AHU'da çalışır ve AHU'da ΔT = HAVA ΔT'sidir (Return − SAT): hava akışı düşük olabilir.",
        "steps": [
            "AHU'da önce HAVA tarafını kontrol edin: fan devri, hava filtreleri, damper konumları",
            "Pompa VFD'si varsa devri artırın",
            "Balans vanasını daha fazla açın",
            "Filtre tıkanıklığını kontrol edin",
            "Sistemde hava olup olmadığını kontrol edin",
            "Bypass vanası kapalı mı kontrol edin"
        ],
        "causes": [
            "Yetersiz debi",
            "Filtre tıkanıklığı",
            "Pompa kapasitesi yetersiz",
            "Sistemde hava var"
        ]
    },
    "LOW_DT": {
        "severity": "WARNING",
        "score": 4.0,
        "title": "Düşük ΔT",
        "description": "ΔT hedefin altında. Bu kural AHU'da çalışır ve AHU'da ΔT = HAVA ΔT'sidir (Return − SAT): coil ısı aktaramıyor veya yük düşük olabilir.",
        "steps": [
            "AHU'da önce HAVA tarafını kontrol edin: coil kirliliği, SAT/Return sensör doğruluğu, düşük yük",
            "Pompa VFD'si varsa devri azaltın",
            "Balans vanasını kısmen kapatın",
            "Bypass vanası açık mı kontrol edin",
            "Sistemde yeterli yük var mı kontrol edin",
            "Birden fazla pompa varsa birini kapatın"
        ],
        "causes": [
            "Aşırı debi",
            "Bypass vanası açık",
            "Düşük yük/talep",
            "Balans vanası çok açık"
        ]
    },
    "SAT_WARNING": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "SAT Uyarısı",
        "description": "Üfleme sıcaklığı ideal aralığın dışında. AHU'da tipik bağlam: vana orta seviyede (vana analiz eşiği ile tam açık eşiği arası; varsayılan %30–%90) iken SAT bant dışı — vana artmaya devam ederse kritikleşir (SOĞUTMUYOR/ISITMIYOR öncesi erken uyarı).",
        "steps": [
            "SAT setpoint'ini kontrol edin",
            "Vana açıklığını kontrol edin",
            "Su sıcaklığını kontrol edin",
            "Hava debisini kontrol edin"
        ],
        "causes": [
            "Setpoint yanlış ayarlanmış",
            "Vana sorunu",
            "Su sıcaklığı problemi"
        ]
    },
    "SAT_HIGH": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "SAT Yüksek",
        "description": "Üfleme sıcaklığı hedefin üstünde. Aşırı ısıtma yapıyor.",
        "steps": [
            "Isıtma vanasını kısın veya kapatın",
            "SAT setpoint'ini düşürün",
            "Su sıcaklığını kontrol edin - çok yüksek olabilir",
            "Kazan/ısıtıcı sıcaklığını düşürün"
        ],
        "causes": [
            "Vana çok açık",
            "Setpoint çok yüksek",
            "Kazan sıcaklığı çok yüksek"
        ]
    },
    "SAT_LOW": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "SAT Düşük (Donma Riski)",
        "description": "Üfleme sıcaklığı (SAT) soğutma alt sınırının tolerans kadar altına düştü (varsayılan 15°C − 3°C = 12°C; lokasyon ayarına göre değişir). Aşırı soğutma yapılıyor, coil donma riski var.",
        "steps": [
            "⚠️ ACİL: Soğutma vanasını kısın veya kapatın — donma riski",
            "Chiller set sıcaklığını yükseltin (6-7°C altına düşmesin)",
            "SAT setpoint'ini 15°C üzerine çıkaracak şekilde artırın",
            "Coil donma koruma sensörünü kontrol edin — aktif mi?",
            "Coil'de buz oluşumu var mı gözle kontrol edin",
            "Oda sıcaklığını kontrol edin — aşırı soğumuş olabilir"
        ],
        "causes": [
            "Soğutma vanası çok açık kalmış",
            "Chiller set sıcaklığı çok düşük ayarlanmış",
            "Setpoint çok agresif",
            "Donma koruma devre dışı",
            "Otomasyon hatası"
        ]
    },
    "COMFORT_CAPACITY_FAULT": {
        "severity": "CRITICAL",
        "score": 8.0,
        "title": "Konfor Sağlanamıyor — Kapasite Yetersiz",
        "description": "Oda-set sapması >6°C ve ilgili vana ≥%90 açık. Santral tam kapasitede ama mahal konforu sağlanamıyor.",
        "steps": [
            "Su giriş sıcaklığını ve debisini kontrol edin (kollektör/chiller/kazan)",
            "Coil ve filtre kirliliğini kontrol edin",
            "Fan debisi ve kanal basıncını kontrol edin",
            "Mahal yükü (kapı/pencere, cihaz ısısı) arttı mı kontrol edin",
            "Sürekli ise ek kapasite değerlendirin"
        ],
    },
    "COMFORT_CONTROL_FAULT": {
        "severity": "CRITICAL",
        "score": 8.0,
        "title": "Konfor Sağlanamıyor — Kontrol/Set Sorunu",
        "description": "Oda-set sapması >6°C ama ilgili vana %90'ın altında. Kapasite kullanılmıyor: kontrol döngüsü, set değeri veya vana aktüatörü sorunu.",
        "steps": [
            "BMS'te santral set değerini ve modunu kontrol edin",
            "Vana aktüatörünün komutu takip ettiğini sahada doğrulayın",
            "Oda/emiş sensörünün doğru okuduğunu kontrol edin",
            "PID/kontrol döngüsü ayarlarını ve manuel override olup olmadığını kontrol edin"
        ],
    },
    "SEASONAL_CHILLER_TRANSITION": {
        "severity": "CRITICAL",
        "score": 8.0,
        "title": "Mevsimsel Chiller Geçiş Uyarısı",
        "description": "Dış hava 10°C altında iken Chiller yüksek kapasitede ve düşük verimle zorlanarak çalışıyor. Free-Cooling fırsatı değerlendirilemiyor.",
        "steps": [
            "AHU'larda %100 taze hava moduna geçerek Free-Cooling yapın",
            "Taze hava damperlerini tam açın — soğuk dış hava doğal soğutma sağlar",
            "Chiller yükü düşmüyorsa ana kollektör setpoint'ini düşürün",
            "Eğer tek Chiller hala %80 üzerinde zorlanıyorsa 2. Chiller'i devreye alın",
            "Free-Cooling sonrası Chiller yükünü tekrar izleyin",
            "Chiller COP değerini takip edin — düşük COP enerji israfına işaret eder"
        ],
        "causes": [
            "Free-Cooling damperlerinin kapalı veya kısmi açık olması",
            "AHU'ların taze hava modunda çalışmaması",
            "Ana kollektör setpoint'inin çok yüksek ayarlanmış olması",
            "Tek Chiller ile karşılanamayan aşırı soğutma talebi",
            "Mevsimsel geçiş programının devreye girmemesi"
        ],
        "setpoint_chain": "Dış Hava (<10°C) → AHU %100 Taze Hava (Free-Cooling) → Kollektör Setpoint Düşür → 2. Chiller Devreye Al"
    },
    "FAN_BASMIYOR": {
        "severity": "CRITICAL",
        "score": 9.5,
        "title": "Fan Basınç Üretmiyor (Start Açık)",
        "description": "BMS start komutu AÇIK ve basınç sensörü geçerli okuma veriyor, ancak kanal fark basıncı ≤ 20 Pa (2 ardışık okuma ile doğrulandı). Fan komut almasına rağmen hava basmıyor — mekanik veya elektriksel fan arızası. Bu santral analiz edilemedi; alarm fan arızasına aittir.",
        "steps": [
            "Sahada fanın fiilen dönüp dönmediğini kontrol edin",
            "Kayış kontrolü yapın - kopuk veya gevşek olabilir",
            "MCC panosunda termik/sigorta atmış mı kontrol edin",
            "Frekans invertörü arıza kodu var mı bakın",
            "Emiş/üfleme damperleri tam kapalı kalmış olabilir - damper konumlarını kontrol edin",
            "Basınç sensörünün hortum bağlantılarını kontrol edin (hortum çıkmışsa okuma 0'a yakın kalır)",
            "Arıza giderildikten sonra santralin analize otomatik döndüğünü bir sonraki turda doğrulayın"
        ],
        "causes": [
            "Kayış kopması/kayması",
            "Termik atması veya elektrik besleme sorunu",
            "Fan motoru arızası",
            "Frekans invertörü arızası veya lokalde durdurulmuş",
            "Damperler kapalı kalmış",
            "Basınç sensörü hortumu çıkmış (yanlış alarm ihtimali)"
        ]
    },
    "LOKAL_CALISMA": {
        "severity": "WARNING",
        "score": 6.0,
        "title": "Kumanda Dışı Çalışma (Lokal)",
        "description": "BMS start komutu KAPALI olmasına rağmen kanal fark basıncı > 20 Pa — santral fiilen çalışıyor. Birisi santrali sahada elle (lokal) çalıştırmış veya pano anahtarı LOKAL konumda bırakılmış. Santral BMS kontrolü dışında; enerji optimizasyonu ve program bu santralde etkisiz.",
        "steps": [
            "MCC panosunda AUTO/LOKAL anahtar konumunu kontrol edin",
            "Bakım sonrası anahtar AUTO'ya alınmamış olabilir - son bakım kaydına bakın",
            "Santrali lokale alan personeli ve gerekçesini tespit edin",
            "Gerekçe geçerliyse (bakım/test) işlem bitince AUTO'ya aldırın",
            "BMS start komut noktasının doğru noktaya eşlendiğini doğrulayın (yanlış eşleme de aynı tabloyu verir)",
            "Mesai dışı çalışma varsa enerji israfını raporlayın"
        ],
        "causes": [
            "Pano anahtarı LOKAL konumda bırakılmış",
            "Bakım/test sonrası AUTO'ya alınmamış",
            "Bilinçli manuel müdahale (konfor şikayeti vb.)",
            "BMS komut noktası yanlış eşlenmiş",
            "Kontaktör köprülenmiş/bypass edilmiş"
        ]
    },
    "TERS_DT": {
        "severity": "CRITICAL",
        "score": 8.5,
        "title": "Ters ΔT — Soğutmada Üfleme Emişten Sıcak",
        "description": "Soğutma modunda üfleme sıcaklığı emiş sıcaklığından yüksek (hava ΔT negatif, eşik < -1.0°C). Santral soğutmak yerine havayı ısıtıyor. Ya ısıtma tarafı devrede/kaçırıyor, ya sensörler karışık, ya da mod ataması yanlış. Enerji israfı + konfor kaybı aynı anda.",
        "steps": [
            "Üfleme ve emiş sensörlerinin fiziksel yerlerini doğrulayın (etiket/bağlantı karışıklığı en sık neden)",
            "Isıtma vanası kapalı görünürken coil'e giden boruyu elle kontrol edin - sıcaksa vana kaçırıyor",
            "Isıtma vanası aktüatörünü %0 komutla test edin - tam kapanıyor mu",
            "BMS'de santralin mod atamasını kontrol edin (ısıtma/soğutma karışıklığı)",
            "Taze hava karışım oranını kontrol edin - dış hava sıcakken yüksek taze hava benzer tablo yapabilir",
            "Plakalı eşanjör/ısı geri kazanım varsa bypass damperini kontrol edin"
        ],
        "causes": [
            "Üfleme/emiş sensörleri ters bağlanmış veya yer değiştirmiş",
            "Isıtma vanası kaçırıyor (aktüatör tam kapatmıyor)",
            "Mod ataması yanlış (ısıtma modunda soğutma beklentisi)",
            "Isı geri kazanım bypass'ı yanlış konumda",
            "Yüksek taze hava oranı + sıcak dış hava"
        ]
    },
    # ── Ön koşul kapısı (on_kosul.py) kararları ──
    # Bu kodlar raporun Kural sütununda görünüyor ama açıklamaları yoktu;
    # talimat butonu "Bu kural için talimat bulunamadı" diyordu.
    "SKIP_STOP": {
        "severity": "OPTIMAL",
        "score": 0.0,
        "title": "Analiz Dışı — Santral Kapalı (STOP)",
        "description": "BMS start komutu KAPALI ve kanal basıncı yok: santral bilerek kapatılmış. Kapalı santralde ΔT/üfleme analizi anlamsız olduğu için analiz yapılmadı. Arıza DEĞİLDİR. Aynı santral günlerce kapalı görünüyorsa kapatmanın bilinçli olduğunu doğrulayın.",
        "steps": [
            "Santralin kapalı olması planlı mı (mahal kullanım dışı, bakım, mevsimsel) doğrulayın",
            "Kapalı olmaması gerekiyorsa BMS'de start komutu ve zaman programını kontrol edin",
            "Satırdaki gün sayısı uzuyorsa (eskalasyon süresini aşarsa; Ayarlar → eskalasyon günü) santral sahibine bilgi verin"
        ],
        "causes": [
            "Planlı kapatma / mahal kullanım dışı",
            "BMS zaman programı santrali kapatıyor",
            "Bakım için elle durdurulmuş"
        ]
    },
    "SKIP_VERI_YOK": {
        "severity": "WARNING",
        "score": 2.0,
        "title": "Analiz Dışı — Veri Alınamadı",
        "description": "Bu santralin BACnet okuması başarısız oldu (iletişim sorunu). Santral arızalı demek DEĞİLDİR; yalnızca veri gelmediği için analiz yapılamadı. Sorun sürerse santral izlenemez hâle gelir.",
        "steps": [
            "BMS/gateway bağlantısını ve ilgili cihazın çevrimiçi olduğunu kontrol edin",
            "Okuma şablonundaki nokta adreslerinin (DNET/MAC/nesne) değişmediğini doğrulayın",
            "Aynı gateway'e bağlı diğer santrallerde de veri yoksa ağ/gateway arızası olabilir",
            "Gün sayısı uzuyorsa (eskalasyon süresini aşarsa; Ayarlar → eskalasyon günü) otomasyon firmasına bildirin"
        ],
        "causes": [
            "Gateway / BACnet ağı iletişim kesintisi",
            "Kontrol paneli kapalı veya yeniden başlıyor",
            "Nokta adresi değişmiş / şablon güncel değil"
        ]
    },
    "SKIP_SENSOR_ARIZA": {
        "severity": "WARNING",
        "score": 3.0,
        "title": "Analiz Dışı — Sensör Arızası",
        "description": "Üfleme veya emiş sensörü fiziksel olarak mümkün olmayan bir değer okuyor (aralık dışı). Hatalı sensörle yapılan analiz yanlış alarm üretir; bu yüzden santral analiz dışı bırakıldı ve dijital bakım kartına otomatik arıza işareti düşüldü.",
        "steps": [
            "Bakım kartında işaretlenen sensörü (üfleme / emiş) sahada kontrol edin",
            "Sensör kablosu, klemens ve BMS'deki ölçek/offset ayarını doğrulayın",
            "Sensör değiştirildiyse bakım kartındaki arıza işaretini kaldırın — analiz otomatik devreye girer"
        ],
        "causes": [
            "Sensör arızalı veya kopuk",
            "Kablo/klemens temassızlığı",
            "BMS'de yanlış ölçek/offset tanımı"
        ]
    },
    "SKIP_BASINC_SENSOR_ARIZA": {
        "severity": "WARNING",
        "score": 3.0,
        "title": "Analiz Dışı — Basınç Sensörü Arızası",
        "description": "Kanal basınç sensörü tutarsız/aralık dışı değer okuyor. Fanın çalışıp çalışmadığı basınçla doğrulandığı için bu sensör olmadan santralin gerçekten hava bastığı onaylanamaz; analiz dışı bırakıldı ve bakım kartına işaret düşüldü.",
        "steps": [
            "Kanal basınç sensörünü ve hortum bağlantılarını kontrol edin (tıkanma, kopma)",
            "BMS'deki basınç ölçeğini ve birimini (Pa) doğrulayın",
            "Sensör onarılınca bakım kartındaki arıza işaretini kaldırın"
        ],
        "causes": [
            "Basınç hortumu kopuk/tıkalı",
            "Sensör arızalı",
            "BMS ölçek/birim hatası"
        ]
    },
    "VERI_EKSIK": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "Veri Eksik — Teşhis Doğrulanamıyor",
        "description": "Kritik teşhis için gereken sensör verisi (genellikle emiş sıcaklığı) sistemde yok. Bu bir arıza teşhisi DEĞİL, veri altyapısı uyarısıdır — nokta tamamlanana kadar bu santralde tam analiz yapılamaz.",
        "steps": [
            "Eksik sensörün BMS'de nokta olarak tanımlı olup olmadığını kontrol edin",
            "BMS'de varsa: ahu_nokta_konfig.json'a noktayı ekleyin (gateway/dnet/mac/obj bilgileri ile)",
            "BMS'de yoksa: sensörün fiziksel montajı var mı sahada kontrol edin",
            "Sensör fiziksel olarak yoksa montaj planlaması yapın",
            "Nokta eklendikten sonra ilk okuma turunda satırın tam analize döndüğünü doğrulayın"
        ],
        "causes": [
            "Nokta konfigürasyona hiç eklenmemiş",
            "Sensör fiziksel olarak monte edilmemiş",
            "BMS'de nokta var ama adreslemesi yanlış",
            "İletişim kopukluğu (gateway/hat sorunu)"
        ]
    },
    "TAKILI_SENSOR": {
        "severity": "WARNING",
        "score": 4.0,
        "title": "Takılı Sensör Şüphesi",
        "description": "Sensör 12 ardışık okumada (~6 saat) hiç değişmedi (±0.05°C bandında sabit). Canlı bir HVAC sisteminde sıcaklık bu kadar uzun süre kılı kılına sabit kalmaz — sensör donmuş/takılı veya bayat veri geliyor olabilir. Değer 'makul' göründüğü için aralık kontrolüne yakalanmaz; bu kural o boşluğu kapatır. Dijital bakım kartına otomatik işaret düşülmüştür.",
        "steps": [
            "BMS'de sensörün anlık değerini canlı izleyin - hiç oynamıyor mu",
            "Sensöre fiziksel etki testi yapın (elle ısıtma) - değer tepki veriyor mu",
            "Tepki yoksa sensör kablosunu ve pano giriş kartı kanalını kontrol edin",
            "Giriş kartı kanalı donmuşsa kartı resetleyin/değiştirin",
            "Sensör arızalıysa değiştirin",
            "Değer tekrar canlanınca bakım kartındaki otomatik işaretin 3 geçerli okuma sonrası kalktığını doğrulayın"
        ],
        "causes": [
            "Sensör elemanı arızası (donmuş çıkış)",
            "Pano giriş kartı kanalı donmuş",
            "İletişim katmanından bayat/önbellek değer geliyor",
            "Kablo kısa devre veya gevşek klemens"
        ]
    },
    "STANDBY": {
        "severity": "OPTIMAL",
        "score": 0.0,
        "title": "Bekleme Modu",
        "description": "Ekipman AUTO modda talep beklerken vanalar kapalı. Analiz yapılmıyor — bu bir arıza değildir.",
        "steps": [
            "Müdahale gerekmez — ekipman talep gelince otomatik devreye girer",
            "Uzun süre beklemede kalması beklenmiyorsa BMS'de mod ve program kontrolü yapın",
            "Konfor şikayeti varsa ekipmanın kapalı kalma nedenini araştırın"
        ],
        "causes": []
    },
    "MAINTENANCE": {
        "severity": "OPTIMAL",
        "score": 0.0,
        "title": "Bakımda",
        "description": "Dijital bakım kartında en az bir bileşen ARIZALI ya da BAKIMDA işaretli (personel). Kart düzeltilene kadar santral analiz edilmez, alarm üretilmez. Sistemin otomatik koyduğu sensör arıza işareti santrali analiz dışına almaz.",
        "steps": [
            "Bakım / onarım tamamlanınca bakım kartında bileşeni OK olarak güncelleyin — analiz otomatik devam eder",
            "Bakım uzadıysa kartı ve saha durumunu kontrol edin"
        ],
        "causes": []
    },
    "AMBIGUOUS": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "Mod Belirsiz",
        "description": "AUTO modda hem ısıtma hem soğutma vanası yüksek açık (her ikisi ≥%15) — çalışma modu güvenle belirlenemiyor.",
        "steps": [
            "BMS'de ekipmanın mod programını kontrol edin (yaz/kış geçişi)",
            "Vana pozisyonlarını sahada doğrulayın — aktüatör sıkışması olabilir",
            "Eşzamanlı ısıtma+soğutma sürüyorsa ES_ZAMANLI_VANA_ORANI talimatını uygulayın"
        ],
        "causes": [
            "Mod geçiş programı hatası",
            "Vana aktüatörü sıkışması",
            "Sensör/sinyal hatası"
        ]
    },
    "TALEP_DISI": {
        "severity": "WARNING",
        "score": 5.0,
        "title": "Gereksiz Soğutma / Isıtma",
        "description": "Vana açık ve santral çalışıyor ama mahalin buna ihtiyacı yok: mahal set sıcaklığının altındayken soğutuluyor ya da üstündeyken ısıtılıyor. Enerji boşa harcanır, konfor bozulur.",
        "steps": [
            "Nem alma için bilerek soğutuluyor mu? (ameliyathane vb.) Öyleyse sorun yoktur",
            "Set değerini ve otomasyonun hangi sıcaklığa göre vanayı açtığını kontrol edin",
            "Vana BMS'te elle (manuel) açık bırakılmış mı bakın",
            "Vana gerçekten o konumda mı, sahada doğrulayın",
            "Emiş sensörünü elle termometre ile karşılaştırın"
        ],
        "causes": [
            "Vana elle açık bırakılmış",
            "Set değeri otomasyonda farklı",
            "Nem alma çalışması",
            "Vana aktüatörü takılı"
        ]
    },
    "SENSOR_FAULT": {
        "severity": "WARNING",
        "score": 3.0,
        "title": "Sensör Arızalı - Analiz Kısıtlı",
        "description": "Bakım kartında üfleme/emiş sensörü arızalı işaretli ya da emiş sıcaklığı bir iç ortam için inandırıcı değil (ör. 8 °C veya 38 °C). Bu sensöre dayanan alarmlar güvenilmez olacağı için bastırıldı; nedeni satırda yazar.",
        "steps": [
            "Arızalı sensörü değiştirin veya kalibre edin",
            "Onarım sonrası bakım kartında bileşeni OK yapın — analiz tam kapsamda devam eder",
            "Sensör arızası süresince cihazı sahada gözle takip edin"
        ],
        "causes": [
            "Sensör arızası (bakım kartında kayıtlı)",
            "Emiş sensörü dış/taze hava tarafında ya da yanlış noktaya bağlı"
        ]
    }
}


# ================ DATA MODELLERİ ================
@dataclass
class TemperatureData:
    supply: Optional[float] = None
    return_: Optional[float] = None
    inlet: Optional[float] = None
    outlet: Optional[float] = None
    room: Optional[float] = None
    setpoint: Optional[float] = None
    sat: Optional[float] = None
    plant_supply: Optional[float] = None
    plant_return: Optional[float] = None
    oat: Optional[float] = None

@dataclass
class ValveData:
    cooling: Optional[float] = None
    heating: Optional[float] = None

@dataclass
class EquipmentProfile:
    type: str
    name: str
    location: str = ""
    mode: str = ""
    priority: str = "Normal"
    temperatures: TemperatureData = None
    valves: ValveData = None
    humidity: Optional[float] = None
    # SAĞLAMLAŞTIRMA F2 — ön koşul kapısı girdileri
    start_stop: Optional[float] = None    # 1.0=START, 0.0=STOP (BMS komut noktası, salt-okuma)
    pressure_pa: Optional[float] = None   # kanal fark basıncı (Pa)
    
    def __post_init__(self):
        if self.temperatures is None:
            self.temperatures = TemperatureData()
        if self.valves is None:
            self.valves = ValveData()

@dataclass
class AnalysisResult:
    delta_t: Optional[float] = None
    air_delta_t: Optional[float] = None  # Air ΔT from Supply/Return
    target_delta_t: Optional[float] = None
    departure: Optional[float] = None
    sat_status: str = "NO DATA"
    approach_supply: Optional[float] = None
    approach_return: Optional[float] = None
    score: float = 0.0
    action: str = "Normal"
    reason: str = ""
    rule: str = ""

    status: str = "IN_BAND"
    severity: str = "OPTIMAL"
    band: str = ""
    dt_source: str = ""
    recommended_sat: Optional[float] = None  # SAT recommendation
    field_experience_issues: List[Dict[str, Any]] = None  # Saha tecrübesi kural ihlalleri
    maintenance_notes: List[str] = None  # Bakım kartı notları
    onay: str = ""            # Ön koşul kapısı onay sayısı ("3/3", "2/3", "-")
    atlama_nedeni: str = ""   # ANALİZ DIŞI ise neden (+ kaç gündür)
    denetim: List[Dict[str, str]] = None   # Çıkış denetimi ihlalleri (kural_denetim.py)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "Su ΔT (°C)": f"{self.delta_t:.2f}" if self.delta_t is not None else "",
            "Hava ΔT (°C)": f"{self.air_delta_t:.2f}" if self.air_delta_t is not None else "",
            "Target ΔT (°C)": f"{self.target_delta_t:.2f}" if self.target_delta_t is not None else "",
            "ΔT Dev (°C)": f"{self.departure:+.2f}" if self.departure is not None else "",
            "SAT Status": self.sat_status,
            "Recommended SAT (°C)": f"{self.recommended_sat:.1f}" if self.recommended_sat is not None else "",
            "Approach_Supply (°C)": f"{self.approach_supply:+.2f}" if self.approach_supply is not None else "",
            "Approach_Return (°C)": f"{self.approach_return:+.2f}" if self.approach_return is not None else "",
            "Score": f"{self.score:.1f}",
            "Action": self.action,
            "Reason": self.reason,
            "Rule": self.rule,

            "Status": self.status,
            "Severity": self.severity,
            "Band": self.band,
            "DT Source": self.dt_source,
            "Maintenance Notes": " | ".join(self.maintenance_notes) if self.maintenance_notes else "",
            "Onay": self.onay,
            "Atlama Nedeni": self.atlama_nedeni,
            "Denetim": " | ".join(f"{i['kod']}: {i['mesaj']}" for i in (self.denetim or [])),
            "Denetim Sayisi": len(self.denetim or []),
        }

# ================ UTILITY FONKSİYONLARI ================
class HVACUtils:
    @staticmethod
    def to_float(value: Any) -> Optional[float]:
        """Convert any value to float safely. Handles %, empty strings, and localized formats."""
        if value is None:
            return None
        
        try:
            if isinstance(value, (int, float)):
                return float(value)
            
            # String cleaning
            s = str(value).strip()
            # Remove % symbol
            s = s.replace('%', '')
            # Replace comma with dot
            s = s.replace(",", ".")
            
            if not s or s.lower() in ("none", "null", "nan", "na", ""):
                return None
            
            return float(s)
        except (ValueError, TypeError):
            return None
    
    @staticmethod
    def canonical_key(key: str) -> str:
        """Standardize column names - FIXED MAPPING for UI compatibility."""
        if not key:
            return ""
        
        key_lower = key.strip().lower()
        
        # Exact mapping from UI to backend expected keys
        mapping = {
            # UI sends these -> backend expects these
            "location": "Location",
            "mahal": "Location",
            "asset": "Name",
            "name": "Name",
            "type": "Type",
            "mode": "Mode",

            # Temperature readings - tüm varyasyonlar
            "supply_temp": "Supply (°C)",
            "supply": "Supply (°C)",
            "supply (°c)": "Supply (°C)",
            "return_temp": "Return (°C)",
            "return": "Return (°C)",
            "return (°c)": "Return (°C)",
            "inlet_temp": "Inlet (°C)",
            "inlet": "Inlet (°C)",
            "inlet (°c)": "Inlet (°C)",
            "outlet_temp": "Outlet (°C)",
            "outlet": "Outlet (°C)",
            "outlet (°c)": "Outlet (°C)",
            "room_temp": "Room (°C)",
            "room": "Room (°C)",
            "room (°c)": "Room (°C)",
            "oda": "Room (°C)",
            "setpoint": "Set (°C)",
            "set": "Set (°C)",
            "set (°c)": "Set (°C)",
            "sat": "SAT (°C)",
            "sat (°c)": "SAT (°C)",
            "supply_air_temp": "SAT (°C)",
            "ufleme": "SAT (°C)",
            
            # Valves
            "cool_valve": "Cool Valve (%)",
            "cooling_valve": "Cool Valve (%)",
            "cool valve (%)": "Cool Valve (%)",
            "sogutma_vana": "Cool Valve (%)",
            "sogutma_vanasi": "Cool Valve (%)",
            "heat_valve": "Heat Valve (%)",
            "heating_valve": "Heat Valve (%)",
            "heat valve (%)": "Heat Valve (%)",
            "isitma_vana": "Heat Valve (%)",
            "isitma_vanasi": "Heat Valve (%)",
            
            # Plant references
            "plant_supply": "Plant Supply (°C)",
            "plant supply (°c)": "Plant Supply (°C)",
            "plant_return": "Plant Return (°C)",
            "plant return (°c)": "Plant Return (°C)",
            
            # Other
            "humidity": "Humidity (%)",
            "humidity %": "Humidity (%)",
            "humidity (%)": "Humidity (%)",
            "nem": "Humidity (%)",
            "oat": "OAT (°C)",
            "oat (°c)": "OAT (°C)",
            "dis_sicaklik": "OAT (°C)",
        }
        
        # Try exact match first
        if key_lower in mapping:
            return mapping[key_lower]
        
        # Try partial matches
        for pattern, canonical in mapping.items():
            if pattern in key_lower:
                return canonical
        
        return key
    
    @staticmethod
    def is_heating_mode(mode_str: str) -> bool:
        """Check if equipment is in heating mode."""
        if not mode_str:
            return False
        
        mode = str(mode_str).strip().lower()
        heating_indicators = ["heat", "heating", "ısıt", "isit", "kalorifer", "winter", "heater"]
        return any(indicator in mode for indicator in heating_indicators)

# ================ HVAC ANALİZ MOTORU ================
class HVACAnalyzer:
    def __init__(self, config: Dict[str, Any] = None):
        self.config = config or CONFIG
        self.utils = HVACUtils()
    
    def classify_equipment_type(self, type_str: str) -> EquipmentType:
        """Classify equipment based on type string."""
        if not type_str:
            return EquipmentType.OTHER
        
        type_lower = str(type_str).strip().lower()
        
        if any(k in type_lower for k in ["ahu", "air handling", "klima santral", "santral", "ks", "hvac unit"]):
            return EquipmentType.AHU
        elif any(k in type_lower for k in ["chiller", "soğutma grubu", "sogutma grubu", "chiler"]):
            return EquipmentType.CHILLER
        elif any(k in type_lower for k in ["fcu", "fan coil", "fancoil", "fan-coil", "fc"]):
            return EquipmentType.FCU
        elif any(k in type_lower for k in ["kollekt", "collector", "header", "manifold", "primary", "primer", "ana hat"]):
            return EquipmentType.COLLECTOR
        elif any(k in type_lower for k in ["heat exchanger", "ısı eşanjörü", "ısı eşanjör", "eşanjör", "esanjor"]):
            return EquipmentType.HEAT_EXCHANGER
        else:
            return EquipmentType.OTHER
    
    def normalize_row(self, row: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize row keys to canonical names."""
        normalized = {}
        for key, value in row.items():
            canonical_key = self.utils.canonical_key(key)
            normalized[canonical_key] = value
        return normalized
    
    def extract_equipment_profile(self, row: Dict[str, Any]) -> EquipmentProfile:
        """Extract equipment profile from normalized row."""
        normalized = self.normalize_row(row)
        
        # Get basic info
        equipment_type = normalized.get("Type", "")
        name = normalized.get("Name", "")
        location = normalized.get("Location", "")
        mode = normalized.get("Mode", "")
        priority = normalized.get("Priority", "Normal")
        
        # Create temperature data
        temps = TemperatureData(
            supply=self.utils.to_float(normalized.get("Supply (°C)")),
            return_=self.utils.to_float(normalized.get("Return (°C)")),
            inlet=self.utils.to_float(normalized.get("Inlet (°C)")),
            outlet=self.utils.to_float(normalized.get("Outlet (°C)")),
            room=self.utils.to_float(normalized.get("Room (°C)")),
            setpoint=self.utils.to_float(normalized.get("Set (°C)")),
            sat=self.utils.to_float(normalized.get("SAT (°C)")),
            plant_supply=self.utils.to_float(normalized.get("Plant Supply (°C)")),
            plant_return=self.utils.to_float(normalized.get("Plant Return (°C)")),
            oat=self.utils.to_float(normalized.get("OAT (°C)"))
        )
        
        # Backward-compat: if Supply is missing but SAT exists, treat SAT as Supply Air
        if temps.supply is None and temps.sat is not None:
            temps.supply = temps.sat
        
        # Fallback: if Return is missing but Room exists, use Room as Return Air
        if temps.return_ is None and temps.room is not None:
            temps.return_ = temps.room

        # Create valve data
        valves = ValveData(
            cooling=self.utils.to_float(normalized.get("Cool Valve (%)")),
            heating=self.utils.to_float(normalized.get("Heat Valve (%)"))
        )
        
        # Otomatik mod algılama ve kolektör seçimi
        # NOT: Kolektör sıcaklıkları analyze_data fonksiyonunda profiles'dan bulunup atanacak
        # Burada sadece mode'u AUTO olarak işaretle
        cooling_valve = valves.cooling if valves.cooling is not None else 0
        heating_valve = valves.heating if valves.heating is not None else 0
        
        if mode.upper() == "AUTO" or (cooling_valve == 0 and heating_valve == 0):
            # Mode AUTO olarak ayarla
            mode = "AUTO"
        
        # DEBUG: SAT, Room, Set değerlerini logla
        logger.debug(f"EXTRACT {name}: SAT={temps.sat}, Room={temps.room}, Set={temps.setpoint}, normalized keys={list(normalized.keys())[:10]}")
        
        # Create profile
        profile = EquipmentProfile(
            type=equipment_type,
            name=name,
            location=location,
            mode=mode,
            priority=priority,
            temperatures=temps,
            valves=valves,
            humidity=self.utils.to_float(normalized.get("Humidity (%)"))
        )
        # SAĞLAMLAŞTIRMA F2: ön koşul kapısı girdileri (collector'dan gelirse)
        profile.start_stop = self.utils.to_float(normalized.get("Start/Stop"))
        profile.pressure_pa = self.utils.to_float(normalized.get("Basınç (Pa)"))
        return profile
    
    def _isitma_modunda(self, profile: EquipmentProfile, effective_mode: Optional[str] = None) -> bool:
        """ΔT yönü için mod kararı — hedef ΔT ile AYNI kaynaktan.

        effective_mode verilirse o kullanılır (AUTO modu vana/sıcaklıkla çözülmüş
        hâli). Eskiden ΔT ham profile.mode'a ("AUTO"), hedef ise effective_mode'a
        bakıyordu: ısıtma vanası %100 olan AUTO santralde ΔT SOĞUTMA formülüyle
        hesaplanıp ISITMA hedefiyle kıyaslanıyordu (MAS-1 Ahu-7: üfleme 13.0,
        emiş 23.57 → ΔT +10.6 / sapma +0.6 görünüyordu; gerçekte −10.6).
        """
        if effective_mode:
            return "HEAT" in str(effective_mode).upper()
        return self.utils.is_heating_mode(profile.mode)

    def calculate_delta_t(self, profile: EquipmentProfile, effective_mode: Optional[str] = None) -> Tuple[Optional[float], str]:
        """Calculate **WATER** ΔT (coil/plant). 

        IMPORTANT:
        - Supply/Return = AIR temperatures (AHU discharge/return air) -> NOT used as ΔT source.
        - Inlet/Outlet   = WATER temperatures (coil water entering/leaving) -> primary ΔT source.
        """
        dt_source = ""
        delta_t = None

        inlet = profile.temperatures.inlet
        outlet = profile.temperatures.outlet

        # Priority 1: Coil water (Inlet/Outlet)
        if inlet is not None and outlet is not None:
            # Cooling coil: water warms across coil -> outlet > inlet
            # Heating coil: water cools across coil -> inlet > outlet
            _eq_dt = self.classify_equipment_type(profile.type)
            if _eq_dt == EquipmentType.CHILLER:
                # CHILLER ÜRETİM tarafıdır — coil'in TERSİ. Evaporatöre dönüş suyu SICAK
                # girer (inlet), soğutulup SOĞUK çıkar (outlet) → faydalı soğutma ΔT'si
                # = inlet - outlet (POZİTİF = soğutuyor). Eskiden coil formülü (outlet-inlet)
                # uygulanıp ΔT negatif çıkıyor, sağlıklı chiller sahte CHILLER_BYPASS (-4)
                # olarak KRİTİK işaretleniyordu.
                delta_t = inlet - outlet
            elif self._isitma_modunda(profile, effective_mode):
                delta_t = inlet - outlet
            else:
                delta_t = outlet - inlet
            dt_source = "Inlet/Outlet (Water)"
            # S5: abs() kaldırıldı — negatif ΔT yön bilgisidir (ters çalışma), korunur.

        # Priority 2: Plant water (Plant Supply/Return) fallback
        # S1: AHU'da YASAK — kolektör suyu ΔT'si tüm santrallere aynı gelir, santral
        # teşhisi gibi kullanılamaz (MAS-1'de 6 santral birebir aynı ΔT vakası).
        # Chiller/Kolektör/Kazan gibi merkezi ekipmanlarda fallback kalır.
        if (delta_t is None
                and self.classify_equipment_type(profile.type) != EquipmentType.AHU
                and profile.temperatures.plant_supply is not None
                and profile.temperatures.plant_return is not None):
            delta_t = profile.temperatures.plant_return - profile.temperatures.plant_supply
            dt_source = "Plant Supply/Return (Water)"
            if delta_t is not None and delta_t < 0:
                delta_t = abs(delta_t)  # merkezi ekipmanda yön Plant S/R sırasından belirsiz olabilir

        return delta_t, dt_source

    def calculate_air_delta_t(self, profile: EquipmentProfile, effective_mode: Optional[str] = None) -> Optional[float]:
        """Calculate AIR ΔT from Supply/Return (AHU discharge vs return air)."""
        # Supply (°C) / Return (°C) yoksa SAT (üfleme) ve Room (dönüş) üzerinden hesapla
        supply_air = profile.temperatures.supply
        if supply_air is None:
            supply_air = profile.temperatures.sat

        return_air = profile.temperatures.return_
        if return_air is None:
            return_air = profile.temperatures.room

        if supply_air is None or return_air is None:
            return None

        if self._isitma_modunda(profile, effective_mode):
            air_dt = supply_air - return_air
        else:
            air_dt = return_air - supply_air

        # S5: abs() kaldırıldı — negatif hava ΔT "ters çalışma" kanıtıdır (soğutmada
        # üfleme emişten sıcak → TERS_DT kuralı). Yön kaybedilmez.
        return air_dt

    
    def get_target_delta_t(self, profile: EquipmentProfile, oat: Optional[float] = None, effective_mode: Optional[str] = None) -> float:
        """Get target ΔT based on equipment type and mode."""
        eq_type = self.classify_equipment_type(profile.type)
        # Use effective_mode if provided (resolves AUTO correctly), else fall back to raw profile.mode
        mode_for_check = effective_mode if effective_mode else profile.mode
        is_heating = self.utils.is_heating_mode(mode_for_check)
        
        # Heating mode target (type-specific)
        if is_heating and eq_type != EquipmentType.CHILLER:
            # AHU: hava ΔT hedefi (SAT-Return)
            if eq_type == EquipmentType.AHU:
                return self.config["TARGET_AIR_DT_AHU_HEAT"]
            # Heat exchanger için
            elif eq_type == EquipmentType.HEAT_EXCHANGER:
                return 8.0
            # Kazan vb. için yüksek ΔT
            else:
                return self.config["TARGET_DT_HEAT"]
        
        # OAT bias for AHUs (cooling mode)
        oat_bias = 0.0  # Default 0 when OAT is None
        if eq_type == EquipmentType.AHU and oat is not None:
            oat_temp = oat
            max_bias = self.config["OAT_BIAS_MAX"]
            if oat_temp <= 15.0:
                oat_bias = -max_bias
            elif oat_temp >= 25.0:
                oat_bias = max_bias
            else:
                oat_bias = (oat_temp - 20.0) / 5.0 * max_bias
        
        # Equipment specific targets (cooling mode)
        if eq_type == EquipmentType.AHU:
            # S6: DİNAMİK hedef — sabit sayı yerine emiş bazlı: hedef = emiş − SAT bandı ortası.
            # Böylece hedef her zaman SAT bandıyla (15-18) fiziksel olarak tutarlı ve
            # ulaşılabilirdir; "5 mi 10 mu" config karışıklığı sonuç üretemez. 4.0-8.0 sıkıştırılır.
            _ret = profile.temperatures.return_ if profile.temperatures.return_ is not None else profile.temperatures.room
            if _ret is not None:
                _sat_orta = (self.config.get("SAT_COOLING_MIN", 15.0)
                             + self.config.get("SAT_COOLING_MAX", 18.0)) / 2.0   # 16.5
                return max(4.0, min(8.0, _ret - _sat_orta + oat_bias))
            return self.config["TARGET_AIR_DT_AHU_COOL"] + oat_bias  # emiş yoksa fallback
        elif eq_type == EquipmentType.CHILLER:
            return self.config["TARGET_DT_CHILLER"]
        elif eq_type == EquipmentType.COLLECTOR:
            return self.config["TARGET_DT_COLLECTOR"]
        elif eq_type == EquipmentType.HEAT_EXCHANGER:
            return self.config["TARGET_DT_HEAT_EXCHANGER"]
        else:
            return self.config["TARGET_DT_DEFAULT"]
    
    def _emis_supheli(self, profile: EquipmentProfile) -> bool:
        """Emiş sıcaklığı bir iç ortam için inandırıcı mı? (16.12.2026)

        Sensör aralığı (1–50 °C) içinde olsa da 7,9 °C ya da 38 °C dönüş havası mahal
        sıcaklığı olamaz: sensör dış hava tarafında ya da yanlış noktadadır. Bu değerle
        "konfor sağlanamıyor" / "ters ΔT" KRİTİK'i üretiliyordu."""
        emis = profile.temperatures.return_ if profile.temperatures.return_ is not None else profile.temperatures.room
        if emis is None or self.classify_equipment_type(profile.type) != EquipmentType.AHU:
            return False
        if self.config.get("EMIS_MAKUL_MIN_C", 10.0) <= emis <= self.config.get("EMIS_MAKUL_MAX_C", 35.0):
            return False
        st = profile.temperatures.setpoint
        return st is None or abs(emis - st) > self.config["COMFORT_CRITICAL_DEPARTURE"]

    def calculate_recommended_sat(self, profile: EquipmentProfile,
                                  sat_status: str,
                                  approach_supply: Optional[float],
                                  rule: str,
                                  effective_mode: str = None) -> Optional[float]:
        """Önerilen üfleme sıcaklığı (yalnız AHU). Öneri yoksa None.

        Soğutma: üfleme soğutma bandına (SAT_COOLING_MIN–MAX) indirilir.
        Isıtma : yalnız mahal setin altındaysa ve üfleme santralin ısıtma bandına
                 çıkmamışsa üfleme YÜKSELTİLİR; öneri her zaman mahalden ve setten
                 sıcaktır. (16.12.2026'ya kadar mahal üşürken üflemeyi düşürmeyi ya da
                 mahalden soğuk üflemeyi önerebiliyordu.)
        """
        if self.classify_equipment_type(profile.type) != EquipmentType.AHU:
            return None
        current_sat = profile.temperatures.sat
        if current_sat is None:
            return None
        if effective_mode and effective_mode.upper() in ["AMBIGUOUS", "UNKNOWN"]:
            return None
        if rule in ("NORMAL", "IN_BAND", "TALEP_DISI", "VERI_EKSIK", "SENSOR_FAULT"):
            return None

        if effective_mode:
            is_heating = "HEAT" in effective_mode.upper()
        else:
            is_heating = self.utils.is_heating_mode(profile.mode)

        sat_cool_min = self.config.get("SAT_COOLING_MIN", 15.0)
        sat_cool_max = self.config.get("SAT_COOLING_MAX", 18.0)
        sat_heat_min = self.config.get("SAT_HEATING_MIN", 27.0)
        sat_heat_max = self.config.get("SAT_HEATING_MAX", 30.0)

        if not is_heating:
            if rule in ("NOT_COOLING", "SAT_LOW") or sat_status == "NOT_COOLING":
                return (sat_cool_min + sat_cool_max) / 2
            if rule == "COOL_EFF_LOW":
                return current_sat - 2.0 if current_sat > sat_cool_max else None
            # Yaklaşım yalnız soğutma suyu dolaşırken anlamlıdır (kışın ısıtma vanasıyla
            # ılıtılan taze havada su sıcaklığı ısıtma suyudur).
            if approach_supply and approach_supply > 7.0 and (profile.valves.cooling or 0) >= 0.5:
                _aday = max(current_sat - 2.0, sat_cool_min)
                return _aday if _aday < current_sat else None
            return None

        if rule in ("NOT_HEATING", "SAT_HIGH") or sat_status == "NOT_HEATING":
            return (sat_heat_min + sat_heat_max) / 2
        set_point = profile.temperatures.setpoint
        mahal = profile.temperatures.room if profile.temperatures.room is not None else profile.temperatures.return_
        if set_point is None or mahal is None or self._emis_supheli(profile) or mahal > set_point - 0.5:
            return None                     # mahal sette / bilinmiyor: yükseltme önerilmez
        _alt = _ahu_sat_limit(profile.location, profile.name, "heating")
        _alt = (_alt if _alt is not None else sat_heat_min) - self.config.get("SAT_TOLERANS", 3.0)
        if current_sat >= _alt:
            return None                     # üfleme zaten ısıtma bandında; sorun üfleme seti değil
        return round(min(max(current_sat + 3.0, set_point + 2.0), sat_heat_max), 1)

    def _serpantin_suyu(self, profile: EquipmentProfile, isitma: bool) -> Tuple[Optional[float], Optional[float]]:
        """AHU serpantininin (giren, çıkan) su sıcaklığı. Kollektör satırlarında Inlet = dönüş,
        elle yüklenen dosyada Inlet = serpantin girişi olabilir; fizik tek: ısıtmada giren su
        sıcak olandır, soğutmada soğuk olan."""
        su = [x for x in (profile.temperatures.inlet, profile.temperatures.outlet) if x is not None]
        if len(su) < 2:
            return profile.temperatures.inlet, profile.temperatures.outlet
        return (max(su), min(su)) if isitma else (min(su), max(su))

    def calculate_approach(self, profile: EquipmentProfile, plant_supply: Optional[float], plant_return: Optional[float],
                           effective_mode: Optional[str] = None) -> Tuple[Optional[float], Optional[float]]:
        """Serpantin yaklaşımı (hava – su). Soğutma: üfleme − giren su, emiş − çıkan su.
        Isıtma: giren su − üfleme, çıkan su − emiş. Doğru yönde sonuç her zaman pozitiftir.

        Hangi serpantinin çalıştığı AÇIK VANADAN gelir (kışın soğutma talebinde de taze hava
        ısıtma vanasıyla ılıtılır); vanalar eşitse moda bakılır. Eskiden ham moda ("")
        bakılıyor, ısıtan her santralde yaklaşım ters işaretle (−50) çıkıyordu."""
        t = profile.temperatures
        supply_air = t.supply if t.supply is not None else t.sat
        return_air = t.return_ if t.return_ is not None else t.room
        heat_v, cool_v = profile.valves.heating or 0, profile.valves.cooling or 0
        if self.classify_equipment_type(profile.type) == EquipmentType.AHU and max(heat_v, cool_v) < 0.5:
            return None, None               # vanalar kapalı / okunamıyor: serpantinden su geçtiği bilinmiyor
        if heat_v != cool_v:
            isitma = heat_v > cool_v
        else:
            isitma = self._isitma_modunda(profile, effective_mode)
        if self.classify_equipment_type(profile.type) == EquipmentType.AHU:
            water_in, water_out = self._serpantin_suyu(profile, isitma)
        else:
            water_in, water_out = t.inlet, t.outlet
        water_in = water_in if water_in is not None else plant_supply
        water_out = water_out if water_out is not None else plant_return
        yon = 1 if isitma else -1
        return (yon * (water_in - supply_air) if supply_air is not None and water_in is not None else None,
                yon * (water_out - return_air) if return_air is not None and water_out is not None else None)

    def calculate_departure(self, profile: EquipmentProfile) -> Optional[float]:
        """Calculate room-setpoint departure for comfort analysis."""
        if profile.temperatures.room is None or profile.temperatures.setpoint is None:
            return None
        return abs(profile.temperatures.room - profile.temperatures.setpoint)
    
    def find_plant_reference(self, profiles: List[EquipmentProfile]) -> Tuple[Optional[float], Optional[float]]:
        """Find plant supply/return reference from collector rows."""
        plant_supply = None
        plant_return = None
        
        for profile in profiles:
            if self.classify_equipment_type(profile.type) == EquipmentType.COLLECTOR:
                name_lower = profile.name.lower()
                # Check if this is a main/primary collector
                is_main_collector = any(
                    pattern in name_lower 
                    for pattern in self.config["PLANT_COLLECTOR_PATTERNS"]
                )
                
                if is_main_collector:
                    # Try different temperature sources in order
                    if profile.temperatures.supply is not None:
                        plant_supply = profile.temperatures.supply
                    elif profile.temperatures.inlet is not None:
                        plant_supply = profile.temperatures.inlet
                    
                    if profile.temperatures.return_ is not None:
                        plant_return = profile.temperatures.return_
                    elif profile.temperatures.outlet is not None:
                        plant_return = profile.temperatures.outlet
                    
                    if plant_supply is not None or plant_return is not None:
                        break
        
        return plant_supply, plant_return
    
    def check_special_conditions(self, profile: EquipmentProfile, delta_t: Optional[float], effective_mode: str = None,
                                 target_dt: Optional[float] = None,
                                 skip_sat: bool = False, skip_return: bool = False) -> Dict[str, Any]:
        """Check for special HVAC conditions.

        Vana, üfleme ve konfor kuralları YALNIZ AHU içindir; chiller, kazan ve kollektör
        yalnız kendi ΔT teşhislerinden geçer (FCU analizi 16.12.2026'da kaldırıldı).
        
        Args:
            target_dt: hedef ΔT (düşük ΔT sorunu hedefin altında değilse verilmez)
            skip_sat / skip_return: üfleme / emiş değeri güvenilmez → ona dayanan kural atlanır
            effective_mode: Hesaplanmış gerçek mod (HEATING/COOLING/AMBIGUOUS).
                           None ise profile.mode'dan çıkarılır.
        """
        result = {
            "action": "",
            "reason": "",
            "rule": "",
        }
        
        eq_type = self.classify_equipment_type(profile.type)
        # effective_mode varsa onu kullan, yoksa profile.mode'dan çıkar
        _mode = effective_mode if effective_mode else profile.mode
        is_heating = self.utils.is_heating_mode(_mode)
        
        # 1. Simultaneous heating/cooling
        # Vana değerlerini güvenli al (None -> 0)
        cool_v = profile.valves.cooling if profile.valves.cooling is not None else 0.0
        heat_v = profile.valves.heating if profile.valves.heating is not None else 0.0
        
        # Eşik AYARDAN okunur. 17.10.2026'ya kadar 5.0 koda gömülüydü; ayar
        # ekranında "Simul. Eşik" alanı vardı ama değiştirmek hiçbir şeyi
        # değiştirmiyordu (ölü ayar).
        _simul_esik = float(self.config.get("VALVE_SIMUL_THRESHOLD", 5.0))
        _ahu = eq_type == EquipmentType.AHU
        if _ahu and cool_v >= _simul_esik and heat_v >= _simul_esik:
            result.update({
                "action": "KRİTİK: Isıtma ve Soğutma Aynı Anda Açık",
                "reason": f"Soğutma ({cool_v:.0f}%) ve ısıtma ({heat_v:.0f}%) vanaları "
                          f"aynı anda açık (Eşik: %{_simul_esik:g})",
                "rule": "SIMUL_HEAT_COOL"
            })
            return result
        
        # S4: COMFORT_OVERRIDE (skor 4) zincirin SONUNA taşındı — eskiden burada erken
        # dönerek HEAT_EFF_LOW(7)/COOL_EFF_LOW(7)/CHILLER_BYPASS(9) gibi daha ağır kuralları
        # maskeliyordu (Ahu-5 vs Ahu-9 vakası: daha kötü santral daha hafif etiket alıyordu).

        # 3. AHU coil effectiveness (AIR vs WATER)
        if eq_type == EquipmentType.AHU:
            supply_air = profile.temperatures.supply
            if supply_air is None:
                supply_air = profile.temperatures.sat
            return_air = profile.temperatures.return_
            if return_air is None:
                return_air = profile.temperatures.room
            water_in = self._serpantin_suyu(profile, is_heating)[0]
            if water_in is None:
                water_in = profile.temperatures.plant_supply
            air_dt = self.calculate_air_delta_t(profile, effective_mode)

            # COOLING: valve high but supply air still warm relative to entering water
            if (not skip_sat and not is_heating and profile.valves.cooling is not None and 
                profile.valves.cooling >= self.config.get("HIGH_VALVE_THRESHOLD", 90)):
                if supply_air is not None and water_in is not None:
                    approach = supply_air - water_in
                    max_app = self.config.get("APPROACH_MAX", 7.0)
                    if approach > max_app:
                        result.update({
                            "action": "KRİTİK: Soğutma Etkisi Düşük (Üfleme Sıcak)",
                            "reason": (
                                f"Cool valve yüksek (%{profile.valves.cooling:.0f}) ama üfleme {supply_air:.1f}°C. "
                                f"Giren su {water_in:.1f}°C → Approach {approach:.1f}°C (limit ~{max_app:.1f}°C). "
                                "Setpoint zinciri: AHU SAT setpoint ↓ → Kolektör/Transfer gidiş seti ↓ → Chiller seti ↓."
                            ),
                            "rule": "COOL_EFF_LOW"
                        })
                        return result

                # If we have air delta, also sanity-check (return should be warmer than supply in cooling)
                if not skip_return and air_dt is not None and air_dt < 3.0 and supply_air is not None and return_air is not None:
                    result.update({
                        "action": "UYARI: Soğutma Etkisi Zayıf (Hava ΔT düşük)",
                        "reason": (
                            f"Cool valve yüksek (%{profile.valves.cooling:.0f}) ama hava ΔT düşük ({air_dt:.1f}°C). "
                            f"Return {return_air:.1f}°C → Supply {supply_air:.1f}°C. "
                            "Önce AHU SAT setpoint ve sensörleri doğrula; sonra su tarafı setpoint zincirini kontrol et."
                        ),
                        "rule": "AIR_DT_LOW_COOL"
                    })
                    return result

            # HEATING: valve high but supply air still cold
            if (not skip_sat and not self._emis_supheli(profile) and is_heating and profile.valves.heating is not None and
                profile.valves.heating >= self.config.get("HIGH_VALVE_THRESHOLD", 90)):
                # Eşik ana SAT kuralıyla AYNI: santrale özel ısıtma sınırı (yoksa SAT_HEATING_MIN)
                # − SAT_TOLERANS. Eskiden tolerans ve santral sınırı burada yoktu; Maslak toleransı
                # 3°C yapınca ana kural 25°C'ye kadar susarken bu kural 27°C'de KRİTİK veriyordu (10.12.2026).
                heat_min = _ahu_sat_limit(profile.location, profile.name, "heating")
                if heat_min is None:
                    heat_min = self.config.get("SAT_HEATING_MIN", 27.0)
                heat_alt = heat_min - self.config.get("SAT_TOLERANS", 3.0)
                if supply_air is not None and supply_air < heat_alt:
                    result.update({
                        "action": "KRİTİK: Isıtma Etkisi Düşük (Üfleme Soğuk)",
                        "reason": (
                            f"Heat valve yüksek (%{profile.valves.heating:.0f}) ama üfleme {supply_air:.1f}°C "
                            f"(<{heat_alt:g}°C = alt sınır {heat_min:g}°C − tolerans). "
                            "Setpoint zinciri: AHU SAT setpoint ↑ → Kolektör/Transfer gidiş seti ↑ → Kazan seti ↑."
                        ),
                        "rule": "HEAT_EFF_LOW"
                    })
                    return result

        # 3. Chiller diagnostics
        if eq_type == EquipmentType.CHILLER and delta_t is not None:
            if delta_t < self.config["CHILLER_BYPASS_DT"]:
                result.update({
                    "action": "KRİTİK: Chiller Bypass / Arıza",
                    "reason": f"ΔT çok düşük ({delta_t:.1f}°C). Bypass açık veya kompresör yük almıyor.",
                    "rule": "CHILLER_BYPASS"
                })
                return result
            elif delta_t < self.config["CHILLER_LOW_DT_THRESHOLD"]:
                result.update({
                    "action": "Düşük ΔT Sendromu (Chiller)",
                    "reason": f"Chiller ΔT düşük ({delta_t:.1f}°C). Hedef ~{self.config['TARGET_DT_CHILLER']:.1f}°C.",
                    "rule": "CHILLER_LOW_DT"
                })
                return result
        
        if not _ahu:
            return result

        # 5. Low ΔT syndrome — ilgili vana tam açıkken ΔT hem düşük ΔT eşiğinin hem HEDEFİN
        # altında. Eskiden hedefe bakılmıyordu: hedefi 5 olan santral 7,9 ΔT ile bile
        # "düşük ΔT sorunu" alıyordu (Maslak, 16.12.2026 — 10 uyarının 9'u yanlıştı).
        _dt_sinir = self.config["LOW_DT_THRESHOLD"]
        if target_dt is not None:
            _dt_sinir = min(_dt_sinir, target_dt - self.config["TOLERANCE_CRITICAL"])
        if (not skip_sat and not skip_return
                and max(cool_v, heat_v) >= self.config["HIGH_VALVE_THRESHOLD"]
                and delta_t is not None and delta_t <= _dt_sinir):
            result.update({
                "action": "Düşük ΔT Sorununu İnceleyin",
                "reason": f"Vana tam açık ama ΔT ({delta_t:.1f}°C) hedefin"
                          + (f" ({target_dt:.1f}°C)" if target_dt is not None else "")
                          + " altında: serpantin kirliliği / bypass / sensör kontrol.",
                "rule": "LOW_DT_SYNDROME"
            })
            return result

        # 6. Comfort override — S4 gereği EN SONA alındı: yalnızca daha ağır hiçbir
        # kural tetiklenmediyse döner (maskeleme gücü kalktı).
        departure = self.calculate_departure(profile)
        # Emiş güvenilmezse ve mahal sıcaklığı emişten geliyorsa konfor yorumu yapılamaz
        if skip_return and profile.temperatures.room in (None, profile.temperatures.return_):
            departure = None
        # Kapalı/boşta cihazda konfor sapması ARIZA DEĞİLDİR (gece durdurulan santralde
        # oda ısınır); kritik konfor kuralları yalnız çalışan cihazda üretilir.
        if (departure is not None and departure > self.config["COMFORT_CRITICAL_DEPARTURE"]
                and self._cihaz_calisiyor(profile)):
            _vana = heat_v if is_heating else cool_v
            if _vana >= self.config["COMFORT_CAPACITY_VALVE"]:
                result.update({
                    "action": "KRİTİK: Konfor Sağlanamıyor — Kapasite Yetersiz",
                    "reason": f"Oda-Setpoint sapması {departure:.1f}°C, vana %{_vana:.0f} (tam açık). Santral kapasitesi yetmiyor.",
                    "rule": "COMFORT_CAPACITY_FAULT"
                })
            else:
                result.update({
                    "action": "KRİTİK: Konfor Sağlanamıyor — Kontrol/Set Sorunu",
                    "reason": f"Oda-Setpoint sapması {departure:.1f}°C ama vana yalnız %{_vana:.0f}. Kontrol döngüsü/set/vana aktüatörü kontrol edilmeli.",
                    "rule": "COMFORT_CONTROL_FAULT"
                })
            return result

        # 7. Talep dışı çalışma: mahal setin altındayken soğutma / üstündeyken ısıtma
        _mahal = profile.temperatures.room if profile.temperatures.room is not None else profile.temperatures.return_
        _st = profile.temperatures.setpoint
        _uf = profile.temperatures.sat if profile.temperatures.sat is not None else profile.temperatures.supply
        _esik = float(self.config["VALVE_THRESHOLD"])
        _mahal_belli = (_mahal is not None and _st is not None
                        and not (skip_return and _mahal == profile.temperatures.return_))
        if _mahal_belli and _uf is not None and not skip_sat and self._cihaz_calisiyor(profile):
            if cool_v >= _esik and _mahal <= _st - 0.5 and _uf < _mahal - 2.0:
                result.update({
                    "action": "UYARI: Gereksiz Soğutma — Mahal Setin Altında",
                    "reason": f"Mahal {_mahal:.1f}°C, set {_st:.1f}°C ama soğutma vanası %{cool_v:.0f} açık, "
                              f"üfleme {_uf:.1f}°C. Nem alma için değilse set ve vana kumandası kontrol edilmeli.",
                    "rule": "TALEP_DISI"})
                return result
            if heat_v >= _simul_esik and _mahal >= _st + 0.5 and _uf > _mahal + 2.0:
                result.update({
                    "action": "UYARI: Gereksiz Isıtma — Mahal Setin Üstünde",
                    "reason": f"Mahal {_mahal:.1f}°C, set {_st:.1f}°C ama ısıtma vanası %{heat_v:.0f} açık, "
                              f"üfleme {_uf:.1f}°C. Set ve vana kumandası kontrol edilmeli.",
                    "rule": "TALEP_DISI"})
                return result

        if departure is not None and departure > self.config["COMFORT_DEPARTURE"]:
            result.update({
                "action": "Önce Konforu Sağlayın",
                "reason": f"Oda-Setpoint sapması yüksek ({departure:.1f}°C). ΔT optimizasyonu ertelendi.",
                "rule": "COMFORT_OVERRIDE"
            })
            return result

        return result
    


    def calculate_score(self, profile: EquipmentProfile, delta_t: Optional[float], 
                       target_dt: float, departure: Optional[float],
                       sat_status: str, special_rule: str) -> float:
        """Calculate 0-10 priority score."""
        score = 0.0
        
        # Base score from ΔT departure
        if departure is not None:
            score += min(abs(departure) * 2.0, 6.0)

        # Valve position impact
        max_valve = max(
            profile.valves.cooling or 0,
            profile.valves.heating or 0
        )
        if max_valve > 80:
            score *= 1.2

        # SAT issues (VALVE_LOW hariç - vana düşükken SAT sorunu normal)
        if sat_status not in ["OPTIMAL", "NO DATA", "VALVE_LOW", "VALVE LOW", "STANDBY",
                              "SENSOR_FAULT", "MAINTENANCE", "KISMI_YUK"]:
            score += 2.0

        # Kural bazlı minimum skor — kural atanmışsa en az bu kadar olmalı
        rule_boosts = {
            "FAN_BASMIYOR":              9.5,  # SAĞLAMLAŞTIRMA F2
            "TERS_DT":                   8.5,  # SAĞLAMLAŞTIRMA S5
            "LOKAL_CALISMA":             6.0,  # SAĞLAMLAŞTIRMA F2
            "VERI_EKSIK":                5.0,  # SAĞLAMLAŞTIRMA S2
            "COMFORT_CAPACITY_FAULT":    8.0,
            "COMFORT_CONTROL_FAULT":     8.0,
            "SIMUL_HEAT_COOL":          10.0,
            "CHILLER_BYPASS":            9.0,
            "NOT_COOLING":               9.0,
            "NOT_HEATING":               9.0,
            "HEAT_EFF_LOW":              7.0,  # doküman: CRITICAL — 6.0 WARNING yapıyordu, düzeltildi
            "COOL_EFF_LOW":              7.0,  # doküman: CRITICAL — 6.0 WARNING yapıyordu, düzeltildi
            "CHILLER_LOW_DT":            6.0,
            "LOW_DT_SYNDROME":           5.0,
            "SAT_HIGH":                  5.0,
            "SAT_LOW":                   5.0,
            "TALEP_DISI":                5.0,
            "SAT_WARNING":               5.0,  # Eksikti — eklendi
            "AMBIGUOUS":                 5.0,  # Eksikti — eklendi
            "AIR_DT_LOW_COOL":           5.0,  # Eksikti — rule_boosts'ta yoktu (E1)
            "HIGH_DT":                   5.0,  # INSTRUCTION_GUIDE ile hizalandi (3.0 idi)
            "LOW_DT":                    4.0,  # INSTRUCTION_GUIDE ile hizalandi (3.0 idi)
            "BAND_HIGH":                 3.0,  # INSTRUCTION_GUIDE/dokuman ile hizalandi (4.0 idi)
            "BAND_LOW":                  3.0,  # INSTRUCTION_GUIDE/dokuman ile hizalandi (4.0 idi)
            "COMFORT_OVERRIDE":          4.0,
        }
        if special_rule in rule_boosts:
            score = max(score, rule_boosts[special_rule])

        return min(score, 10.0)
    
    def tutarlilik_kontrol(self, result: AnalysisResult, profile: EquipmentProfile,
                           effective_mode: str = "") -> AnalysisResult:
        """S8/S9 — Motorun kendi çelişkilerini yakalayan son kontrol katmanı.
        Her düzeltme loglanır: motorun çelişki üretme sıklığı bir kalite metriğidir."""
        _duzeltmeler = []
        _is_cooling = "COOL" in (effective_mode or "").upper()
        ret = profile.temperatures.return_ if profile.temperatures.return_ is not None else profile.temperatures.room
        sat_cool_min = self.config.get("SAT_COOLING_MIN", 15.0)

        # 1) SAT OPTIMAL iken LOW_DT/LOW_DT_SYNDROME CRITICAL olamaz → WARNING + İNCELE
        if (result.sat_status in ("OPTIMAL", "KISMI_YUK") and result.severity == "CRITICAL"
                and result.rule in ("LOW_DT", "LOW_DT_SYNDROME")):
            result.severity = "WARNING"
            result.reason = (result.reason + " | İNCELE: SAT optimal iken ΔT kritiği çelişkili — şiddet düşürüldü.").strip(" |")
            _duzeltmeler.append("LOW_DT kritik + SAT optimal → WARNING")

        # 2) Önerilen SAT fiziksel tutarlılık (S9 — Ahu-9 27°C vakası):
        #    soğutmada öneri emişten yüksek veya bandın belirgin altında olamaz.
        if result.recommended_sat is not None and _is_cooling:
            _rs = result.recommended_sat
            if (ret is not None and _rs >= ret) or _rs < sat_cool_min - 1.0:
                result.recommended_sat = None
                result.reason = (result.reason + " | Öneri tutarsız bulundu ve kaldırıldı.").strip(" |")
                _duzeltmeler.append(f"tutarsız SAT önerisi ({_rs:.1f}) boşaltıldı")

        #    Isıtmada (mahal setin altındayken) öneri mahalden soğuk olamaz.
        _st = profile.temperatures.setpoint
        if (result.recommended_sat is not None and "HEAT" in (effective_mode or "").upper()
                and ret is not None and _st is not None and ret < _st and result.recommended_sat <= ret):
            _duzeltmeler.append(f"tutarsız SAT önerisi ({result.recommended_sat:.1f}) boşaltıldı")
            result.recommended_sat = None

        # 3) NORMAL satırın skoru en hafif uyarının (5.0) altında kalır: normal santral
        #    listede gerçek uyarının üstüne çıkmaz (eskiden 5.9'a kadar kalabiliyordu).
        if result.rule in ("NORMAL", "IN_BAND") and result.severity == "OPTIMAL" and result.score >= 5.0:
            _duzeltmeler.append(f"NORMAL satır skoru {result.score:.1f} → 4.9")
            result.score = 4.9
        # 3b) Rehberde UYARI olarak tanımlı bir kural, kritik skor taşıyamaz.
        #     (Skor sonunda vana çarpanıyla 7.0'ı aşabiliyor: "uyarı ama skoru
        #     kritik" satırı sıralamada gerçek kritiklerin arasına giriyordu.)
        if result.severity == "WARNING" and round(result.score or 0, 1) >= 7.0 \
                and INSTRUCTION_GUIDE.get(result.rule, {}).get("severity") == "WARNING":
            _duzeltmeler.append(f"UYARI kuralı {result.rule} skoru {result.score:.1f} → 6.9")
            result.score = 6.9

        if result.severity == "OPTIMAL" and result.score >= 6.0 and result.rule not in ("STANDBY", "MAINTENANCE"):
            result.severity = "WARNING"
            _duzeltmeler.append(f"OPTIMAL + skor {result.score:.1f} → WARNING")

        # 4) NORMAL/IN_BAND satırda öneri olamaz (S10 yan bulgusu)
        if result.rule in ("NORMAL", "IN_BAND") and result.recommended_sat is not None:
            result.recommended_sat = None
            _duzeltmeler.append("NORMAL satırdaki SAT önerisi boşaltıldı")

        if _duzeltmeler:
            logging.info(f"TUTARLILIK[{profile.name}]: " + " ; ".join(_duzeltmeler))

        # ── ÇIKIŞ DENETİMİ ──────────────────────────────────────────────
        # Sonuç ekrana basılmadan önce değişmez kurallardan geçer (kural_denetim.py
        # — testlerle AYNI kaynak). Sonuç DEĞİŞTİRİLMEZ: satır "tutarsız" olarak
        # işaretlenir, loga yazılır ve ön yüzde Tutarsız filtresinde toplanır.
        try:
            result.denetim = kural_denetim.denetle(
                result, profile, analyzer=self, rehber=INSTRUCTION_GUIDE,
                effective_mode=effective_mode)
            if result.denetim:
                DENETIM_SAYACI["ihlal"] += 1
                logging.warning("DENETIM[%s]: %s", profile.name,
                                " ; ".join(f"{i['kod']} {i['mesaj']}" for i in result.denetim))
            DENETIM_SAYACI["kontrol"] += 1
        except Exception as e:                     # denetim analizi ASLA çökertmez
            logging.error("DENETIM hatasi (%s): %s", profile.name, e)
        return result

    def _cihaz_calisiyor(self, profile: EquipmentProfile) -> bool:
        """Cihaz fiilen çalışıyor mu? (veri eksikliğinin ciddiyetini belirler)

        ÇALIŞAN bir santralden veri gelmemesi KRİTİKTİR (kör uçuş); kapalı/boşta
        bir cihazda veri olmaması beklenen durumdur ve kırmızı alarm gürültüsüdür.
        """
        if getattr(profile, "start_stop", None) == 1:
            return True
        _p = getattr(profile, "pressure_pa", None)
        if _p is not None and _p > self.config.get("PRESSURE_RUN_MIN_PA", 50.0):
            return True
        _c = profile.valves.cooling if profile.valves else None
        _h = profile.valves.heating if profile.valves else None
        return (_c or 0) >= 0.5 or (_h or 0) >= 0.5

    def _veri_eksik_siddeti(self, profile: EquipmentProfile):
        """MISSING_DATA için (önem, skor). Çalışıyorsa kritik, değilse uyarı."""
        if self._cihaz_calisiyor(profile):
            return "CRITICAL", 7.5
        return "WARNING", 5.0

    def map_severity(self, status: str, score: float) -> str:
        """Map backend status to UI severity. Score takes priority."""
        # CRITICAL: Score >= 7.0 always means CRITICAL, regardless of status
        if score >= 7.0:
            return "CRITICAL"

        # NOT: "MISSING_DATA her zaman KRİTİK" kuralı KALDIRILDI. Kapalı cihazda
        # veri olmaması beklenen durumdur; önem artık _veri_eksik_siddeti() ile
        # cihazın çalışıp çalışmadığına göre atanır (skor da onunla tutarlı).

        # WARNING: Score between 5.0 and 7.0, or status is LOW/HIGH
        if 5.0 <= score < 7.0:
            return "WARNING"
        if status in ["LOW", "HIGH"]:
            return "WARNING"
        
        # OPTIMAL: Everything else (low score and IN_BAND status)
        return "OPTIMAL"
    
    def determine_effective_mode(self, profile: EquipmentProfile) -> str:
        """Determine effective operation mode, especially for AUTO.

        Öncelik sırası:
        1. Açık mod (HEAT/COOL/OFF)
        2. Vana pozisyonu (hangisi daha açık)
        3. SAT vs Return sıcaklık farkı
        4. OAT (dış hava — son çare)
        5. UNKNOWN (SAT analizi atlanır, sadece ΔT band kontrolü yapılır)
        """
        raw_mode = str(profile.mode).strip().upper()

        # 1. Açık mod tanımlanmışsa direkt döndür
        if "HEAT" in raw_mode or "ISIT" in raw_mode or "WINTER" in raw_mode:
            return "HEATING"
        if "COOL" in raw_mode or "SOGUT" in raw_mode or "SUMMER" in raw_mode:
            return "COOLING"

        # 2. AUTO veya boş mod → sensör/vana ile tespit et
        if raw_mode == "AUTO" or not raw_mode:
            heat_v = profile.valves.heating or 0
            cool_v = profile.valves.cooling or 0

            # AMBIGUOUS: her iki vana da yüksek açık
            if heat_v >= 15 and cool_v >= 15:
                return "AMBIGUOUS"

            # 2a. Vana TAM açıksa (ayar: Yüksek Vana Eşiği) mod kesindir
            _yuksek = float(self.config.get("HIGH_VALVE_THRESHOLD", 90))
            if heat_v >= _yuksek and heat_v > cool_v:
                return "HEATING (Auto)"
            if cool_v >= _yuksek and cool_v > heat_v:
                return "COOLING (Auto)"

            # 2b. KISMİ açıklıkta modu TALEP belirler (set ile mahal/dönüş farkı).
            # Kışın mahal setin üstündeyse santral SOĞUTMA yapar; ısıtma vanası
            # yalnızca üflemeyi santralin minimumunun altına düşürmemek için açılır.
            # Vanaya bakıp "ısıtma" demek, ΔT hedefini (10°C) yanlış seçtiriyordu.
            _oda = profile.temperatures.room
            if _oda is None:
                _oda = profile.temperatures.return_
            _set = profile.temperatures.setpoint
            if self._emis_supheli(profile):      # inandırıcı olmayan emişten talep çıkarılmaz
                _oda = None
            if _oda is not None and _set is not None and abs(_oda - _set) >= 0.5:
                return "COOLING (Demand)" if _oda > _set else "HEATING (Demand)"

            if heat_v > cool_v and heat_v >= 15:
                return "HEATING (Auto)"
            if cool_v > heat_v and cool_v >= 15:
                return "COOLING (Auto)"

            # Tek vana açık (diğeri ~%0): kısık da olsa mod o vanadır
            # (MAS-1 Ahu-26: ısıtma %9.44 / soğutma %0 iken OAT'tan SOĞUTMA çıkıyordu)
            if heat_v >= 0.5 and cool_v < 0.5:
                return "HEATING (Auto)"
            if cool_v >= 0.5 and heat_v < 0.5:
                return "COOLING (Auto)"

            # 3. SAT vs Return sıcaklık farkı
            sat = profile.temperatures.sat or profile.temperatures.supply
            ret = profile.temperatures.return_ or profile.temperatures.room
            if sat is not None and ret is not None and not self._emis_supheli(profile):
                if sat > ret + 2.0:
                    return "HEATING (Auto-Detected)"
                if sat < ret - 2.0:
                    return "COOLING (Auto-Detected)"

            # 4. OAT son çare — soğuk hava ısıtma, sıcak hava soğutma
            oat = profile.temperatures.oat
            if oat is not None:
                if oat <= 12.0:
                    return "HEATING (OAT-Inferred)"
                if oat >= 20.0:
                    return "COOLING (OAT-Inferred)"

        # 5. Tespit edilemedi — SAT analizi atlanacak, sadece ΔT band kontrolü
        return "UNKNOWN"

    def analyze_equipment(self, profile: EquipmentProfile, 
                         plant_supply: Optional[float], 
                         plant_return: Optional[float],
                         oat: Optional[float],
                         tol_crit: float,
                         tol_norm: float) -> AnalysisResult:
        """Main dispatcher for equipment analysis."""
        eq_type = self.classify_equipment_type(profile.type)
        
        # Determine effective mode (crucial for AHU)
        effective_mode = self.determine_effective_mode(profile)
        
        # Dispatch based on type
        if eq_type == EquipmentType.AHU:
            # Bakım kartını al (varsa)
            maint_card = get_maintenance_card(profile.name, profile.location) if profile.name else {}
            return self.analyze_ahu_performance(profile, effective_mode, plant_supply, plant_return, oat, tol_crit, tol_norm, maintenance_card=maint_card)
        elif eq_type == EquipmentType.FCU:
            # FCU analizi yapılmaz (16.12.2026); satırlar analyze_data'da ayıklanır
            raise ValueError("FCU analizi yapılmıyor")
        else:
            return self.analyze_merkezi_performance(profile, effective_mode, plant_supply, plant_return, oat, tol_crit, tol_norm)

    def _analyze_base(self, profile: EquipmentProfile, result: AnalysisResult, oat, effective_mode: Optional[str] = None) -> Optional[AnalysisResult]:
        """Ortak delta_t hesaplaması ve STANDBY kontrolü. STANDBY ise doldurulmuş result döner, değilse None."""
        # Delta T hesaplamaları (tüm path'ler için ortak)
        eq_type = self.classify_equipment_type(profile.type)
        # ΔT yönü hedefle AYNI moddan (effective_mode) — bkz. _isitma_modunda
        delta_t, dt_source = self.calculate_delta_t(profile, effective_mode)
        air_dt = self.calculate_air_delta_t(profile, effective_mode)
        result.air_delta_t = air_dt

        # AHU'larda bireysel su sensörü yok — kolektör suyu tüm AHU'lara aynı
        # değeri verir, bu yüzden AHU performansı için ana metrik hava ΔT'si
        # (SAT-Return) olmalı. Su ΔT'si sadece Chiller/Kazan/Kolektör gibi
        # merkezi ekipman satırlarında kullanılır.
        # S1 SAĞLAMLAŞTIRMA: AHU metriği DAİMA hava ΔT'sidir. Emiş yoksa hava ΔT
        # hesaplanamaz → ΔT boş kalır (MISSING_DATA / VERI_EKSIK yolu). ESKİDEN emiş
        # yokken enjekte edilen kolektör suyuna düşülüp sahte su-tarafı TERS_DT/
        # LOW_DT_SYNDROME üretiliyordu; artık su ΔT'sine ASLA düşülmez.
        if eq_type == EquipmentType.AHU:
            delta_t = air_dt
            dt_source = "Supply/Return (Air)" if air_dt is not None else ""

        result.delta_t = delta_t
        result.dt_source = dt_source
        target_dt = self.get_target_delta_t(profile, oat, effective_mode=effective_mode)
        result.target_delta_t = target_dt
        if delta_t is not None:
            result.departure = delta_t - target_dt

        # Chiller, Kazan ve Kolektörler vana ile kontrol edilmez (veya farklı mantık), bu yüzden STANDBY'a düşmemeli
        SKIP_STANDBY_TYPES = ["CHILLER", "KAZAN", "KOLLEKTOR", "COLLECTOR", "POMPA", "PUMP", "HEAT_EXCHANGER", "HEAT EXCHANGER"]
        eq_type_upper = profile.type.upper() if profile.type else ""

        cooling_valve = profile.valves.cooling if profile.valves.cooling is not None else 0
        heating_valve = profile.valves.heating if profile.valves.heating is not None else 0
        mode_upper = profile.mode.upper() if profile.mode else ""

        # SAĞLAMLAŞTIRMA F2: Start/Stop verisi VARSA STANDBY kararını ön koşul kapısı
        # verir — vana bazlı tahmin devre dışı (kapı ANALIZ dediyse fan fiilen çalışıyor).
        if getattr(profile, "start_stop", None) is not None:
            return None

        # OFF modu → direkt STANDBY (vanaya bakmadan)
        OFF_MODES = {"OFF", "KAPALI", "DEVRE DISI", "DISABLED", "STOP", "STOPPED"}
        if (not any(t in eq_type_upper for t in SKIP_STANDBY_TYPES)) and \
           mode_upper in OFF_MODES:
            result.status = "STANDBY"
            result.action = "Kapalı"
            result.reason = "Ekipman kapalı (OFF). Analiz yapılmıyor."
            result.rule = "STANDBY"
            result.atlama_nedeni = result.atlama_nedeni or "KAPALI (OFF)"
            result.severity = "OPTIMAL"
            result.sat_status = "STANDBY"
            result.score = 0.0
            return result

        # AUTO + vanalar kapalı → STANDBY (talep bekliyor)
        # < 0.5 toleransı: sahadan gelen gürültü/kalibrasyon sürüklenmesi için
        if (not any(t in eq_type_upper for t in SKIP_STANDBY_TYPES)) and \
           mode_upper == "AUTO" and cooling_valve < 0.5 and heating_valve < 0.5:
            result.status = "STANDBY"
            result.action = "Bekleme Modu"
            result.reason = "Sistem AUTO modda, vanalar kapalı. Ekipman talep bekliyor."
            result.rule = "STANDBY"
            result.atlama_nedeni = result.atlama_nedeni or "BEKLEME (AUTO, vana kapalı)"
            result.severity = "OPTIMAL"
            result.sat_status = "STANDBY"
            result.score = 0.0
            return result

        return None

    def analyze_ahu_performance(self, profile: EquipmentProfile, effective_mode: str,
                              plant_supply, plant_return, oat, tol_crit, tol_norm,
                              maintenance_card: dict = None) -> AnalysisResult:
        """Specific logic for Air Handling Units (Santraller)."""
        result = AnalysisResult()
        
        # --- BAKIM KARTI KONTROLÜ (BİLEŞEN BAZLI) ---
        # 22.09.2026: BAKIMDA artık bileşen bazında uygulanır. Eskiden TEK bir bileşen
        # bakımda işaretlenince santralin TÜM analizi atlanıyordu — ör. yalnız basınç
        # sensörü kalibrasyondayken santral soğutmasa bile görünmüyordu. Artık ARIZALI
        # ve BAKIMDA aynı modelle işlenir: o bileşenin verisi güvenilmez sayılır, ona
        # bağlı teşhisler bastırılır, geri kalan analiz sürer. Yalnızca santralin
        # TÜM (N/A olmayan) bileşenleri bakımdaysa santral bütünüyle bakımdadır.
        maint = maintenance_card or {}
        maintenance_notes = []
        skip_sat = False
        skip_return = False
        _DISI = ("FAULTY", "MAINTENANCE")          # verisi güvenilmez durumlar
        _DURUM_ADI = {"FAULTY": "arızalı", "MAINTENANCE": "bakımda"}

        def _kd(alan):
            return maint.get(alan)

        if _kd("supply_sensor") in _DISI:
            skip_sat = True
            maintenance_notes.append(f"Üfleme sensörü {_DURUM_ADI[_kd('supply_sensor')]} - SAT verisi güvenilmez")
        if _kd("return_sensor") in _DISI:
            skip_return = True
            maintenance_notes.append(f"Emiş sensörü {_DURUM_ADI[_kd('return_sensor')]} - Emiş verisi güvenilmez")
        if _kd("heating_valve_body") in _DISI:
            maintenance_notes.append(f"Isıtma vanası gövdesi {_DURUM_ADI[_kd('heating_valve_body')]} - Bilinen durum")
        if _kd("cooling_valve_body") in _DISI:
            maintenance_notes.append(f"Soğutma vanası gövdesi {_DURUM_ADI[_kd('cooling_valve_body')]} - Bilinen durum")
        if _kd("heating_valve_signal") in _DISI:
            maintenance_notes.append(f"Isıtma vanası 0-10V {_DURUM_ADI[_kd('heating_valve_signal')]} - Vana pozisyonu güvenilmez")
        if _kd("cooling_valve_signal") in _DISI:
            maintenance_notes.append(f"Soğutma vanası 0-10V {_DURUM_ADI[_kd('cooling_valve_signal')]} - Vana pozisyonu güvenilmez")

        # Basınç sensörü: PERSONELİN işaretlediği arıza/bakım → basınç okuması yok
        # sayılır (kapı start + sıcaklık sensörleriyle karar verir). Eskiden kart
        # işareti okunmuyordu: bozuk sensör 10 Pa gösterince personel işaretlese bile
        # "FAN BASMIYOR — KRİTİK" üretiliyordu. SİSTEMİN otomatik koyduğu işarette
        # okuma kullanılmaya devam eder — sensör düzelince sistem bunu görüp işareti
        # kendisi kaldırabilsin (on_kosul).
        _bas_meta = maint.get("pressure_sensor_meta") or {}
        basinc_yok_say = (_kd("pressure_sensor") in _DISI
                          and not (_kd("pressure_sensor") == "FAULTY"
                                   and _bas_meta.get("source") == "SISTEM"))
        if basinc_yok_say:
            maintenance_notes.append(f"Basınç sensörü {_DURUM_ADI[_kd('pressure_sensor')]} - "
                                     f"basınç doğrulaması yapılmadı")

        result.maintenance_notes = maintenance_notes

        # --- MZ-9: BAKIM KARTI ANALİZE ENTEGRE ---
        # a) 27.11.2026 (kullanıcı kararı): PERSONELİN herhangi bir bileşeni ARIZALI ya da
        #    BAKIMDA seçtiği santral analize HİÇ alınmaz (STANDBY ile aynı model).
        #    Eskiden (22.09.2026) yalnız TÜM bileşenler bakımdaysa atlanıyor, tek bileşen
        #    seçilince analiz sürüp yalnız o bileşene bağlı teşhis susturuluyordu; sahada
        #    bakımdaki santral yine de analiz listesinde ve uyarılarda görünüyordu.
        #    İSTİSNA: SİSTEMİN otomatik koyduğu ARIZALI işareti (source=SISTEM, on_kosul)
        #    santrali dışarı almaz — sensör düzelince sistem işareti kendisi kaldırır;
        #    dışarı alsaydı bozulan bir sensör santrali sessizce analizden düşürürdü.
        #    N/A (santralde olmayan bileşen) sayılmaz.
        _MAINT_KEYS = ("supply_sensor", "return_sensor", "heating_valve_body",
                       "cooling_valve_body", "heating_valve_signal", "cooling_valve_signal",
                       "pressure_sensor")

        def _sistem_isareti(k):
            return (maint.get(k) == "FAULTY"
                    and (maint.get(k + "_meta") or {}).get("source") == "SISTEM")

        _secili = [k for k in _MAINT_KEYS if maint.get(k) in _DISI and not _sistem_isareti(k)]
        if _secili:
            _ariza = [k for k in _secili if maint.get(k) == "FAULTY"]
            _bakim = [k for k in _secili if maint.get(k) == "MAINTENANCE"]
            _ad = lambda ks: ", ".join(MAINTENANCE_LABELS.get(k, "Basınç Sensörü") for k in ks)
            _parca = ([f"arızalı: {_ad(_ariza)}"] if _ariza else []) + \
                     ([f"bakımda: {_ad(_bakim)}"] if _bakim else [])
            result.status = "MAINTENANCE"
            result.action = "Arızalı" if _ariza and not _bakim else "Bakımda"
            result.reason = ("Bakım kartında " + "; ".join(_parca) +
                             ". Kart düzeltilene kadar santral analiz edilmiyor.")
            result.rule = "MAINTENANCE"
            result.atlama_nedeni = "BAKIM KARTI (" + "; ".join(_parca) + ")"
            result.severity = "OPTIMAL"
            result.sat_status = "MAINTENANCE"
            result.score = 0.0
            return result

        # b) Vana SİNYALİ (0-10V) arızalı/bakımda → pozisyon verisi güvenilmez; o vananın
        #    değeri yok sayılır. Böylece SIMUL_HEAT_COOL / NOT_COOLING / NOT_HEATING gibi
        #    vana koşullu kurallar sahte tetiklenmez (not zaten satıra düşüyor).
        if _kd("heating_valve_signal") in _DISI:
            profile.valves.heating = None
        if _kd("cooling_valve_signal") in _DISI:
            profile.valves.cooling = None

        # --- SAĞLAMLAŞTIRMA F2: ÖN KOŞUL KAPISI (Start → Basınç → Sensör aralık) ---
        # Kapı; santral start/basınç TELEMETRİSİ gönderiyorsa VEYA nokta envanterinde
        # start/basınç noktası TANIMLIYSA çalışır. Böylece değer bu döngüde gelmese bile
        # (null okuma) sensör aralık kontrolü + Onay sütunu işler — 'sensör analizi
        # yapmıyor / Onay boş' regresyonu giderilir. Nokta hiç tanımlı olmayan santraller
        # eski davranışta kalır.
        _kapi_bulgu = None
        _n = _nokta_var(profile.location, profile.name)
        _kapi_aktif = (getattr(profile, "start_stop", None) is not None
                       or getattr(profile, "pressure_pa", None) is not None
                       or _n.get("start") or _n.get("basinc"))
        if _kapi_aktif:
            try:
                from on_kosul import kapi_degerlendir
                _kapi = kapi_degerlendir(
                    profile.location, profile.name,
                    start=profile.start_stop,
                    # Kartta arızalı/bakımda işaretli basınç sensörü → okuma yok sayılır
                    basinc=None if basinc_yok_say else profile.pressure_pa,
                    basinc_nokta_var=(False if basinc_yok_say else
                                      (_n.get("basinc", False) or profile.pressure_pa is not None)),
                    ufleme=profile.temperatures.sat if profile.temperatures.sat is not None else profile.temperatures.supply,
                    donus=profile.temperatures.return_ if profile.temperatures.return_ is not None else profile.temperatures.room,
                    ufleme_var=_n.get("sat", True),
                    donus_var=_n.get("return", True),
                    cfg=self.config,
                )
            except Exception as _ke:
                logging.warning(f"Ön koşul kapısı hatası ({profile.name}): {_ke}")
                _kapi = {"karar": "ANALIZ", "bulgu": None, "notlar": [], "onay": "", "skip_gun": 0, "eskalasyon": False}

            result.onay = _kapi.get("onay", "")
            _skip_gun_not = f" ({_kapi['skip_gun']} gündür)" if _kapi.get("skip_gun", 0) >= 1 else ""
            _esk = f" — {self.config['SKIP_ESKALASYON_GUN']:g}+ GÜN ESKALASYON!" if _kapi.get("eskalasyon") else ""

            if _kapi["karar"] == "SKIP_STOP":
                result.status = "ANALIZ_DISI"
                result.rule = "SKIP_STOP"
                result.action = "ANALİZ DIŞI — STOP"
                result.reason = "BMS start komutu KAPALI, basınç yok — normal kapalı santral."
                result.atlama_nedeni = "STOP" + _skip_gun_not + _esk
                result.severity = "OPTIMAL"
                result.sat_status = "STANDBY"
                result.score = 0.0
                return result
            if _kapi["karar"] == "SKIP_FAN":
                _ig = INSTRUCTION_GUIDE.get("FAN_BASMIYOR", {})
                result.status = "ANALIZ_DISI"
                result.rule = "FAN_BASMIYOR"
                result.action = "KRİTİK: Fan Basınç Üretmiyor (Start Açık)"
                result.reason = f"Start AÇIK ama kanal basıncı ≤ {self.config.get('PRESSURE_RUN_MIN_PA', 20):.0f} Pa ({self.config.get('DEBOUNCE_OKUMA', 2):g} ardışık okuma). Kayış/termik/fan arızası."
                result.atlama_nedeni = "FAN_BASMIYOR" + _skip_gun_not + _esk
                result.severity = _ig.get("severity", "CRITICAL")
                result.score = _ig.get("score", 9.5)
                result.sat_status = "NO DATA"
                return result
            if _kapi["karar"] in ("SKIP_BASINC_SENSOR_ARIZA", "SKIP_SENSOR_ARIZA"):
                result.status = "ANALIZ_DISI"
                result.rule = _kapi["karar"]
                result.action = "ANALİZ DIŞI — Sensör Arızası"
                result.reason = "Sensör aralık/basınç onayı geçilemedi; dijital bakım kartına otomatik işaret düşüldü."
                _pa, _t = profile.pressure_pa, profile.temperatures
                if (_kapi["karar"] == "SKIP_BASINC_SENSOR_ARIZA" and _pa is not None and _pa <= 0
                        and profile.start_stop == 1 and _t.sat is not None and _t.return_ is not None
                        and abs(_t.sat - _t.return_) < 1.0):
                    result.reason += (f" Basınç {_pa:.0f} Pa ve üfleme ({_t.sat:.1f}°C) emişle ({_t.return_:.1f}°C) "
                                      "neredeyse aynı: fan durmuş da olabilir, sahada bakılmalı.")
                result.atlama_nedeni = _kapi["karar"] + _skip_gun_not + _esk
                result.severity = "WARNING"
                result.sat_status = "SENSOR_FAULT"
                result.score = 3.0
                return result
            if _kapi["karar"] == "SKIP_VERI_YOK":
                result.status = "ANALIZ_DISI"
                result.rule = "SKIP_VERI_YOK"
                result.action = "ANALİZ DIŞI — Veri Alınamadı"
                result.reason = "BACnet okuması başarısız (iletişim) — arıza değil, veri sorunu."
                result.atlama_nedeni = "VERI_YOK" + _skip_gun_not + _esk
                result.severity = "WARNING"
                result.sat_status = "NO DATA"
                result.score = 2.0
                return result
            # Bu okuma kapıdan geçemedi ama karar henüz kesinleşmedi (ardışık okuma bekleniyor):
            # doğrulanmamış değerle teşhis konmaz (basınç 0 Pa iken "Soğutmuyor" yazılıyordu).
            if _kapi.get("ham") in ("SKIP_STOP", "SKIP_FAN", "SKIP_BASINC_SENSOR_ARIZA", "SKIP_SENSOR_ARIZA"):
                _ne = {"SKIP_STOP": "durma komutu", "SKIP_FAN": "düşük fan basıncı",
                       "SKIP_BASINC_SENSOR_ARIZA": "basınç değeri",
                       "SKIP_SENSOR_ARIZA": "üfleme/emiş değeri"}[_kapi["ham"]]
                _pa = f" (basınç {profile.pressure_pa:.0f} Pa)" if profile.pressure_pa is not None else ""
                result.status = "STANDBY"
                result.rule = "STANDBY"
                result.action = "Teyit Bekleniyor"
                _neden = ("Üfleme/emiş sensörü son okumalarda geçersiz değer verdi"
                          if _kapi["ham"] == "SKIP_SENSOR_ARIZA" else f"Son okumada {_ne} çalışma koşuluna uymuyor{_pa}")
                result.reason = (f"{_neden}. "
                                 f"{self.config.get('DEBOUNCE_OKUMA', 2):g} ardışık okumada kesinleşir; "
                                 "o zamana kadar teşhis üretilmez.")
                result.atlama_nedeni = f"TEYİT BEKLENİYOR ({_ne})"
                result.sat_status = "STANDBY"
                return result
            # ANALIZ kararı: LOKAL_CALISMA bulgusu ve 2/3 notu sona taşınır
            _kapi_bulgu = _kapi.get("bulgu")
            if _kapi.get("notlar"):
                maintenance_notes.extend(_kapi["notlar"])
                result.maintenance_notes = maintenance_notes

        # Üfleme okunamadı ama santral izleniyor (emiş geliyor): teşhis konamaz, GİZLENMEZ —
        # analiz dışı listesinde nedeniyle görünür (eskiden listeden sessizce düşüyordu).
        if (not skip_sat and profile.temperatures.sat is None and profile.temperatures.supply is None
                and (profile.temperatures.return_ is not None or profile.temperatures.room is not None)):
            result.status = "ANALIZ_DISI"
            result.rule = "SKIP_VERI_YOK"
            result.action = "ANALİZ DIŞI — Üfleme Sıcaklığı Okunamadı"
            result.reason = ("Üfleme sıcaklığı " + ("okunamadı" if _n.get("sat", True) else "noktası tanımlı değil")
                             + "; santral analiz edilemiyor. BACnet noktası / sensör kontrol edilmeli.")
            result.atlama_nedeni = "ÜFLEME OKUNAMADI"
            result.severity = "WARNING"
            result.sat_status = "NO DATA"
            result.score = 2.0
            return result

        # Emiş bir iç ortam için inandırıcı değilse emişe dayanan teşhis üretilmez
        emis_supheli = not skip_return and self._emis_supheli(profile)
        if emis_supheli:
            skip_return = True

        # --- 0. STANDBY CHECK ---
        standby = self._analyze_base(profile, result, oat, effective_mode=effective_mode)
        if standby is not None:
            return standby

        # AHU Logic: Focus on SAT (Supply Air Temp) vs Setpoint vs Return
        sat = profile.temperatures.sat or profile.temperatures.supply
        ret = profile.temperatures.return_ or profile.temperatures.room
        _emis_okunan = ret
        if emis_supheli:
            ret = None
        set_temp = profile.temperatures.setpoint

        delta_t = result.delta_t
        target_dt = result.target_delta_t

        # MZ-9: SAT/Return sensörü arızalıysa sapma güvenilmez — skoru şişirmesin. ΔT yoksa sapma
        # da yoktur (eskiden üfleme−set farkı yazılıyordu: "ΔT boş, sapma +0,85").
        if skip_sat or skip_return:
            result.departure = None

        # Calculate approach
        app_sup, app_ret = self.calculate_approach(profile, plant_supply, plant_return, effective_mode)
        result.approach_supply = app_sup
        result.approach_return = app_ret
        _soguk_ufleme = False

        # --- 1. PERFORMANCE CHECK ---
        is_heating = "HEAT" in effective_mode
        
        # Default Logic (similar to base but customized)
        if skip_sat or skip_return:
            # MZ-9: hava ΔT, SAT/Return sensörlerinden türetilir — arızalı sensörle
            # bant kararı (LOW_DT/HIGH_DT) güvenilmez. Bastır, düşük öncelikli uyarı bırak.
            result.status = "SENSOR_FAULT"
            result.band = "N/A"
            _bakimdaki = (maint.get("supply_sensor") == "MAINTENANCE" and skip_sat) or \
                         (maint.get("return_sensor") == "MAINTENANCE" and skip_return)
            result.action = ("Sensör Bakımda - ΔT Bant Kontrolü Atlandı" if _bakimdaki
                             else "Sensör Arızalı - ΔT Bant Kontrolü Atlandı")
            result.reason = ("Bakım kartında arızalı/bakımda işaretli sensör var; "
                             "hava ΔT bant analizi güvenilmez.")
            result.rule = "SENSOR_FAULT"   # Kural sütunu boş kalmasın (özel kural sonra ezebilir)
            # Önem rehberden (UYARI). Atanmazsa aşağıdaki map_severity skor 3.0'dan
            # OPTIMAL türetiyordu: arızalı sensörlü santral "optimal" görünüyordu
            # (Mekanik Zeka agent'ı sensor_mantigi, RPR-2026-11xx; 24.11.2026).
            _ig_sf = INSTRUCTION_GUIDE.get("SENSOR_FAULT", {})
            result.severity = _ig_sf.get("severity", "WARNING")
            result.score = _ig_sf.get("score", 3.0)
            if emis_supheli:
                result.action = "UYARI: Emiş Sıcaklığı İnandırıcı Değil"
                result.reason = (f"Emiş {_emis_okunan:.1f}°C"
                                 + (f", set {set_temp:.1f}°C" if set_temp is not None else "")
                                 + ": iç ortam dönüş havası bu değerde olamaz. Emiş sensörünü ve bağlı "
                                   "olduğu noktayı kontrol edin; emişe dayanan teşhis üretilmedi.")
                result.score = 5.0
        elif delta_t is None and sat is not None and profile.temperatures.return_ is None and self._cihaz_calisiyor(profile):
            # Üfleme geliyor, yalnız emiş yok: santral kör değil, teşhis doğrulanamıyor → UYARI. Eskiden
            # üfleme iyiyken KRİTİK, kötüyken UYARI yazılıyordu (17.12.2026, öz test G1).
            _ig_ve = INSTRUCTION_GUIDE.get("VERI_EKSIK", {})
            result.status = "MISSING_DATA"
            result.band = "N/A"
            result.rule = "VERI_EKSIK"
            result.action = "UYARI: Veri Eksik — Emiş Sıcaklığı Okunamıyor"
            result.reason = (f"Üfleme {sat:.1f}°C okunuyor ama emiş verisi gelmiyor; hava ΔT hesaplanamadı. "
                             "Emiş noktasını (BACnet adresi) kontrol edin.")
            result.severity = _ig_ve.get("severity", "WARNING")
            result.score = _ig_ve.get("score", 5.0)
        elif delta_t is None:
            result.status = "MISSING_DATA"
            result.band = "N/A"
            result.rule = "MISSING_DATA"
            result.severity, result.score = self._veri_eksik_siddeti(profile)
            if result.severity == "CRITICAL":
                result.action = "KRİTİK: Veri Eksik — Cihaz Çalışıyor"
                result.reason = "Cihaz çalışıyor ama ΔT hesaplanamadı: sensör/nokta verisi gelmiyor (kör uçuş)."
            else:
                result.action = "Veri Eksik"
                result.reason = "ΔT hesaplanamadı; cihaz çalışmıyor/boşta — veri eksikliği beklenen durum."
        else:
            check_tolerance = tol_norm
            # TALEP KAPISI: her iki vana da fiilen KAPALIYSA (<%0.5) santral iklimlendirme
            # talebi görmüyordur. Fan dönse bile (start=1, basınç var) hava ΔT'si aktif
            # soğutma/ısıtma değil; sirkülasyon/fan ısısıdır — üflemenin emişten hafif
            # sıcak olması BEKLENEN durumdur. Bu durumda TERS_DT/LOW_DT/HIGH_DT üretmek
            # YANLIŞ pozitiftir (vana %0 iken sahte KRİTİK). Boşta çalışma → STANDBY.
            _c_valve = profile.valves.cooling if profile.valves.cooling is not None else 0
            _h_valve = profile.valves.heating if profile.valves.heating is not None else 0
            # Okunamayan vana "kapalı" sayılmaz: öteki vana kapalıyken üfleme emişten belirgin
            # farklıysa santral çalışıyor olabilir, "talep yok" denemez.
            _bilinmeyen = [ad for ad, deger, nokta in (("Soğutma", profile.valves.cooling, "sogutma"),
                                                        ("Isıtma", profile.valves.heating, "isitma"))
                           if deger is None and _n.get(nokta, True)]
            if _c_valve < 0.5 and _h_valve < 0.5 and _bilinmeyen and abs(delta_t) >= 3.0:
                _ig_ve = INSTRUCTION_GUIDE.get("VERI_EKSIK", {})
                _ad = " ve ".join(_bilinmeyen)
                result.status = "MISSING_DATA"
                result.band = "N/A"
                result.rule = "VERI_EKSIK"
                result.action = f"UYARI: Veri Eksik — {_ad} Vanası Okunamıyor"
                result.reason = (f"{_ad} vanasının değeri gelmiyor; üfleme ile emiş arasında {abs(delta_t):.1f}°C fark var. "
                                 "Santralin soğutup ısıtmadığı doğrulanamıyor: vana noktasını (BACnet adresi) kontrol edin.")
                result.severity = _ig_ve.get("severity", "WARNING")
                result.score = _ig_ve.get("score", 5.0)
                result.sat_status = "NO DATA"
                return self.tutarlilik_kontrol(result, profile, effective_mode)
            # İki vana kapalı olması talep olmadığı anlamına gelmez: mahal setten belirgin uzaksa ve
            # taze hava da bunu karşılamıyorsa vana kumandası çalışmıyordur (16.12.2026, MAS-2 Ahu-10).
            _fark = (ret - set_temp) if ret is not None and set_temp is not None and not skip_return else 0.0
            _pay = float(self.config["TOLERANCE_CRITICAL"])
            _kapali = (("Isıtma", profile.valves.heating) if _fark <= -_pay
                       else ("Soğutma", profile.valves.cooling) if _fark >= _pay and sat > ret - 2.0 else None)
            if (_c_valve < 0.5 and _h_valve < 0.5 and _kapali and _kapali[1] is not None
                    and self._cihaz_calisiyor(profile)):
                result.status = "LOW"
                result.band = "N/A"
                result.rule = "SAT_WARNING"
                result.sat_status = "WARNING"
                result.severity = "WARNING"
                result.score = 5.0
                result.action = f"UYARI: {_kapali[0]} Gerekiyor Ama Vana Kapalı"
                result.reason = (f"Mahal {ret:.1f}°C, set {set_temp:.1f}°C ama {'ısıtma' if _fark < 0 else 'soğutma'} vanası "
                                 f"%{_kapali[1]:.0f}; üfleme {sat:.1f}°C. ")
                if _fark < 0 and sat >= ret + 3.0:
                    result.reason += ("Üfleme buna rağmen emişten sıcak: vana konum bilgisi yanlış olabilir "
                                      "ya da vana kapalıyken sıcak su kaçırıyor.")
                else:
                    result.reason += "Vana kumandası ve set değeri kontrol edilmeli."
                return self.tutarlilik_kontrol(result, profile, effective_mode)
            if _c_valve < 0.5 and _h_valve < 0.5:
                result.status = "STANDBY"
                result.action = "Bekleme (fan açık, talep yok)"
                _vy = lambda v: "okunamıyor" if v is None else f"%{v:.0f}"
                result.reason = (f"Her iki vana kapalı (soğutma {_vy(profile.valves.cooling)}, ısıtma {_vy(profile.valves.heating)}); "
                                 f"fan dönüyor ama iklimlendirme talebi yok. Hava ΔT ({delta_t:+.1f}°C) "
                                 f"tanısal değil (sirkülasyon/fan ısısı).")
                result.rule = "STANDBY"
                result.atlama_nedeni = result.atlama_nedeni or "BEKLEME (fan açık, vana kapalı)"
                result.severity = "OPTIMAL"
                result.sat_status = "STANDBY"
                result.score = 0.0
                return result
            # S5/TERS_DT: soğutmada negatif hava ΔT = üfleme emişten SICAK — santral
            # havayı ısıtıyor. Isıtma vanası kaçağı / sensör yer değişikliği / mod karışıklığı.
            if (not is_heating) and delta_t < -1.0:
                _ig_ters = INSTRUCTION_GUIDE.get("TERS_DT", {})
                result.status = "TERS"
                result.action = "KRİTİK: Ters ΔT — Soğutmada Üfleme Emişten Sıcak"
                result.reason = f"Hava ΔT = {delta_t:+.1f}°C (negatif): üfleme emişten sıcak. Isıtma vanası kaçağı / sensör karışıklığı / mod hatası."
                result.rule = "TERS_DT"
                result.severity = _ig_ters.get("severity", "CRITICAL")
                result.score = _ig_ters.get("score", 8.5)
            elif (is_heating and delta_t < -1.0 and ret is not None and set_temp is not None
                  and 0.5 <= _h_valve < self.config["HIGH_VALVE_THRESHOLD"]):
                # Isıtma vanası kısmen açık (kısıksa daha da önemli) ama üfleme mahalden SOĞUK. Mahal üşüyorsa sorundur;
                # mahal setteyse vana yalnız taze havayı ılıtıyordur ve bu normaldir.
                if ret <= set_temp - 0.5:
                    _soguk_ufleme = True
                    result.status = "LOW"
                    result.action = "UYARI: Isıtma İsterken Mahale Soğuk Üfleniyor"
                    result.reason = (f"Mahal {ret:.1f}°C, set {set_temp:.1f}°C (ısıtma gerekiyor) ama üfleme {sat:.1f}°C "
                                     f"ve ısıtma vanası %{_h_valve:.0f}. Vana yeterince açılmıyor: set değeri ve vana "
                                     "kumandası kontrol edilmeli.")
                    result.rule = "SAT_WARNING"
                    result.severity = "WARNING"
                else:
                    result.status = "IN_BAND"
                    result.band = "Taze hava ılıtma"
                    result.action = "Normal (taze hava ılıtılıyor)"
                    result.reason = (f"Mahal {ret:.1f}°C sette ({set_temp:.1f}°C); ısıtma vanası (%{_h_valve:.0f}) yalnız "
                                     "taze havayı ılıtıyor.")
                    result.rule = "NORMAL"
            elif delta_t < (target_dt - check_tolerance) and \
                    (_h_valve if is_heating else _c_valve) < self.config["VALVE_THRESHOLD"]:
                # Vana kısık → düşük ΔT beklenen kısmi yüktür, arıza değil
                result.status = "IN_BAND"
                result.band = "Kısmi yük"
                result.action = "Normal (kısmi yük)"
                result.reason = (f"ΔT ({delta_t:.1f}) < Hedef ({target_dt:.1f}) ama ilgili vana "
                                 f"%{(_h_valve if is_heating else _c_valve):.0f} (<%{self.config['VALVE_THRESHOLD']:.0f}): kısmi yük.")
                result.rule = "NORMAL"
            elif delta_t < (target_dt - check_tolerance):
                result.status = "LOW"
                result.action = "Düşük ΔT"
                result.reason = f"ΔT ({delta_t:.1f}) < Hedef ({target_dt:.1f})"
                result.rule = "LOW_DT"
            elif delta_t > (target_dt + check_tolerance):
                result.status = "HIGH"
                result.action = "Yüksek ΔT"
                result.reason = f"ΔT ({delta_t:.1f}) > Hedef ({target_dt:.1f})"
                result.rule = "HIGH_DT"
            else:
                result.status = "IN_BAND"
                result.band = f"±{check_tolerance}"
                result.action = "Normal"
                result.rule = "NORMAL"
        
        # --- 2. FUNCTIONAL CHECK (SAT vs Setpoint) ---
        # VANA EŞİK KONTROLÜ: Vana <%40 ise SAT kontrolü yapılmaz

        _ters_onceki = ({_a: getattr(result, _a) for _a in
                         ("status", "action", "reason", "rule", "severity", "score")}
                        if result.rule == "TERS_DT" else None)

        # UNKNOWN mod → mod tespit edilemedi, SAT analizi yanlış sonuç üretir — atla
        _skip_sat_check = (effective_mode == "UNKNOWN")
        if _skip_sat_check:
            result.sat_status = "NO DATA"
            if not result.action or result.action == "Normal":
                result.action = "Mod Tespit Edilemedi"
                result.reason = "Çalışma modu belirlenemedi. Vana ve sıcaklık verisi yetersiz."

        VALVE_THRESHOLD = float(self.config.get("VALVE_THRESHOLD", 30.0))  # 10.12.2026: sabit 40 yazılıydı, ayar yok sayılıyordu
        heating_valve = profile.valves.heating if profile.valves.heating is not None else 0
        cooling_valve = profile.valves.cooling if profile.valves.cooling is not None else 0

        # İlgili vana değerini al
        # UNKNOWN modda is_heating=False (varsayılan) → cooling_valve kullanılır
        # ama bu güvenli değil. _skip_sat_check=True ise relevant_valve=0 yaparak
        # VALVE_LOW path'ini tetikle → SAT analizi güvenli şekilde atlanır.
        relevant_valve = 0 if _skip_sat_check else (heating_valve if is_heating else cooling_valve)

        # Vana eşikleri AYAR EKRANINDAN gelir (Ayarlar → Vana Eşikleri):
        #   VALVE_THRESHOLD      "Min Analiz Eşiği"  (30) → SAT kontrolüne giriş kapısı
        #   HIGH_VALVE_THRESHOLD "Yüksek Vana Eşiği" (90) → KRİTİK tanı için gereken açıklık
        # DÜZELTME: burada 70.0 SABİT yazılıydı; ayar ekranındaki değer (90)
        # yok sayılıyordu. Kullanıcının girdiği eşik artık gerçekten uygulanır.
        HIGH_VALVE_FOR_CRITICAL = float(self.config.get("HIGH_VALVE_THRESHOLD", 90))

        # Santralin ÜFLEME SINIRLARI (configs/ahu_sat_limitleri.json):
        #   "cooling" = santralin MİNİMUM üflemesi (15/18)
        #   "heating" = santralin MAKSİMUM üflemesi (28/31)
        # Vana tam açılmadan (eşik altı) üflemenin bu iki sınır arasında olması
        # NORMALDİR: kışın mahal setin üstündeyken santral soğutma yapar, ısıtma
        # vanası yalnızca üflemeyi minimumun altına düşürmemek için açılır; ne
        # kadar açılacağını set-mahal farkı belirler. Bu durumda üflemenin 28'e
        # çıkmasını beklemek YANLIŞ alarm üretiyordu.
        _birim_min = _ahu_sat_limit(profile.location, profile.name, "cooling")
        if _birim_min is None:
            _birim_min = self.config.get("SAT_COOLING_MIN", 15.0)
        _birim_max = _ahu_sat_limit(profile.location, profile.name, "heating")
        if _birim_max is None:
            _birim_max = self.config.get("SAT_HEATING_MIN", 27.0)
        _birim_tol = self.config.get("SAT_TOLERANS", 3.0)

        if skip_sat:
            # MZ-9: Üfleme sensörü FAULTY — SAT verisi güvenilmez, SAT tabanlı
            # alarmlar (NOT_COOLING/NOT_HEATING/SAT_*) üretilmez, not satırda kalır.
            result.sat_status = "SENSOR_FAULT"
        elif relevant_valve < VALVE_THRESHOLD:
            result.sat_status = "VALVE_LOW"
            # SAT kontrolü yapılmadan devam et
        elif (sat is not None and relevant_valve < HIGH_VALVE_FOR_CRITICAL
              and (_birim_min - _birim_tol) <= sat <= (_birim_max + _birim_tol)):
            # KISMİ YÜK: vana tam açık değil ve üfleme santralin sınırları içinde.
            # Talep neyse o kadar ısıtıyor/soğutuyor — alarm üretilmez.
            result.sat_status = "KISMI_YUK"
        elif sat is not None:
            if is_heating:
                # Isıtma: SAT 28-35°C aralığında olmalı
                sat_min = self.config.get("SAT_HEATING_MIN", 27.0)
                sat_max = self.config.get("SAT_HEATING_MAX", 30.0)

                # AHU'ya özel max üfleme (heating) değeri varsa, o santralin
                # kapasite tavanı olarak sat_min'i bununla değiştir.
                ozel_sat_heat = _ahu_sat_limit(profile.location, profile.name, "heating")
                if ozel_sat_heat is not None:
                    sat_min = ozel_sat_heat

                sat_tol = self.config.get("SAT_TOLERANS", 3.0)

                if sat < sat_min - sat_tol:
                    # Return şartı: hava gerçekten ısınmıyor mu, yoksa ısıtıyor ama
                    # hedefe çıkamıyor mu? Emiş verisi varsa ve üfleme emişten en az
                    # 2°C sıcaksa santral fiilen ISITIYOR demektir → KRİTİK değil UYARI.
                    _isitiyor = (not skip_return and ret is not None and sat > ret + 2.0)
                    # S2 (simetrik): Emiş verisi yoksa ısıtma doğrulanamaz — VERI_EKSIK.
                    if emis_supheli and relevant_valve >= HIGH_VALVE_FOR_CRITICAL:
                        # Satırın asıl bulgusu emiş sensörüdür; üfleme bilgisi nedene eklenir
                        result.sat_status = "NO DATA"
                        result.reason += f" Üfleme ({sat:.1f}°C) hedef altında, vana %{relevant_valve:.0f}: santralin ısıttığı doğrulanamadı."
                    elif ret is None and relevant_valve >= HIGH_VALVE_FOR_CRITICAL:
                        _ig_ve = INSTRUCTION_GUIDE.get("VERI_EKSIK", {})
                        result.sat_status = "NO DATA"
                        result.action = "UYARI: Veri Eksik — Isıtma Doğrulanamıyor"
                        result.reason = f"Üfleme ({sat:.1f}°C) hedef altında ama EMİŞ verisi yok — 'ısıtmıyor' teşhisi doğrulanamaz. Emiş noktası tamamlanmalı."
                        result.rule = "VERI_EKSIK"
                        result.severity = _ig_ve.get("severity", "WARNING")
                        # Skor önemle AYNI kaynaktan gelir: VERI_EKSIK bilinçli olarak
                        # UYARI'dır (teşhis doğrulanamıyor), bu yüzden skoru da uyarı
                        # seviyesine ÇEKİLİR. max() kullanılırsa ΔT yokluğundan gelen
                        # 7.5'lik kritik skor kalıp "uyarı ama skor kritik" çelişkisi doğar.
                        result.score = _ig_ve.get("score", 5.0)
                    elif relevant_valve >= HIGH_VALVE_FOR_CRITICAL and not _isitiyor:
                        # Vana yüksek açık ve hava ısınmıyor → gerçek sorun
                        result.sat_status = "NOT_HEATING"
                        result.action = "KRİTİK: Isıtmıyor"
                        result.reason = f"Üfleme ({sat:.1f}°C) < {sat_min}°C, vana %{relevant_valve:.0f} açık" + (f" ve üfleme emişten ({ret:.1f}°C) sıcak değil — hava ısınmıyor." if ret is not None else ".") + " Vana veya kazan kontrolü gerekli."
                        result.severity = "CRITICAL"
                        result.score = 9.0
                        result.rule = "NOT_HEATING"
                    elif relevant_valve >= HIGH_VALVE_FOR_CRITICAL and _isitiyor:
                        # Isıtıyor (SAT emişten >2°C sıcak) ama hedef SAT'a çıkamıyor → UYARI
                        result.sat_status = "WARNING"
                        result.action = "UYARI: SAT Hedefin Altında (Isıtıyor)"
                        result.reason = f"Üfleme ({sat:.1f}°C) < {sat_min}°C ama emişten ({ret:.1f}°C) sıcak — santral ısıtıyor, hedefe çıkamıyor. Kapasite/set/SAT limiti kontrol edin."
                        result.severity = "WARNING"
                        result.score = max(result.score, 5.0)
                        result.rule = "SAT_WARNING"
                    else:
                        # Vana orta seviyede (%40-69) — SAT düşük ama henüz kritik değil
                        result.sat_status = "WARNING"
                        result.action = "UYARI: SAT Düşük (Isıtmada)"
                        result.reason = f"Üfleme ({sat:.1f}°C) < {sat_min}°C, vana orta seviyede (%{relevant_valve:.0f}). Vana artmaya devam ederse kritik."
                        result.severity = "WARNING"
                        result.score = max(result.score, 5.0)
                        result.rule = "SAT_WARNING"
                elif sat > sat_max + sat_tol:
                    result.sat_status = "WARNING"
                    result.action = "UYARI: SAT Yüksek"
                    result.reason = f"Üfleme ({sat:.1f}°C) > {sat_max}°C. Aşırı ısıtma."
                    result.severity = "WARNING"
                    result.rule = "SAT_HIGH"
                else:
                    result.sat_status = "OPTIMAL"
            else:
                # Soğutma: SAT 15-18°C aralığında olmalı
                sat_min = self.config.get("SAT_COOLING_MIN", 15.0)
                sat_max = self.config.get("SAT_COOLING_MAX", 18.0)

                # AHU'ya özel min üfleme (cooling) değeri varsa, o santralin
                # kapasite tavanı olarak sat_min/sat_max'ı bununla değiştir.
                ozel_sat = _ahu_sat_limit(profile.location, profile.name, "cooling")
                if ozel_sat is not None:
                    sat_max = ozel_sat

                sat_tol = self.config.get("SAT_TOLERANS", 3.0)

                if sat > sat_max + sat_tol:
                    # Return şartı: hava gerçekten soğumuyor mu, yoksa soğutuyor ama
                    # hedefe inemiyor mu? Emiş verisi varsa ve üfleme emişten en az
                    # 2°C soğuksa santral fiilen SOĞUTUYOR demektir → KRİTİK değil UYARI.
                    _sogutuyor = (not skip_return and ret is not None and sat < ret - 2.0)
                    # S2: Emiş verisi hiç YOKSA soğutma doğrulanamaz — KRİTİK yerine VERI_EKSIK.
                    if emis_supheli and relevant_valve >= HIGH_VALVE_FOR_CRITICAL:
                        # Satırın asıl bulgusu emiş sensörüdür; üfleme bilgisi nedene eklenir
                        result.sat_status = "NO DATA"
                        result.reason += f" Üfleme ({sat:.1f}°C) hedef üstünde, vana %{relevant_valve:.0f}: santralin soğuttuğu doğrulanamadı."
                    elif ret is None and relevant_valve >= HIGH_VALVE_FOR_CRITICAL:
                        _ig_ve = INSTRUCTION_GUIDE.get("VERI_EKSIK", {})
                        result.sat_status = "NO DATA"
                        result.action = "UYARI: Veri Eksik — Soğutma Doğrulanamıyor"
                        result.reason = f"Üfleme ({sat:.1f}°C) hedef üstünde ama EMİŞ verisi yok — 'soğutmuyor' teşhisi doğrulanamaz. Emiş noktası tamamlanmalı."
                        result.rule = "VERI_EKSIK"
                        result.severity = _ig_ve.get("severity", "WARNING")
                        # Skor önemle AYNI kaynaktan gelir: VERI_EKSIK bilinçli olarak
                        # UYARI'dır (teşhis doğrulanamıyor), bu yüzden skoru da uyarı
                        # seviyesine ÇEKİLİR. max() kullanılırsa ΔT yokluğundan gelen
                        # 7.5'lik kritik skor kalıp "uyarı ama skor kritik" çelişkisi doğar.
                        result.score = _ig_ve.get("score", 5.0)
                    elif relevant_valve >= HIGH_VALVE_FOR_CRITICAL and not _sogutuyor:
                        # Vana yüksek açık ve hava soğumuyor → gerçek soğutma sorunu
                        result.sat_status = "NOT_COOLING"
                        result.action = "KRİTİK: Soğutmuyor"
                        result.reason = f"Üfleme ({sat:.1f}°C) > {sat_max}°C, vana %{relevant_valve:.0f} açık" + (f" ve üfleme emişten ({ret:.1f}°C) soğuk değil — hava soğumuyor." if ret is not None else ".") + " Vana veya chiller kontrolü gerekli."
                        result.severity = "CRITICAL"
                        result.score = 9.0
                        result.rule = "NOT_COOLING"
                    elif relevant_valve >= HIGH_VALVE_FOR_CRITICAL and _sogutuyor:
                        # Soğutuyor (SAT emişten >2°C soğuk) ama hedef SAT'a inemiyor → UYARI
                        result.sat_status = "WARNING"
                        result.action = "UYARI: SAT Hedefin Üstünde (Soğutuyor)"
                        result.reason = f"Üfleme ({sat:.1f}°C) > {sat_max}°C ama emişten ({ret:.1f}°C) soğuk — santral soğutuyor, hedefe inemiyor. Kapasite/set/SAT limiti kontrol edin."
                        result.severity = "WARNING"
                        result.score = max(result.score, 5.0)
                        result.rule = "SAT_WARNING"
                    else:
                        # Vana orta seviyede (%40-69) — SAT hedef dışında ama henüz kritik değil
                        result.sat_status = "WARNING"
                        result.action = "UYARI: SAT Yüksek (Soğutmada)"
                        result.reason = f"Üfleme ({sat:.1f}°C) > {sat_max}°C, vana orta seviyede (%{relevant_valve:.0f}). Vana artmaya devam ederse kritik."
                        result.severity = "WARNING"
                        result.score = max(result.score, 5.0)
                        result.rule = "SAT_WARNING"
                elif sat < sat_min - sat_tol:
                    result.sat_status = "WARNING"
                    result.action = "UYARI: SAT Düşük"
                    result.reason = f"Üfleme ({sat:.1f}°C) < {sat_min}°C. Aşırı soğutma/donma riski."
                    result.severity = "WARNING"
                    result.rule = "SAT_LOW"
                else:
                    result.sat_status = "OPTIMAL"

        if _soguk_ufleme and result.sat_status in ("KISMI_YUK", "VALVE_LOW", "OPTIMAL"):
            result.sat_status = "WARNING"

        # TERS_DT (KRİTİK) daha hafif bir SAT kuralıyla (SAT_WARNING vb.) ezilmesin
        if _ters_onceki is not None and result.rule != "TERS_DT" and result.severity != "CRITICAL":
            for _a, _v in _ters_onceki.items():
                setattr(result, _a, _v)

        # --- 3. SPECIAL CONDITIONS ---
        # Arızalı / inandırıcı olmayan sensöre dayanan özel kurallar içeride atlanır (MZ-9).
        special = self.check_special_conditions(profile, delta_t, effective_mode=effective_mode, target_dt=target_dt,
                                                skip_sat=skip_sat, skip_return=skip_return)
        # Aşırı soğuk üfleme (donma riski) uyarısı "gereksiz soğutma" ile örtülmez
        if special["rule"] == "TALEP_DISI" and result.rule == "SAT_LOW":
            special = {"action": "", "reason": "", "rule": ""}
        # NOT_COOLING / NOT_HEATING / TERS_DT / VERI_EKSIK — özel durum tarafından ezilmez
        # İstisna: SIMUL_HEAT_COOL, TERS_DT'nin kök nedenidir (ısıtma+soğutma birlikte) — o kazanır.
        # TALEP_DISI de öyle: ısıtma vanası açıksa üflemenin sıcak olması "ters" değil, gereksiz ısıtmadır.
        # VERI_EKSIK'i de emişe dayanmayan KRİTİK bulgu ezer (iki vana birden açık gibi); üfleme kötü
        # ama doğrulanamıyorsa ("NO DATA") yalnız iki vananın birden açık olması ezer.
        _ve_ezer = (result.rule == "VERI_EKSIK"
                    and (special["rule"] == "SIMUL_HEAT_COOL"
                         or (result.sat_status != "NO DATA"
                             and INSTRUCTION_GUIDE.get(special["rule"], {}).get("severity") == "CRITICAL")))
        if special["rule"] and (result.rule not in ("NOT_COOLING", "NOT_HEATING", "TERS_DT", "VERI_EKSIK") or _ve_ezer
                                or (result.rule == "TERS_DT" and special["rule"] in ("SIMUL_HEAT_COOL", "TALEP_DISI"))):
            result.action = special["action"]
            result.reason = special["reason"]
            result.rule = special["rule"]
            # Severity ve skor TEK KAYNAKTAN (INSTRUCTION_GUIDE) gelir — eski kırılgan
            # "KRİTİK metinde var mı" kontrolü ve blanket 8.0 kaldırıldı.
            # Böylece HEAT_EFF_LOW=CRITICAL, AIR_DT_LOW_COOL=WARNING gibi tutarsızlıklar giderildi.
            _ig = INSTRUCTION_GUIDE.get(special["rule"], {})
            result.severity = _ig.get("severity", "WARNING")
            result.score = max(result.score, _ig.get("score", 8.0))

        # Calculate final score — mevcut skorla max al; özel kural veya SAT skoru korunur (P1-1)
        result.score = max(result.score, self.calculate_score(
            profile, delta_t, target_dt, result.departure,
            result.sat_status, result.rule
        ))

        # Calculate recommended SAT (effective_mode geçiriliyor)
        result.recommended_sat = self.calculate_recommended_sat(
            profile, result.sat_status, result.approach_supply, result.rule,
            effective_mode=effective_mode
        )

        # Severity haritalaması (MZ-1 fix): SAT/özel-kural dalları severity atamadıysa
        # skor+status'tan türet. AHU'da eksikti;
        # LOW_DT/HIGH_DT (skor 4-6) ve MISSING_DATA satırları OPTIMAL görünüyordu.
        if result.severity == "OPTIMAL" and result.rule not in ("NORMAL", "IN_BAND", "STANDBY"):
            result.severity = self.map_severity(result.status, result.score)

        # SAĞLAMLAŞTIRMA F2: LOKAL_CALISMA bulgusu (STOP komutu + basınç var) — analiz
        # yapıldı; daha ağır bir bulgu yoksa satır etiketi LOKAL_CALISMA olur, varsa not düşülür.
        if _kapi_bulgu == "LOKAL_CALISMA":
            _ig = INSTRUCTION_GUIDE.get("LOKAL_CALISMA", {})
            if result.severity == "OPTIMAL":
                result.rule = "LOKAL_CALISMA"
                result.action = "UYARI: Kumanda Dışı Çalışma (Lokal)"
                result.reason = "BMS start komutu KAPALI ama kanal basıncı var — santral lokalde çalıştırılıyor."
                result.severity = _ig.get("severity", "WARNING")
                result.score = max(result.score, _ig.get("score", 6.0))
            else:
                result.reason = (result.reason + " | LOKAL ÇALIŞMA: BMS komutu kapalıyken çalışıyor.").strip(" |")

        # S8/S9: tutarlılık son kontrolü
        return self.tutarlilik_kontrol(result, profile, effective_mode)

    def analyze_merkezi_performance(self, profile: EquipmentProfile, effective_mode: str,
                                    plant_supply, plant_return, oat, tol_crit, tol_norm) -> AnalysisResult:
        """Chiller, kazan ve kollektör: yalnız su ΔT'si hedef bandı + chiller teşhisleri.

        16.12.2026: FCU kuralları (oda konforu, üfleme durumu, yetersiz kapasite, düşük debi)
        kaldırıldı — FCU analizi yapılmıyor."""
        result = AnalysisResult()
        standby = self._analyze_base(profile, result, oat, effective_mode=effective_mode)
        if standby is not None:
            return standby

        delta_t, target_dt = result.delta_t, result.target_delta_t
        result.approach_supply, result.approach_return = self.calculate_approach(
            profile, plant_supply, plant_return, effective_mode)

        if delta_t is None:
            result.status, result.band, result.rule = "MISSING_DATA", "N/A", "MISSING_DATA"
            result.severity, result.score = self._veri_eksik_siddeti(profile)
            if result.severity == "CRITICAL":
                result.action = "KRİTİK: Veri Eksik — Cihaz Çalışıyor"
                result.reason = "Cihaz çalışıyor ama ΔT hesaplanamadı: sensör/nokta verisi gelmiyor."
            else:
                result.action = "Veri Eksik"
                result.reason = "ΔT hesaplanamadı; cihaz çalışmıyor/boşta — beklenen durum."
            return self.tutarlilik_kontrol(result, profile, effective_mode)

        result.band = f"±{tol_norm:.1f}"
        result.status = ("LOW" if delta_t < target_dt - tol_norm else
                         "HIGH" if delta_t > target_dt + tol_norm else "IN_BAND")
        ozel = self.check_special_conditions(profile, delta_t, effective_mode=effective_mode, target_dt=target_dt)
        if ozel["rule"]:
            result.action, result.reason, result.rule = ozel["action"], ozel["reason"], ozel["rule"]
        elif result.status == "LOW":
            result.action = "ΔT Hedef Altında - Akış Azalt"
            result.reason = f"ΔT ({delta_t:.1f}°C) < Hedef ({target_dt:.1f}°C)"
            result.rule = "BAND_LOW"
        elif result.status == "HIGH":
            if profile.type and "heat" in profile.type.lower() and "exchanger" in profile.type.lower():
                result.action = "Yüksek ΔT - Akış Azalt / Pompa Hızını Kontrol Et"
                result.reason = f"ΔT ({delta_t:.1f}°C) > Hedef ({target_dt:.1f}°C) — ısı eşanjörü akışı fazla kısılmış olabilir"
            else:
                result.action = "ΔT Hedef Üstünde - Akış Artır"
                result.reason = f"ΔT ({delta_t:.1f}°C) > Hedef ({target_dt:.1f}°C)"
            result.rule = "BAND_HIGH"
        else:
            result.action = "Normal"
            result.reason = "Hedef band içinde"
            result.rule = "IN_BAND"

        result.score = max(result.score, self.calculate_score(
            profile, delta_t, target_dt, result.departure, result.sat_status, result.rule))
        if result.rule == "IN_BAND":
            result.severity = "OPTIMAL"
        elif result.rule in ("BAND_LOW", "BAND_HIGH"):
            result.severity = "WARNING"
        else:
            result.severity = self.map_severity(result.status, result.score)
        return self.tutarlilik_kontrol(result, profile, effective_mode)

# ================ FASTAPI UYGULAMASI ================
app = FastAPI(title=CONFIG["APP_TITLE"])

# Logging setup — UTF-8 stream handler (Windows charmap uyumluluğu)
_log_handler = logging.StreamHandler(stream=open(sys.stderr.fileno(), 'w', encoding='utf-8', closefd=False))
_log_handler.setFormatter(logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s'))
logging.basicConfig(
    level=logging.INFO,
    handlers=[_log_handler]
)
logger = logging.getLogger(__name__)
try:                                    # uyarı / hata özeti merkeze (N5)
    import hata_ozeti as _hata_ozeti
    _hata_ozeti.kur("mz")
except Exception:
    pass

# Portlar: ayar/portlar.json (kurulumda seçilir; yoksa 8501 / 8005) — portlar.py
try:
    import portlar as _portlar
    _PORT = _portlar.yukle()
except Exception:
    _PORT = {"enerji": 8501, "mekanik_zeka": 8005}

# CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:%d" % _PORT["mekanik_zeka"], "http://localhost:%d" % _PORT["enerji"]],
    allow_methods=["*"],
    allow_headers=["*"],
    allow_credentials=True,
)

# Hata yönetimi
@app.exception_handler(HTTPException)
async def http_exception_handler(request: Request, exc: HTTPException):
    return JSONResponse(
        {"success": False, "detail": exc.detail},
        status_code=exc.status_code
    )

@app.exception_handler(Exception)
async def unhandled_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception")
    return JSONResponse(
        {"success": False, "detail": f"Internal Server Error: {type(exc).__name__}"},
        status_code=500
    )

# Statik dosyalar
STATIC_DIR = os.path.join(os.path.dirname(__file__), "static")
os.makedirs(STATIC_DIR, exist_ok=True)

# Çıktı dizini: veri/ciktilar (Faz 1). İndirme adresi eskisi gibi /static/outputs/...;
# bu yüzden /static'ten ÖNCE ayrı bağlanır (eski kurulumda static/outputs'un kendisi).
OUTPUT_DIR = yollar.klasor("static/outputs", os.path.dirname(__file__))
app.mount("/static/outputs", StaticFiles(directory=OUTPUT_DIR), name="outputs")
app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

# ================ INPUT VALIDATION ================

def validate_equipment_data(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Validate equipment data for correct ranges and required fields.
    
    Returns:
        dict: {"valid": bool, "errors": List[str], "warnings": List[str]}
    """
    errors = []
    warnings = []
    
    # Temperature field names (all possible variations)
    temp_fields = [
        "Supply (°C)", "Return (°C)", "Inlet (°C)", "Outlet (°C)",
        "Room (°C)", "Set (°C)", "SAT (°C)", 
        "Plant Supply (°C)", "Plant Return (°C)"
    ]
    
    # Valve field names
    valve_fields = ["Cool Valve (%)", "Heat Valve (%)"]
    
    # Required fields
    required_fields = ["Type", "Name"]
    
    for idx, row in enumerate(rows, start=1):
        row_id = f"Satır {idx}"
        equipment_name = row.get("Name", row_id)
        
        # Check required fields
        for field in required_fields:
            value = row.get(field)
            if not value or (isinstance(value, str) and value.strip() == ""):
                errors.append(f"{equipment_name}: '{field}' alanı zorunludur")
        
        # Validate temperature ranges (-10°C to +100°C)
        # SAĞLAMLAŞTIRMA: aralık dışı okuma (örn. 409.2°C) ARIZALI SENSÖR sinyalidir —
        # tüm partiyi (55 santral) reddetmek yerine o alanı GEÇERSIZ sayıp None yaparız.
        # Böylece diğer santraller analiz edilir; bozuk okuyan santral ilgili satırda
        # "veri eksik / sensör arızası" olarak yüzeye çıkar. Batch ASLA bu yüzden çökmez.
        for field in temp_fields:
            value = row.get(field)
            if value is not None and value != "":
                try:
                    temp = float(value)
                    if temp < -10 or temp > 100:
                        warnings.append(
                            f"{equipment_name}: '{field}' aralık dışı ({temp}°C) — "
                            f"arızalı sensör, okuma geçersiz sayıldı (-10°C..+100°C)."
                        )
                        row[field] = None   # geçersiz okuma → eksik veri gibi ele alınır
                except (ValueError, TypeError):
                    # Skip non-numeric values (they might be intentionally empty)
                    pass

        # Validate valve percentages (0-100%) — aynı ilke: aralık dışı vana okuması
        # partiyi çökertmez, geçersiz sayılır (vana pozisyonu bilinmiyor kabul edilir).
        for field in valve_fields:
            value = row.get(field)
            if value is not None and value != "":
                try:
                    valve = float(value)
                    if valve < 0 or valve > 100:
                        warnings.append(
                            f"{equipment_name}: '{field}' aralık dışı ({valve}%) — "
                            f"okuma geçersiz sayıldı (0%..100%)."
                        )
                        row[field] = None
                except (ValueError, TypeError):
                    pass
        
        # Logical validation: Supply vs Return (cooling mode)
        mode = str(row.get("Mode", "")).upper()
        supply = row.get("Supply (°C)")
        return_temp = row.get("Return (°C)")
        
        if supply is not None and return_temp is not None:
            try:
                supply_val = float(supply)
                return_val = float(return_temp)
                
                if "COOL" in mode:
                    if supply_val > return_val:
                        warnings.append(
                            f"{equipment_name}: Soğutma modunda Supply ({supply_val}°C) "
                            f"Return'den ({return_val}°C) yüksek. Kontrol edin."
                        )
                elif "HEAT" in mode:
                    if supply_val < return_val:
                        warnings.append(
                            f"{equipment_name}: Isıtma modunda Supply ({supply_val}°C) "
                            f"Return'den ({return_val}°C) düşük. Kontrol edin."
                        )
            except (ValueError, TypeError):
                pass
    
    return {
        "valid": len(errors) == 0,
        "errors": errors,
        "warnings": warnings
    }

# ================ API ENDPOINTS ================

@app.get("/", include_in_schema=False)
async def portal_home(request: Request):
    """Ana giriş ekranı (HVAC / Enerji)."""
    return HTMLResponse(_load_or_create_portal_html())

@app.get("/api/instruction-guide")
async def api_instruction_guide():
    """Talimat butonlarının TEK kaynağı.

    Ön yüzdeki (index.html) talimat listesi elle kopyalanmıştı ve arka uçtan
    geri kalmıştı (25'e karşı 32 kural): TERS_DT, SENSOR_FAULT, VERI_EKSIK,
    FAN_BASMIYOR... butonları "talimat bulunamadı" diyordu. Ön yüz artık
    buradan okur; gömülü liste yalnızca yedek olarak kalır.
    10.12.2026: her kurala sahanın gördüğü Türkçe kod ("kod") eklenir (kural_kodlari.py).
    """
    return {k: {**v, "kod": _gorunen_kod(k)} for k, v in INSTRUCTION_GUIDE.items()}


@app.get("/api/gorunen-adlar")
async def api_gorunen_adlar():
    """Ekranda gösterilecek Türkçe kural kodları ve ayar adları (iç kod/anahtar değişmez)."""
    from kural_kodlari import GORUNEN_KOD, PARAMETRE_ADI, DURUM_ADI
    return {"kurallar": GORUNEN_KOD, "parametreler": PARAMETRE_ADI, "durumlar": DURUM_ADI}


@app.get("/home", include_in_schema=False)
async def home_redirect():
    return RedirectResponse(url="/", status_code=302)

@app.get("/hvac", include_in_schema=False)
async def hvac_entry():
    """HVAC arayüzünü portal çerçevesinde aç."""
    # ÇERÇEVE KALDIRILDI (23.10.2026): eskiden üstte "ACIBADEM SAĞLIK GRUBU —
    # HVAC ΔT Öneri Motoru" + Ana Sayfa / Ayrı Sekmede Aç çubuğu vardı. Başlık
    # gereksizdi, düğmeler artık arayüzün kendi başlığında (Ana Sayfa, Ayarlar,
    # Bakım Kartları yan yana). Bu yüzden arayüz doğrudan açılır.
    _bootstrap_static_assets()
    return RedirectResponse(url="/static/index.html", status_code=302)

@app.get("/enerji", include_in_schema=False)
async def enerji_entry():
    """Enerji (Streamlit) uygulamasını portal çerçevesinde aç."""
    # ÇERÇEVE KALDIRILDI (29.10.2026, /hvac ile aynı): üstteki "ACIBADEM SAĞLIK
    # GRUBU — Enerji Yönetimi & Raporlama" çubuğu kalktı; Ana Sayfa / Ayarlar
    # düğmeleri artık Enerji portalının kendi başlık kartında (Mekanik Zeka düzeni).
    streamlit_url = os.environ.get("STREAMLIT_URL", "http://localhost:%d" % _PORT["enerji"]).rstrip("/")
    return RedirectResponse(url=f"{streamlit_url}/?embed=true", status_code=302)

# --- Portal yardımcıları (Acıbadem temalı ana sayfa) ---
ACIBADEM_PRIMARY = os.environ.get("ACIBADEM_PRIMARY", "#012D75")  # koyu mavi

def _bootstrap_static_assets():
    """static/index.html yoksa kök dizindeki index.html'i kopyala (HVAC UI için)."""
    try:
        os.makedirs(STATIC_DIR, exist_ok=True)
        # HVAC UI
        hvac_static = os.path.join(STATIC_DIR, "index.html")
        hvac_root = os.path.join(os.path.dirname(__file__), "index.html")
        if (not os.path.exists(hvac_static)) and os.path.exists(hvac_root):
            shutil.copyfile(hvac_root, hvac_static)
    except Exception:
        # sessiz geç: portal yine de çalışır
        pass

_INTERNET_KAYNAK_SATIRI = re.compile(
    r"^[ \t]*(<link[^>]+(fonts\.googleapis\.com|fonts\.gstatic\.com)[^>]*>"
    r"|@import url\(['\"]?https://fonts\.googleapis\.com[^)]*\);?)[ \t]*\r?\n", re.M)


def _internetsiz_html(html: str) -> str:
    """Sayfadaki internet kaynaklarını yerel karşılıklarına çevirir (11.11.2026).

    Lokasyon PC'si internete çıkamayınca tarayıcı her sayfada Google Fonts / cdnjs /
    unsplash'i zaman aşımına kadar bekliyordu (yavaş açılış). static/portal.html
    lokasyonda elle de değişebildiği için dosyaya DOKUNULMAZ; ayıklama gönderim anında
    bellekte yapılır. Yazı tipi Windows'un kendi tipine düşer; ikonlar ve arka plan
    fotoğrafları static/vendor'daki gömülü kopyalardan gelir.
    """
    html = _INTERNET_KAYNAK_SATIRI.sub("", html)
    html = re.sub(r'<link[^>]+cdnjs\.cloudflare\.com/ajax/libs/font-awesome/[^>]*>',
                  '<link rel="stylesheet" href="/static/vendor/fontawesome-all.css">', html)
    # Unsplash arka plan görselleri: static/vendor/portal_gorseller.css'te base64 gömülü
    # (--gorsel-photo-<id>). Bilinen fotoğraf o değişkene bağlanır; dosyada olmayan bir
    # fotoğrafsa var() boş kalır ve arka plan düz renge düşer (internet beklenmez).
    html, n = re.subn(r"url\(['\"]?https://images\.unsplash\.com/(photo-[0-9a-f-]+)[^)]*\)",
                      r"var(--gorsel-\1)", html)
    # Dosyada karşılığı olmayan başka bir Unsplash adresi kalırsa o da kaldırılır (internet beklenmez)
    html = re.sub(r"url\(['\"]?https://images\.unsplash\.com[^)]*\)", "none", html)
    if n and "portal_gorseller.css" not in html:
        html = html.replace("</head>", '  <link rel="stylesheet" href="/static/vendor/portal_gorseller.css">\n</head>', 1)
    return html


def _load_or_create_portal_html() -> str:
    """Portal HTML'ini static/portal.html olarak tut; yoksa üret. İnternet kaynakları ayıklanır."""
    return _internetsiz_html(_portal_html_oku())


def _portal_html_oku() -> str:
    _bootstrap_static_assets()
    portal_path = os.path.join(STATIC_DIR, "portal.html")
    if not os.path.exists(portal_path):
        html = _portal_html()
        try:
            with open(portal_path, "w", encoding="utf-8") as f:
                f.write(html)
        except Exception:
            return html
    try:
        with open(portal_path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return _portal_html()

def _portal_html() -> str:
    # Modern, premium ve dinamik görsel düzen
    return f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>Acıbadem Sağlık Grubu — Sistem Girişi</title>
  <link rel="preconnect" href="https://fonts.googleapis.com">
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800;900&display=swap" rel="stylesheet">
  <link href="https://cdnjs.cloudflare.com/ajax/libs/font-awesome/6.5.1/css/all.min.css" rel="stylesheet">
  <style>
    :root {{
      --acibadem: {ACIBADEM_PRIMARY};
      --acibadem-light: #1a4a9e;
      --bg: #0a0e1a;
      --card: #ffffff;
      --text: #0f172a;
      --text-light: #ffffff;
      --muted: #64748b;
      --border: #e2e8f0;
      --shadow: 0 20px 60px rgba(1, 45, 117, 0.25);
      --glow: 0 0 40px rgba(1, 45, 117, 0.3);
    }}
    
    * {{ 
      box-sizing: border-box;
      margin: 0;
      padding: 0;
    }}
    
    @keyframes gradient {{
      0% {{ background-position: 0% 50%; }}
      50% {{ background-position: 100% 50%; }}
      100% {{ background-position: 0% 50%; }}
    }}
    
    @keyframes float {{
      0%, 100% {{ transform: translateY(0px); }}
      50% {{ transform: translateY(-20px); }}
    }}
    
    @keyframes glow {{
      0%, 100% {{ opacity: 0.5; }}
      50% {{ opacity: 1; }}
    }}
    
    body {{
      margin: 0;
      font-family: 'Inter', system-ui, -apple-system, sans-serif;
      color: var(--text-light);
      background: linear-gradient(-45deg, #0a0e1a, var(--acibadem), #1a2332, var(--acibadem-light));
      background-size: 400% 400%;
      animation: gradient 15s ease infinite;
      min-height: 100vh;
      display: flex;
      align-items: center;
      justify-content: center;
      position: relative;
      overflow-x: hidden;
    }}
    
    body::before {{
      content: '';
      position: absolute;
      top: -50%;
      left: -50%;
      width: 200%;
      height: 200%;
      background: radial-gradient(circle, rgba(1,45,117,0.1) 0%, transparent 70%);
      animation: float 20s ease-in-out infinite;
    }}
    
    .wrap {{
      max-width: 1200px;
      width: 100%;
      margin: 0 auto;
      padding: 60px 24px;
      position: relative;
      z-index: 1;
    }}
    
    .brand {{
      text-align: center;
      margin-bottom: 60px;
      animation: float 6s ease-in-out infinite;
    }}
    
    .logo-container {{
      width: 120px;
      height: 120px;
      margin: 0 auto 24px;
      background: rgba(255, 255, 255, 0.1);
      backdrop-filter: blur(10px);
      border-radius: 30px;
      display: flex;
      align-items: center;
      justify-content: center;
      border: 2px solid rgba(255, 255, 255, 0.2);
      box-shadow: var(--glow);
      animation: glow 3s ease-in-out infinite;
    }}
    
    .logo-container i {{
      font-size: 56px;
      color: white;
    }}
    
    .title {{
      font-weight: 900;
      letter-spacing: 2px;
      color: white;
      font-size: 42px;
      line-height: 1.1;
      text-transform: uppercase;
      margin-bottom: 12px;
      text-shadow: 0 4px 20px rgba(0, 0, 0, 0.3);
    }}
    
    .subtitle {{
      color: rgba(255, 255, 255, 0.9);
      font-weight: 500;
      font-size: 18px;
      letter-spacing: 0.5px;
    }}
    
    .cards {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(400px, 1fr));
      gap: 32px;
      margin-top: 48px;
    }}
    
    @media (max-width: 900px) {{
      .cards {{ 
        grid-template-columns: 1fr;
        gap: 24px;
      }}
    }}
    
    .card {{
      background: rgba(255, 255, 255, 0.95);
      backdrop-filter: blur(20px);
      border: 1px solid rgba(255, 255, 255, 0.3);
      border-radius: 24px;
      box-shadow: var(--shadow);
      padding: 40px 32px;
      position: relative;
      overflow: hidden;
      transition: all 0.4s cubic-bezier(0.175, 0.885, 0.32, 1.275);
      cursor: pointer;
    }}
    
    .card::before {{
      content: '';
      position: absolute;
      top: 0;
      left: 0;
      right: 0;
      height: 6px;
      background: linear-gradient(90deg, var(--acibadem), var(--acibadem-light));
      transform: scaleX(0);
      transform-origin: left;
      transition: transform 0.4s ease;
    }}
    
    .card:hover::before {{
      transform: scaleX(1);
    }}
    
    .card::after {{
      content: '';
      position: absolute;
      inset: 0;
      background: linear-gradient(135deg, rgba(1,45,117,0.05), transparent 60%);
      opacity: 0;
      transition: opacity 0.4s ease;
    }}
    
    .card:hover {{
      transform: translateY(-12px) scale(1.02);
      box-shadow: 0 30px 80px rgba(1, 45, 117, 0.35);
    }}
    
    .card:hover::after {{
      opacity: 1;
    }}
    
    .icon {{
      width: 80px;
      height: 80px;
      border-radius: 20px;
      display: flex;
      align-items: center;
      justify-content: center;
      background: linear-gradient(135deg, var(--acibadem), var(--acibadem-light));
      color: white;
      font-size: 36px;
      margin-bottom: 24px;
      position: relative;
      box-shadow: 0 10px 30px rgba(1, 45, 117, 0.3);
      transition: all 0.4s ease;
    }}
    
    .card:hover .icon {{
      transform: rotate(5deg) scale(1.1);
      box-shadow: 0 15px 40px rgba(1, 45, 117, 0.5);
    }}
    
    .card h2 {{
      margin: 0 0 12px 0;
      font-size: 28px;
      font-weight: 800;
      color: var(--text);
      position: relative;
    }}
    
    .card p {{
      margin: 0 0 24px 0;
      color: var(--muted);
      line-height: 1.6;
      font-size: 15px;
      position: relative;
    }}
    
    .btn {{
      display: inline-flex;
      align-items: center;
      gap: 12px;
      padding: 16px 28px;
      border-radius: 14px;
      background: linear-gradient(135deg, var(--acibadem), var(--acibadem-light));
      color: white;
      font-weight: 700;
      font-size: 15px;
      text-decoration: none;
      position: relative;
      overflow: hidden;
      transition: all 0.3s ease;
      box-shadow: 0 4px 15px rgba(1, 45, 117, 0.3);
    }}
    
    .btn::before {{
      content: '';
      position: absolute;
      inset: 0;
      background: linear-gradient(135deg, var(--acibadem-light), var(--acibadem));
      opacity: 0;
      transition: opacity 0.3s ease;
    }}
    
    .btn:hover::before {{
      opacity: 1;
    }}
    
    .btn:hover {{
      transform: translateX(4px);
      box-shadow: 0 6px 25px rgba(1, 45, 117, 0.5);
    }}
    
    .btn i, .btn span {{
      position: relative;
      z-index: 1;
    }}
    
    .foot {{
      margin-top: 60px;
      text-align: center;
      display: flex;
      justify-content: center;
      gap: 16px;
      flex-wrap: wrap;
    }}
    
    .pill {{
      display: inline-flex;
      align-items: center;
      gap: 10px;
      padding: 12px 20px;
      border-radius: 999px;
      background: rgba(255, 255, 255, 0.15);
      backdrop-filter: blur(10px);
      border: 1px solid rgba(255, 255, 255, 0.2);
      color: white;
      font-size: 14px;
      font-weight: 600;
      transition: all 0.3s ease;
    }}
    
    .pill:hover {{
      background: rgba(255, 255, 255, 0.25);
      transform: translateY(-2px);
    }}
    
    .pill i {{
      font-size: 16px;
    }}
    
    @media (max-width: 600px) {{
      .title {{
        font-size: 32px;
      }}
      
      .subtitle {{
        font-size: 16px;
      }}
      
      .card {{
        padding: 28px 24px;
      }}
      
      .cards {{
        grid-template-columns: 1fr;
      }}
    }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="brand">
      <div class="logo-container">
        <i class="fa-solid fa-hospital"></i>
      </div>
      <div class="title">ACIBADEM SAĞLIK GRUBU</div>
      <div class="subtitle">Enerji & HVAC Yönetim Sistemi</div>
    </div>

    <div class="cards">
      <div class="card" onclick="window.location.href='/hvac'">
        <div class="icon"><i class="fa-solid fa-wind"></i></div>
        <h2>HVAC Optimizasyon</h2>
        <p>Delta-T analizi, ekipman performans takibi ve akıllı öneri sistemi ile HVAC sistemlerinizi optimize edin.</p>
        <a class="btn" href="/hvac">
          <span>HVAC'ı Aç</span>
          <i class="fa-solid fa-arrow-right"></i>
        </a>
      </div>

      <div class="card" onclick="window.location.href='/enerji'">
        <div class="icon"><i class="fa-solid fa-bolt"></i></div>
        <h2>Enerji Yönetimi</h2>
        <p>Günlük enerji tüketimi takibi, detaylı raporlama ve trend analizi ile enerji verimliliğinizi artırın.</p>
        <a class="btn" href="/enerji">
          <span>Enerji'yi Aç</span>
          <i class="fa-solid fa-arrow-right"></i>
        </a>
      </div>
    </div>

    <div class="foot">
      <div class="pill">
        <i class="fa-solid fa-shield-heart"></i>
        <span>Güvenli Portal</span>
      </div>
      <div class="pill">
        <i class="fa-solid fa-chart-line"></i>
        <span>Gerçek Zamanlı Analiz</span>
      </div>
      <div class="pill">
        <i class="fa-solid fa-link"></i>
        <span>API: /docs</span>
      </div>
    </div>
  </div>
</body>
</html>"""

def _iframe_wrapper_html(title: str, iframe_src: str) -> str:
    return f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width,initial-scale=1" />
  <title>{title}</title>
  <style>
    :root {{
      --acibadem: {ACIBADEM_PRIMARY};
      --bg: #0b1220;
      --panel: #ffffff;
      --muted: #475569;
      --border: #e2e8f0;
      --shadow: 0 12px 35px rgba(15, 23, 42, 0.12);
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: Inter, system-ui, -apple-system, Segoe UI, Roboto, Arial, sans-serif;
      background: #f6f8fb;
    }}
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 10;
      background: rgba(255,255,255,0.92);
      backdrop-filter: blur(8px);
      border-bottom: 1px solid var(--border);
    }}
    .topbar-inner {{
      max-width: 1400px;
      margin: 0 auto;
      padding: 12px 14px;
      display:flex;
      align-items:center;
      justify-content:space-between;
      gap: 10px;
    }}
    .left {{
      display:flex; align-items:center; gap: 10px;
    }}
    .brand {{
      font-weight: 800;
      color: var(--acibadem);
      letter-spacing: 0.4px;
      text-transform: uppercase;
      font-size: 14px;
    }}
    .title {{
      font-weight: 700;
      color: #0f172a;
      font-size: 14px;
      opacity: 0.85;
    }}
    a.home {{
      display:inline-flex;
      align-items:center;
      gap: 10px;
      padding: 10px 12px;
      border-radius: 12px;
      border: 1px solid rgba(1,45,117,0.25);
      background: rgba(1,45,117,0.06);
      color: var(--acibadem);
      font-weight: 800;
      text-decoration:none;
      white-space: nowrap;
    }}
    a.home:hover {{
      background: rgba(1,45,117,0.12);
      border-color: rgba(1,45,117,0.35);
    }}
    .frame {{
      width: 100%;
      height: calc(100vh - 58px);
      border: 0;
      display:block;
      background: #fff;
    }}
  </style>
</head>
<body>
  <div class="topbar">
    <div class="topbar-inner">
      <div class="left">
        <div class="brand">ACIBADEM SAĞLIK GRUBU</div>
        <div class="title">— {title}</div>
      </div>
      <div style="display:flex; align-items:center; gap:10px;"><a class="home" href="/" target="_top">⬅ Ana Sayfa</a><a class="home" href="{iframe_src}" target="_blank" style="background:rgba(1,45,117,0.03); font-weight:700;">↗ Ayrı Sekmede Aç</a></div>
    </div>
  </div>
  <iframe class="frame" src="{iframe_src}" loading="lazy"></iframe>
</body>
</html>"""

# ================ AYARLAR API'LERİ ================

@app.get("/api/ahu_tasarim_kapasiteleri")
async def get_ahu_tasarim_kapasiteleri():
    """AHU'ların tasarım soğutma VE ısıtma kapasitelerini (Qt, kW) döndürür.

    Ekran, ısıtma üretimini kazan satırlarının ΔT'sinden kendisi de
    hesaplayabilsin diye kazan birim gücü ve tasarım ΔT'si de burada döner
    (elle Excel yüklemesinde otomatik analizden gelen gerçek değer yoktur).
    """
    try:
        with open(AHU_TASARIM_KAPASITE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}

    try:
        with open(AHU_TASARIM_ISITMA_KAPASITE_FILE, "r", encoding="utf-8") as f:
            isitma_data = json.load(f)
    except Exception:
        isitma_data = {}

    tasarim_hava_dt = 5.0
    fcu_kapasite_kw = 0.0
    kazan_adedi = 0.0
    kazan_birim_kw = 0.0
    try:
        with open(CHILLER_FCU_AYARLAR_FILE, "r", encoding="utf-8") as f:
            ayarlar = json.load(f)
            tasarim_hava_dt = ayarlar.get("tasarim_hava_dt", 5.0)
            fcu_kapasite_kw = (
                float(ayarlar.get("fcu_adedi", 0))
                * float(ayarlar.get("fcu_birim_kw_ortalama", 0))
                * float(ayarlar.get("fcu_esanjor_diversity", 1.0))
            )
            kazan_adedi = float(ayarlar.get("kazan_adedi", 0))
            kazan_birim_kw = float(ayarlar.get("kazan_birim_kw", 0))
    except Exception:
        pass

    return {
        "success": True,
        "kapasiteler": data,
        "isitma_kapasiteleri": isitma_data,
        "tasarim_hava_dt": tasarim_hava_dt,
        "fcu_kapasite_kw": round(fcu_kapasite_kw, 1),
        "kazan_adedi": kazan_adedi,
        "kazan_birim_kw": kazan_birim_kw,
        # Kazan tasarım ΔT'si ayrı bir ayar DEĞİL: kural motorunun kendi eşiği
        "kazan_tasarim_dt": float(CONFIG.get("TARGET_DT_HEAT_EXCHANGER", 10.0)),
    }


@app.get("/api/uretim_tuketim_gecmis")
async def get_uretim_tuketim_gecmis():
    """Üretilen/talep edilen soğutma kW geçmişini döndürür (canlı çizgi grafik için)."""
    gecmis_file = yollar.yol("configs/uretim_tuketim_gecmis.json", os.path.dirname(__file__))
    try:
        with open(gecmis_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = []
    return {"success": True, "gecmis": data}


@app.get("/api/chiller_fcu_ayarlari")
async def get_chiller_fcu_ayarlari():
    """Chiller/FCU kapasite ayarlarını getirir."""
    try:
        with open(CHILLER_FCU_AYARLAR_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception:
        data = {}
    return {"success": True, "ayarlar": data}


@app.post("/api/chiller_fcu_ayarlari")
async def save_chiller_fcu_ayarlari(request: Request):
    """Chiller/FCU kapasite ayarlarını kaydeder."""
    try:
        body = await request.json()
        ayarlar = body.get("ayarlar", {})
        if not ayarlar:
            raise HTTPException(status_code=400, detail="Ayarlar boş olamaz")

        # DİKKAT: Bu liste bir BEYAZ LİSTEDİR — burada olmayan anahtar sessizce
        # düşer. Ekrana yeni bir kapasite alanı eklendiğinde buraya da eklenmeli
        # (yoksa kullanıcı kaydeder, değer kaybolur).
        numeric_keys = [
            "chiller_adedi", "chiller_birim_kw", "chiller_t1_gidis", "chiller_t2_donus",
            "kazan_adedi", "kazan_birim_kw",
            "fcu_adedi", "fcu_birim_kw_ortalama", "fcu_esanjor_diversity", "tasarim_hava_dt",
        ]
        cleaned = {}
        for k in numeric_keys:
            if k in ayarlar:
                cleaned[k] = float(ayarlar[k])

        with open(CHILLER_FCU_AYARLAR_FILE, "w", encoding="utf-8") as f:
            json.dump(cleaned, f, ensure_ascii=False, indent=2)

        return {"success": True, "message": "Ayarlar kaydedildi"}
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Geçersiz JSON formatı")


@app.get("/api/settings")
async def get_settings():
    """Mevcut ayarları getir."""
    # List'leri hariç tut (UI'da gösterilmeyecek)
    settings = {k: v for k, v in CONFIG.items() if not isinstance(v, list) and k != "APP_TITLE"}
    return {
        "success": True,
        "settings": settings,
        "defaults": {k: v for k, v in DEFAULT_CONFIG.items() if not isinstance(v, list) and k != "APP_TITLE"},
        # SINIRLAR ARTIK UI'A GİDİYOR. Önceden HTML'deki min/max elle yazılmıştı
        # ve sunucudaki CONFIG_LIMITS ile tutmuyordu: ekran 1-20 kabul ediyor,
        # sunucu 4-8 istiyordu. Kullanıcı geçersiz değeri girebiliyor, Kaydet
        # 422 dönüyor ve sebebi görünmüyordu. Tek kaynak burasıdır.
        "limits": {k: list(v) for k, v in CONFIG_LIMITS.items()},
    }

@app.post("/api/settings")
async def save_settings(request: Request):
    """Ayarları kaydet."""
    try:
        body = await request.json()
        new_settings = body.get("settings", {})
        
        if not new_settings:
            raise HTTPException(status_code=400, detail="Ayarlar boş olamaz")
        
        success = save_settings_to_file(new_settings)

        # F5: doğrulama reddi — hangi anahtarın neden reddedildiği kullanıcıya döner.
        # Hata listesi AYRICA yapısal olarak döner: ekran hangi alanı kırmızıya
        # boyayacağını metni ayrıştırmadan bilsin.
        if isinstance(success, dict) and not success.get("success", True):
            _hatalar = success.get("errors", [])
            _anahtarlar = [h.split(":", 1)[0].strip() for h in _hatalar if ":" in h]
            return JSONResponse(
                {"success": False,
                 "detail": "Ayar reddedildi: " + " | ".join(_hatalar),
                 "errors": _hatalar,
                 "keys": [k for k in _anahtarlar if k in CONFIG]},
                status_code=422)
        if success:
            return {"success": True, "message": "Ayarlar kaydedildi"}
        else:
            raise HTTPException(status_code=500, detail="Ayarlar kaydedilemedi")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Geçersiz JSON formatı")

@app.post("/api/settings/reset")
async def reset_settings():
    """Ayarları varsayılana döndür."""
    success = reset_settings_to_default()
    if success:
        return {"success": True, "message": "Ayarlar varsayılana döndürüldü"}
    else:
        raise HTTPException(status_code=500, detail="Ayarlar sıfırlanamadı")

# ================ BAKIM KARTLARI API ================

@app.get("/api/maintenance")
async def get_all_maintenance():
    """Tüm bakım kartlarını getir."""
    data = load_maintenance_cards()
    return {
        "success": True,
        "data": data,
        "components": MAINTENANCE_COMPONENTS,
        "statuses": MAINTENANCE_STATUSES,
        "labels": MAINTENANCE_LABELS
    }

@app.post("/api/maintenance")
async def save_maintenance(request: Request):
    """Bakım kartlarını kaydet."""
    try:
        body = await request.json()
        cards = body.get("cards", {})
        
        if not cards:
            raise HTTPException(status_code=400, detail="Bakım kartı verisi boş")
        
        # Validate statuses
        for eq_name, card in cards.items():
            for comp in MAINTENANCE_COMPONENTS:
                if comp in card and card[comp] not in MAINTENANCE_STATUSES:
                    raise HTTPException(
                        status_code=400, 
                        detail=f"Geçersiz durum: {card[comp]} (İzin verilenler: {MAINTENANCE_STATUSES})"
                    )
        
        # Kart bazında değişiklik damgası (_updated_at, UTC) — cloud_sync'in
        # çift yönlü senkronunda son-yazan-kazanır kıyası için gereklidir.
        eski_cards = load_maintenance_cards().get("cards", {}) or {}
        simdi_utc = datetime.datetime.now(datetime.timezone.utc).isoformat()
        _suppress_listesi = []  # SAĞLAMLAŞTIRMA F3: SİSTEM FAULTY → elle OK çekilenler
        for eq_name, card in cards.items():
            eski_kart = eski_cards.get(eq_name) or {}
            eski = {k: v for k, v in eski_kart.items() if k != "_updated_at" and not k.endswith("_meta")}
            yeni = {k: v for k, v in card.items() if k != "_updated_at" and not k.endswith("_meta")}
            if yeni != eski:
                card["_updated_at"] = simdi_utc
            else:
                card["_updated_at"] = eski_kart.get("_updated_at", simdi_utc)
            # Meta alanları UI'dan gelmez — SİSTEM metalarını (history/susturma) koru
            for _mk, _mv in eski_kart.items():
                if _mk.endswith("_meta") and _mk not in card:
                    card[_mk] = _mv
            # Elle temizleme tespiti: SİSTEM kaynaklı FAULTY → OK çekildi mi?
            for comp in MAINTENANCE_COMPONENTS:
                if (eski_kart.get(comp) == "FAULTY" and card.get(comp) == "OK"
                        and (eski_kart.get(comp + "_meta") or {}).get("source") == "SISTEM"):
                    _suppress_listesi.append((eq_name, comp))

        data = {
            "last_updated": datetime.datetime.now().isoformat(),
            "updated_by": body.get("updated_by", "Operatör"),
            "cards": cards
        }

        success = save_maintenance_cards(data)
        if success:
            # SAĞLAMLAŞTIRMA F3: elle OK çekilen SİSTEM işaretlerine 24s susturma yaz
            # (işaret silinmez; süre dolunca sensör hâlâ arızalıysa otomatik geri gelir)
            for _eq, _comp in _suppress_listesi:
                try:
                    from on_kosul import elle_ok_suppress
                    elle_ok_suppress(_eq, _comp, kim=body.get("updated_by", "Operatör"), cfg=CONFIG)
                except Exception as _se:
                    logging.warning(f"Elle susturma kaydı hatası ({_eq}.{_comp}): {_se}")
            return {"success": True, "message": f"{len(cards)} cihazın bakım kartı kaydedildi"}
        else:
            raise HTTPException(status_code=500, detail="Bakım kartları kaydedilemedi")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail="Geçersiz JSON formatı")

@app.get("/api/maintenance/{equipment_name}")
async def get_equipment_maintenance(equipment_name: str):
    """Tek bir cihazın bakım kartını getir."""
    card = get_maintenance_card(equipment_name)
    notes = get_maintenance_notes(equipment_name)
    return {
        "success": True,
        "equipment": equipment_name,
        "card": card,
        "notes": notes,
        "has_issues": any(card.get(c) in ["FAULTY", "MAINTENANCE"] for c in MAINTENANCE_COMPONENTS)
    }

# ================ AYLIK BAKIM TAKVİMİ ================
# Lokasyon geneli tek işaret: her ay "santral bakımları yapıldı" olarak işaretlenir.
# Ayın BAKIM_UYARI_GUNU gününden itibaren işaret yoksa Synergy/Synapse'de uyarı
# üretilir ve tüm raporlara "bu ay santral bakımları yapılmamıştır" notu düşülür.
BAKIM_TAKVIMI_FILE = yollar.yol("configs/bakim_takvimi.json", os.path.dirname(__file__))
BAKIM_UYARI_GUNU = 25

def _bakim_takvimi_oku() -> dict:
    try:
        with open(BAKIM_TAKVIMI_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}

def _bakim_takvimi_yaz(data: dict) -> bool:
    try:
        os.makedirs(os.path.dirname(BAKIM_TAKVIMI_FILE), exist_ok=True)
        with open(BAKIM_TAKVIMI_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        return True
    except Exception as e:
        logging.error(f"Bakım takvimi yazılamadı: {e}")
        return False

# Okuma mantığı ortak modülde (bakim_durum.py) — raporlar/portal aynı kaynağı kullanır
from bakim_durum import (
    ay_durumu as bakim_ay_durumu,
    uyari_gerekli as bakim_uyari_gerekli,
    rapor_notu as bakim_rapor_notu,
)

@app.get("/api/monthly-maintenance")
async def get_monthly_maintenance():
    """Bu ayın bakım işareti + son 12 ayın geçmişi."""
    takvim = _bakim_takvimi_oku()
    gecmis = dict(sorted(takvim.items(), reverse=True)[:12])
    return {
        "success": True,
        "bu_ay": bakim_ay_durumu(),
        "uyari": bakim_uyari_gerekli(),
        "uyari_gunu": BAKIM_UYARI_GUNU,
        "gecmis": gecmis,
    }

@app.post("/api/monthly-maintenance")
async def set_monthly_maintenance(request: Request):
    """Bu ayın bakımını yapıldı/geri al olarak işaretle."""
    try:
        body = await request.json()
    except Exception:
        body = {}
    yapildi = bool(body.get("yapildi", True))
    ay = body.get("ay") or datetime.datetime.now().strftime("%Y-%m")
    takvim = _bakim_takvimi_oku()
    if yapildi:
        takvim[ay] = {
            "yapildi": True,
            "tarih": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "isaretleyen": body.get("isaretleyen", "Operatör"),
        }
    else:
        takvim.pop(ay, None)
    if not _bakim_takvimi_yaz(takvim):
        raise HTTPException(status_code=500, detail="Bakım takvimi kaydedilemedi")
    return {"success": True, "bu_ay": bakim_ay_durumu(ay)}

# ================ GÜNLÜK RAPOR ================

import threading
from fastapi.responses import FileResponse

def _generate_daily_report():
    """Otomatik günlük rapor PDF'i oluştur."""
    try:
        from daily_report import DailyReportGenerator
        gen = DailyReportGenerator()
        filepath = gen.generate()
        logging.info(f"Günlük rapor oluşturuldu: {filepath}")
        # Bildirim dosyası yaz
        _write_report_notification("daily", filepath)
    except Exception as e:
        logging.error(f"Günlük rapor hatası: {e}")

# Global timer referansları (ayar değişince iptal + yeniden zamanlama için)
_daily_timer = None
_monthly_timer = None
_daily_stop_event = threading.Event()
_monthly_stop_event = threading.Event()

def _write_report_notification(report_type: str, filepath: str):
    """Otomatik rapor oluşturulduğunda bildirim dosyası yaz."""
    try:
        notif_file = yollar.yol("configs/report_notifications.json", os.path.dirname(__file__))
        
        # Mevcut bildirimleri oku
        notifications = {}
        if os.path.exists(notif_file):
            with open(notif_file, "r", encoding="utf-8") as f:
                notifications = json.load(f)
        
        # Yeni bildirimi ekle
        notifications[report_type] = {
            "filepath": filepath,
            "filename": os.path.basename(filepath),
            "timestamp": datetime.datetime.now().strftime("%d.%m.%Y %H:%M"),
            "seen": False
        }
        
        with open(notif_file, "w", encoding="utf-8") as f:
            json.dump(notifications, f, indent=2, ensure_ascii=False)
        
        logging.debug(f"Rapor bildirimi kaydedildi: {report_type} → {filepath}")
    except Exception as e:
        logging.error(f"Bildirim yazma hatası: {e}")

def _schedule_daily_report(from_settings_change=False):
    """Config'ten okunan saatte günlük rapor üretimi zamanlayıcısı.
    Polling tabanlı: her 30 saniyede saati kontrol eder."""
    global _daily_timer, _daily_stop_event
    # Eski thread varsa stop flag ile durdur
    if _daily_timer is not None and _daily_timer.is_alive():
        _daily_stop_event.set()
        _daily_timer.join(timeout=5)
    _daily_stop_event = threading.Event()
    
    hour = int(CONFIG.get("DAILY_REPORT_HOUR", 17))
    minute = int(CONFIG.get("DAILY_REPORT_MINUTE", 0))
    
    # Ayar değişikliğinden geliyorsa ve saat geçmişse → hemen üret
    if from_settings_change:
        now = datetime.datetime.now()
        target_today = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
        if now >= target_today:
            logging.info(f"Günlük rapor saati geçmiş ({hour:02d}:{minute:02d}), 30 saniye içinde üretilecek...")
            def run_immediate():
                import time
                time.sleep(30)
                _generate_daily_report()
            t = threading.Thread(target=run_immediate, daemon=True)
            t.start()
    
    # Polling thread: her 30 sn kontrol et
    _daily_generated_today = {"date": None}
    
    # Sunucu açılışında bugünün raporu zaten varsa işaretle (tekrar üretme)
    _today_check = datetime.datetime.now().strftime("%Y%m%d")
    _yesterday_check = (datetime.datetime.now() - datetime.timedelta(days=1)).strftime("%Y%m%d")
    _daily_report_dir = yollar.yol("daily_reports", os.path.dirname(__file__))
    for _check_date in [_today_check, _yesterday_check]:
        _check_file = os.path.join(_daily_report_dir, f"gunluk_rapor_{_check_date}.pdf")
        if os.path.exists(_check_file):
            _mod = datetime.datetime.fromtimestamp(os.path.getmtime(_check_file))
            if _mod.strftime("%Y-%m-%d") == datetime.datetime.now().strftime("%Y-%m-%d"):
                _daily_generated_today["date"] = datetime.datetime.now().strftime("%Y-%m-%d")
                logging.debug(f"Bugünün günlük raporu zaten mevcut, tekrar üretilmeyecek.")
                break
    
    stop_event = _daily_stop_event  # closure için yerel referans
    
    def daily_polling_loop():
        import time
        while not stop_event.is_set():
            try:
                now = datetime.datetime.now()
                target_h = int(CONFIG.get("DAILY_REPORT_HOUR", 17))
                target_m = int(CONFIG.get("DAILY_REPORT_MINUTE", 0))
                today_str = now.strftime("%Y-%m-%d")
                
                target_time = now.replace(hour=target_h, minute=target_m, second=0, microsecond=0)
                
                if now >= target_time and _daily_generated_today["date"] != today_str:
                    logging.info(f"Günlük rapor üretim zamanı geldi: {target_h:02d}:{target_m:02d}")
                    _daily_generated_today["date"] = today_str
                    _generate_daily_report()
                    logging.info("Günlük rapor başarıyla üretildi.")
            except Exception as e:
                logging.error(f"Günlük rapor polling hatası: {e}")
            
            stop_event.wait(30)  # Event ile bekleme — stop anında hemen çıkar
    
    _daily_timer = threading.Thread(target=daily_polling_loop, daemon=True, name="daily_report_poller")
    _daily_timer.start()
    logging.info(f"Günlük rapor zamanlayıcı başlatıldı → Hedef: {hour:02d}:{minute:02d} (polling)")

# ─── Sunucu başlangıcında mevcut raporları kontrol et ───
def _check_existing_reports_on_startup():
    """Sunucu başladığında mevcut günlük/aylık raporları kontrol edip
    bildirim dosyası yoksa otomatik oluşturur."""
    try:
        notif_file = yollar.yol("configs/report_notifications.json", os.path.dirname(__file__))
        notifications = {}
        if os.path.exists(notif_file):
            with open(notif_file, "r", encoding="utf-8") as f:
                notifications = json.load(f)
        
        changed = False
        
        # Günlük rapor kontrolü — dünün raporunu ara
        if "daily" not in notifications or not notifications.get("daily", {}).get("filepath"):
            yesterday = (datetime.datetime.now() - datetime.timedelta(days=1)).strftime("%Y%m%d")
            daily_dir = yollar.yol("daily_reports", os.path.dirname(__file__))
            if os.path.isdir(daily_dir):
                # En son üretilen raporu bul
                daily_files = sorted(
                    [f for f in os.listdir(daily_dir) if f.startswith("gunluk_rapor_") and f.endswith(".pdf")],
                    reverse=True
                )
                if daily_files:
                    latest = daily_files[0]
                    filepath = os.path.join(daily_dir, latest)
                    mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(filepath))
                    # Son 24 saat içinde oluşturulmuşsa bildirim yaz
                    if (datetime.datetime.now() - mod_time).total_seconds() < 86400:
                        notifications["daily"] = {
                            "filepath": filepath,
                            "filename": latest,
                            "timestamp": mod_time.strftime("%d.%m.%Y %H:%M"),
                            "seen": False
                        }
                        changed = True
                        logging.debug(f"Başlangıç: Mevcut günlük rapor bulundu → {latest}")
        
        # Aylık rapor kontrolü
        if "monthly" not in notifications or not notifications.get("monthly", {}).get("filepath"):
            monthly_dir = yollar.yol("monthly_reports_summary", os.path.dirname(__file__))
            if os.path.isdir(monthly_dir):
                monthly_files = sorted(
                    [f for f in os.listdir(monthly_dir) if f.endswith(".pdf")],
                    reverse=True
                )
                if monthly_files:
                    latest = monthly_files[0]
                    filepath = os.path.join(monthly_dir, latest)
                    mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(filepath))
                    # Son 31 gün içinde oluşturulmuşsa bildirim yaz
                    if (datetime.datetime.now() - mod_time).total_seconds() < 31 * 86400:
                        notifications["monthly"] = {
                            "filepath": filepath,
                            "filename": latest,
                            "timestamp": mod_time.strftime("%d.%m.%Y %H:%M"),
                            "seen": False
                        }
                        changed = True
                        logging.debug(f"Başlangıç: Mevcut aylık rapor bulundu → {latest}")
        
        if changed:
            os.makedirs(os.path.dirname(notif_file), exist_ok=True)
            with open(notif_file, "w", encoding="utf-8") as f:
                json.dump(notifications, f, indent=2, ensure_ascii=False)
            logging.debug("Başlangıç: Rapor bildirimleri güncellendi.")
    except Exception as e:
        logging.error(f"Başlangıç rapor kontrolü hatası: {e}")

_check_existing_reports_on_startup()


# Zamanlayıcıyı başlat
_schedule_daily_report()

# ─── Aylık Rapor Zamanlayıcı ───
def _generate_monthly_report():
    """Aylık rapor PDF'i oluştur (önceki ay verileri)."""
    try:
        from monthly_summary_report import MonthlyReportGenerator, ay_verisi_var, onceki_ay
        if not ay_verisi_var():
            # Yeni kurulan lokasyonda geçen ayın verisi yok: boş rapor ve "rapor hazır" bildirimi üretilmez
            logging.info("Aylık rapor atlandı: %04d-%02d için enerji verisi yok" % onceki_ay())
        else:
            gen = MonthlyReportGenerator()
            filepath = gen.generate()
            logging.info(f"Aylık rapor oluşturuldu: {filepath}")
            _write_report_notification("monthly", filepath)
    except Exception as e:
        logging.error(f"Aylık rapor hatası: {e}")
    # Aylık BAKIM raporu — aynı zamanlayıcıda, önceki ayın bakım durumu
    try:
        import bakim_raporu
        if not bakim_raporu.veri_var():
            logging.info("Aylık bakım raporu atlandı: bakım kartı ve geçen aya ait bakım kaydı yok")
            return
        bk_path = bakim_raporu.generate()
        logging.info(f"Aylık bakım raporu oluşturuldu: {bk_path}")
    except Exception as e:
        logging.error(f"Aylık bakım raporu hatası: {e}")

def _schedule_monthly_report(from_settings_change=False):
    """Config'ten okunan gün ve saatte aylık rapor üretimi zamanlayıcısı.
    Polling tabanlı: her 60 saniyede saati kontrol eder."""
    global _monthly_timer, _monthly_stop_event
    # Eski thread varsa stop flag ile durdur
    if _monthly_timer is not None and _monthly_timer.is_alive():
        _monthly_stop_event.set()
        _monthly_timer.join(timeout=5)
    _monthly_stop_event = threading.Event()
    
    day = int(CONFIG.get("MONTHLY_REPORT_DAY", 5))
    hour = int(CONFIG.get("MONTHLY_REPORT_HOUR", 17))
    
    # Ayar değişikliğinden geliyorsa ve saat geçmişse → hemen üret
    if from_settings_change:
        now = datetime.datetime.now()
        if now.day >= day:
            target_today = now.replace(day=day, hour=hour, minute=0, second=0, microsecond=0)
            if now >= target_today:
                logging.info(f"Aylık rapor saati geçmiş ({day}/{hour:02d}:00), 30 saniye içinde üretilecek...")
                def run_immediate():
                    import time
                    time.sleep(30)
                    _generate_monthly_report()
                t = threading.Thread(target=run_immediate, daemon=True)
                t.start()
    
    # Polling thread: her 60 sn kontrol et
    _monthly_generated_this_month = {"month": None}
    
    # Sunucu açılışında bu ayın raporu zaten varsa tekrar üretme
    _monthly_report_dir = yollar.yol("monthly_reports_summary", os.path.dirname(__file__))
    if os.path.isdir(_monthly_report_dir):
        _existing_monthly = sorted(
            [f for f in os.listdir(_monthly_report_dir) if f.endswith(".pdf")],
            reverse=True
        )
        if _existing_monthly:
            _em_path = os.path.join(_monthly_report_dir, _existing_monthly[0])
            _em_mod = datetime.datetime.fromtimestamp(os.path.getmtime(_em_path))
            _em_month = _em_mod.strftime("%Y-%m")
            _cur_month = datetime.datetime.now().strftime("%Y-%m")
            if _em_month == _cur_month:
                _monthly_generated_this_month["month"] = _cur_month
                logging.debug(f"Bu ayın aylık raporu zaten mevcut ({_existing_monthly[0]}), tekrar üretilmeyecek.")
    
    stop_event = _monthly_stop_event  # closure için yerel referans
    
    def monthly_polling_loop():
        import time
        while not stop_event.is_set():
            try:
                now = datetime.datetime.now()
                target_d = int(CONFIG.get("MONTHLY_REPORT_DAY", 5))
                target_h = int(CONFIG.get("MONTHLY_REPORT_HOUR", 17))
                month_str = now.strftime("%Y-%m")
                
                if now.day >= target_d:  # Kaçırma koruması: gün geçmişse de üret
                    target_time = now.replace(day=target_d, hour=target_h, minute=0, second=0, microsecond=0)
                    if now >= target_time and _monthly_generated_this_month["month"] != month_str:
                        logging.info(f"Aylık rapor üretim zamanı geldi: gün {now.day} >= hedef {target_d}, saat {target_h:02d}:00")
                        _monthly_generated_this_month["month"] = month_str
                        _generate_monthly_report()
                        logging.info("Aylık rapor başarıyla üretildi.")
            except Exception as e:
                logging.error(f"Aylık rapor polling hatası: {e}")
            
            stop_event.wait(60)  # Event ile bekleme — stop anında hemen çıkar
    
    _monthly_timer = threading.Thread(target=monthly_polling_loop, daemon=True, name="monthly_report_poller")
    _monthly_timer.start()
    logging.info(f"Aylık rapor zamanlayıcı başlatıldı → Hedef: Her ayın {day}. günü {hour:02d}:00 (polling)")

def _reschedule_all_timers():
    """Tüm zamanlayıcıları yeniden başlat (ayar değişikliği sonrası)."""
    logging.info("Zamanlayıcılar yeniden başlatılıyor (ayar değişikliği)...")
    _schedule_daily_report(from_settings_change=True)
    _schedule_monthly_report(from_settings_change=True)

_schedule_monthly_report()

# ─── Zamanlayıcı Durumu API ───
@app.get("/api/scheduler/status")
async def scheduler_status():
    """Sistem saatini ve zamanlayıcı durumunu göster."""
    now = datetime.datetime.now()
    
    # Günlük rapor bilgisi
    daily_hour = int(CONFIG.get("DAILY_REPORT_HOUR", 17))
    daily_minute = int(CONFIG.get("DAILY_REPORT_MINUTE", 0))
    daily_target_today = now.replace(hour=daily_hour, minute=daily_minute, second=0, microsecond=0)
    
    if now < daily_target_today:
        next_daily = daily_target_today
    else:
        next_daily = daily_target_today + datetime.timedelta(days=1)
    
    daily_remaining = (next_daily - now).total_seconds()
    daily_h = int(daily_remaining // 3600)
    daily_m = int((daily_remaining % 3600) // 60)
    
    # Bugünün günlük raporu var mı?
    daily_dir = yollar.yol("daily_reports", os.path.dirname(__file__))
    today_daily_file = os.path.join(daily_dir, f"gunluk_rapor_{now.strftime('%Y%m%d')}.pdf")
    daily_generated_today = os.path.exists(today_daily_file)
    
    # Aylık rapor bilgisi
    monthly_day = int(CONFIG.get("MONTHLY_REPORT_DAY", 5))
    monthly_hour = int(CONFIG.get("MONTHLY_REPORT_HOUR", 17))
    
    # Bu ayın aylık raporu var mı?
    monthly_dir = yollar.yol("monthly_reports_summary", os.path.dirname(__file__))
    monthly_generated_this_month = False
    monthly_last_file = None
    if os.path.isdir(monthly_dir):
        monthly_pdfs = sorted([f for f in os.listdir(monthly_dir) if f.endswith(".pdf")], reverse=True)
        if monthly_pdfs:
            monthly_last_file = monthly_pdfs[0]
            mp = os.path.join(monthly_dir, monthly_pdfs[0])
            mt = datetime.datetime.fromtimestamp(os.path.getmtime(mp))
            if mt.strftime("%Y-%m") == now.strftime("%Y-%m"):
                monthly_generated_this_month = True
    
    # Sonraki aylık rapor zamanı
    try:
        next_monthly = now.replace(day=monthly_day, hour=monthly_hour, minute=0, second=0, microsecond=0)
        if now >= next_monthly:
            # Sonraki ay
            if now.month == 12:
                next_monthly = next_monthly.replace(year=now.year + 1, month=1)
            else:
                next_monthly = next_monthly.replace(month=now.month + 1)
        monthly_remaining = (next_monthly - now).total_seconds()
        monthly_days = int(monthly_remaining // 86400)
        monthly_h = int((monthly_remaining % 86400) // 3600)
    except ValueError:
        next_monthly = None
        monthly_days = 0
        monthly_h = 0
    
    return {
        "success": True,
        "system_time": now.strftime("%d.%m.%Y %H:%M:%S"),
        "timezone": "Yerel Saat",
        "daily": {
            "target_time": f"{daily_hour:02d}:{daily_minute:02d}",
            "next_run": next_daily.strftime("%d.%m.%Y %H:%M"),
            "remaining": f"{daily_h} saat {daily_m} dakika",
            "generated_today": daily_generated_today,
            "status": "✅ Bugün üretildi" if daily_generated_today else f"⏳ {daily_h}s {daily_m}dk sonra"
        },
        "monthly": {
            "target_day": monthly_day,
            "target_hour": f"{monthly_hour:02d}:00",
            "next_run": next_monthly.strftime("%d.%m.%Y %H:%M") if next_monthly else "—",
            "remaining": f"{monthly_days} gün {monthly_h} saat",
            "generated_this_month": monthly_generated_this_month,
            "last_report": monthly_last_file,
            "status": "✅ Bu ay üretildi" if monthly_generated_this_month else f"⏳ {monthly_days}g {monthly_h}s sonra"
        }
    }

@app.post("/api/daily-report/generate")
async def generate_daily_report():
    """Manuel günlük rapor tetikleme."""
    try:
        from daily_report import DailyReportGenerator
        gen = DailyReportGenerator()
        filepath = gen.generate()
        filename = os.path.basename(filepath)
        return {"success": True, "filename": filename, "message": "Günlük rapor başarıyla oluşturuldu."}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.get("/api/daily-report/status")
async def daily_report_status():
    """En son günlük raporun durumunu kontrol et."""
    reports_dir = yollar.yol("daily_reports", os.path.dirname(__file__))
    if not os.path.exists(reports_dir):
        return {"success": True, "ready": False, "message": "Henüz rapor oluşturulmamış."}
    
    # En son PDF'i bul
    pdfs = sorted([f for f in os.listdir(reports_dir) if f.endswith('.pdf')], reverse=True)
    if not pdfs:
        return {"success": True, "ready": False, "message": "Henüz rapor oluşturulmamış."}
    
    latest = pdfs[0]
    filepath = os.path.join(reports_dir, latest)
    mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(filepath))
    
    # Bugün oluşturulmuş mu?
    is_today = mod_time.date() == datetime.date.today()
    
    return {
        "success": True,
        "ready": True,
        "is_today": is_today,
        "filename": latest,
        "created_at": mod_time.strftime("%d.%m.%Y %H:%M"),
        "size_kb": round(os.path.getsize(filepath) / 1024, 1)
    }

def _rapor_adi_dogrula(filename: str):
    """İndirilecek rapor adı yalın bir .pdf dosya adı olmalı (klasör / '..' yok).
    Denetim F-07 (14.12.2026): ad doğrudan klasörle birleştiriliyordu; '../' ile
    rapor klasörünün dışındaki dosyalar istenebiliyordu."""
    if (not filename or os.path.basename(filename) != filename or "/" in filename
            or "\\" in filename or filename in (".", "..")
            or not filename.lower().endswith(".pdf")):
        raise HTTPException(status_code=400, detail="Geçersiz rapor adı")


@app.get("/api/daily-report/download")
async def download_daily_report(filename: str = None):
    """Günlük rapor PDF indirme."""
    reports_dir = yollar.yol("daily_reports", os.path.dirname(__file__))

    if filename:
        _rapor_adi_dogrula(filename)
        filepath = os.path.join(reports_dir, filename)
    else:
        # En son raporu indir
        if not os.path.exists(reports_dir):
            raise HTTPException(status_code=404, detail="Rapor dizini bulunamadı")
        pdfs = sorted([f for f in os.listdir(reports_dir) if f.endswith('.pdf')], reverse=True)
        if not pdfs:
            raise HTTPException(status_code=404, detail="Henüz rapor oluşturulmamış")
        filepath = os.path.join(reports_dir, pdfs[0])
    
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Rapor dosyası bulunamadı")
    
    return FileResponse(
        filepath,
        media_type="application/pdf",
        filename=os.path.basename(filepath)
    )

@app.get("/api/daily-report/list")
async def list_daily_reports():
    """Mevcut tüm günlük raporları listele."""
    reports_dir = yollar.yol("daily_reports", os.path.dirname(__file__))
    if not os.path.exists(reports_dir):
        return {"success": True, "reports": []}
    
    pdfs = sorted([f for f in os.listdir(reports_dir) if f.endswith('.pdf')], reverse=True)
    reports = []
    for pdf in pdfs[:30]:  # Son 30 rapor
        fp = os.path.join(reports_dir, pdf)
        mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(fp))
        reports.append({
            "filename": pdf,
            "created_at": mod_time.strftime("%d.%m.%Y %H:%M"),
            "size_kb": round(os.path.getsize(fp) / 1024, 1)
        })
    return {"success": True, "reports": reports}

# ================ AYLIK RAPOR ================

@app.post("/api/monthly-report/generate")
async def generate_monthly_report(year: int = None, month: int = None):
    """Manuel aylık rapor tetikleme."""
    try:
        from monthly_summary_report import MonthlyReportGenerator
        gen = MonthlyReportGenerator()
        filepath = gen.generate(year, month)
        filename = os.path.basename(filepath)
        return {"success": True, "filename": filename, "message": "Aylık rapor başarıyla oluşturuldu."}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.post("/api/bakim-raporu/generate")
async def generate_bakim_raporu(year: int = None, month: int = None):
    """Manuel aylık bakım raporu tetikleme (varsayılan: önceki ay)."""
    try:
        import bakim_raporu
        filepath = bakim_raporu.generate(year, month)
        return {"success": True, "filename": os.path.basename(filepath),
                "message": "Aylık bakım raporu oluşturuldu."}
    except Exception as e:
        return {"success": False, "error": str(e)}

@app.get("/api/monthly-report/status")
async def monthly_report_status():
    """En son aylık raporun durumunu kontrol et."""
    reports_dir = yollar.yol("monthly_reports_summary", os.path.dirname(__file__))
    if not os.path.exists(reports_dir):
        return {"success": True, "ready": False}
    pdfs = sorted([f for f in os.listdir(reports_dir) if f.endswith('.pdf')], reverse=True)
    if not pdfs:
        return {"success": True, "ready": False}
    latest = pdfs[0]
    filepath = os.path.join(reports_dir, latest)
    mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(filepath))
    return {
        "success": True, "ready": True,
        "filename": latest,
        "created_at": mod_time.strftime("%d.%m.%Y %H:%M"),
        "size_kb": round(os.path.getsize(filepath) / 1024, 1)
    }

@app.get("/api/monthly-report/download")
async def download_monthly_report(filename: str = None):
    """Aylık rapor PDF indirme."""
    reports_dir = yollar.yol("monthly_reports_summary", os.path.dirname(__file__))
    if filename:
        _rapor_adi_dogrula(filename)
        filepath = os.path.join(reports_dir, filename)
    else:
        if not os.path.exists(reports_dir):
            raise HTTPException(status_code=404, detail="Rapor dizini bulunamadı")
        pdfs = sorted([f for f in os.listdir(reports_dir) if f.endswith('.pdf')], reverse=True)
        if not pdfs:
            raise HTTPException(status_code=404, detail="Henüz rapor oluşturulmamış")
        filepath = os.path.join(reports_dir, pdfs[0])
    if not os.path.exists(filepath):
        raise HTTPException(status_code=404, detail="Rapor dosyası bulunamadı")
    return FileResponse(filepath, media_type="application/pdf", filename=os.path.basename(filepath))

@app.get("/api/monthly-report/list")
async def list_monthly_reports():
    """Mevcut tüm aylık raporları listele."""
    reports_dir = yollar.yol("monthly_reports_summary", os.path.dirname(__file__))
    if not os.path.exists(reports_dir):
        return {"success": True, "reports": []}
    pdfs = sorted([f for f in os.listdir(reports_dir) if f.endswith('.pdf')], reverse=True)
    reports = []
    for pdf in pdfs[:24]:
        fp = os.path.join(reports_dir, pdf)
        mod_time = datetime.datetime.fromtimestamp(os.path.getmtime(fp))
        reports.append({
            "filename": pdf,
            "created_at": mod_time.strftime("%d.%m.%Y %H:%M"),
            "size_kb": round(os.path.getsize(fp) / 1024, 1)
        })
    return {"success": True, "reports": reports}

# ================ HEALTH CHECK ================

@app.get("/api/health")
async def health_check():
    """Sağlık kontrol endpoint'i."""
    return {
        "success": True,
        "status": "healthy",
        "service": "HVAC ΔT Öneri Motoru",
        "version": "2.0",
        "timestamp": datetime.datetime.utcnow().isoformat() + "Z"
    }

@app.get("/api/alarm_tekrar_raporu/pdf")
async def alarm_tekrar_raporu_pdf(yil: int = None, ay: int = None):
    """
    Verilen (veya bu) ay icin AHU alarm tekrar raporunu PDF olarak uretir ve indirir.
    """
    try:
        from monthly_report.ahu_alarm_pdf import olustur
        now = datetime.datetime.now()
        yil = yil or now.year
        ay = ay or now.month
        out_path = olustur(yil, ay)
        return FileResponse(
            out_path,
            media_type="application/pdf",
            filename=os.path.basename(out_path)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Rapor olusturulamadi: {e}")


@app.get("/api/alarm_tekrar_ozet")
async def alarm_tekrar_ozet(yil: int = None, ay: int = None):
    """
    Bu ay (veya verilen yıl/ay) için ekipman bazlı tekrar eden alarm özetini döndürür.
    Kaynak: monthly_report/ahu_alarm_sayaclari_YYYYMM.csv
    """
    try:
        from monthly_report.ahu_alarm_takip import ay_sonu_raporu, TEKRAR_ESIK
        now = datetime.datetime.now()
        yil = yil or now.year
        ay = ay or now.month
        df = ay_sonu_raporu(yil, ay)
        return {
            "success": True,
            "yil": yil,
            "ay": ay,
            "esik": TEKRAR_ESIK,
            "rows": df.to_dict(orient="records"),
        }
    except Exception as e:
        return {"success": False, "error": str(e), "rows": []}


@app.post("/api/recommend")
async def recommend(
    csv_file: UploadFile = File(...),
    oat: str = Form("20"),
    engine: str = Form("v2"),
    tol_ahu_critical: str = Form(None),
    tol_ahu_normal: str = Form(None),
    chiller_load_percent: str = Form(None),
    chiller_cop: str = Form(None)
):
    """CSV veya Excel dosyasını analiz eder."""
    try:
        # Read file content
        content = await csv_file.read()
        filename = csv_file.filename.lower()
        
        # Determine file type and parse accordingly
        rows = []
        
        if filename.endswith('.xlsx') or filename.endswith('.xls'):
            # Excel file - use pandas
            try:
                df = pd.read_excel(io.BytesIO(content))
                # Convert DataFrame to list of dictionaries
                rows = df.to_dict('records')
                # Convert NaN to None for consistency
                for row in rows:
                    for key, value in row.items():
                        if pd.isna(value):
                            row[key] = None
            except Exception as e:
                logger.error(f"Excel parsing error: {e}")
                raise HTTPException(
                    status_code=400, 
                    detail=f"Excel dosyası okunamadı: {str(e)}"
                )
        else:
            # CSV file - use csv.DictReader
            # Try different encodings
            text = None
            for encoding in ['utf-8-sig', 'utf-8', 'cp1254', 'iso-8859-9']:
                try:
                    text = content.decode(encoding)
                    break
                except UnicodeDecodeError:
                    continue
            
            if text is None:
                text = content.decode('utf-8-sig', errors='ignore')
            
            # Parse CSV with automatic delimiter detection
            try:
                # Detect delimiter (tab, semicolon, or comma)
                sample = text[:1000]  # First 1000 chars
                delimiter = ','
                
                # Check for tab first (Excel paste often uses tab)
                if sample.count('\t') > sample.count(',') and sample.count('\t') > sample.count(';'):
                    delimiter = '\t'
                elif sample.count(';') > sample.count(','):
                    delimiter = ';'
                
                logger.info(f"Detected CSV delimiter: '{delimiter}' (repr: {repr(delimiter)})")
                
                reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
                for row in reader:
                    rows.append(row)
            except Exception as e:
                logger.error(f"CSV parsing error: {e}")
                raise HTTPException(
                    status_code=400,
                    detail=f"CSV dosyası okunamadı: {str(e)}"
                )
        
        if not rows:
            raise HTTPException(status_code=400, detail="Dosya boş veya geçersiz format")
        
        # Normalize column names BEFORE validation
        # This handles Turkish/English variations and different formats
        normalized_rows = []
        for row in rows:
            normalized_row = {}
            for key, value in row.items():
                # Use canonical_key to normalize column names
                canonical = HVACUtils.canonical_key(key)
                normalized_row[canonical] = value
            normalized_rows.append(normalized_row)
        
        # Use normalized rows for validation and analysis
        rows = normalized_rows
        
        # Validate input data
        validation_result = validate_equipment_data(rows)
        if not validation_result["valid"]:
            error_msg = "Veri doğrulama hataları:\n" + "\n".join(validation_result["errors"])
            raise HTTPException(status_code=400, detail=error_msg)
        
        # Log warnings if any
        if validation_result["warnings"]:
            for warning in validation_result["warnings"]:
                logger.warning(f"Validation warning: {warning}")
        
        # Analyze
        result = await analyze_data(
            rows=rows,
            oat=oat,
            engine=engine,
            tol_crit=tol_ahu_critical,
            tol_norm=tol_ahu_normal,
            chiller_load_percent=chiller_load_percent,
            chiller_cop=chiller_cop
        )

        return JSONResponse(result)

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Recommend error: {e}")
        raise HTTPException(status_code=500, detail=f"Analiz hatası: {str(e)}")

@app.post("/api/recommend_json")
async def recommend_json(payload: Dict[str, Any]):
    """JSON payload ile analiz."""
    try:
        rows = payload.get("rows", [])
        
        if not rows:
            raise HTTPException(status_code=400, detail="Veri listesi boş")
        
        # Normalize column names BEFORE validation
        normalized_rows = []
        for row in rows:
            normalized_row = {}
            for key, value in row.items():
                canonical = HVACUtils.canonical_key(key)
                normalized_row[canonical] = value
            normalized_rows.append(normalized_row)
        
        rows = normalized_rows
        
        # Validate input data
        validation_result = validate_equipment_data(rows)
        if not validation_result["valid"]:
            error_msg = "Veri doğrulama hataları:\n" + "\n".join(validation_result["errors"])
            raise HTTPException(status_code=400, detail=error_msg)
        
        # Log warnings if any
        if validation_result["warnings"]:
            for warning in validation_result["warnings"]:
                logger.warning(f"Validation warning: {warning}")
        
        result = await analyze_data(
            rows=rows,
            oat=payload.get("oat", "20"),
            engine=payload.get("engine", "v2"),
            # Verilmezse Ayarlar → "ΔT Toleransı" (otomatik analiz hep böyle çağırır;
            # 16.12.2026'ya kadar burada sabit 3.0 vardı, ayar yok sayılıyordu)
            tol_crit=payload.get("tol_ahu_critical"),
            tol_norm=payload.get("tol_ahu_normal"),
            chiller_load_percent=payload.get("chiller_load_percent"),
            chiller_cop=payload.get("chiller_cop")
        )

        return JSONResponse(result)

    except HTTPException:
        # Doğrulama (400) vb. HTTP hataları olduğu gibi geçer — 500'e maskelenmez.
        raise
    except Exception as e:
        logger.error(f"Recommend JSON error: {e}")
        raise HTTPException(status_code=500, detail=f"Analiz hatası: {str(e)}")

def calculate_chiller_cop(load_percent: float) -> float:
    """2000 KW Chiller Performans Eğrisine göre COP hesapla (doğrusal interpolasyon)."""
    import bisect
    _curve = [
        (10.0, 2.52), (20.0, 4.59), (25.0, 5.37), (30.0, 6.04),
        (40.0, 7.25), (50.0, 7.98), (60.0, 7.52), (70.0, 6.98),
        (75.0, 6.68), (80.0, 6.38), (90.0, 5.72), (100.0, 5.05),
    ]
    loads = [x[0] for x in _curve]
    cops  = [x[1] for x in _curve]
    p = max(0.0, min(100.0, float(load_percent)))
    if p <= loads[0]:
        return cops[0]
    if p >= loads[-1]:
        return cops[-1]
    i = bisect.bisect_right(loads, p)
    x0, y0 = loads[i - 1], cops[i - 1]
    x1, y1 = loads[i],     cops[i]
    return round(y0 + (y1 - y0) * (p - x0) / (x1 - x0), 4)


async def analyze_data(rows: List[Dict[str, Any]],
                      oat: str,
                      engine: str,
                      tol_crit: str,
                      tol_norm: str,
                      chiller_load_percent: str = None,
                      chiller_cop: str = None) -> Dict[str, Any]:
    """Ana analiz fonksiyonu."""
    # Initialize analyzer
    analyzer = HVACAnalyzer()
    utils = HVACUtils()

    # Convert parameters
    oat_float = utils.to_float(oat)
    tol_crit_float = utils.to_float(tol_crit) or CONFIG["TOLERANCE_CRITICAL"]
    tol_norm_float = utils.to_float(tol_norm) or CONFIG["TOLERANCE_NORMAL"]
    chiller_load_float = utils.to_float(chiller_load_percent)
    # COP otomatik hesaplanır; chiller_cop parametresi geriye dönük uyumluluk için tutulur
    if chiller_load_float is not None:
        chiller_cop_float = calculate_chiller_cop(chiller_load_float)
    else:
        chiller_cop_float = utils.to_float(chiller_cop)
    
    # Extract profiles (FCU analizi yapılmaz: FCU satırları ayıklanır, sayısı sonuçta döner)
    profiles = []
    atlanan_fcu = 0
    for row in rows:
        try:
            profile = analyzer.extract_equipment_profile(row)
            if analyzer.classify_equipment_type(profile.type) == EquipmentType.FCU:
                atlanan_fcu += 1
                continue
            profiles.append(profile)
        except Exception as e:
            logger.warning(f"Row processing error: {e}")
            continue
    
    if atlanan_fcu:
        logger.info("FCU analizi yapılmıyor: %d satır atlandı", atlanan_fcu)

    # Find plant reference
    plant_supply, plant_return = analyzer.find_plant_reference(profiles)
    
    # Kolektörleri bul (soğutma ve ısıtma)
    cooling_collector = None
    heating_collector = None
    
    logger.debug("=== KOLEKTÖR ARAMA BAŞLADI ===")
    for profile in profiles:
        eq_type = analyzer.classify_equipment_type(profile.type)
        logger.debug(f"Profile: {profile.name}, Type: {profile.type}, Classified: {eq_type}, Mode: {profile.mode}")

        if eq_type == EquipmentType.COLLECTOR:
            mode_upper = profile.mode.upper() if profile.mode else ""
            name_lower = profile.name.lower() if profile.name else ""

            logger.debug(f"  → KOLEKTÖR BULUNDU: {profile.name}, Mode: {mode_upper}")
            logger.debug(f"     Inlet: {profile.temperatures.inlet}, Outlet: {profile.temperatures.outlet}")

            # Mode'a göre veya isme göre algıla
            is_cooling = "COOL" in mode_upper or any(k in name_lower for k in ["soğutma", "sogutma", "cooling", "chilled"])
            is_heating = "HEAT" in mode_upper or any(k in name_lower for k in ["ısıtma", "isitma", "heating", "hot"])

            if is_cooling:
                cooling_collector = profile
                logger.debug(f"  ✅ SOĞUTMA KOLEKTÖRÜ ATANDI: {profile.name}")
            elif is_heating:
                heating_collector = profile
                logger.debug(f"  ✅ ISITMA KOLEKTÖRÜ ATANDI: {profile.name}")

    logger.debug(f"Soğutma Kolektörü: {cooling_collector.name if cooling_collector else 'YOK'}")
    logger.debug(f"Isıtma Kolektörü: {heating_collector.name if heating_collector else 'YOK'}")

    # Kolektörlerden mod-bazlı plant referansları türet
    # Soğutma kolektörü → soğutma referansı
    plant_supply_cooling = None
    plant_return_cooling = None
    if cooling_collector:
        plant_supply_cooling = (cooling_collector.temperatures.inlet
                                or cooling_collector.temperatures.supply)
        plant_return_cooling = (cooling_collector.temperatures.outlet
                                or cooling_collector.temperatures.return_)

    # Isıtma kolektörü → ısıtma referansı
    plant_supply_heating = None
    plant_return_heating = None
    if heating_collector:
        plant_supply_heating = (heating_collector.temperatures.inlet
                                or heating_collector.temperatures.supply)
        plant_return_heating = (heating_collector.temperatures.outlet
                                or heating_collector.temperatures.return_)

    # Analyze each equipment
    results = []
    for profile in profiles:
        try:
            # Mod-bazlı doğru plant referansını seç (SORUN 6 fix)
            eff_mode_for_ref = analyzer.determine_effective_mode(profile)
            if eff_mode_for_ref.startswith("HEATING"):
                ps = plant_supply_heating or plant_supply
                pr = plant_return_heating or plant_return
            else:
                # COOLING, AMBIGUOUS, UNKNOWN → soğutma referansı (varsayılan)
                ps = plant_supply_cooling or plant_supply
                pr = plant_return_cooling or plant_return

            analysis = analyzer.analyze_equipment(
                profile=profile,
                plant_supply=ps,
                plant_return=pr,
                oat=oat_float,
                tol_crit=tol_crit_float,
                tol_norm=tol_norm_float
            )
            
            # Create result row
            result_row = {
                "Location": profile.location,
                "Asset": f"{profile.type}:{profile.name}",
                "Type": profile.type,
                "Name": profile.name,
                "Mode": profile.mode,
                "Supply (°C)": profile.temperatures.supply,
                "Return (°C)": profile.temperatures.return_,
                "Inlet (°C)": profile.temperatures.inlet,
                "Outlet (°C)": profile.temperatures.outlet,
                "Room (°C)": profile.temperatures.room,
                "Set (°C)": profile.temperatures.setpoint,
                "SAT (°C)": profile.temperatures.sat,
                "Cool Valve (%)": profile.valves.cooling,
                "Heat Valve (%)": profile.valves.heating,
                "Humidity (%)": profile.humidity,
                "Plant Supply (°C)": plant_supply,
                "Plant Return (°C)": plant_return,
                "OAT (°C)": oat_float,
            }
            
            # Add analysis results
            result_row.update(analysis.to_dict())
            
            # Frontend tablo uyumluluğu için "ΔT (°C)" key'i ekle
            if "Su ΔT (°C)" in result_row:
                result_row["ΔT (°C)"] = result_row["Su ΔT (°C)"]
            
            # Frontend tablo uyumluluğu için "Recommended SAT (°C)" key'i ekle
            for key in result_row.keys():
                if "recommended" in key.lower() and "sat" in key.lower():
                    result_row["Recommended SAT (°C)"] = result_row[key]
                    break
            
            # Saha tecrübesi kural kontrolü (yalnız AHU)
            result_row["Field Experience Issues"] = check_field_experience_rules(
                result_row, eff_mode_for_ref, *_ahu_ufleme_araligi(profile.location, profile.name, eff_mode_for_ref))
            result_row["Field Experience Count"] = len(result_row["Field Experience Issues"])

            results.append(result_row)
            
        except Exception as e:
            logger.error(f"Analysis error for {profile.name}: {e}")
            results.append({
                "Location": profile.location,
                "Asset": f"{profile.type}:{profile.name}",
                "Type": profile.type,
                "Name": profile.name,
                "Action": "Hata",
                "Reason": f"Analiz hatası: {str(e)}",
                "Status": "MISSING_DATA",
                "Severity": "CRITICAL",
                "Score": 0
            })
    
    # ========== KURAL 8: SEASONAL_CHILLER_TRANSITION ==========
    # Dış hava <10°C iken Chiller yüksek kapasitede zorlanıyorsa uyar
    if (oat_float is not None and oat_float < 10 and
            chiller_load_float is not None and chiller_load_float > 80):
        cop_str = f"{chiller_cop_float:.2f}" if chiller_cop_float is not None else "bilinmiyor"
        chiller_warning_row = {
            "Location": "SİSTEM",
            "Asset": "SISTEM:Chiller-Yuk-Analizi",
            "Type": "CHILLER",
            "Name": "Chiller Yük/COP Analizi",
            "Mode": "COOLING",
            "Priority": "Critical",
            "OAT (°C)": oat_float,
            "Chiller Yük (%)": chiller_load_float,
            "Chiller COP": chiller_cop_float,
            "Status": "SEASONAL_CHILLER_TRANSITION",
            "Severity": analyzer.map_severity("SEASONAL_CHILLER_TRANSITION", 8.0),
            "Score": 8.0,
            "Rule": "SEASONAL_CHILLER_TRANSITION",
            "Action": "Free-Cooling Potansiyelini Artırın",
            "Reason": (
                f"Dış hava ({oat_float}°C) serbest soğutma için çok uygun ancak "
                f"Chiller {chiller_load_float}% kapasite ve {cop_str} COP ile zorlanarak çalışıyor! "
                f"Free-Cooling potansiyelini artırın. Eğer sistem hala bu yüksek yükte çalışmaya "
                f"devam ederse, 2. Chiller'i devreye almak için ana kollektör setini düşürmeniz gerekebilir."
            ),
            "Field Experience Issues": [],
            "Field Experience Count": 0,
            "Maintenance Notes": "",
        }
        # Kural bilgilerini INSTRUCTION_GUIDE'dan ekle
        rule_info = INSTRUCTION_GUIDE.get("SEASONAL_CHILLER_TRANSITION", {})
        chiller_warning_row["Band"] = rule_info.get("title", "Mevsimsel Chiller Geçiş Uyarısı")
        results.append(chiller_warning_row)
        logger.info(
            f"KURAL 8 TETİKLENDİ: OAT={oat_float}°C, "
            f"Chiller Yük={chiller_load_float}%, COP={cop_str}"
        )

    # ========== AYLIK ALARM TEKRAR SAYACI ==========
    # Her satıra, bu ay aynı (Ekipman, Kural) kombinasyonunun kaç gündür
    # tekrarlandığını gösteren bilgi ekle (ahu_alarm_takip.py tarafından üretilir)
    try:
        from monthly_report.ahu_alarm_takip import _sayac_dosyasi
        sayac_path = _sayac_dosyasi(datetime.datetime.now())
        if os.path.exists(sayac_path):
            sayac_df = pd.read_csv(sayac_path)
            sayac_map = {
                (row.get("Mahal", ""), row["Ekipman"], row["Kural"]): int(row["Gun_Sayisi"])
                for _, row in sayac_df.iterrows()
            }
        else:
            sayac_map = {}
    except Exception:
        sayac_map = {}

    for r in results:
        mahal = r.get("Location", r.get("Mahal", ""))
        ekipman = r.get("Name", r.get("Asset", ""))
        kural = r.get("Rule") or r.get("Status", "")
        gun_sayisi = sayac_map.get((mahal, ekipman, kural), 0)
        r["Tekrar (Bu Ay)"] = gun_sayisi if gun_sayisi else ""

    # Önce önem, sonra skor: normal satır hiçbir uyarının üstüne çıkmaz
    _onem_sira = {"CRITICAL": 2, "WARNING": 1}
    results.sort(key=lambda x: (_onem_sira.get(x.get("Severity"), 0), float(x.get("Score", 0))), reverse=True)

    # Calculate KPIs
    critical_count = sum(1 for r in results if r.get("Severity") == "CRITICAL")
    warning_count = sum(1 for r in results if r.get("Severity") == "WARNING")
    optimal_count = sum(1 for r in results if r.get("Severity") == "OPTIMAL")
    
    # Generate output columns
    output_columns = [
        "Asset", "Type", "Name", "Status", "Severity", "Su ΔT (°C)", "Hava ΔT (°C)", "Target ΔT (°C)", 
        "ΔT Dev (°C)", "Band", "SAT Status", "Recommended SAT (°C)", "Score", 
        "Action", "Reason", "Rule", "DT Source",
        "Approach_Supply (°C)", "Approach_Return (°C)",
        "Plant Supply (°C)", "Plant Return (°C)", "OAT (°C)",
        "Tekrar (Bu Ay)"
    ]
    
    # Save to CSV
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    unique_id = uuid.uuid4().hex[:8]
    filename = f"hvac_analysis_{timestamp}_{unique_id}.csv"
    filepath = os.path.join(OUTPUT_DIR, filename)
    
    with open(filepath, 'w', newline='', encoding='utf-8-sig') as f:
        writer = csv.DictWriter(f, fieldnames=output_columns)
        writer.writeheader()
        for row in results:
            writer.writerow({col: row.get(col, "") for col in output_columns})

    # 7 günden eski output dosyalarını temizle
    try:
        cutoff = datetime.datetime.now() - datetime.timedelta(days=7)
        for old_file in os.listdir(OUTPUT_DIR):
            old_path = os.path.join(OUTPUT_DIR, old_file)
            if os.path.isfile(old_path):
                file_mtime = datetime.datetime.fromtimestamp(os.path.getmtime(old_path))
                if file_mtime < cutoff:
                    os.remove(old_path)
                    logger.debug(f"Eski output dosyası silindi: {old_file}")
    except Exception as e:
        logger.warning(f"Output temizleme hatası: {e}")

    # Calculate average score
    avg_score = sum(float(r.get("Score", 0)) for r in results) / len(results) if results else 0.0
    
    # ========== OTOMATİK HVAC HİSTORY KAYDETME ==========
    # Analiz sonuçlarını aylık rapor için otomatik kaydet
    try:
        from monthly_report.hvac_history import HVACHistoryManager
        from datetime import date as dt_date
        
        hvac_history = HVACHistoryManager()
        analysis_date = dt_date.today()  # Bugünün tarihi
        
        # CSV dosya adından tarih çıkarmaya çalış (opsiyonel)
        # Örnek: "2026-01-17_santral_analizi.csv" -> 2026-01-17
        if filename:
            import re
            date_match = re.search(r'(\d{4}-\d{2}-\d{2})', filename)
            if date_match:
                try:
                    from datetime import datetime as dt
                    analysis_date = dt.strptime(date_match.group(1), "%Y-%m-%d").date()
                except:
                    pass
        
        # Sonuçları kaydet
        hvac_history.save_analysis_summary(
            analysis_date=analysis_date,
            results=results,
            csv_filename=filename
        )
        logger.info(f"HVAC analiz sonuçları otomatik kaydedildi: {analysis_date}")
        
    except ImportError:
        logger.warning("monthly_report modülü bulunamadı, HVAC history kaydedilmedi")
    except Exception as e:
        logger.warning(f"HVAC history kaydetme hatası: {e}")
    
    return {
        "success": True,
        "recs_table": {
            "cols": output_columns,
            "rows": results,
            "meta": {
                "engine": engine,
                "oat": oat_float,
                "plant_supply": plant_supply,
                "plant_return": plant_return,
                "total_count": len(results),
                "critical_count": critical_count,
                "warning_count": warning_count,
                "optimal_count": optimal_count
            }
        },
        "kpi": {
            "total": len(results),
            "crit": critical_count,
            "warn": warning_count,
            "optimal": optimal_count,
            "avg_score": round(avg_score, 1)
        },
        "outputs": {
            "csv_bundle": f"/static/outputs/{filename}"
        }
    }

# ================================================================
# OTOMATİK ANALİZ — Son sonucu getir + Onay & Excel export
# ================================================================

AUTO_RESULT_FILE = yollar.yol("hvac_ahu_analiz_sonuclari.json", os.path.dirname(__file__))

@app.get("/api/last_auto_analysis")
async def last_auto_analysis(ozet: int = 0):
    """
    Son otomatik AHU analiz sonucunu döndür. ozet=1: yalnız zamanı (açık ekranın "yeni analiz var mı" sorusu).
    Frontend: 'Son Otomatik Analizi Göster' butonu çağırır.
    """
    if not os.path.exists(AUTO_RESULT_FILE):
        raise HTTPException(status_code=404, detail="Henüz otomatik analiz yapılmamış.")
    try:
        with open(AUTO_RESULT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if ozet:
            return JSONResponse({"success": True, "auto_timestamp": data.get("timestamp", "")})
        sonuc = data.get("sonuc", {})
        # recs_table içindeki rows listesine 'Location' bazlı erişim
        return JSONResponse({
            **sonuc,
            "auto_timestamp": data.get("timestamp", ""),
            "ahu_sayisi":     data.get("ahu_sayisi", 0),
            "oat":            data.get("oat", 20.0),
        })
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Dosya okuma hatası: {e}")


@app.post("/api/onay_ver")
async def onay_ver():
    """
    Analizi onayla: Excel dosyası oluştur ve indir.
    Renk kodlu: CRITICAL=kırmızı, WARNING=sarı, OPTIMAL=yeşil.
    Onay kaydı hvac_onay_log.json'a yazılır.
    """
    if not os.path.exists(AUTO_RESULT_FILE):
        raise HTTPException(status_code=404, detail="Analiz sonucu bulunamadı.")
    try:
        with open(AUTO_RESULT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)

        rows = data["sonuc"]["recs_table"]["rows"]
        ts   = datetime.datetime.fromisoformat(
                   data.get("timestamp", datetime.datetime.now().isoformat())
               ).strftime("%Y%m%d_%H%M")

        try:
            from openpyxl import Workbook
            from openpyxl.styles import Font, PatternFill, Alignment
        except ImportError:
            raise HTTPException(status_code=500, detail="openpyxl yüklü değil: pip install openpyxl")

        wb = Workbook()
        ws = wb.active
        ws.title = "HVAC Analiz"

        # S10: Meta satırı — raporun hangi motor/config ile üretildiği izlenebilir olsun
        import hashlib
        try:
            with open(_get_settings_file(), "rb") as _cf:
                _cfg_sha = hashlib.sha256(_cf.read()).hexdigest()[:8]
        except Exception:
            _cfg_sha = "????????"
        _oat_meta = next((r.get("OAT (°C)") for r in rows if r.get("OAT (°C)") not in (None, "")), "—")
        _eskalasyon_var = any("ESKALASYON" in str(r.get("Atlama Nedeni", "")) for r in rows)
        _sat_orta = f"{(CONFIG['SAT_COOLING_MIN'] + CONFIG['SAT_COOLING_MAX']) / 2:g}".replace(".", ",")
        _esk_gun = f"{CONFIG['SKIP_ESKALASYON_GUN']:g}"
        _meta_txt = (f"Motor v2.1-SAGLAM | Config: {_cfg_sha} | AHU hedef: dinamik(4-8, emiş−{_sat_orta}) "
                     f"| OAT: {_oat_meta} | Üretim: {ts}")
        if _eskalasyon_var:
            _meta_txt = f"⚠ {_esk_gun}+ GÜNDÜR ANALİZ DIŞI SANTRAL VAR — 'Analiz Dışı' sayfasına bakın! | " + _meta_txt
        _mc = ws.cell(row=1, column=1, value=_meta_txt)
        _mc.font = Font(bold=True, size=9, color=("9C0006" if _eskalasyon_var else "444444"))
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=20)

        headers = [
            "Mahal", "Tip", "Ekipman", "Aksiyon",
            "ΔT (°C)", "Hedef (°C)", "Sapma",
            "SAT Durum", "Önerilen SAT (°C)", "Skor", "Durum",
            "Kural", "Üfleme °C", "Emiş °C", "Set °C",
            "Soğutma V%", "Isıtma V%",
            "ΔT Kaynağı", "Onay", "Atlama Nedeni",   # S10 yeni sütunlar
        ]

        # Başlık satırı (2. satır — 1. satır meta)
        hdr_fill = PatternFill("solid", fgColor="012D75")
        hdr_font = Font(bold=True, color="FFFFFF", size=10)
        for ci, h in enumerate(headers, 1):
            cell = ws.cell(row=2, column=ci, value=h)
            cell.fill = hdr_fill
            cell.font = hdr_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.row_dimensions[2].height = 32

        # S10: ANALİZ DIŞI satırlar ayrı sayfaya — ana tabloda kaybolmaz, çöp ΔT yazılmaz
        _skip_rows = [r for r in rows
                      if str(r.get("Status", "")) in ("ANALIZ_DISI", "STANDBY", "MAINTENANCE")
                      or str(r.get("Rule", "")).startswith("SKIP")]
        _ana_rows = [r for r in rows if r not in _skip_rows]

        # Veri satırları — renk kodlaması
        sev_renk = {"CRITICAL": "FFCCCC", "WARNING": "FFF3CC", "OPTIMAL": "CCFFEE"}
        for ri, r in enumerate(_ana_rows, 3):
            sev  = str(r.get("Severity", ""))
            fill = PatternFill("solid", fgColor=sev_renk.get(sev, "FFFFFF"))
            vals = [
                r.get("Location", ""),
                r.get("Type", ""),
                r.get("Name", r.get("Asset", "")),
                r.get("Action", ""),
                r.get("ΔT (°C)", r.get("Su ΔT (°C)", "")),
                r.get("Target ΔT (°C)", ""),
                r.get("ΔT Dev (°C)", ""),   # S10: Sapma artık dolu (işaretli deviation)
                _durum_adi(r.get("SAT Status", "")),
                r.get("Recommended SAT (°C)", ""),
                r.get("Score", ""),
                _durum_adi(sev),
                _gorunen_kod(r.get("Rule", "")),
                r.get("SAT (°C)", r.get("Supply (°C)", "")),
                r.get("Return (°C)", ""),
                r.get("Set (°C)", ""),
                r.get("Cool Valve (%)", ""),
                r.get("Heat Valve (%)", ""),
                r.get("DT Source", ""),      # S10: ΔT Kaynağı (Hava / Su-Coil / boş=YOK)
                r.get("Onay", ""),           # S10: ön koşul onayı (3/3, 2/3)
                r.get("Atlama Nedeni", ""),
            ]
            for ci, val in enumerate(vals, 1):
                cell = ws.cell(row=ri, column=ci, value=val)
                cell.fill = fill

        # Sütun genişlikleri
        for ci, w in enumerate([10,8,14,22,8,10,8,14,16,7,10,16,10,10,8,10,10,14,7,18], 1):
            ws.column_dimensions[ws.cell(row=2, column=ci).column_letter].width = w
        ws.freeze_panes = "A3"

        # S10 / Not 3.4: "ANALİZ DIŞI" sayfası — atlanan santral kaybolmaz
        if _skip_rows:
            ws2 = wb.create_sheet("Analiz Dışı")
            _h2 = ["Mahal", "Ekipman", "Kural", "Atlama Nedeni", "Aksiyon", "Açıklama", "Onay"]
            for ci, h in enumerate(_h2, 1):
                c2 = ws2.cell(row=1, column=ci, value=h)
                c2.fill = hdr_fill
                c2.font = hdr_font
            for ri, r in enumerate(_skip_rows, 2):
                _esk = "ESKALASYON" in str(r.get("Atlama Nedeni", ""))
                f2 = PatternFill("solid", fgColor=("FFCCCC" if _esk or str(r.get("Severity")) == "CRITICAL" else "EEEEEE"))
                for ci, val in enumerate([
                    r.get("Location", ""), r.get("Name", ""), _gorunen_kod(r.get("Rule", "")),
                    r.get("Atlama Nedeni", ""), r.get("Action", ""), r.get("Reason", ""),
                    r.get("Onay", ""),
                ], 1):
                    c2 = ws2.cell(row=ri, column=ci, value=val)
                    c2.fill = f2
            for ci, w in enumerate([10, 14, 22, 22, 28, 60, 7], 1):
                ws2.column_dimensions[ws2.cell(row=1, column=ci).column_letter].width = w

        # Kaydet
        onay_klasor = yollar.yol("hvac_onaylanan", os.path.dirname(__file__))
        os.makedirs(onay_klasor, exist_ok=True)
        excel_dosya = f"hvac_analiz_{ts}_ONAYLANDI.xlsx"
        excel_yolu  = os.path.join(onay_klasor, excel_dosya)
        wb.save(excel_yolu)

        # Onay logu
        log_yolu = yollar.yol("hvac_onay_log.json", os.path.dirname(__file__))
        log_data = []
        if os.path.exists(log_yolu):
            try:
                with open(log_yolu) as f:
                    log_data = json.load(f)
            except Exception:
                pass
        log_data.append({
            "onay_zamani":   datetime.datetime.now().isoformat(),
            "analiz_zamani": data.get("timestamp", ""),
            "excel_dosya":   excel_dosya,
            "ahu_sayisi":    data.get("ahu_sayisi", 0),
        })
        with open(log_yolu, "w", encoding="utf-8") as f:
            json.dump(log_data, f, ensure_ascii=False, indent=2)

        logger.info("Onay verildi, Excel kaydedildi: %s", excel_dosya)

        from fastapi.responses import FileResponse
        return FileResponse(
            excel_yolu,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            filename=excel_dosya,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error("onay_ver hatası: %s", e)
        raise HTTPException(status_code=500, detail=f"Excel oluşturma hatası: {e}")


# Uygulamayı başlat
if __name__ == "__main__":
    import uvicorn
    
    print("=" * 60)
    print("HVAC Delta-T Oneri Motoru - Engine v2")
    print(f"Baslatiliyor...")
    print(f"API URL: http://localhost:{_PORT['mekanik_zeka']}")
    print(f"API Docs: http://localhost:{_PORT['mekanik_zeka']}/docs")
    print("=" * 60)

    uvicorn.run(
        app,
        host="127.0.0.1",   # watchdog ile aynı: yalnız bu PC (denetim F-05, 14.12.2026)
        port=_PORT["mekanik_zeka"],
        log_level="info"
    )
