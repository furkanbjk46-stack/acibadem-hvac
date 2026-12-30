# ahu_collector.py
# AHU BACnet nokta okuma + main_portal.py HVAC analiz motoru entegrasyonu
# Book2 formatındaki Excel'den üretilen JSON konfig kullanılır.
# Her 30 dakikada bir: BACnet oku → JSON satırları oluştur → /api/recommend_json POST → sonucu kaydet
# cloud_sync._heartbeat_loop tarafından çağrılır (veya bağımsız çalıştırılır).

import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)
import ameliyathane
import socket
import struct
import random
import time
import logging
import os
import json
import urllib.request
import urllib.error
from datetime import datetime
try:  # lokasyon anahtarı (sb_kimlik.py); yoksa ortak anahtar — bugünkü davranış
    from sb_kimlik import yetki as _sb_yetki
except Exception:
    def _sb_yetki(_k):
        return "Bearer " + _k

logger = logging.getLogger(__name__)

BASE_DIR          = os.path.dirname(os.path.abspath(__file__))
AHU_CONFIG_FILE   = yollar.yol("ahu_nokta_konfig.json", BASE_DIR)   # yalnız testler/simülasyon değiştirir
_AHU_CONFIG_OTOMATIK = AHU_CONFIG_FILE


def _nokta_dosyasi() -> str:
    """Geçerli BACnet nokta dosyası (ayar_yollari: iki kopyadan en son düzenlenen; 12.11.2026).
    AHU_CONFIG_FILE dışarıdan değiştirildiyse (simülasyon) o kullanılır."""
    if AHU_CONFIG_FILE != _AHU_CONFIG_OTOMATIK:
        return AHU_CONFIG_FILE
    try:
        import ayar_yollari
        return ayar_yollari.nokta_konfig_yolu(BASE_DIR)
    except Exception:            # yarım güncelleme: eski davranış
        return AHU_CONFIG_FILE
AHU_RESULTS_FILE  = yollar.yol("hvac_ahu_analiz_sonuclari.json", BASE_DIR)
AHU_TRIGGER_FILE  = yollar.yol("hvac_analiz_trigger.txt", BASE_DIR)
AHU_TASARIM_KAPASITE_FILE = yollar.yol("configs/ahu_tasarim_kapasiteleri.json", BASE_DIR)
AHU_TASARIM_ISITMA_KAPASITE_FILE = yollar.yol("configs/ahu_tasarim_isitma_kapasiteleri.json", BASE_DIR)
SETTINGS_FILE     = yollar.yol("configs/hvac_settings.json", BASE_DIR)
URETIM_TUKETIM_GECMIS_FILE = yollar.yol("configs/uretim_tuketim_gecmis.json", BASE_DIR)
GECMIS_MAKS_KAYIT = 1008  # 5 dk aralıkla ~3,5 gün; 2 sa aralıkla ~12 hafta
ANALIZ_PERIYOT_VARSAYILAN = 120


def _json_yaz(yol: str, veri, indent=None):
    """Dosyayı yanında hazırlayıp tek adımda yerine koyar: ekran ve agent yarım yazılmış dosya okumaz.
    (29.12.2026: /api/last_auto_analysis analiz yazılırken okunursa 500 veriyordu, RPR-2026-1223-001.)"""
    metin = json.dumps(veri, ensure_ascii=False, indent=indent)
    gecici = yol + ".tmp"
    with open(gecici, "w", encoding="utf-8") as f:
        f.write(metin)
    bitis = time.monotonic() + 5
    while time.monotonic() < bitis:
        try:
            os.replace(gecici, yol)
            return
        except PermissionError:          # Windows: dosya o anda okunuyor, birkaç milisaniyede bırakılır
            time.sleep(0.01)
    logger.warning("%s 5 saniyedir kullanımda, doğrudan yazılıyor", os.path.basename(yol))
    with open(yol, "w", encoding="utf-8") as f:
        f.write(metin)
    os.remove(gecici)


def json_oku(yol: str):
    """_json_yaz ile yazılan dosyayı okur. Dosya tam o anda yer değiştiriyorsa Windows birkaç milisaniye
    erişim vermez; en çok yarım saniye yeniden denenir, sonra hata çağırana gider."""
    bitis = time.monotonic() + 0.5
    while True:
        try:
            with open(yol, "r", encoding="utf-8") as f:
                return json.load(f)
        except (PermissionError, ValueError):
            if time.monotonic() >= bitis:
                raise
            time.sleep(0.01)


def analiz_periyot_dk(dosya: str = None) -> int:
    """Otomatik analiz sıklığı (dakika): Mekanik Zeka → Ayarlar, ANALIZ_PERIYOT_DK (5 ve katları).
    Ayar yoksa ya da bozuksa 120. cloud_sync ve mekanik_zeka_agent her turda buradan okur."""
    try:
        with open(dosya or SETTINGS_FILE, encoding="utf-8") as f:
            dk = float(json.load(f).get("ANALIZ_PERIYOT_DK", ANALIZ_PERIYOT_VARSAYILAN))
        return int(dk) if 5 <= dk <= 240 else ANALIZ_PERIYOT_VARSAYILAN
    except Exception:
        return ANALIZ_PERIYOT_VARSAYILAN
ENERGY_CSV_TAZELIK_ESIK_SAAT = 3  # bu süreden eski hedefli_enerji_verileri.csv için uyarı

# data_collector.py ile aynı Excel kaynağı — enerji/kolektör/chiller/kazan noktaları
_ENERGY_EXCEL_CONFIGS = yollar.yol("configs/hedefli_okuma_sablonu_2.xlsx", BASE_DIR)
_ENERGY_EXCEL_ROOT    = yollar.yol("hedefli_okuma_sablonu_2.xlsx", BASE_DIR)
ENERGY_EXCEL_FILE     = _ENERGY_EXCEL_CONFIGS if os.path.exists(_ENERGY_EXCEL_CONFIGS) else _ENERGY_EXCEL_ROOT

try:  # Mekanik Zeka portu: ayar/portlar.json (yoksa 8005)
    import portlar as _portlar
    MAIN_PORTAL_URL = "http://localhost:%d/api/recommend_json" % _portlar.mekanik_zeka(BASE_DIR)
except Exception:
    MAIN_PORTAL_URL = "http://localhost:8005/api/recommend_json"
BACNET_PORT       = 47808
# Nokta başına cevap bekleme (sn). 24.11.2026: 4 → 30 — bazı noktaların cevabı geç
# geliyor, 4 sn'de None sayılıp analiz hataya düşüyordu. Okuma sıralı: cevap vermeyen
# her nokta turu 30 sn uzatır; analiz bu yüzden kalp atışı döngüsünü bekletmeyen ayrı
# iş parçacığında, Ayarlar'daki sıklıkla çalışır (analiz_periyot_dk).
BACNET_TIMEOUT    = 30.0
PROP_PRESENT_VAL  = 85


# ================================================================
# NOKTA TİPİ TESPİTİ
# ================================================================

def _detect_point_type(point_name: str) -> str:
    """Nokta adından canonical key türet (main_portal.py HVACUtils uyumlu).
    Tanınmayan ad → boş string döner (çağıran atlar) — eskiden her bilinmeyen
    ad Return (emiş) sayılıyordu; start/basınç noktaları emiş sıcaklığı gibi
    analize sızıyordu (SAĞLAMLAŞTIRMA 2.3)."""
    pn = point_name.lower().strip()
    # Sıra önemli: önce daha spesifik kontroller
    if "start" in pn:                        # start/stop komut noktası (binary)
        return "Start/Stop"
    if ("bas" in pn and ("nc" in pn or "nç" in pn)) or "pressure" in pn:
        return "Basınç (Pa)"                 # kanal fark basıncı
    if pn.endswith(" set") or pn == "set":
        return "Set (°C)"
    if "fleme" in pn:                        # üfleme sıcaklığı
        return "SAT (°C)"
    if "so" in pn and "van" in pn:           # soğutma vanası
        return "Cool Valve (%)"
    if "van" in pn:                          # ısıtma vanası (soğutma zaten yakalandı)
        return "Heat Valve (%)"
    if "emi" in pn or "emü" in pn or "return" in pn or "dönü" in pn or "donu" in pn:
        return "Return (°C)"                 # emiş / dönüş sıcaklığı
    # Tanınmayan ad — Return varsaymak yerine uyar ve atla
    logger.warning("Tanınmayan nokta adı (atlandı): %s", point_name)
    return ""


def _ahu_adi(point_name: str) -> str:
    """Nokta adından AHU adını çıkar (ilk kelime, örn. 'Ahu-3')."""
    parts = point_name.strip().split()
    return parts[0] if parts else "Unknown"


# ================================================================
# KONFİGÜRASYON YÖNETİMİ
# ================================================================

def load_ahu_config() -> list:
    """Santral noktaları. Aynı dosyadaki ameliyathane noktaları buraya karışmaz (load_salon_config)."""
    return [n for n in _nokta_konfig() if not ameliyathane.salon_noktasi_mi(n)]


def load_salon_config() -> list:
    """Ameliyathane noktaları (Lokasyon Donanımı → Ameliyathane); girilmemişse boş."""
    return [n for n in _nokta_konfig() if ameliyathane.salon_noktasi_mi(n)]


