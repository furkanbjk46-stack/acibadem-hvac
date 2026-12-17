"""
Temperature Cascade Rules
Sıcaklık kademesi kontrol kuralları - 3 yıllık saha tecrübesi
"""

from typing import Dict, Any, Optional
from kural_tanimlari import SABIT
from .location_config import get_location_config


class TemperatureCascadeRules:
    """
    Sıcaklık kademesi kuralları
    Uçtan merkeze: Santral → Transfer → Chiller (FCU kuralları 16.12.2026'da kaldırıldı)
    """
    
    def __init__(self):
        self.config = get_location_config()
    
    def validate_ahu_sat(self, sat: Optional[float], is_heating: bool, sat_min: float, sat_max: float,
                         tolerance: float, oneri: Optional[float] = None) -> Dict[str, Any]:
        """Santral üflemesi, Ayarlar ekranındaki üfleme aralığında mı? (sınırları main_portal verir)

        16.12.2026'ya kadar sabit 18 / 28 °C ± 2 ile karşılaştırılıyordu: ayarı 13–18 °C olan
        lokasyonda 13,9 °C üfleyen santrale de "optimal değil" deniyordu."""
        if sat is None or sat_min - tolerance <= sat <= sat_max + tolerance:
            return {"valid": True}
        return {
            "valid": False,
            "issue": f"Santral Üfleme {'Isıtma' if is_heating else 'Soğutma'} İçin Optimal Değil",
            "current": sat,
            "recommended": oneri if oneri is not None else (sat_min if sat < sat_min else sat_max),
            "reason": "Üfleme sıcaklığı Ayarlar'daki aralığın dışında",
            "saving_potential": "Orta"
        }
    
    def validate_transfer_temp(self, transfer_temp: Optional[float], 
                               equipment_type: str, 
                               mode: str) -> Dict[str, Any]:
        """Transfer hattı sıcaklık kontrolü"""
        if transfer_temp is None:
            return {"valid": True}
        
        is_heating = "HEAT" in mode.upper() if mode else False
        if is_heating:
            target = self.config.get("rules.ahu.transfer_heating", SABIT["SU_ISITMA_HEDEF"])
        else:
            target = self.config.get("rules.ahu.transfer_cooling", SABIT["SU_SOGUTMA_HEDEF"])
        
        tolerance = self.config.get("tolerances.temperature", SABIT["SU_TOLERANS"])
        
        if abs(transfer_temp - target) > tolerance:
            return {
                "valid": False,
                "issue": f"Transfer Sıcaklığı {equipment_type} İçin Optimal Değil",
                "current": transfer_temp,
                "recommended": target,
                "reason": "Su tarafında tasarruf fırsatı",
                "saving_potential": "Yüksek"
            }
        
        return {"valid": True}


# Motorun üflemeyi değerlendirmediği durumlar: vana kısık, kısmi yük, veri / sensör yok, santral duruyor
_UFLEME_DEGERLENMEZ = ("VALVE_LOW", "VALVE LOW", "KISMI_YUK", "NO DATA", "SENSOR_FAULT", "STANDBY", "N/A", "")


def check_field_experience_rules(equipment_data: Dict[str, Any], mode: str, sat_min: float, sat_max: float,
                                 sat_tolerans: float) -> list:
    """Santral satırının saha uyarıları (yalnız AHU) — main_portal.py'den çağrılır.

    mode: motorun çözdüğü çalışma modu; sat_min / sat_max / sat_tolerans: o modda motorun
    kullandığı üfleme sınırları (Ayarlar ekranı + santrale özel limit)."""
    if "AHU" not in str(equipment_data.get("Type", "")).upper():
        return []
    mod = (mode or "").upper()
    if not ("HEAT" in mod or "COOL" in mod):        # mod belirsiz: yanlış yön kararı verilebilir
        return []
    if equipment_data.get("Status") in ("ANALIZ_DISI", "MAINTENANCE", "STANDBY"):
        return []
    rules = TemperatureCascadeRules()
    sonuclar = []

    if str(equipment_data.get("SAT Status") or "") not in _UFLEME_DEGERLENMEZ:
        sat = equipment_data.get("SAT (°C)")
        if sat is None:
            sat = equipment_data.get("Supply (°C)")
        try:
            oneri = float(equipment_data.get("Recommended SAT (°C)"))
        except (TypeError, ValueError):
            oneri = None
        sonuclar.append(rules.validate_ahu_sat(sat, "HEAT" in mod, sat_min, sat_max, sat_tolerans, oneri))

    # Su, açık olan vananın suyudur (kışın soğutma talebinde de ısıtma vanası çalışabilir)
    heat_v = equipment_data.get("Heat Valve (%)") or 0
    cool_v = equipment_data.get("Cool Valve (%)") or 0
    if heat_v != cool_v and max(heat_v, cool_v) >= 0.5:
        sonuclar.append(rules.validate_transfer_temp(
            equipment_data.get("Inlet (°C)"), equipment_data["Type"], "HEATING" if heat_v > cool_v else "COOLING"))

    return [s for s in sonuclar if not s["valid"]]
