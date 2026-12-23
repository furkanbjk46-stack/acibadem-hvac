# savings_engine.py
# Otomatik tasarruf önerileri motoru - kural bazlı, kendi öğrenen sistem

from __future__ import annotations
from datetime import datetime
from typing import Dict, List, Optional, Callable
import json
import os
import string
import sys as _sys_y
_sys_y.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)
from kural_tanimlari import TASARRUF  # kural metinleri ve sınırları (kaynak: kural Excel'i)

# Kuralın koşulu. Ad, önem, metin ve sınırlar kural_tanimlari.TASARRUF'tadır.
KOSULLAR = {
    "CHILLER_SET_LOW": "_check_chiller_set_low",
    "MCC_SPIKE": "_check_mcc_spike",
    "SIMUL_HEAT_COOL": "_check_simultaneous_heat_cool",
    "LOW_DELTA_T": "_check_low_delta_t",
    "HIGH_CRITICAL_COUNT": "_check_high_critical_count",
    "TOTAL_CONSUMPTION_INCREASE": "_check_total_consumption_increase",
    "CHILLER_HIGH_DELTA_LOW": "_check_chiller_high_delta_low",
    "CHILLER_SET_VS_CONSUMPTION": "_check_chiller_set_vs_consumption",
    "SIMUL_HEAT_COOL_HIGH_CONSUMPTION": "_check_simul_with_high_consumption",
    "SAT_OPTIMIZATION": "_check_sat_optimization",
    "CHILLER_SET_DYNAMIC": "_check_chiller_set_dynamic",
    "VRF_BYPASS_DETECTED": "_check_vrf_bypass",
    "FREE_COOLING_POTENTIAL": "_check_free_cooling_potential",
    "EFFICIENCY_INDEX_DROP": "_check_efficiency_index",
    "MAS_IMBALANCE": "_check_mas_imbalance",
    "WATER_CONSUMPTION_ANOMALY": "_check_water_anomaly",
}
# Aylık özetten değil, ayın günlük enerji kayıtlarından bakılan kurallar
GUNLUK_KOSULLAR = {
    "MEVSIMSEL_CHILLER": "rapor_mevsimsel_chiller",
    "CHILLER_SET_DIS_HAVA": "rapor_chiller_set_dis_hava",
    "CHILLER_YUK_YUKSEK": "rapor_chiller_yuk_yuksek",
    "CHILLER_YUK_DUSUK": "rapor_chiller_yuk_dusuk",
}


class _TrBicim(string.Formatter):
    """Rapor metnindeki sayılar Türkçe yazılır: 18.8 → 18,8 ; 1,234 → 1.234"""

    def format_field(self, value, format_spec):
        metin = super().format_field(value, format_spec)
        if isinstance(value, (str, bool)) or not hasattr(value, "__float__"):
            return metin
        return metin.replace(",", "\0").replace(".", ",").replace("\0", ".")


def metin_yaz(sablon: str, degerler: Dict) -> str:
    return _TrBicim().format(sablon, **degerler)


class SavingsRule:
    """Tek bir tasarruf kuralı"""
    
    def __init__(self, rule_id: str, name: str, severity: str,
                 condition: Callable, message_template: str,
                 savings_potential: str, category: str):
        self.rule_id = rule_id
        self.name = name
        self.severity = severity  # CRITICAL, WARNING, INFO
        self.condition = condition
        self.message_template = message_template
        self.savings_potential = savings_potential
        self.category = category  # ENERGY, HVAC, CHILLER, MCC