def _nokta_konfig() -> list:
    """AHU nokta konfigürasyonunu JSON dosyasından yükle."""
    yol = _nokta_dosyasi()
    if not os.path.exists(yol):
        logger.warning("AHU konfig dosyası bulunamadı: %s", yol)
        logger.warning("Çalıştır: python ahu_collector.py --setup <Book2.xlsx>")
        return []
    with open(yol, "r", encoding="utf-8") as f:
        return json.load(f)


def build_config_from_excel(excel_path: str) -> list:
    """
    Book 2 formatındaki Excel'den AHU konfig JSON üret ve kaydet.
    Kolon yapısı: Gateway IP | Network (DNET) | MAC (DADR) | Device Instance ID
                  Object Type | Object Instance | Point Name | LOCATION (MAHAL)
    Bir kez çalıştır — sonuç ahu_nokta_konfig.json olarak saklanır.
    """
    try:
        import pandas as pd
    except ImportError:
        raise RuntimeError("pandas gerekli: pip install pandas openpyxl")

    df = pd.read_excel(excel_path)
    # Gateway IP ve DNET boşsa bir önceki satırdan doldur
    df["Gateway IP"]     = df["Gateway IP"].ffill()
    df["Network (DNET)"] = df["Network (DNET)"].ffill()
    df["MAC (DADR)"]     = df["MAC (DADR)"].ffill()

    config = []
    for _, row in df.iterrows():
        point_name = str(row.get("Point Name", "")).strip()
        if not point_name or point_name.lower() == "nan":
            continue
        try:
            _tip = _detect_point_type(point_name)
            if not _tip:
                continue  # tanınmayan nokta adı — uyarı loglandı, konfige eklenmez
            config.append({
                "ahu_adi":    _ahu_adi(point_name),
                "lokasyon":   str(row.get("LOCATION (MAHAL)", "MAS-1")).strip(),
                "nokta_tipi": _tip,
                "gateway_ip": str(row.get("Gateway IP", "")).strip(),
                "dnet":       int(float(row.get("Network (DNET)", 0))),
                "mac_hex":    str(row.get("MAC (DADR)", "0x01")).strip(),
                "obj_type":   int(float(row.get("Object Type", 0))),
                "obj_inst":   int(float(row.get("Object Instance", 0))),
            })
        except Exception as e:
            logger.warning("Satır atlandı (%s): %s", point_name, e)

    yol = _nokta_dosyasi()
    with open(yol, "w", encoding="utf-8") as f:
        json.dump(config, f, ensure_ascii=False, indent=2)

    logger.info("AHU konfig oluşturuldu: %d nokta → %s", len(config), yol)
    return config


def load_energy_config() -> list:
    """
    Kolektör/Chiller/Kazan nokta konfigürasyonunu data_collector.py'nin kullandığı
    aynı Excel dosyasından (hedefli_okuma_sablonu_2.xlsx) doğrudan oku.
    Ayrı bir JSON konfig dosyası tutulmaz — tek kaynak Excel'dir.
    """
    if not os.path.exists(ENERGY_EXCEL_FILE):
        logger.warning("Enerji Excel dosyası bulunamadı: %s", ENERGY_EXCEL_FILE)
        return []
    try:
        import pandas as pd
    except ImportError:
        logger.warning("pandas/openpyxl yüklü değil — enerji noktaları canlı okunamayacak")
        return []

    try:
        df = pd.read_excel(ENERGY_EXCEL_FILE)
        df["Gateway IP"]     = df["Gateway IP"].ffill()
        df["Network (DNET)"] = df["Network (DNET)"].ffill()
        df["MAC (DADR)"]     = df["MAC (DADR)"].ffill()
    except Exception as e:
        logger.warning("Enerji Excel okunamadı: %s", e)
        return []

    config = []
    for _, row in df.iterrows():
        point_name = str(row.get("Point Name", "")).strip()
        if not point_name or point_name.lower() == "nan":
            continue
        try:
            config.append({
                "point_name": point_name.upper(),
                "gateway_ip": str(row.get("Gateway IP", "")).strip(),
                "dnet":       int(float(row.get("Network (DNET)", 0))),
                "mac_hex":    str(row.get("MAC (DADR)", "0x01")).strip(),
                "obj_type":   int(float(row.get("Object Type", 0))),
                "obj_inst":   int(float(row.get("Object Instance", 0))),
            })
        except Exception as e:
            logger.warning("Enerji nokta satırı atlandı (%s): %s", point_name, e)

    return config


# ================================================================
# BACNET OKUMA (data_collector.py ile aynı yaklaşım)
# ================================================================

def _pack_length(packet: bytes) -> bytes:
    return packet[:2] + struct.pack(">H", len(packet)) + packet[4:]


def _build_read_property(obj_type: int, obj_inst: int, prop_id: int = PROP_PRESENT_VAL,
                          invoke_id: int = 1, dnet: int = None, dadr: bytes = None) -> bytes:
    bvlc = bytes([0x81, 0x0a, 0x00, 0x00])
    if dnet is not None and dadr is not None:
        npdu = struct.pack(">BBH B", 0x01, 0x20, dnet, len(dadr)) + dadr + b"\xff"
    else:
        npdu = bytes([0x01, 0x00])
    obj_id = (int(obj_type) << 22) | int(obj_inst)
    apdu  = bytes([0x00, 0x04, invoke_id & 0xFF, 0x0c])
    apdu += bytes([0x0c]) + struct.pack(">I", obj_id)
    apdu += bytes([0x19, prop_id])
    return _pack_length(bvlc + npdu + apdu)


def _parse_real_value(data: bytes):
    """BACnet ComplexACK yanıtından float değer çözümle. Hata varsa None döner."""
    try:
        for i in range(4, min(15, len(data))):
            pdu = data[i] & 0xF0
            if pdu in [0x50, 0x60, 0x70]:   # Error / Reject / Abort
                return None
            if pdu == 0x30:
                break
        prop_idx = data.find(b"\x19\x55")
        if prop_idx != -1:
            start = data.find(b"\x3e", prop_idx)
            end   = data.find(b"\x3f", start)
            payload = data[start+1:end] if (start != -1 and end != -1) else data[prop_idx+2:]
        else:
            start = data.rfind(b"\x3e")
            end   = data.rfind(b"\x3f")
            payload = data[start+1:end] if (start != -1 and end != -1) else data[-10:]
        if not payload:
            return None
        tag       = payload[0]
        tag_class = (tag & 0xF0) >> 4
        tag_len   = tag & 0x0F
        idx = 1
        if tag_len == 5:
            tag_len = payload[1] if len(payload) > 1 else 0
            idx = 2
        if tag_class == 4 and len(payload) >= idx + 4:   # REAL
            return round(struct.unpack(">f", payload[idx:idx+4])[0], 2)
        if tag_class == 1:                                # BOOLEAN
            return 1.0 if tag == 0x11 else 0.0
        if tag_class in [2, 9] and len(payload) >= idx + tag_len:  # UINT/ENUM
            return float(int.from_bytes(payload[idx:idx+tag_len], "big", signed=False))
        if tag_class == 3 and len(payload) >= idx + tag_len:       # SINT
            return float(int.from_bytes(payload[idx:idx+tag_len], "big", signed=True))
    except Exception:
        return None
    return None


def _bacnet_oku(gateway_ip: str, dnet: int, mac_hex: str,
                obj_type: int, obj_inst: int) -> float | None:
    """Tek BACnet noktasını oku. Hata / timeout → None."""
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind(("0.0.0.0", 0))
    sock.settimeout(BACNET_TIMEOUT)
    try:
        mac_str = str(mac_hex).replace("0x", "").replace(" ", "").strip()
        if len(mac_str) % 2 != 0:
            mac_str = "0" + mac_str
        mac_bytes = bytes.fromhex(mac_str)
        pkt = _build_read_property(
            obj_type, obj_inst,
            invoke_id=random.randint(1, 255),
            dnet=dnet, dadr=mac_bytes
        )
        sock.sendto(pkt, (gateway_ip, BACNET_PORT))
        data, _ = sock.recvfrom(1024)
        return _parse_real_value(data)
    except Exception:
        return None
    finally:
        sock.close()


# ================================================================
# VERİ OKUMA & FORMATLAMA
# ================================================================

# Nokta → art arda kaç turdur cevap vermiyor (süreç ömrü boyunca)
_BOS_TUR: dict = {}
TEKRAR_OKUMA_SURE = 120.0      # tekrar denemelerin toplam süre sınırı (sn)
TEKRAR_OKUMA_BOS_TUR = 3       # bu kadar turdur hiç okunamayan nokta tekrar denenmez (ölü nokta)


def _nokta_kimlik(nokta: dict) -> tuple:
    return (nokta["gateway_ip"], nokta["dnet"], nokta["mac_hex"], nokta["obj_type"], nokta["obj_inst"])


