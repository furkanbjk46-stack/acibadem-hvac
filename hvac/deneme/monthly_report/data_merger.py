# data_merger.py
# HVAC + Enerji verilerini birleştiren modül

from __future__ import annotations
import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)
import os
import pandas as pd
from datetime import date, datetime
from typing import Dict, List, Optional
import statistics
import math
from pathlib import Path


def _safe_mean(values):
    """Güvenli ortalama — float'a çevirir, NaN/None temizler."""
    clean = []
    for v in values:
        try:
            f = float(v)
            if not math.isnan(f):
                clean.append(f)
        except (TypeError, ValueError):
            continue
    return statistics.mean(clean) if clean else None

# Enerji veri dosyası (app_portal.py ile aynı)
DATA_FILE = yollar.yol("energy_data.csv", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_LOKASYON_DIZINI = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _isitma_hatlari():
    """Lokasyonun ısıtma / santral hatları: ayar/bacnet_esleme.json (yol haritası R1, 12.11.2026).

    Eskiden rapor yalnız Maslak'ın iki hattını (Mas1_*, Mas2_* sütunları) biliyordu. Dosya yoksa []
    (rapor sıcaklık bölümü boş kalır, hata vermez).
    """
    try:
        import bacnet_esleme
        return bacnet_esleme.hatlar(_LOKASYON_DIZINI) or []
    except Exception:
        return []


def _hat_etiketi(hat):
    """Rapor metnindeki kısa ad: 'MAS-1' → 'MAS1' (eski rapor metni korunur)."""
    return str(hat.get("ad") or hat.get("etiket") or "?").replace("-", "").upper()

class UnifiedDataMerger:
    """
    HVAC ve Enerji portal verilerini birleştiren sınıf.
    Aylık rapor için günlük birleşik veri sağlar.
    HVAC history modülü ile entegre çalışır.
    """
    
    def __init__(self, energy_csv_path: str = None, hvac_data_callback = None):
        """
        Args:
            energy_csv_path: Enerji CSV dosyasının yolu
            hvac_data_callback: HVAC verilerini getiren fonksiyon (opsiyonel)
        """
        self.energy_csv_path = energy_csv_path or DATA_FILE
        self.hvac_data_callback = hvac_data_callback
        
        # HVAC History Manager'ı yükle
        self.hvac_history = None
        try:
            from .hvac_history import HVACHistoryManager
            self.hvac_history = HVACHistoryManager()
        except ImportError:
            pass
        
    def load_energy_data(self) -> pd.DataFrame:
        """Enerji portal verilerini yükle"""
        if not os.path.exists(self.energy_csv_path):
            return pd.DataFrame()
        
        try:
            df = pd.read_csv(self.energy_csv_path)
            if "Tarih" in df.columns:
                df["Tarih"] = pd.to_datetime(df["Tarih"], format="%Y-%m-%d", errors="coerce").dt.date
            return df
        except Exception as e:
            print(f"Enerji verisi yükleme hatası: {e}")
            return pd.DataFrame()
    
    def get_energy_data_for_date(self, target_date: date) -> Dict:
        """Belirli bir gün için enerji verileri"""
        df = self.load_energy_data()
        if df.empty:
            return {}
        
        day_data = df[df["Tarih"] == target_date]
        if day_data.empty:
            return {}
        
        row = day_data.iloc[0]
        sonuc = {
            "date": target_date,
            "chiller_set_temp": row.get("Chiller_Set_Temp_C"),
            "chiller_count": row.get("Chiller_Adet"),
            "absorption_chiller_count": row.get("Absorption_Chiller_Adet"),
            "boiler_count": row.get("Kazan_Adet"),
            "grid_consumption": row.get("Sebeke_Tuketim_kWh"),
            "cogen_production": row.get("Kojen_Uretim_kWh"),
            "boiler_gas": row.get("Kazan_Dogalgaz_m3"),
            "cogen_gas": row.get("Kojen_Dogalgaz_m3"),
            "water_consumption": row.get("Su_Tuketimi_m3"),
            "chiller_consumption": row.get("Chiller_Tuketim_kWh"),
            "mcc_consumption": row.get("MCC_Tuketim_kWh"),
            "vrf_consumption": row.get("VRF_Split_Tuketim_kWh"),
            "outdoor_temp": row.get("Dis_Hava_Sicakligi_C"),
            "total_hospital": row.get("Toplam_Hastane_Tuketim_kWh"),
            "total_cooling": row.get("Toplam_Sogutma_Tuketim_kWh"),
            "other_load": row.get("Diger_Yuk_kWh"),
            # Sıcaklık verileri: hat başına (sütun adları ayar/bacnet_esleme.json'dan)
            "hatlar": {h.get("ad"): {"etiket": _hat_etiketi(h),
                                     "heating_temp": row.get(h["isitma"]) if h.get("isitma") else None,
                                     "boiler_temp": row.get(h["kazan"]) if h.get("kazan") else None,
                                     "cooling_temp": row.get(h["sogutma"]) if h.get("sogutma") else None}
                       for h in _isitma_hatlari()},
        }
        # Eski anahtarlar (mas1_* / mas2_* = ilk iki hat): eski rapor şablonları bunları okur
        for _i in (1, 2):
            for _alan in ("heating_temp", "boiler_temp", "cooling_temp"):
                sonuc["mas%d_%s" % (_i, _alan)] = None
        for _i, _h in enumerate(list(sonuc["hatlar"].values())[:2], 1):
            for _alan in ("heating_temp", "boiler_temp", "cooling_temp"):
                sonuc["mas%d_%s" % (_i, _alan)] = _h[_alan]
        return sonuc

    def get_energy_data_for_month(self, year: int, month: int) -> pd.DataFrame:
        """Belirli bir ay için tüm enerji verileri"""
        df = self.load_energy_data()
        if df.empty:
            return df
        
        # Ay filtresi
        df_month = df[
            (pd.to_datetime(df["Tarih"], format="%Y-%m-%d", errors="coerce").dt.year == year) &
            (pd.to_datetime(df["Tarih"], format="%Y-%m-%d", errors="coerce").dt.month == month)
        ]
        return df_month
    
    def get_hvac_data_for_date(self, target_date: date) -> List[Dict]:
        """
        Belirli bir gün için HVAC santral verileri.
        NOT: Bu fonksiyon HVAC portalından veri çekecek şekilde genişletilebilir.
        Şimdilik placeholder olarak boş liste döner.
        """
        if self.hvac_data_callback:
            return self.hvac_data_callback(target_date)
        
        # Placeholder - gerçek implementasyonda HVAC portalından veri çekilecek
        return []
    
    def merge_daily_data(self, target_date: date) -> Dict:
        """
        Belirli bir gün için HVAC + Enerji birleşik veri.
        """
        energy = self.get_energy_data_for_date(target_date)
        hvac_list = self.get_hvac_data_for_date(target_date)
        
        # HVAC özet istatistikleri
        hvac_summary = {
            "total_ahu_count": len(hvac_list),
            "cooling_mode_count": 0,
            "heating_mode_count": 0,
            "avg_delta_t": None,
            "critical_count": 0,
            "warning_count": 0,
            "optimal_count": 0,
        }
        
        if hvac_list:
            delta_t_values = []
            for ahu in hvac_list:
                mode = ahu.get("mode", "").upper()
                if "COOL" in mode:
                    hvac_summary["cooling_mode_count"] += 1
                elif "HEAT" in mode:
                    hvac_summary["heating_mode_count"] += 1
                
                severity = ahu.get("severity", "").upper()
                if severity == "CRITICAL":
                    hvac_summary["critical_count"] += 1
                elif severity == "WARNING":
                    hvac_summary["warning_count"] += 1
                else:
                    hvac_summary["optimal_count"] += 1
                
                dt = ahu.get("delta_t")
                if dt is not None:
                    delta_t_values.append(float(dt))
            
            if delta_t_values:
                hvac_summary["avg_delta_t"] = _safe_mean(delta_t_values)
        
        return {
            "date": target_date,
            "energy": energy,
            "hvac": hvac_summary,
            "hvac_details": hvac_list
        }
    
    def merge_monthly_data(self, year: int, month: int, son_gun: int = None) -> Dict:
        """
        Bir ay için tüm günlerin birleşik verileri ve özet istatistikler.
        HVAC history modülünden de veri alır.
        son_gun: verilirse ayın yalnız ilk `son_gun` günü (yarım ayı geçen yılın aynı günleriyle kıyaslamak için).
        """
        import calendar
        
        # Ayın gün sayısı
        _, days_in_month = calendar.monthrange(year, month)
        if son_gun:
            days_in_month = min(days_in_month, son_gun)
        
        daily_data = []
        for day in range(1, days_in_month + 1):
            try:
                d = date(year, month, day)
                daily = self.merge_daily_data(d)
                if daily["energy"]:  # Veri varsa ekle
                    daily_data.append(daily)
            except ValueError:
                continue
        
        # Aylık özet hesapla (önce enerji verileri)
        summary = self._calculate_monthly_summary(daily_data)
        
        # HVAC history'den aylık özet al ve birleştir
        hvac_monthly = self._get_hvac_history_summary(year, month)
        if hvac_monthly and hvac_monthly.get("days_with_data"):
            # Günde bir analiz satırı saklanır; aylık toplam aynı sorunu her gün yeniden sayar → günlük ortalama
            _gun = hvac_monthly["days_with_data"]
            _gunluk = lambda k: round(float(hvac_monthly.get(k) or 0) / _gun, 1)
            _sorun = self._gunluk_sorunlar(year, month) or {
                "kritik": _gunluk("total_critical"), "uyari": _gunluk("total_warning"),
                "ufleme": _gunluk("sat_issues_total"), "yontem": "son_analiz", "gun_boyu": 0, "gun": _gun}
            summary.update({
                "hvac_history_available": True,
                "total_ahu_analyzed": int(round(float(hvac_monthly.get("avg_ahu_count") or 0))),
                "cooling_mode_percentage": hvac_monthly.get("avg_cooling_pct"),
                "heating_mode_percentage": hvac_monthly.get("avg_heating_pct"),
                "total_critical_issues": _sorun["kritik"],
                "total_warning_issues": _sorun["uyari"],
                "sat_issues_daily": _sorun["ufleme"],
                "sorun_yontem": _sorun["yontem"],            # gun_boyu / son_analiz / karisik
                "sorun_gun_boyu": _sorun["gun_boyu"],
                "sorun_gun": _sorun["gun"],
                "hvac_days_with_data": hvac_monthly.get("days_with_data", 0),
                "hvac_avg_delta_t": hvac_monthly.get("avg_delta_t"),
                "hvac_total_critical": hvac_monthly.get("total_critical", 0),
                "hvac_total_warning": hvac_monthly.get("total_warning", 0),
                "hvac_avg_cooling_pct": hvac_monthly.get("avg_cooling_pct"),
                "hvac_avg_heating_pct": hvac_monthly.get("avg_heating_pct"),
                "hvac_simul_heat_cool_days": hvac_monthly.get("simul_heat_cool_days", 0),
                "hvac_low_delta_t_total": hvac_monthly.get("low_delta_t_total", 0),
                "hvac_sat_issues_total": hvac_monthly.get("sat_issues_total", 0),
                # AHU Kapasite Analizi
                "ahu_avg_cooling_valve": hvac_monthly.get("ahu_avg_cooling_valve"),
                "ahu_avg_heating_valve": hvac_monthly.get("ahu_avg_heating_valve"),
                "ahu_cooling_capacity": hvac_monthly.get("ahu_cooling_capacity", "VERİ YOK"),
                "ahu_heating_capacity": hvac_monthly.get("ahu_heating_capacity", "VERİ YOK"),
            })
        else:
            summary["hvac_history_available"] = False
        
        return {
            "year": year,
            "month": month,
            "days_with_data": len(daily_data),
            "daily_data": daily_data,
            "summary": summary,
            "hvac_monthly_summary": hvac_monthly
        }
    
    def _gunluk_sorunlar(self, year: int, month: int) -> Optional[Dict]:
        """Günlük ortalama sorun sayısı: günün BÜTÜN analizlerinden (analiz_ozet), analizi bulunan saate göre
        ağırlıklı: birkaç dakika analiz yapılmış gün tam gün kadar sayılmaz. Ham kaydı kalmamış günde geçmiş
        dosyasındaki tek satır (günün son analizi) bütün günü temsil eder. Hiç gün boyu kayıt yoksa None."""
        try:
            from . import analiz_ozet
            gunler = analiz_ozet.sorunlar(analiz_ozet.ay(year, month))
            if not gunler:
                return None
            tam = len(gunler)
            for _, r in self.hvac_history.get_history_for_month(year, month).iterrows():
                gunler.setdefault(str(r["Tarih"])[:10], {
                    a: _safe_mean([r.get(s)]) or 0.0 for a, s in (("Kritik", "Kritik_Sorun_Adet"),
                                                                  ("Uyari", "Uyari_Adet"), ("Ufleme", "SAT_Sorun_Adet"))} | {"Kapsam": 24.0})
            saat = sum(g["Kapsam"] for g in gunler.values())
            ort = lambda a: round(sum(g[a] * g["Kapsam"] for g in gunler.values()) / saat, 1)
            return {"kritik": ort("Kritik"), "uyari": ort("Uyari"), "ufleme": ort("Ufleme"), "gun_boyu": tam,
                    "gun": len(gunler), "yontem": "gun_boyu" if tam >= 0.8 * len(gunler) else "karisik"}
        except Exception as e:
            print(f"Gün boyu analiz özeti okunamadı, günün son analizi kullanılıyor: {e}")
            return None
    
    def _get_hvac_history_summary(self, year: int, month: int) -> Optional[Dict]:
        """HVAC history'den aylık özet al"""
        if self.hvac_history is None:
            return None
        
        try:
            return self.hvac_history.get_monthly_summary(year, month)
        except Exception as e:
            print(f"HVAC history özet hatası: {e}")
            return None
    
    def _calculate_monthly_summary(self, daily_data: List[Dict]) -> Dict:
        """Aylık özet istatistikler"""
        if not daily_data:
            return {}
        
        # Enerji toplamları - NaN güvenli toplama
        def safe_sum(key):
            """Bir anahtar için tüm günleri topla, NaN/None'ı 0 say"""
            total = 0.0
            for d in daily_data:
                val = d["energy"].get(key)
                if val is not None:
                    try:
                        f_val = float(val)
                        if not math.isnan(f_val):
                            total += f_val
                    except (ValueError, TypeError):
                        pass
            return total

        total_grid = safe_sum("grid_consumption")
        total_cooling = safe_sum("total_cooling")
        total_hospital = safe_sum("total_hospital")
        total_boiler_gas = safe_sum("boiler_gas")
        total_cogen_gas = safe_sum("cogen_gas")
        total_cogen_production = safe_sum("cogen_production")   # kojen elektrik üretimi (kWh)
        total_mcc = safe_sum("mcc_consumption")
        
        # Yeni: VRF/Split ve Su tüketimi toplamları
        total_vrf = safe_sum("vrf_consumption")
        total_water = safe_sum("water_consumption")
        total_chiller = safe_sum("chiller_consumption")
        
        # Ortalamalar — MR-2 fix: `if get(...)` 0.0 degerini de eliyordu (falsy);
        # donma gunlerinde 0.0°C dis hava ortalamadan dusuyordu. `is not None` kullanilir.
        chiller_sets = [d["energy"].get("chiller_set_temp") for d in daily_data if d["energy"].get("chiller_set_temp") is not None]
        outdoor_temps = [d["energy"].get("outdoor_temp") for d in daily_data if d["energy"].get("outdoor_temp") is not None]
        
        avg_chiller_set = _safe_mean(chiller_sets) if chiller_sets else None
        avg_outdoor_temp = _safe_mean(outdoor_temps) if outdoor_temps else None
        
        # Santral (ısıtma hattı) sıcaklık ortalamaları — hat sayısı lokasyona göre (R1)
        def _hat_degerleri(ad, alan):
            return [d["energy"]["hatlar"][ad][alan] for d in daily_data
                    if ad in (d["energy"].get("hatlar") or {}) and d["energy"]["hatlar"][ad].get(alan) is not None]

        _hat_adlari = []
        for d in daily_data:
            for _ad in (d["energy"].get("hatlar") or {}):
                if _ad not in _hat_adlari:
                    _hat_adlari.append(_ad)
        _sogutma = {ad: _hat_degerleri(ad, "cooling_temp") for ad in _hat_adlari}
        _isitma = {ad: _hat_degerleri(ad, "heating_temp") for ad in _hat_adlari}
        hat_ortalamalari = []
        for ad in _hat_adlari:
            _et = next((d["energy"]["hatlar"][ad].get("etiket") for d in daily_data
                        if ad in (d["energy"].get("hatlar") or {})), ad)
            hat_ortalamalari.append({"ad": ad, "etiket": _et,
                                     "sogutma": _safe_mean(_sogutma[ad]) if _sogutma[ad] else None,
                                     "isitma": _safe_mean(_isitma[ad]) if _isitma[ad] else None})
        _ilk2 = hat_ortalamalari[:2] + [{}] * (2 - len(hat_ortalamalari[:2]))
        avg_mas1_cooling, avg_mas2_cooling = _ilk2[0].get("sogutma"), _ilk2[1].get("sogutma")
        avg_mas1_heating, avg_mas2_heating = _ilk2[0].get("isitma"), _ilk2[1].get("isitma")

        # Yeni: Dönüş sıcaklıkları ortalaması (iç ortam göstergesi olarak):
        # önce bütün hatların soğutma, sonra ısıtma değerleri (eski sırayla aynı)
        all_return_temps = [v for ad in _hat_adlari for v in _sogutma[ad]] + \
                           [v for ad in _hat_adlari for v in _isitma[ad]]
# Düzeltme: NumPy tiplerini (int64/float64) standart float'a çevir
        all_return_temps = [float(x) for x in all_return_temps if x is not None]
        avg_return_temp = _safe_mean(all_return_temps) if all_return_temps else None
        
        # HVAC özet
        total_ahu = sum(d["hvac"]["total_ahu_count"] for d in daily_data)
        total_cooling_mode = sum(d["hvac"]["cooling_mode_count"] for d in daily_data)
        total_heating_mode = sum(d["hvac"]["heating_mode_count"] for d in daily_data)
        total_critical = sum(d["hvac"]["critical_count"] for d in daily_data)
        
        delta_t_values = [d["hvac"]["avg_delta_t"] for d in daily_data if d["hvac"]["avg_delta_t"]]
        avg_delta_t = _safe_mean(delta_t_values) if delta_t_values else None
        
        return {
            # Enerji toplamları
            "total_grid_consumption": total_grid,
            "total_cooling_consumption": total_cooling,
            "total_hospital_consumption": total_hospital,
            "total_gas": total_boiler_gas + total_cogen_gas,
            "total_boiler_gas": total_boiler_gas,
            "total_cogen_gas": total_cogen_gas,
            "total_cogen_production": total_cogen_production,
            "total_mcc_consumption": total_mcc,
            
            # Yeni: VRF, Su, Chiller toplamları
            "total_vrf_consumption": total_vrf,
            "total_water_consumption": total_water,
            "total_chiller_consumption": total_chiller,
            
            # Ortalamalar
            "avg_chiller_set_temp": avg_chiller_set,
            "avg_outdoor_temp": avg_outdoor_temp,
            
            # Yeni: MAS santral sıcaklıkları
            "avg_mas1_cooling_temp": avg_mas1_cooling,
            "avg_mas2_cooling_temp": avg_mas2_cooling,
            "avg_mas1_heating_temp": avg_mas1_heating,
            "avg_mas2_heating_temp": avg_mas2_heating,
            "hat_ortalamalari": hat_ortalamalari,      # [{"ad","etiket","sogutma","isitma"}], hat sırasıyla
            "avg_return_temp": avg_return_temp,

            # HVAC özet
            "total_ahu_analyzed": total_ahu or None,
            "cooling_mode_percentage": (total_cooling_mode / total_ahu * 100) if total_ahu > 0 else None,
            "heating_mode_percentage": (total_heating_mode / total_ahu * 100) if total_ahu > 0 else None,
            "total_critical_issues": total_critical if total_ahu > 0 else None,
            "avg_delta_t": avg_delta_t,      # SU ΔT'si; geçmişteki hvac_avg_delta_t santralde HAVA ΔT'sidir
        }