class SavingsRecommendationEngine:
    """
    Otomatik tasarruf önerileri motoru.
    Kural bazlı analiz yaparak tasarruf fırsatlarını tespit eder.
    Feedback loop ile kendi öğrenir.
    """
    
    def __init__(self, training_data_path: str = None):
        # veri/savings_training_data.json (Faz 1); eskiden çalışma klasörüne göre aranıyordu
        training_data_path = training_data_path or yollar.yol(
            "savings_training_data.json", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
        self.training_data_path = training_data_path
        self.training_data = self._load_training_data()
        self.rules = self._initialize_rules()
    
    def _load_training_data(self) -> List[Dict]:
        """Eğitim verilerini yükle"""
        if os.path.exists(self.training_data_path):
            try:
                with open(self.training_data_path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except:
                return []
        return []
    
    def _save_training_data(self):
        """Eğitim verilerini kaydet"""
        try:
            with open(self.training_data_path, "w", encoding="utf-8") as f:
                json.dump(self.training_data, f, ensure_ascii=False, indent=2, default=str)
        except Exception as e:
            print(f"Training data kaydetme hatası: {e}")
    
    def _initialize_rules(self) -> List[SavingsRule]:
        """Etkin tasarruf kuralları"""
        return [SavingsRule(rule_id=k, name=t["ad"], severity=t["onem"], condition=getattr(self, KOSULLAR[k]),
                            message_template=t["mesaj"], savings_potential=t["potansiyel"], category=t["kategori"])
                for k, t in TASARRUF.items() if k in KOSULLAR and t["etkin"]]

    # ========== KURAL KOŞULLARI ==========
    
    def _check_chiller_set_low(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Chiller set sıcaklığı düşük mü?"""
        s = TASARRUF["CHILLER_SET_LOW"]["sinir"]
        comparisons = yoy_data.get("comparisons", {})
        chiller_cmp = comparisons.get("avg_chiller_set_temp", {})
        
        cur = chiller_cmp.get("current")
        prev = chiller_cmp.get("previous")
        
        if cur is None or prev is None:
            return None
        
        # Geçen yıldan düşükse
        if cur < prev - s["SET_DUSUS"]:
            return {
                "cur_chiller_set": cur,
                "prev_chiller_set": prev,
                "difference": prev - cur
            }
        
        return None
    
    def _check_mcc_spike(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """MCC tüketiminde spike var mı?"""
        s = TASARRUF["MCC_SPIKE"]["sinir"]
        comparisons = yoy_data.get("comparisons", {})
        mcc_cmp = comparisons.get("total_mcc_consumption", {})
        
        cur = mcc_cmp.get("current")
        prev = mcc_cmp.get("previous")
        change_pct = mcc_cmp.get("change_percent")
        
        if cur is None or prev is None or change_pct is None:
            return None
        
        if change_pct > s["ARTIS_PCT"]:
            return {
                "cur_mcc": cur,
                "prev_mcc": prev,
                "change_pct": change_pct
            }
        
        return None
    
    def _check_simultaneous_heat_cool(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Eş zamanlı ısıtma-soğutma var mı?"""
        s = TASARRUF["SIMUL_HEAT_COOL"]["sinir"]
        summary = unified_data.get("summary", {})
        
        cooling_pct = summary.get("cooling_mode_percentage") or 0
        heating_pct = summary.get("heating_mode_percentage") or 0
        
        if min(cooling_pct, heating_pct) > s["MOD_PCT"]:
            return {
                "cooling_pct": cooling_pct,
                "heating_pct": heating_pct
            }
        
        return None
    
    def _check_low_delta_t(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Su ΔT (gidiş-dönüş su sıcaklığı farkı) düşük mü?"""
        s = TASARRUF["LOW_DELTA_T"]["sinir"]
        summary = unified_data.get("summary", {})
        avg_delta_t = summary.get("avg_delta_t")
        
        if avg_delta_t is None:
            return None
        
        if avg_delta_t < s["DT_SINIR"]:
            return {
                "avg_delta_t": avg_delta_t
            }
        
        return None
    
    def _check_high_critical_count(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Kritik sorun sayısı (günlük ortalama) yüksek mi?"""
        s = TASARRUF["HIGH_CRITICAL_COUNT"]["sinir"]
        current_summary = yoy_data.get("current_summary", {})
        previous_summary = yoy_data.get("previous_summary", {})
        
        cur_critical = current_summary.get("total_critical_issues") or 0
        prev_critical = previous_summary.get("total_critical_issues")
        
        if cur_critical > s["KRITIK_ADET"]:
            if prev_critical is None:
                change_text = "kıyaslanacak kayıt yok"
            elif cur_critical > prev_critical:
                change_text = metin_yaz("günde ortalama {f:.1f} adet artış var", {"f": cur_critical - prev_critical})
            elif cur_critical < prev_critical:
                change_text = metin_yaz("günde ortalama {f:.1f} adet azalma var", {"f": prev_critical - cur_critical})
            else:
                change_text = "değişiklik yok"
            
            return {
                "critical_count": cur_critical,
                "change_text": change_text
            }
        
        return None
    
    def _check_total_consumption_increase(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Toplam tüketim arttı mı?"""
        s = TASARRUF["TOTAL_CONSUMPTION_INCREASE"]["sinir"]
        comparisons = yoy_data.get("comparisons", {})
        total_cmp = comparisons.get("total_hospital_consumption", {})
        
        cur = total_cmp.get("current")
        prev = total_cmp.get("previous")
        change_pct = total_cmp.get("change_percent")
        
        if cur is None or prev is None or change_pct is None:
            return None
        
        if change_pct > s["ARTIS_PCT"]:
            return {
                "cur_total": cur,
                "prev_total": prev,
                "change_pct": change_pct
            }
        
        return None
    
    # ========== AKILLI HARMANLAMA KOŞULLARI (HVAC + ENERJİ) ==========
    
    def _check_chiller_high_delta_low(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Chiller tüketimi yüksek + Su ΔT düşük = Pompa/Vana sorunu"""
        s = TASARRUF["CHILLER_HIGH_DELTA_LOW"]["sinir"]
        summary = unified_data.get("summary", {})
        comparisons = yoy_data.get("comparisons", {})
        
        # Yalnız SU ΔT'si: hvac_avg_delta_t santralde hava (üfleme–emiş) farkıdır, burada kullanılmaz
        avg_delta_t = summary.get("avg_delta_t")
        
        # Chiller tüketim karşılaştırması
        chiller_cmp = comparisons.get("total_cooling_consumption", {})
        chiller_change = chiller_cmp.get("change_percent")
        chiller_consumption = chiller_cmp.get("current")
        
        if avg_delta_t is None or chiller_change is None or chiller_consumption is None:
            return None
        
        # ΔT düşük VE Chiller tüketimi artmış
        if avg_delta_t < s["DT_SINIR"] and chiller_change > s["ARTIS_PCT"]:
            return {
                "avg_delta_t": avg_delta_t,
                "chiller_consumption": chiller_consumption,
                "chiller_change": chiller_change
            }
        
        return None
    
    def _check_chiller_set_vs_consumption(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Chiller set düşük + soğutma tüketimi yüksek"""
        s = TASARRUF["CHILLER_SET_VS_CONSUMPTION"]["sinir"]
        comparisons = yoy_data.get("comparisons", {})
        
        # Chiller set karşılaştırması
        chiller_set_cmp = comparisons.get("avg_chiller_set_temp", {})
        cur_set = chiller_set_cmp.get("current")
        prev_set = chiller_set_cmp.get("previous")
        
        # Soğutma tüketimi karşılaştırması
        consumption_cmp = comparisons.get("total_cooling_consumption", {})
        consumption_change = consumption_cmp.get("change_percent")
        cur_consumption = consumption_cmp.get("current")
        
        if cur_set is None or prev_set is None or consumption_change is None:
            return None
        
        # Set düşük VE tüketim artmış
        if cur_set < prev_set - s["SET_DUSUS"] and consumption_change > s["ARTIS_PCT"]:
            set_difference = prev_set - cur_set
            estimated_savings = (cur_consumption or 0) * (set_difference * s["TASARRUF_PCT"] / 100)
            
            return {
                "cur_chiller_set": cur_set,
                "prev_chiller_set": prev_set,
                "consumption_change": consumption_change,
                "estimated_savings": estimated_savings
            }
        
        return None
    
    def _check_simul_with_high_consumption(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Eşzamanlı ısıtma-soğutma + yüksek tüketim"""
        s = TASARRUF["SIMUL_HEAT_COOL_HIGH_CONSUMPTION"]["sinir"]
        summary = unified_data.get("summary", {})
        comparisons = yoy_data.get("comparisons", {})
        
        # HVAC modları (history veya standart)
        cooling_pct = summary.get("cooling_mode_percentage") or 0
        heating_pct = summary.get("heating_mode_percentage") or 0
        simul_days = summary.get("hvac_simul_heat_cool_days", 0)
        
        # Tüketim değişimi
        consumption_cmp = comparisons.get("total_hospital_consumption", {})
        consumption_change = consumption_cmp.get("change_percent") or 0
        
        # Hem ısıtma hem soğutma yüksek VE tüketim artmış
        if min(cooling_pct, heating_pct) > s["MOD_PCT"] and consumption_change > s["ARTIS_PCT"]:
            return {
                "cooling_pct": cooling_pct,
                "heating_pct": heating_pct,
                "consumption_change": consumption_change,
                "simul_days": simul_days
            }
        
        return None
    
    def _check_sat_optimization(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """SAT sorunları var mı?"""
        s = TASARRUF["SAT_OPTIMIZATION"]["sinir"]
        summary = unified_data.get("summary", {})
        # Günde ortalama kaç santralde üfleme sorunu var (aynı santral ay boyu tekrar tekrar sayılmaz)
        sat_issues = summary.get("sat_issues_daily") or 0
        
        if sat_issues > s["SORUN_ADET"]:
            return {
                "sat_issues": sat_issues
            }
        
        return None
    
    # ========== YENİ GELİŞMİŞ KURAL FONKSİYONLARI (11-16) ==========
    
    def _check_chiller_set_dynamic(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Dış hava bazlı dinamik Chiller set optimizasyonu (tablo: kural Excel'i)."""
        s = TASARRUF["CHILLER_SET_DYNAMIC"]["sinir"]
        summary = unified_data.get("summary", {})
        
        outdoor_temp = summary.get("avg_outdoor_temp")
        chiller_set = summary.get("avg_chiller_set_temp")
        
        if outdoor_temp is None or chiller_set is None:
            return None
        
        capacity_note = ""
        if outdoor_temp < s["DIS_HAVA_1"]:
            recommended_set = s["SET_1"]
            capacity_note = " (NOT: Chiller kapasitesini %40 altına düşürmeyin!)"
        elif outdoor_temp <= s["DIS_HAVA_2"]:
            recommended_set = s["SET_2"]
        elif outdoor_temp <= s["DIS_HAVA_3"]:
            recommended_set = s["SET_3"]
        else:
            recommended_set = s["SET_4"]
            capacity_note = " (NOT: Chiller kapasitesini %85 üzerine çıkarmayın!)"

        if abs(chiller_set - recommended_set) <= s["TOLERANS"]:
            return None  # Zaten optimal

        # Öneri mesajı oluştur
        if chiller_set < recommended_set:
            action = "yükseltebilirsiniz"
            benefit = "enerji tasarrufu"
        else:
            action = "düşürebilirsiniz"
            benefit = "soğutma kapasitesi artışı"
        
        h1, h2, h3 = s["DIS_HAVA_1"], s["DIS_HAVA_2"], s["DIS_HAVA_3"]
        return {
            "outdoor_temp": outdoor_temp,
            "chiller_set": chiller_set,
            "recommended_set": recommended_set,
            "capacity_note": capacity_note,
            "action": action,
            "benefit": benefit,
            "tablo": (f"• <{h1:g}°C → {s['SET_1']:g}°C (Kapasite: min %40)\n"
                      f"• {h1:g}-{h2:g}°C → {s['SET_2']:g}°C\n"
                      f"• {h2:g}-{h3:g}°C → {s['SET_3']:g}°C\n"
                      f"• >{h3:g}°C → {s['SET_4']:g}°C (Kapasite: max %85)"),
        }

    def _check_vrf_bypass(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """VRF/Split merkezi sistemi bypass ediyor mu?"""
        s = TASARRUF["VRF_BYPASS_DETECTED"]["sinir"]
        summary = unified_data.get("summary", {})
        comparisons = yoy_data.get("comparisons", {})
        
        # VRF tüketimi
        vrf_consumption = summary.get("total_vrf_consumption", 0)
        chiller_consumption = summary.get("total_chiller_consumption", 0)
        
        # VRF değişimi (YoY)
        vrf_cmp = comparisons.get("total_vrf_consumption", {})
        vrf_change = vrf_cmp.get("change_percent")
        
        if vrf_consumption is None or vrf_consumption == 0:
            return None
        
        # VRF artmış VE Chiller hala çalışıyor
        if vrf_change is not None and vrf_change > s["ARTIS_PCT"] and chiller_consumption > 0:
            return {
                "vrf_consumption": vrf_consumption,
                "vrf_change": vrf_change,
                "chiller_consumption": chiller_consumption
            }
        
        return None
    
    def _check_free_cooling_potential(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Free cooling potansiyeli var mı?"""
        s = TASARRUF["FREE_COOLING_POTENTIAL"]["sinir"]
        summary = unified_data.get("summary", {})
        
        outdoor_temp = summary.get("avg_outdoor_temp")
        cooling_pct = summary.get("cooling_mode_percentage") or 0
        
        if outdoor_temp is None:
            return None
        
        # Dış hava düşük ama soğutma hala aktif
        if outdoor_temp < s["DIS_HAVA"] and cooling_pct > s["SOGUTMA_PCT"]:
            return {
                "outdoor_temp": outdoor_temp,
                "cooling_pct": cooling_pct
            }
        
        return None
    
    def _check_efficiency_index(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Tüketim, aynı hava ve takvim için beklenenin üstünde mi? (günlük tahmin modeli; ay bitince)"""
        s = TASARRUF["EFFICIENCY_INDEX_DROP"]["sinir"]
        current_summary = unified_data.get("summary", {})
        previous_summary = yoy_data.get("previous_summary", {})
        
        index_change = current_summary.get("model_sapma_pct")
        if index_change is None:
            return None
        
        if index_change > s["ARTIS_PCT"]:
            # Dinamik öneri oluşturma
            advice_list = []
            
            # Kritik sorun sayısına bak
            critical_count = current_summary.get("total_critical_issues", 0) or 0
            if critical_count > s["KRITIK_ADET"]:
                advice_list.append(metin_yaz("🔴 HVAC analizinde günde ortalama {k:.1f} kritik sorun var. Öncelikle bunları giderin (vana/sensör arızaları).", {"k": critical_count}))
            
            # Chiller set değişimine bak
            cur_chiller = current_summary.get("avg_chiller_set_temp")
            prev_chiller = previous_summary.get("avg_chiller_set_temp")
            if cur_chiller and prev_chiller and (cur_chiller < prev_chiller - s["SET_DUSUS"]):
                diff = prev_chiller - cur_chiller
                advice_list.append(metin_yaz("❄️ Chiller set değeri geçen yıla göre {d:.1f}°C düşük ({c:.1f}°C, geçen yıl {p:.1f}°C). Yükseltmeyi deneyin.", {"d": diff, "c": cur_chiller, "p": prev_chiller}))
            
            # Hastane tüketim artışına bak
            cur_hosp = current_summary.get("total_hospital_consumption", 0) or 0
            prev_hosp = previous_summary.get("total_hospital_consumption", 0) or 0
            if prev_hosp > 0:
                hosp_change = ((cur_hosp - prev_hosp) / prev_hosp) * 100
                if hosp_change > s["TUKETIM_PCT"]:
                    advice_list.append(f"📈 Hastane genel tüketimi %{hosp_change:.0f} artmış. Binadaki cihaz yükü veya doluluk artmış olabilir.")
            
            # Eğer hiçbir özel sebep bulunamadıysa genel öneri
            if not advice_list:
                advice_list.append("🔧 Sistemde genel verimlilik kaybı var.")
                advice_list.append("⚙️ Pompa basınç farkı set değerlerini ve sürücü frekanslarını kontrol edin.")
                advice_list.append("🌡️ Sistem gidiş suyu set değerlerini optimize edin.")
            
            dynamic_advice = "\n".join(advice_list)
            
            return {
                "gerceklesen": current_summary.get("model_gerceklesen") or 0,
                "beklenen": current_summary.get("model_beklenen") or 0,
                "index_change": index_change,
                "dynamic_advice": dynamic_advice
            }
        
        return None
    
    def _check_mas_imbalance(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Santraller (ısıtma hatları) arasında sıcaklık dengesizliği var mı?

        Hat listesi lokasyona göre (summary["hat_ortalamalari"], yol haritası R1); eski özetlerde
        yalnız avg_mas1_* / avg_mas2_* vardır. Önce soğutma, sonra ısıtma; en sıcak ile en soğuk hat
        arasında sınırdan fazla fark (iki hatta eski kuralla aynı: |MAS1 - MAS2|).
        """
        s = TASARRUF["MAS_IMBALANCE"]["sinir"]
        summary = unified_data.get("summary", {})
        hatlar = summary.get("hat_ortalamalari")
        if not hatlar:
            hatlar = [{"etiket": "MAS%d" % i, "sogutma": summary.get("avg_mas%d_cooling_temp" % i),
                       "isitma": summary.get("avg_mas%d_heating_temp" % i)} for i in (1, 2)]

        for alan in ("sogutma", "isitma"):
            degerler = [(h.get("etiket") or h.get("ad") or "?", h[alan]) for h in hatlar if h.get(alan) is not None]
            if len(degerler) < 2:
                continue
            en_cok, en_az = max(v for _, v in degerler), min(v for _, v in degerler)
            temp_diff = abs(en_cok - en_az)
            if temp_diff > s["FARK"]:
                return {
                    "hat_satirlari": "\n".join(("🏭 %s Ortalama: %.1f" % (e, v)).replace(".", ",") + "°C"
                                               for e, v in degerler),
                    "mas1_temp": degerler[0][1],
                    "mas2_temp": degerler[1][1],
                    "temp_diff": temp_diff
                }

        return None

    def _check_water_anomaly(self, unified_data: Dict, yoy_data: Dict) -> Optional[Dict]:
        """Su tüketim anomalisi var mı?"""
        s = TASARRUF["WATER_CONSUMPTION_ANOMALY"]["sinir"]
        summary = unified_data.get("summary", {})
        comparisons = yoy_data.get("comparisons", {})
        
        # Su tüketimi
        water_consumption = summary.get("total_water_consumption", 0)
        
        # Su ve soğutma değişimi (YoY)
        water_cmp = comparisons.get("total_water_consumption", {})
        cooling_cmp = comparisons.get("total_cooling_consumption", {})
        
        water_change = water_cmp.get("change_percent")
        cooling_change = cooling_cmp.get("change_percent", 0) or 0
        
        if water_consumption is None or water_consumption == 0 or water_change is None:
            return None
        
        # Su artmış AMA soğutma pek değişmemiş
        if water_change > s["SU_ARTIS_PCT"] and abs(cooling_change) < s["SOGUTMA_PCT"]:
            return {
                "water_consumption": water_consumption,
                "water_change": water_change,
                "cooling_change": cooling_change
            }
        
        return None

    # ========== GÜNLÜK KAYITTAN BAKILAN KURALLAR ==========

    def rapor_mevsimsel_chiller(self, gunler) -> Optional[Dict]:
        """Dış hava soğukken yüksek chiller yüküyle geçen günler"""
        s = TASARRUF["MEVSIMSEL_CHILLER"]["sinir"]
        if not {"Chiller_Load_Percent", "Dis_Hava_Sicakligi_C"} <= set(gunler.columns):
            return None
        gun = int(((gunler["Dis_Hava_Sicakligi_C"] < s["DIS_HAVA"])
                   & (gunler["Chiller_Load_Percent"] > s["CHILLER_YUK"])).sum())
        if not gun:
            return None
        return {"gun": gun, "dis_hava_sinir": s["DIS_HAVA"], "yuk_sinir": s["CHILLER_YUK"]}

    def rapor_chiller_set_dis_hava(self, gunler) -> Optional[Dict]:
        """Ay ortalaması chiller seti, dış havaya göre önerilen setten uzak mı?"""
        s = TASARRUF["CHILLER_SET_DIS_HAVA"]["sinir"]
        if not {"Dis_Hava_Sicakligi_C", "Chiller_Set_Temp_C"} <= set(gunler.columns):
            return None
        gunler = gunler.dropna(subset=["Dis_Hava_Sicakligi_C", "Chiller_Set_Temp_C"])
        if gunler.empty:
            return None
        dis_hava, chiller_set = gunler["Dis_Hava_Sicakligi_C"].mean(), gunler["Chiller_Set_Temp_C"].mean()
        onerilen = (s["SET_1"] if dis_hava < s["DIS_HAVA_1"] else s["SET_2"] if dis_hava < s["DIS_HAVA_2"]
                    else s["SET_3"] if dis_hava < s["DIS_HAVA_3"] else s["SET_4"])
        fark = chiller_set - onerilen
        if abs(fark) < s["FARK"]:
            return None
        kritik = abs(fark) >= s["KRITIK_FARK"]
        return {"dis_hava": dis_hava, "chiller_set": chiller_set, "onerilen_set": onerilen, "fark": abs(fark),
                "yon": "düşük" if fark < 0 else "yüksek",
                "_onem": "CRITICAL" if kritik else None, "_potansiyel": "Yüksek" if kritik else None}

    def rapor_chiller_yuk_yuksek(self, gunler) -> Optional[Dict]:
        """Çalışan chiller'ların yükü üst sınırı geçti mi? Boşta chiller varsa bir tane daha önerilir."""
        import chiller_yuk as cy
        s = TASARRUF["CHILLER_YUK_YUKSEK"]["sinir"]
        gun = cy.sinir_disi(cy.gunluk(gunler), lambda y, n: y > s["YUK_UST"], s["SURE_SAAT"])
        if not gun:
            return None
        en = max(gun, key=lambda g: g["max"])
        yuk, adet = max(en["saatler"], key=lambda x: x[0])
        kurulu, oneri = cy.kurulu_adet(), "Boşta chiller varsa yük bu sınırı geçtiğinde bir chiller daha devreye alın."
        if adet and kurulu and round(adet) >= kurulu:
            oneri = "Kurulu chiller'ların hepsi çalışıyordu; soğutma talebini ve chiller setini gözden geçirin."
        elif adet and round(adet) >= 1:
            oneri += " " + cy.paylasim_metni(cy.paylasim(yuk, adet, int(round(adet)) + 1))
        return {"gun": len(gun), "yuk_sinir": s["YUK_UST"], "en_yuksek": en["max"],
                "tarih": en["tarih"].strftime("%d.%m.%Y"), "oneri": oneri}

    def rapor_chiller_yuk_dusuk(self, gunler) -> Optional[Dict]:
        """Birden çok chiller düşük yükte mi çalıştı? Birini kapatmak önerilir."""
        import chiller_yuk as cy
        s = TASARRUF["CHILLER_YUK_DUSUK"]["sinir"]
        disinda = lambda y, n: n is not None and round(n) >= s["CHILLER_ADET"] and y < s["YUK_ALT"]
        gun = cy.sinir_disi(cy.gunluk(gunler), disinda, s["SURE_SAAT"])
        if not gun:
            return None
        en = min(gun, key=lambda g: min(y for y, n in g["saatler"] if disinda(y, n)))
        yuk, adet = min((x for x in en["saatler"] if disinda(*x)), key=lambda x: x[0])
        oneri = ("Bu yükte bir chiller'ı pompalarıyla birlikte kapatmayı değerlendirin. "
                 + cy.paylasim_metni(cy.paylasim(yuk, adet, max(1, int(round(adet)) - 1))))
        return {"gun": len(gun), "yuk_sinir": s["YUK_ALT"], "adet_sinir": s["CHILLER_ADET"], "en_dusuk": yuk,
                "tarih": en["tarih"].strftime("%d.%m.%Y"), "oneri": oneri}

    def gunluk_oneriler(self, gunler) -> List[Dict]:
        """Ayın günlük enerji kayıtlarından (DataFrame) çıkan öneriler."""
        oneriler = []
        for kural, kosul in GUNLUK_KOSULLAR.items():
            t = TASARRUF.get(kural)
            if not t or not t["etkin"] or gunler.empty:
                continue
            try:
                sonuc = getattr(self, kosul)(gunler)
                if sonuc:
                    oneriler.append({"rule_id": kural, "name": t["ad"], "severity": sonuc.get("_onem") or t["onem"],
                                     "savings_potential": sonuc.get("_potansiyel") or t["potansiyel"],
                                     "message": metin_yaz(t["mesaj"], sonuc),
                                     "data": {k: v for k, v in sonuc.items() if not k.startswith("_")}})
            except Exception as e:
                print(f"Kural {kural} hatası: {e}")
        return oneriler

    # ========== ANA FONKSİYONLAR ==========
    
    def generate_recommendations(self, unified_data: Dict, yoy_data: Dict) -> List[Dict]:
        """
        Tüm kuralları uygulayarak tasarruf önerileri üret.
        """
        recommendations = []
        
        for rule in self.rules:
            try:
                result = rule.condition(unified_data, yoy_data)
                
                if result is not None:
                    # Kural tetiklendi
                    message = metin_yaz(rule.message_template, result)
                    
                    recommendations.append({
                        "rule_id": rule.rule_id,
                        "name": rule.name,
                        "severity": rule.severity,
                        "category": rule.category,
                        "message": message,
                        "savings_potential": rule.savings_potential,
                        "data": result,
                        "timestamp": datetime.now().isoformat()
                    })
            except Exception as e:
                print(f"Kural {rule.rule_id} hatası: {e}")
                continue
        
        # Severity'ye göre sırala (CRITICAL > WARNING > INFO)
        severity_order = {"CRITICAL": 0, "WARNING": 1, "INFO": 2}
        recommendations.sort(key=lambda x: severity_order.get(x["severity"], 3))
        
        # ========== ML TRAINING DATA KAYDETME ==========
        # Her öneri için bağlam verilerini kaydet (Faz 2 hazırlığı)
        if recommendations:
            try:
                from .training_data import TrainingDataCollector
                collector = TrainingDataCollector()
                
                summary = unified_data.get("summary", {})
                
                # Enerji ve HVAC verilerini ayrıştır
                energy_keys = {"total_hospital_consumption", "total_grid_consumption", 
                              "total_cooling_consumption", "total_vrf_consumption",
                              "total_water_consumption", "total_gas_m3",
                              "avg_outdoor_temp", "avg_chiller_set_temp", "efficiency_index"}
                hvac_keys = {"hvac_avg_delta_t", "hvac_avg_cooling_pct", "hvac_avg_heating_pct",
                            "total_critical_issues", "sat_issues_total",
                            "hvac_simul_heat_cool_days", "cooling_mode_percentage", "heating_mode_percentage"}
                
                energy_summary = {k: v for k, v in summary.items() if k in energy_keys}
                hvac_summary = {k: v for k, v in summary.items() if k in hvac_keys}
                
                # A1: kural + rapor dönemi = kimlik; aynı ayın raporu tekrar
                # üretilirse yeni kayıt açılmaz, mevcut öneri güncellenir.
                for rec in recommendations:
                    rec["kayit_id"] = collector.save_recommendation_context(
                        recommendation=rec,
                        energy_summary=energy_summary,
                        hvac_summary=hvac_summary,
                        yoy_data=yoy_data,
                        yil=unified_data.get("year"),
                        ay=unified_data.get("month"),
                    )
                
                print(f"ML Training: {len(recommendations)} oneri kaydedildi/guncellendi")
            except Exception as e:
                print(f"Training data kaydetme hatasi: {e}")
        
        return recommendations
    
    def learn_from_outcome(self, recommendation_id: str, outcome: str, 
                           actual_savings: Optional[float] = None):
        """
        Öneri sonuçlarından öğren (feedback loop).
        
        Args:
            recommendation_id: Öneri ID'si
            outcome: "applied", "ignored", "partially_applied"
            actual_savings: Gerçekleşen tasarruf yüzdesi
        """
        self.training_data.append({
            "recommendation_id": recommendation_id,
            "outcome": outcome,
            "actual_savings": actual_savings,
            "timestamp": datetime.now().isoformat()
        })
        
        self._save_training_data()
    
    def get_recommendation_summary(self, recommendations: List[Dict]) -> Dict:
        """Önerilerin özet istatistikleri"""
        if not recommendations:
            return {
                "total_count": 0,
                "critical_count": 0,
                "warning_count": 0,
                "info_count": 0,
                "total_potential_savings": "0%"
            }
        
        critical = sum(1 for r in recommendations if r["severity"] == "CRITICAL")
        warning = sum(1 for r in recommendations if r["severity"] == "WARNING")
        info = sum(1 for r in recommendations if r["severity"] == "INFO")
        
        # Potansiyel tasarruf hesaplama (tahmini)
        # Gerçek hesaplama için daha detaylı analiz gerekir
        total_potential = 0
        for r in recommendations:
            potential = r.get("savings_potential", "0%")
            # "5-10%" formatını parse et
            if "-" in potential:
                low, high = potential.replace("%", "").split("-")
                total_potential += (float(low) + float(high)) / 2
            elif potential.endswith("%"):
                total_potential += float(potential.replace("%", ""))
        
        return {
            "total_count": len(recommendations),
            "critical_count": critical,
            "warning_count": warning,
            "info_count": info,
            "total_potential_savings": f"{total_potential:.0f}%"
        }