def _kacanlari_tekrar_oku(noktalar: list, sonuc_yaz) -> int:
    """Cevabı kaçan noktaları tur sonunda bir kez daha okur; kurtarılan sayısını döndürür.

    Sahada her turda başka birkaç nokta cevapsız kalıyordu (16.12.2026): santral o tur
    "okunamadı" görünüyor, bir sonrakinde düzeliyordu. Sürekli cevapsız nokta turu
    uzatmasın diye art arda TEKRAR_OKUMA_BOS_TUR turdan sonra tekrar denenmez."""
    kurtarilan, bitis = 0, time.monotonic() + TEKRAR_OKUMA_SURE
    for nokta in noktalar:
        kimlik = _nokta_kimlik(nokta)
        deger = None
        if _BOS_TUR.get(kimlik, 0) < TEKRAR_OKUMA_BOS_TUR and time.monotonic() < bitis:
            deger = _bacnet_oku(*kimlik)
        if deger is None:
            _BOS_TUR[kimlik] = _BOS_TUR.get(kimlik, 0) + 1
        else:
            _BOS_TUR.pop(kimlik, None)
            sonuc_yaz(nokta, deger)
            kurtarilan += 1
    if noktalar:
        logger.info("Cevapsız kalan %d noktadan %d tanesi tekrar okumada alındı", len(noktalar), kurtarilan)
    return kurtarilan


def ahu_verileri_oku(config: list) -> dict:
    """
    Tüm AHU noktalarını BACnet ile oku.
    Dönüş: {(ahu_adi, lokasyon): {"SAT (°C)": val, "Return (°C)": val, ...}}
    """
    sonuclar: dict = {}
    toplam = len(config)
    ok = 0
    kacan = []

    def _yaz(nokta, deger):
        # Sıcaklık noktalarında BACnet'ten 0.0 gelmesi sensör arızasına işaret eder
        # (0°C oda/üfleme sıcaklığı fiziksel olarak imkânsız). Vana değerleri için 0.0 geçerlidir.
        if deger == 0.0 and nokta["nokta_tipi"].endswith("°C)"):
            deger = None
        sonuclar[(nokta["ahu_adi"], nokta["lokasyon"])][nokta["nokta_tipi"]] = deger

    for i, nokta in enumerate(config):
        key = (nokta["ahu_adi"], nokta["lokasyon"])
        if key not in sonuclar:
            sonuclar[key] = {}
        deger = _bacnet_oku(
            nokta["gateway_ip"], nokta["dnet"], nokta["mac_hex"],
            nokta["obj_type"], nokta["obj_inst"]
        )
        _yaz(nokta, deger)
        if deger is None:
            kacan.append(nokta)
        else:
            _BOS_TUR.pop(_nokta_kimlik(nokta), None)
            ok += 1
        if (i + 1) % 50 == 0:
            logger.info("  BACnet ilerleme: %d/%d (başarılı: %d)", i+1, toplam, ok)

    ok += _kacanlari_tekrar_oku(kacan, _yaz)
    logger.info("BACnet okuma tamamlandı: %d/%d başarılı", ok, toplam)
    return sonuclar


def energy_verileri_oku(config: list) -> dict:
    """
    Kolektör/Chiller/Kazan noktalarını BACnet ile canlı oku.
    Dönüş: {"POINT_NAME": deger_veya_None}
    """
    sonuclar: dict = {}
    toplam = len(config)
    ok = 0
    kacan = []
    for nokta in config:
        deger = _bacnet_oku(
            nokta["gateway_ip"], nokta["dnet"], nokta["mac_hex"],
            nokta["obj_type"], nokta["obj_inst"]
        )
        sonuclar[nokta["point_name"]] = deger
        if deger is None:
            kacan.append(nokta)
        else:
            _BOS_TUR.pop(_nokta_kimlik(nokta), None)
            ok += 1
    ok += _kacanlari_tekrar_oku(kacan, lambda n, d: sonuclar.__setitem__(n["point_name"], d))

    logger.info("Enerji noktaları BACnet okuma tamamlandı: %d/%d başarılı", ok, toplam)
    return sonuclar


def _csv_tazelik_kontrol(csv_yolu: str = None, esik_saat: float = ENERGY_CSV_TAZELIK_ESIK_SAAT):
    """hedefli_enerji_verileri.csv'nin son satırının Timestamp'i çok eskiyse uyarı logla."""
    if csv_yolu is None:
        csv_yolu = yollar.yol("hedefli_enerji_verileri.csv", BASE_DIR)
    try:
        import csv as _csv
        son_ts = None
        with open(csv_yolu, "r", encoding="utf-8") as f:
            reader = _csv.DictReader(f)
            for row in reader:
                ts = row.get("Timestamp", "").strip()
                if ts:
                    son_ts = ts
        if not son_ts:
            return
        dt = datetime.strptime(son_ts, "%Y-%m-%d %H:%M:%S")
        fark_saat = (datetime.now() - dt).total_seconds() / 3600
        if fark_saat > esik_saat:
            logger.warning(
                "hedefli_enerji_verileri.csv %.1f saat eski (son okuma: %s) — "
                "fallback olarak kullanılacaksa kolektör/chiller/kazan verileri bayat olabilir",
                fark_saat, son_ts
            )
    except Exception as e:
        logger.warning("hedefli_enerji_verileri.csv tazelik kontrolü yapılamadı: %s", e)


def _enerji_nokta_csv_oku(point_name: str, csv_yolu: str = None) -> float | None:
    """hedefli_enerji_verileri.csv'den tek bir Point_Name değerini okur. Yoksa None."""
    if csv_yolu is None:
        csv_yolu = yollar.yol("hedefli_enerji_verileri.csv", BASE_DIR)
    try:
        import csv as _csv
        with open(csv_yolu, "r", encoding="utf-8") as f:
            reader = _csv.DictReader(f)
            for row in reader:
                pn = str(row.get("Point_Name", "")).strip().upper()
                if pn == point_name.upper():
                    try:
                        return float(row.get("Value", ""))
                    except (ValueError, TypeError):
                        pass
    except Exception as e:
        logger.warning("%s okunamadı: %s", point_name, e)
    return None


def sogutma_outlet_oku(enerji_verileri: dict = None, csv_yolu: str = None) -> float | None:
    """
    MAS-1 ve MAS-2 soğutma sıcaklıklarının ortalamasını döndür.
    Önce canlı BACnet (enerji_verileri), yoksa hedefli_enerji_verileri.csv. Veri yoksa None.
    """
    # Hatların soğutma noktaları: ayar/bacnet_esleme.json (Maslak: MAS-1 / MAS-2 SOGUTMA SICAKLIK)
    import bacnet_esleme
    noktalar = tuple(bacnet_esleme.nokta_adlari("sogutma", BASE_DIR))
    degerler = []
    for pn in noktalar:
        val = None
        if enerji_verileri:
            val = enerji_verileri.get(pn)
        if val is None:
            val = _enerji_nokta_csv_oku(pn, csv_yolu)
        if val is not None:
            degerler.append(val)
    if degerler:
        ort = round(sum(degerler) / len(degerler), 2)
        logger.debug("Soğutma Outlet ortalaması: %.2f°C (%d nokta)", ort, len(degerler))
        return ort
    return None


def isitma_outlet_oku(enerji_verileri: dict = None, csv_yolu: str = None) -> float | None:
    """
    MAS-1 ve MAS-2 ısıtma sıcaklıklarının (ısıtma kolektör gidiş) ortalamasını döndür.
    Önce canlı BACnet (enerji_verileri), yoksa hedefli_enerji_verileri.csv. Veri yoksa None.
    """
    # Hatların ısıtma noktaları: ayar/bacnet_esleme.json (Maslak: MAS-1 / MAS-2 ISITMA SICAKLIK)
    import bacnet_esleme
    noktalar = tuple(bacnet_esleme.nokta_adlari("isitma", BASE_DIR))
    degerler = []
    for pn in noktalar:
        val = None
        if enerji_verileri:
            val = enerji_verileri.get(pn)
        if val is None:
            val = _enerji_nokta_csv_oku(pn, csv_yolu)
        if val is not None:
            degerler.append(val)
    if degerler:
        ort = round(sum(degerler) / len(degerler), 2)
        logger.debug("Isıtma Outlet ortalaması: %.2f°C (%d nokta)", ort, len(degerler))
        return ort
    return None


def isitma_donus_oku(enerji_verileri: dict = None, csv_yolu: str = None) -> float | None:
    """
    Ortak kolektör ısıtma dönüş sıcaklığını (KOLLEKTOR ISITMA DONUS SICAKLIK) döndür.
    Önce canlı BACnet (enerji_verileri), yoksa hedefli_enerji_verileri.csv. Veri yoksa None.
    """
    pn = "KOLLEKTOR ISITMA DONUS SICAKLIK"
    if enerji_verileri and enerji_verileri.get(pn) is not None:
        return enerji_verileri[pn]
    return _enerji_nokta_csv_oku(pn, csv_yolu)


def kollektor_donus_oku(enerji_verileri: dict = None, csv_yolu: str = None) -> float | None:
    """
    Ortak kolektör soğutma dönüş sıcaklığını (KOLLEKTOR DONUS SICAKLIK) döndür.
    Önce canlı BACnet (enerji_verileri), yoksa hedefli_enerji_verileri.csv. Veri yoksa None.
    """
    adlar = ("KOLLEKTOR SOGUTMA DONUS SICAKLIK", "KOLLEKTOR DONUS SICAKLIK")
    if enerji_verileri:
        for pn in adlar:
            if enerji_verileri.get(pn) is not None:
                return enerji_verileri[pn]
    for pn in adlar:
        val = _enerji_nokta_csv_oku(pn, csv_yolu)
        if val is not None:
            return val
    return None


def _nokta_oku(point_name: str, enerji_verileri: dict = None, csv_yolu: str = None) -> float | None:
    """
    Tek bir nokta değerini döndür (CH-x / KAZAN-x DURUM/INLET/OUTLET vb.).
    Önce canlı BACnet (enerji_verileri), yoksa hedefli_enerji_verileri.csv. Yoksa None.
    """
    if enerji_verileri:
        val = enerji_verileri.get(point_name.upper())
        if val is not None:
            return val
    return _enerji_nokta_csv_oku(point_name, csv_yolu)


def ek_ekipman_satirlari_olustur(outlet: float | None, inlet: float | None,
                                  outlet_heat: float | None, inlet_heat: float | None,
                                  lokasyon: str = "MAS-1", enerji_verileri: dict = None) -> list:
    """
    AHU dışındaki merkezi ekipmanlar için analiz satırları:
    - Chiller        : soğutma kolektör gidiş/dönüş (TARGET_DT_CHILLER ~5°C)
    - Isıtma Kolektörü: ısıtma kolektör gidiş/dönüş (TARGET_DT_COLLECTOR ~10°C)
    - Kazan-1/2/3    : kendi INLET/OUTLET noktaları (TARGET_DT_HEAT_EXCHANGER ~10°C)
    """
    rows = []

    from kural_tanimlari import SABIT
    CALISMA_DT_ESIGI = SABIT["CIHAZ_CALISMA_DT"]  # °C — bu değerin altındaki ΔT, cihaz çalışmıyor demektir

    # CH-1..5 chiller'ları — kendi DURUM BILGISI ve INLET/OUTLET noktalarıyla
    CH_OUTLET_ADLARI = {
        1: "CH-1 OUTLET CIKIS SICAKLIK",
        2: "CH-2 OUTLET SICAKLIK",
        3: "CH-3 OUTLET SICAKLIK",
        4: "CH-4 OUTLET SICAKLIK",
        5: "CH-5 OUTLET CIKIS SICAKLIK",
    }
    for n in (1, 2, 3, 4, 5):
        durum = _nokta_oku(f"CH-{n} DURUM BILGISI", enerji_verileri)
        if durum is not None and durum == 0:
            logger.info("CH-%d kapalı (DURUM=0) — analiz atlandı", n)
            continue

        c_inlet = _nokta_oku(f"CH-{n} INLET SICAKLIK", enerji_verileri)
        c_outlet = _nokta_oku(CH_OUTLET_ADLARI[n], enerji_verileri)
        if c_inlet is not None and c_outlet is not None:
            if abs(c_outlet - c_inlet) < CALISMA_DT_ESIGI:
                logger.info("CH-%d ΔT≈0 — çalışmıyor, analiz atlandı", n)
                continue
            row = {
                "Name": f"CH-{n}", "Location": lokasyon, "Type": "Chiller",
                "Inlet (°C)": c_inlet, "Outlet (°C)": c_outlet,
            }
            yuzde = _nokta_oku(f"CH-{n} CALISMA YUZDELIK", enerji_verileri)
            if yuzde is not None:
                row["Calisma Yuzdelik (%)"] = yuzde
            ic_set = _nokta_oku(f"CH-{n} IC SET", enerji_verileri)
            if ic_set is not None:
                row["Set (°C)"] = ic_set
            rows.append(row)

    # Üç kazanın durumu da okunabiliyor ve hepsi KAPALI ise kollektör ΔT'si soğuma
    # artığıdır (sahte BAND_LOW). Durum bilinmiyorsa eski davranış korunur.
    _kazan_durum = [_nokta_oku(f"KAZAN-{n} DURUM BILGISI", enerji_verileri) for n in (1, 2, 3)]
    _kazanlar_kapali = all(d is not None and d == 0 for d in _kazan_durum)
    if _kazanlar_kapali:
        logger.info("Tüm kazanlar kapalı — ısıtma kollektörü analiz dışı")
    if (not _kazanlar_kapali and outlet_heat is not None and inlet_heat is not None
            and abs(outlet_heat - inlet_heat) >= CALISMA_DT_ESIGI):
        rows.append({
            "Name": "Isitma Kollektoru", "Location": lokasyon, "Type": "Collector",
            "Inlet (°C)": inlet_heat, "Outlet (°C)": outlet_heat,
        })

    for n in (1, 2, 3):
        durum = _nokta_oku(f"KAZAN-{n} DURUM BILGISI", enerji_verileri)
        if durum is not None and durum == 0:
            logger.info("Kazan-%d kapalı (DURUM=0) — analiz atlandı", n)
            continue

        k_inlet = _nokta_oku(f"KAZAN-{n} INLET", enerji_verileri)
        k_outlet = _nokta_oku(f"KAZAN-{n} OUTLET", enerji_verileri)
        if k_inlet is not None and k_outlet is not None:
            if abs(k_outlet - k_inlet) < CALISMA_DT_ESIGI:
                logger.info("Kazan-%d ΔT≈0 — çalışmıyor, analiz atlandı", n)
                continue
            rows.append({
                "Name": f"Kazan-{n}", "Location": lokasyon, "Type": "Heat Exchanger",
                "Inlet (°C)": k_inlet, "Outlet (°C)": k_outlet,
            })

    return rows


def chiller_uretim_hesapla(enerji_verileri: dict = None) -> dict:
    """
    Çalışan chiller'ların yük yüzdesine (CH-n CALISMA YUZDELIK) ve Sistem
    Ayarları'ndaki birim kapasiteye (chiller_birim_kw) göre gerçek üretilen
    soğutma kW'ını hesaplar. Debi ölçümü olmadığı için bu, su ΔT'sinden değil
    chiller'ın kendi bildirdiği yük yüzdesinden türetilir.

    fcu_kapasite_kw, Sistem Ayarları'ndaki FCU filosunun (fcu_adedi x
    fcu_birim_kw_ortalama x fcu_esanjor_diversity) tüketim/dağıtım tarafındaki
    teorik kapasitesidir — bilgi amaçlıdır, üretim değerini sınırlamaz
    (üretim tamamen chiller tarafına ait bir değer).
    Dönen: {"uretilen_kw": float, "calisan_adet": int, "ortalama_yuzde": float|None,
            "fcu_kapasite_kw": float}
    """
    try:
        chiller_fcu_dosya = yollar.yol("configs/chiller_fcu_ayarlari.json", BASE_DIR)
        with open(chiller_fcu_dosya, "r", encoding="utf-8") as f:
            ayarlar = json.load(f)
        birim_kw = float(ayarlar.get("chiller_birim_kw", 0))
        chiller_adedi = int(ayarlar.get("chiller_adedi", 5))
        fcu_adedi = float(ayarlar.get("fcu_adedi", 0))
        fcu_birim_kw = float(ayarlar.get("fcu_birim_kw_ortalama", 0))
        fcu_diversity = float(ayarlar.get("fcu_esanjor_diversity", 1.0))
    except Exception:
        birim_kw = 0
        chiller_adedi = 5
        fcu_adedi = 0
        fcu_birim_kw = 0
        fcu_diversity = 1.0

    fcu_kapasite_kw = fcu_adedi * fcu_birim_kw * fcu_diversity

    uretilen_kw = 0.0
    calisan_adet = 0
    yuzdeler = []

    # BACnet şablonunda CH-1..CH-5 tanımlı — lokasyondaki gerçek chiller adedi
    # (Sistem Ayarları'ndan) bu üst sınırı aşamaz
    for n in range(1, min(chiller_adedi, 5) + 1):
        durum = _nokta_oku(f"CH-{n} DURUM BILGISI", enerji_verileri)
        if durum is not None and durum == 0:
            continue
        yuzde = _nokta_oku(f"CH-{n} CALISMA YUZDELIK", enerji_verileri)
        if yuzde is None:
            continue
        calisan_adet += 1
        yuzdeler.append(yuzde)
        uretilen_kw += birim_kw * (yuzde / 100.0)

    ortalama_yuzde = sum(yuzdeler) / len(yuzdeler) if yuzdeler else None
    return {
        "uretilen_kw": round(uretilen_kw, 1),
        "calisan_adet": calisan_adet,
        "ortalama_yuzde": round(ortalama_yuzde, 1) if ortalama_yuzde is not None else None,
        "fcu_kapasite_kw": round(fcu_kapasite_kw, 1),
    }


def _kazan_tasarim_dt() -> float:
    """
    Kazan tasarım ΔT'si TEK KAYNAKTAN gelir: kural motorunun
    TARGET_DT_HEAT_EXCHANGER ayarı (configs/hvac_settings.json). Ayrıca bir
    "kazan tasarım ΔT" ayarı AÇILMADI — aynı eşiğin iki yerde durması
    kaçınılmaz olarak ayrışmaya götürüyor.
    """
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            return float(json.load(f).get("TARGET_DT_HEAT_EXCHANGER", 10.0))
    except Exception:
        return 8.0


def kazan_uretim_hesapla(enerji_verileri: dict = None) -> dict:
    """
    Çalışan kazanların ürettiği ısıtma kW'ını hesaplar.

    ── GEÇİCİ YÖNTEM (ÖNEMLİ) ────────────────────────────────────────────────
    Kazanlarda chiller'ın "CH-n CALISMA YUZDELIK" noktasının KARŞILIĞI YOK;
    BACnet şablonunda kazan için yalnızca DURUM BILGISI / INLET / OUTLET var.
    Bu yüzden yük oranı kazanın kendi su ΔT'sinden türetilir:

        oran = kazan ΔT / tasarım ΔT          (debi SABİT varsayımı, tavan 1.0)

    Sahada kazanlara yüzdelik modülasyon noktası eklendiğinde ("KAZAN-n
    CALISMA YUZDELIK") hesap kendiliğinden ona geçer: nokta okunabiliyorsa ΔT
    yerine yüzde kullanılır ve chiller tarafıyla bire bir aynı mantık olur.
    Ekrandaki not da yöntemi yazar — kullanıcı neyi gördüğünü bilsin.

    Dönen: {"uretilen_kw", "calisan_adet", "ortalama_yuk_pct", "yontem",
            "kazan_birim_kw", "tasarim_dt"}
    yontem: "yuzde"    → saha noktası var, gerçek modülasyon
            "dt"       → ΔT'den tahmin (bugünkü durum)
            "kapasite" → kazan açık ama ΔT okunamadı, tam kapasite sayıldı
            None       → çalışan kazan yok
    En kaba yöntem kazanır: biri "kapasite" ise sonuç "kapasite" döner.
    """
    try:
        kazan_dosya = yollar.yol("configs/chiller_fcu_ayarlari.json", BASE_DIR)
        with open(kazan_dosya, "r", encoding="utf-8") as f:
            ayarlar = json.load(f)
        birim_kw = float(ayarlar.get("kazan_birim_kw", 0))
        kazan_adedi = int(ayarlar.get("kazan_adedi", 3))
    except Exception:
        birim_kw = 0
        kazan_adedi = 3

    tasarim_dt = _kazan_tasarim_dt()
    if tasarim_dt <= 0:
        tasarim_dt = 8.0

    uretilen_kw = 0.0
    calisan_adet = 0
    oranlar = []
    yontemler = []

    # BACnet şablonunda KAZAN-1..3 tanımlı — ayarlardaki adet bu sınırı aşamaz
    for n in range(1, min(kazan_adedi, 3) + 1):
        durum = _nokta_oku(f"KAZAN-{n} DURUM BILGISI", enerji_verileri)
        if durum is not None and durum == 0:
            continue

        oran = None
        # 1) İleride eklenecek saha noktası: varsa her şeyin üstünde
        yuzde = _nokta_oku(f"KAZAN-{n} CALISMA YUZDELIK", enerji_verileri)
        if yuzde is not None:
            oran = max(0.0, yuzde / 100.0)
            yontem = "yuzde"
        else:
            # 2) Bugünkü yöntem: kazanın kendi ΔT'si
            k_inlet = _nokta_oku(f"KAZAN-{n} INLET", enerji_verileri)
            k_outlet = _nokta_oku(f"KAZAN-{n} OUTLET", enerji_verileri)
            if k_inlet is not None and k_outlet is not None:
                dt = abs(k_outlet - k_inlet)
                if dt < 0.5:
                    # ΔT≈0 → kazan fiilen ısıtmıyor (ek_ekipman_satirlari_olustur
                    # da aynı eşikle bu kazanı analiz dışı bırakıyor)
                    continue
                oran = min(dt / tasarim_dt, 1.0)
                yontem = "dt"
            elif durum is not None and durum != 0:
                # 3) Kazan açık diyor ama sıcaklık okunamıyor: üretimi gizlemek
                #    yerine tam kapasite sayılır ve yöntem bunu söyler
                oran = 1.0
                yontem = "kapasite"

        if oran is None:
            continue

        calisan_adet += 1
        oranlar.append(oran)
        yontemler.append(yontem)
        uretilen_kw += birim_kw * oran

    if "kapasite" in yontemler:
        yontem_sonuc = "kapasite"
    elif "dt" in yontemler:
        yontem_sonuc = "dt"
    elif "yuzde" in yontemler:
        yontem_sonuc = "yuzde"
    else:
        yontem_sonuc = None

    ortalama = sum(oranlar) / len(oranlar) * 100 if oranlar else None
    return {
        "uretilen_kw": round(uretilen_kw, 1),
        "calisan_adet": calisan_adet,
        "ortalama_yuk_pct": round(ortalama, 1) if ortalama is not None else None,
        "yontem": yontem_sonuc,
        "kazan_birim_kw": birim_kw,
        "tasarim_dt": tasarim_dt,
    }


def _ahu_talep_hesapla(rows: list, kapasite_dosya: str, vana_alani: str) -> float:
    """
    AHU vana açıklığı (%) × tasarım kapasitesi (kW) toplamı.
    Soğutma ve ısıtma talebi AYNI formülü kullanır — iki ayrı kopya yazılmadı,
    yalnızca kapasite dosyası ve vana alanı değişir.
    """
    try:
        with open(kapasite_dosya, "r", encoding="utf-8") as f:
            kapasiteler = json.load(f)
    except Exception:
        kapasiteler = {}

    talep_kw = 0.0
    for r in rows:
        if (r.get("Type") or "AHU").upper() != "AHU":
            continue
        v = r.get(vana_alani)
        if v is None or v <= 0:
            continue
        qt = (kapasiteler.get(r.get("Location", "")) or {}).get(r.get("Name", ""))
        if qt is None:
            continue
        talep_kw += qt * (v / 100.0)

    return round(talep_kw, 1)


def talep_hesapla(rows: list) -> float:
    """
    AHU'ların soğutma vana açıklığı (%) ve Sistem Ayarları'ndaki tasarım
    kapasitelerine (ahu_tasarim_kapasiteleri.json) göre talep edilen soğutma
    kW'ını hesaplar (frontend'deki updateTalepUretimKw ile aynı mantık).
    FCU filosu, chiller -> kolektör -> FCU hiyerarşisinde üretilen soğutmayı
    tüketen taraf olduğu için talebe ayrıca eklenmez/tavan olarak kullanılmaz
    (çift sayım olur) — fcu_kapasite_kw sadece bilgi amaçlı ayrı tutulur.
    """
    return _ahu_talep_hesapla(rows, AHU_TASARIM_KAPASITE_FILE, "Cool Valve (%)")


def talep_isitma_hesapla(rows: list) -> float:
    """
    AHU'ların ısıtma vana açıklığı (%) ve tasarım ısıtma kapasitelerine
    (ahu_tasarim_isitma_kapasiteleri.json) göre talep edilen ısıtma kW'ı.

    Bu değer YALNIZCA AHU talebidir. Kazanlar ayrıca FCU ısıtma serpantinlerini,
    kar eritme hattını ve kullanım sıcak suyunu da besliyor; bunların vana/debi
    ölçümü olmadığı için talebe eklenemez. Dolayısıyla ısıtmada üretimin
    talepten büyük çıkması yapısaldır, tek başına "boşa üretim" demek değildir.
    """
    return _ahu_talep_hesapla(rows, AHU_TASARIM_ISITMA_KAPASITE_FILE, "Heat Valve (%)")


def gecmis_kaydet(uretilen_kw: float, talep_kw: float,
                  isitma_uretilen_kw: float = None, isitma_talep_kw: float = None) -> None:
    """Üretilen/talep edilen kW'ı zaman damgasıyla geçmiş dosyasına ekler (canlı grafik için).

    Isıtma alanları SONRADAN eklendi: eski kayıtlarda yok. Grafik tarafı bu
    yüzden eksik alanı 0 değil null saymalı — yoksa ısıtma eğrisi geçmişin
    tamamında tabana yapışır ve veri yokluğu "üretim yok" gibi okunur.
    """
    try:
        os.makedirs(os.path.dirname(URETIM_TUKETIM_GECMIS_FILE), exist_ok=True)
        try:
            with open(URETIM_TUKETIM_GECMIS_FILE, "r", encoding="utf-8") as f:
                gecmis = json.load(f)
        except Exception:
            gecmis = []

        kayit = {
            "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "uretilen_kw": uretilen_kw,
            "talep_kw": talep_kw,
        }
        if isitma_uretilen_kw is not None:
            kayit["isitma_uretilen_kw"] = isitma_uretilen_kw
        if isitma_talep_kw is not None:
            kayit["isitma_talep_kw"] = isitma_talep_kw
        gecmis.append(kayit)
        gecmis = gecmis[-GECMIS_MAKS_KAYIT:]

        _json_yaz(URETIM_TUKETIM_GECMIS_FILE, gecmis)
    except Exception as e:
        logger.error("Üretim/tüketim geçmişi kaydedilemedi: %s", e)


def _ahu_row_olustur(ahu_adi: str, lokasyon: str, veriler: dict,
                     outlet: float | None = None, inlet: float | None = None,
                     outlet_heat: float | None = None, inlet_heat: float | None = None) -> dict:
    """
    AHU verisini /api/recommend_json formatına dönüştür.
    - Room    = emiş sıcaklığı (Return ile aynı)
    - Outlet/Inlet (soğutma) = MAS-1/MAS-2 soğutma gidiş ortalaması / kolektör soğutma dönüş
    - Outlet/Inlet (ısıtma)  = MAS-1/MAS-2 ısıtma gidiş ortalaması / kolektör ısıtma dönüş

    Hangi çiftin kullanılacağı AHU'nun Heat Valve / Cool Valve açıklığına göre
    seçilir: Heat Valve > Cool Valve ise ısıtma kolektör çifti, aksi halde
    soğutma kolektör çifti atanır.
    """
    row: dict = {
        "Name":     ahu_adi,
        "Location": lokasyon,
        "Type":     "AHU",
    }

    # BACnet'ten okunan değerler (Start/Stop ve Basınç: ön koşul kapısı için — SAĞLAMLAŞTIRMA F1)
    for alan in ["SAT (°C)", "Return (°C)", "Cool Valve (%)", "Heat Valve (%)", "Set (°C)",
                 "Start/Stop", "Basınç (Pa)"]:
        if veriler.get(alan) is not None:
            row[alan] = veriler[alan]

    # Room = emiş (Return) ile aynı
    if veriler.get("Return (°C)") is not None:
        row["Room (°C)"] = veriler["Return (°C)"]

    # AHU modu: Heat Valve > Cool Valve ise ısıtma kolektör çiftini kullan
    cool_valve = veriler.get("Cool Valve (%)") or 0
    heat_valve = veriler.get("Heat Valve (%)") or 0
    if heat_valve > cool_valve and inlet_heat is not None and outlet_heat is not None:
        row["Inlet (°C)"] = inlet_heat
        row["Outlet (°C)"] = outlet_heat
    else:
        if inlet is not None:
            row["Inlet (°C)"] = inlet
        if outlet is not None:
            row["Outlet (°C)"] = outlet

    return row


# ================================================================
# OAT (DIŞ HAVA) — Open-Meteo'dan anlık sıcaklık
# ================================================================

def _oat_yedek(enerji_verileri: dict = None) -> tuple[float, str]:
    """İnternet yokken dış hava (11.11.2026, Maslak). Eskiden 20 °C varsayılıyordu: dışarısı
    10 °C iken analiz ısıtma/soğutma kararını yanlış sıcaklıkla veriyordu.

    Sıra: canlı BACnet dış hava sensörü → Synapse'teki bugünün günlük ortalaması
    (merkez hava besleyici) → 07:05 BACnet okuması (hedefli_enerji_verileri.csv) → 20 °C.
    """
    v = (enerji_verileri or {}).get("DIS HAVA")
    if isinstance(v, (int, float)) and -40 < v < 60:
        return float(v), "BACnet dış hava sensörü (canlı)"
    try:
        import hava_durumu
        bugun = datetime.now().strftime("%Y-%m-%d")
        g = hava_durumu._synapse_hava(bugun, bugun, tahmin=False).get(bugun) or {}
        if g.get("Hava_Sicaklik_Ort_C") is not None:
            return float(g["Hava_Sicaklik_Ort_C"]), "Synapse günlük ortalama"
    except Exception as e:
        logger.debug("Synapse dış hava okunamadı: %s", e)
    v = _enerji_nokta_csv_oku("DIS HAVA")
    if v is not None and -40 < v < 60:
        return float(v), "BACnet 07:05 okuması"
    return 20.0, "varsayılan"


def _oat_cek(lat: float | None = None, lon: float | None = None, enerji_verileri: dict = None) -> float:
    """Open-Meteo'dan anlık dış hava sıcaklığını çek. Hata → _oat_yedek (sensör / Synapse / 20).

    Koordinat verilmezse lokasyonun kendi profilinden okunur
    (configs/lokasyon_profili.json — oto_set ile AYNI kaynak). Önceden
    İstanbul koordinatı gömülüydü; farklı şehirdeki bir hastanede analiz
    yanlış dış hava ile çalışırdı.
    """
    if lat is None or lon is None:
        try:
            from oto_set import konum_oku
            _k = konum_oku()
            lat, lon = _k["enlem"], _k["boylam"]
        except Exception:
            lat, lon = 41.0082, 28.9784
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast"
            f"?latitude={lat}&longitude={lon}"
            f"&current=temperature_2m&forecast_days=1"
        )
        with urllib.request.urlopen(url, timeout=8) as r:
            data = json.loads(r.read().decode())
        return float(data["current"]["temperature_2m"])
    except Exception as e:
        deger, kaynak = _oat_yedek(enerji_verileri)
        logger.warning("OAT internetten çekilemedi: %s — %s kullanıldı: %.1f°C", e, kaynak, deger)
        return deger


# ================================================================
# ANALİZ API ENTEGRASYONU
# ================================================================

def salon_satirlari_oku() -> list:
    """Ameliyathane salonlarını okuyup analiz isteği satırlarına çevirir. Salon girilmemişse boş; burada çıkan
    hiçbir hata santral analizini durdurmaz."""
    try:
        noktalar = load_salon_config()
        if not noktalar:
            return []
        okunan = ameliyathane.oku(noktalar, lambda *a: _bacnet_oku(*a))
        ameliyathane.okuma_kaydet(okunan, BASE_DIR)
        return ameliyathane.istek_satirlari(okunan, ameliyathane.salonlar(BASE_DIR))
    except Exception as e:
        logger.error("Ameliyathane okuması yapılamadı: %s", e)
        return []


def analiz_gonder(rows: list, oat: float = 20.0, chiller_load_percent: float | None = None) -> dict | None:
    """
    main_portal.py /api/recommend_json endpoint'ine POST et.
    Başarısız → None.
    """
    body = {
        "rows":   rows,
        "oat":    str(oat),
        "engine": "v2",
    }
    if chiller_load_percent is not None:
        body["chiller_load_percent"] = str(chiller_load_percent)
    payload = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(
        MAIN_PORTAL_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as e:
        logger.error("HVAC analiz API hatası: %s", e)
        return None


def bacnet_okuma_csv_kaydet(veriler: dict, zaman_damgasi: str) -> str:
    """
    Ham BACnet okuma sonuçlarını CSV'ye yaz.
    Format: Timestamp, AHU_Adi, Lokasyon, Nokta_Tipi, Deger, Durum
    Dönüş: Kaydedilen dosya adı
    """
    import csv as _csv
    klasor = yollar.yol("ahu_okuma_gecmis", BASE_DIR)
    os.makedirs(klasor, exist_ok=True)
    dosya_adi = f"ahu_bacnet_{zaman_damgasi}.csv"
    tam_yol   = os.path.join(klasor, dosya_adi)

    with open(tam_yol, "w", newline="", encoding="utf-8") as f:
        yazar = _csv.writer(f)
        yazar.writerow(["Timestamp", "AHU_Adi", "Lokasyon", "Nokta_Tipi", "Deger", "Durum"])
        for (ahu_adi, lokasyon), noktalar in sorted(veriler.items()):
            for nokta_tipi, deger in noktalar.items():
                durum = "OK" if deger is not None else "Zaman Asimi"
                yazar.writerow([
                    zaman_damgasi.replace("_", " "),
                    ahu_adi, lokasyon, nokta_tipi,
                    round(deger, 2) if deger is not None else "",
                    durum
                ])

    logger.info("BACnet okuma CSV kaydedildi → %s (%d AHU)", tam_yol, len(veriler))
    return dosya_adi


def analiz_detay_csv_kaydet(results: list, zaman_damgasi: str) -> str:
    """
    Analiz sonuçlarını personel için detaylı CSV'ye yaz (web arayüzündeki tablo ile aynı).
    Dönüş: Kaydedilen dosya adı
    """
    import csv as _csv
    klasor = yollar.yol("ahu_analiz_gecmis", BASE_DIR)
    os.makedirs(klasor, exist_ok=True)
    dosya_adi = f"hvac_analysis_{zaman_damgasi}.csv"
    tam_yol   = os.path.join(klasor, dosya_adi)

    # Web arayüzündeki tabloyla birebir aynı sütunlar
    sutunlar = [
        "Mahal", "Tip", "Ekipman", "Aksiyon",
        "Delta_T_C", "Hedef_C", "Sapma",
        "SAT_Durum", "Onerilen_SAT_C",
        "Skor", "Durum", "Siddет",
        "Yaklasim_Giris", "Yaklasim_Donus",
        "Kural", "Talimat_Baslik",
        "Ufleme_SAT_C", "Emis_C", "Set_C",
        "Sogutma_Vana_Yuzde", "Isitma_Vana_Yuzde",
    ]

    with open(tam_yol, "w", newline="", encoding="utf-8") as f:
        yazar = _csv.DictWriter(f, fieldnames=sutunlar, extrasaction="ignore")
        yazar.writeheader()
        for r in results:
            yazar.writerow({
                "Mahal":              r.get("Location", ""),
                "Tip":                r.get("Type", ""),
                "Ekipman":            r.get("Name", r.get("Asset", "")),
                "Aksiyon":            r.get("Action", ""),
                "Delta_T_C":          r.get("ΔT (°C)", r.get("Su ΔT (°C)", "")),
                "Hedef_C":            r.get("Target ΔT (°C)", r.get("Hedef", "")),
                "Sapma":              r.get("Departure", r.get("Sapma", "")),
                "SAT_Durum":          r.get("SAT Status", r.get("SAT Durum", "")),
                "Onerilen_SAT_C":     r.get("Recommended SAT (°C)", ""),
                "Skor":               r.get("Score", ""),
                "Durum":              r.get("Status", ""),
                "Siddет":             r.get("Severity", ""),
                "Yaklasim_Giris":     r.get("Approach Gidis", r.get("Approach Supply", "")),
                "Yaklasim_Donus":     r.get("Approach Donus", r.get("Approach Return", "")),
                "Kural":              r.get("Rule", ""),
                "Talimat_Baslik":     r.get("Instruction Title", r.get("instruction_title", "")),
                "Ufleme_SAT_C":       r.get("SAT (°C)", r.get("Supply (°C)", "")),
                "Emis_C":             r.get("Return (°C)", ""),
                "Set_C":              r.get("Set (°C)", ""),
                "Sogutma_Vana_Yuzde": r.get("Cool Valve (%)", ""),
                "Isitma_Vana_Yuzde":  r.get("Heat Valve (%)", ""),
            })

    logger.info("Detaylı analiz CSV kaydedildi → %s (%d satır)", tam_yol, len(results))
    return dosya_adi


_BILDIRIM_SAATI = 13
BILDIRIM_SON_GUN_FILE = yollar.yol("bildirim_son_gun.txt", BASE_DIR)


def _bildirim_gunde_bir_gonder(kritik: int, uyari: int, optimal: int, toplam: int, aml: dict = None):
    """
    Supabase bildirimi her çalışmada gönderilmez — günde bir kez, saat
    _BILDIRIM_SAATI'nden SONRAKİ ilk analizde gönderilir (bildirim yığını oluşmaz).
    24.11.2026: analiz 2 saatte bire çekildi; eski "saat tam _BILDIRIM_SAATI ise"
    koşulunda o saate analiz denk gelmeyen günler bildirimsiz kalırdı.
    """
    bugun = datetime.now().strftime("%Y-%m-%d")
    if datetime.now().hour < _BILDIRIM_SAATI:
        return
    try:
        if os.path.exists(BILDIRIM_SON_GUN_FILE):
            with open(BILDIRIM_SON_GUN_FILE, "r") as f:
                if f.read().strip() == bugun:
                    return  # bugün zaten gönderildi
    except Exception:
        pass

    # Slot'u önce burada "kullanılmış" işaretle — aynı saatte art arda
    # (örn. zamanlayıcı + manuel "Yeniden Analiz") iki analiz çalışırsa
    # ikincisi bildirim gönderilmeden önce bu dosyayı görüp atlasın
    try:
        with open(BILDIRIM_SON_GUN_FILE, "w") as f:
            f.write(bugun)
    except Exception:
        pass

    _bildirim_gonder(kritik, uyari, optimal, toplam, aml)



def _bildirim_gonder(kritik: int, uyari: int, optimal: int, toplam: int, aml: dict = None):
    """
    Analiz tamamlanınca Supabase bildirimler tablosuna bildirim ekle.
    Personel app_portal.py'deki banner'da görür.
    """
    try:
        config_yolu = yollar.yol("supabase_config.json", BASE_DIR)
        if not os.path.exists(config_yolu):
            return
        with open(config_yolu, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        sb_url = cfg.get("supabase_url", "")
        sb_key = cfg.get("supabase_key", "")
        import location_manager as _lm_k   # kimlik: lokasyon profili (Faz 1)
        lok_id = _lm_k.lokasyon_id(BASE_DIR, cfg.get("lokasyon_id")) or "bilinmeyen"
        if not sb_url or not sb_key:
            return

        # Öncelik belirle
        aml = aml or {}
        if kritik + aml.get("crit", 0) > 0:
            oncelik = "acil"
        elif uyari + aml.get("warn", 0) > 0:
            oncelik = "uyari"
        else:
            oncelik = "bilgi"

        mesaj = (
            f"🌬️ HVAC Santral Analizi Tamamlandı — "
            f"{toplam} santral | 🔴 {kritik} Kritik | 🟡 {uyari} Uyarı | 🟢 {optimal} Optimal\n"
            + (f"🏥 {aml['salon']} ameliyathane | 🔴 {aml['crit']} Kritik | 🟡 {aml['warn']} Uyarı\n" if aml else "") +
            f"Sonuçları HVAC portalde kontrol edin ve onaylayın."
        )

        payload = json.dumps({
            "lokasyon": lok_id,
            "mesaj":    mesaj,
            "gonderen": "HVAC Sistem",
            "oncelik":  oncelik,
            "okundu":   False,
        }).encode("utf-8")

        req = urllib.request.Request(
            sb_url + "/rest/v1/bildirimler",
            data=payload,
            headers={
                "apikey":        sb_key,
                "Authorization": _sb_yetki(sb_key),
                "Content-Type":  "application/json",
                "Prefer":        "return=minimal",
            },
            method="POST",
        )
        urllib.request.urlopen(req, timeout=8)
        logger.info("Supabase bildirim gönderildi: %s (%s)", oncelik, lok_id)
    except Exception as e:
        logger.warning("Bildirim gönderilemedi: %s", e)


def sonuclari_kaydet(sonuc: dict, veriler: dict, ahu_sayisi: int, oat: float):
    """
    3 çıktı üret + bildirim gönder:
    1) hvac_ahu_analiz_sonuclari.json  — son analizin tam JSON'u (main_portal için)
    2) ahu_okuma_gecmis/ahu_bacnet_YYYYMMDD_HHMM.csv — ham BACnet okuma
    3) ahu_analiz_gecmis/hvac_analysis_YYYYMMDD_HHMM.csv — detaylı analiz tablosu
    NOT: hvac_analysis_history.csv → main_portal.py zaten analiz sırasında kendisi yazıyor.
    """
    zaman_damgasi = datetime.now().strftime("%Y%m%d_%H%M")
    results = sonuc.get("recs_table", {}).get("rows", [])
    kpi     = sonuc.get("kpi", {})

    # 1) JSON
    out = {
        "timestamp":  datetime.now().isoformat(),
        "ahu_sayisi": ahu_sayisi,
        "oat":        oat,
        "sonuc":      sonuc,
    }
    _json_yaz(AHU_RESULTS_FILE, out, indent=2)

    # 2) Ham BACnet okuma CSV
    bacnet_okuma_csv_kaydet(veriler, zaman_damgasi)

    # 3) Detaylı analiz CSV
    detay_dosya_adi = analiz_detay_csv_kaydet(results, zaman_damgasi)

    # 3b) Aylık alarm sayacını güncelle (gün-gün karşılaştırma)
    try:
        from monthly_report.ahu_alarm_takip import gunluk_analiz_isle
        detay_yolu = os.path.join(yollar.yol("ahu_analiz_gecmis", BASE_DIR), detay_dosya_adi)
        karsilastirma = gunluk_analiz_isle(detay_yolu)
        logger.info(
            "Alarm sayacı güncellendi — yeni: %s, devam eden: %s, düzelen: %s",
            karsilastirma["yeni"], karsilastirma["devam_eden"], karsilastirma["duzelen"]
        )
    except Exception as e:
        logger.warning("Alarm sayacı güncellenemedi: %s", e)

    # 4) Supabase bildirim — bildirim yığını oluşmaması adına günde sadece 1 kez
    # (13:00'ten sonraki ilk analizde) gönderilir.
    _bildirim_gunde_bir_gonder(
        kritik  = kpi.get("crit", 0),
        uyari   = kpi.get("warn", 0),
        optimal = kpi.get("optimal", 0),
        toplam  = kpi.get("total", ahu_sayisi),
        aml     = kpi.get("aml"),
    )

    logger.info("Tüm çıktılar kaydedildi — %d AHU, zaman: %s", ahu_sayisi, zaman_damgasi)


# ================================================================
# ANA GİRİŞ NOKTASI
# ================================================================

def hvac_analiz_calistir() -> dict | None:
    """
    Tam döngü:
    1) Konfig yükle (ahu_nokta_konfig.json)
    2) BACnet ile tüm AHU noktalarını oku
    3) Satırları /api/recommend_json formatına çevir
    4) main_portal.py'ye POST et
    5) Sonucu hvac_ahu_analiz_sonuclari.json'a kaydet
    6) Trigger dosyası varsa sil
    """
    # Trigger dosyasını temizle (manuel "Yeniden Analiz" isteği)
    try:
        if os.path.exists(AHU_TRIGGER_FILE):
            os.remove(AHU_TRIGGER_FILE)
    except Exception:
        pass

    config = load_ahu_config()
    if not config:
        return None

    logger.info("═══ HVAC AHU ANALİZİ BAŞLADI (%d nokta) ═══", len(config))

    # hedefli_enerji_verileri.csv bayatsa uyar (fallback olarak kullanılacaksa)
    _csv_tazelik_kontrol()

    # Kolektör/Chiller/Kazan noktalarını canlı BACnet ile oku (config varsa)
    enerji_config = load_energy_config()
    enerji_verileri = energy_verileri_oku(enerji_config) if enerji_config else None

    # Dış hava sıcaklığı — internet yoksa canlı BACnet sensörü / Synapse (bu yüzden BACnet'ten SONRA)
    oat = _oat_cek(enerji_verileri=enerji_verileri)
    logger.info("Dış hava sıcaklığı: %.1f°C", oat)

    # Soğutma suyu Outlet (gidiş) sıcaklığını çek (MAS-1 + MAS-2 ortalaması)
    outlet = sogutma_outlet_oku(enerji_verileri)
    if outlet is not None:
        logger.info("Soğutma Outlet/Gidiş (ortalama): %.2f°C", outlet)
    else:
        logger.warning("Soğutma Outlet/Gidiş okunamadı — Outlet sütunu boş bırakılacak")

    # Kolektör soğutma Inlet (dönüş) sıcaklığını çek (ortak kolektör)
    inlet = kollektor_donus_oku(enerji_verileri)
    if inlet is not None:
        logger.info("Soğutma Inlet/Dönüş (kolektör): %.2f°C", inlet)
    else:
        logger.warning("Soğutma Inlet/Dönüş okunamadı — Inlet sütunu boş bırakılacak")

    # Isıtma suyu Outlet (gidiş) sıcaklığını çek (MAS-1 + MAS-2 ortalaması)
    outlet_heat = isitma_outlet_oku(enerji_verileri)
    if outlet_heat is not None:
        logger.info("Isıtma Outlet/Gidiş (ortalama): %.2f°C", outlet_heat)
    else:
        logger.warning("Isıtma Outlet/Gidiş okunamadı")

    # Kolektör ısıtma Inlet (dönüş) sıcaklığını çek (ortak kolektör)
    inlet_heat = isitma_donus_oku(enerji_verileri)
    if inlet_heat is not None:
        logger.info("Isıtma Inlet/Dönüş (kolektör): %.2f°C", inlet_heat)
    else:
        logger.warning("Isıtma Inlet/Dönüş okunamadı")

    # BACnet okuma
    veriler = ahu_verileri_oku(config)

    # Ham BACnet verilerini debug Excel'e yaz
    try:
        import openpyxl
        from openpyxl.styles import PatternFill, Font

        # Tüm nokta tiplerini topla (sütun başlıkları)
        tum_nokta_tipleri = sorted({
            pt for nokta_verileri in veriler.values()
            for pt in nokta_verileri.keys()
        })

        wb_debug = openpyxl.Workbook()
        ws_debug = wb_debug.active
        ws_debug.title = "Ham BACnet Verileri"

        basliklar = ["AHU", "Lokasyon"] + tum_nokta_tipleri
        ws_debug.append(basliklar)

        # Başlık satırı formatla
        header_fill = PatternFill("solid", fgColor="1F4E79")
        for cell in ws_debug[1]:
            cell.fill = header_fill
            cell.font = Font(color="FFFFFF", bold=True)

        # None = kırmızı, değer var = beyaz
        none_fill = PatternFill("solid", fgColor="FFCCCC")

        for (ahu_adi, lokasyon), nokta_verileri in sorted(veriler.items()):
            satir = [ahu_adi, lokasyon] + [
                nokta_verileri.get(pt) for pt in tum_nokta_tipleri
            ]
            ws_debug.append(satir)
            row_idx = ws_debug.max_row
            for col_idx, pt in enumerate(tum_nokta_tipleri, start=3):
                if nokta_verileri.get(pt) is None:
                    ws_debug.cell(row=row_idx, column=col_idx).fill = none_fill

        # Enerji verileri — ayrı sheet
        if enerji_verileri:
            ws_enerji = wb_debug.create_sheet("Enerji Ham Verileri")
            ws_enerji.append(["Nokta Adı", "Değer", "Durum"])
            for cell in ws_enerji[1]:
                cell.fill = header_fill
                cell.font = Font(color="FFFFFF", bold=True)
            for nokta_adi, deger in sorted(enerji_verileri.items()):
                durum = "OK" if deger is not None else "OKUNAMADI"
                ws_enerji.append([nokta_adi, deger, durum])
                if deger is None:
                    for col in range(1, 4):
                        ws_enerji.cell(row=ws_enerji.max_row, column=col).fill = none_fill

        debug_dosya = yollar.yol("bacnet_ham_veriler.xlsx", BASE_DIR)
        wb_debug.save(debug_dosya)
        logger.info("Ham BACnet verileri kaydedildi: %s", debug_dosya)
    except Exception as _e:
        logger.warning("Ham BACnet debug Excel yazılamadı: %s", _e)

    # Satırları oluştur. Üflemesi okunamayan santral teşhis edilemez ama GİZLENMEZ: analiz
    # dışı listesinde "üfleme okunamadı" diye görünür (16.12.2026). Talep hesabına girmez.
    rows, uflemesiz = [], []
    for (ahu_adi, lokasyon), nokta_verileri in veriler.items():
        hedef = uflemesiz if nokta_verileri.get("SAT (°C)") is None else rows
        hedef.append(_ahu_row_olustur(ahu_adi, lokasyon, nokta_verileri, outlet=outlet, inlet=inlet,
                                      outlet_heat=outlet_heat, inlet_heat=inlet_heat))
    eksik = len(uflemesiz)

    # Merkezi ekipmanlar: Chiller, Isıtma Kolektörü, Kazan-1/2/3
    rows.extend(ek_ekipman_satirlari_olustur(outlet, inlet, outlet_heat, inlet_heat,
                                              enerji_verileri=enerji_verileri))

    logger.info(
        "AHU: toplam=%d, eksik SAT=%d, analiz edilecek=%d",
        len(veriler), eksik, len(rows)
    )

    if not rows:
        logger.warning("Analiz edilecek AHU yok — BACnet bağlantısını kontrol edin.")
        return None

    # Chiller yük yüzdesinden gerçek üretilen soğutma kW'ını hesapla
    uretim = chiller_uretim_hesapla(enerji_verileri)
    logger.info(
        "Chiller üretimi: %.0f kW (%d çalışan, ortalama yük %s%%)",
        uretim["uretilen_kw"], uretim["calisan_adet"], uretim["ortalama_yuzde"]
    )

    # Her chiller'ın yükü kalıcı kayda (aylık rapordaki min / max / ortalama yük)
    try:
        import chiller_yuk
        chiller_yuk.kaydet(enerji_verileri)
    except Exception as e:
        logger.warning("Chiller yükü kaydedilemedi: %s", e)

    # Her chiller ve kazanın çalışması, yükü ve su sıcaklıkları (Grafik Tablosu)
    try:
        import merkez_cihaz
        merkez_cihaz.kaydet(enerji_verileri)
    except Exception as e:
        logger.warning("Chiller / kazan okuması kaydedilemedi: %s", e)

    # Kazan tarafı: yüzdelik modülasyon noktası olmadığı için ΔT'den tahmin
    isitma = kazan_uretim_hesapla(enerji_verileri)
    logger.info(
        "Kazan üretimi: %.0f kW (%d çalışan, ortalama yük %s%%, yöntem=%s)",
        isitma["uretilen_kw"], isitma["calisan_adet"],
        isitma["ortalama_yuk_pct"], isitma["yontem"]
    )

    # API'ye gönder (ameliyathane salonları santrallerden sonra okunur; talep hesabına girmez)
    sonuc = analiz_gonder(rows + uflemesiz + salon_satirlari_oku(), oat=oat, chiller_load_percent=uretim["ortalama_yuzde"])
    if sonuc:
        talep_kw = talep_hesapla(rows)
        isitma_talep_kw = talep_isitma_hesapla(rows)
        sonuc["uretilen_sogutma_kw"] = uretim["uretilen_kw"]
        sonuc["calisan_chiller_adet"] = uretim["calisan_adet"]
        sonuc["chiller_ortalama_yuk_pct"] = uretim["ortalama_yuzde"]
        sonuc["fcu_kapasite_kw"] = uretim["fcu_kapasite_kw"]
        sonuc["talep_sogutma_kw"] = talep_kw
        sonuc["uretilen_isitma_kw"] = isitma["uretilen_kw"]
        sonuc["calisan_kazan_adet"] = isitma["calisan_adet"]
        sonuc["kazan_ortalama_yuk_pct"] = isitma["ortalama_yuk_pct"]
        sonuc["isitma_uretim_yontem"] = isitma["yontem"]
        sonuc["talep_isitma_kw"] = isitma_talep_kw
        sonuclari_kaydet(sonuc, veriler=veriler, ahu_sayisi=len(rows), oat=oat)
        gecmis_kaydet(uretim["uretilen_kw"], talep_kw,
                      isitma_uretilen_kw=isitma["uretilen_kw"],
                      isitma_talep_kw=isitma_talep_kw)
        logger.info("═══ HVAC ANALİZİ TAMAMLANDI (%d AHU) ═══", len(rows))
    return sonuc


# ================================================================
# KOMMAnd-LINE: python ahu_collector.py --setup <excel_dosyasi>
# ================================================================

if __name__ == "__main__":
    import sys

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [AHU] %(message)s",
        datefmt="%H:%M:%S",
    )

    if len(sys.argv) >= 3 and sys.argv[1] == "--setup":
        excel_yolu = sys.argv[2]
        print(f"Excel okunuyor: {excel_yolu}")
        cfg = build_config_from_excel(excel_yolu)
        print(f"Konfig oluşturuldu: {len(cfg)} nokta → {_nokta_dosyasi()}")
    else:
        print("Kullanım:")
        print("  AHU konfig oluştur : python ahu_collector.py --setup <Book2.xlsx>")
        print("  Analiz çalıştır: import ahu_collector; ahu_collector.hvac_analiz_calistir()")
        print("  (Enerji/kolektör noktaları otomatik olarak hedefli_okuma_sablonu_2.xlsx'ten okunur)")
        print()
        print("Tek seferlik analiz başlatılıyor...")
        hvac_analiz_calistir()
