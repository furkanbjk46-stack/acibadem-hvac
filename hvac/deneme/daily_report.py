# daily_report.py
# Günlük Özet PDF Raporu Oluşturucu
# Her gün belirlenen saatte önceki günün verilerini derleyerek kurumsal PDF rapor üretir.
# 10.12.2026: kurumsal görünüm (monthly_report/kurumsal_pdf.py); grafikler dış kütüphane
# (matplotlib / kaleido) gerektirmeden PDF içinde çizilir.

from __future__ import annotations
import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)

import os
import json
from datetime import date, datetime, timedelta
from typing import Dict, List, Optional

import pandas as pd

# ─── Sabitler ───
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Lokasyon bazlı dosya yolları (fallback: eski hardcoded yollar)
try:
    from location_manager import get_manager as _get_loc_mgr
    _lm = _get_loc_mgr()
    DATA_FILE = _lm.get_data_path("energy_data.csv")
    SETTINGS_FILE = _lm.get_data_path("configs/hvac_settings.json")
    REPORTS_DIR = _lm.get_data_path("daily_reports")
except Exception:
    DATA_FILE = yollar.yol("energy_data.csv", BASE_DIR)
    SETTINGS_FILE = yollar.yol("configs/hvac_settings.json", BASE_DIR)
    REPORTS_DIR = yollar.yol("daily_reports", BASE_DIR)
GAS_TO_KWH = 10.64  # 1 m³ doğalgaz ≈ 10.64 kWh
KURUM = "Acıbadem Hastanesi"
SISTEM = "Enerji Yönetim Sistemi"
GUNLER = ["Pazartesi", "Salı", "Çarşamba", "Perşembe", "Cuma", "Cumartesi", "Pazar"]

# Günlük rapordaki kalemler: anahtar → sütun
_SUTUN = {
    "hastane": "Toplam_Hastane_Tuketim_kWh",
    "sebeke": "Sebeke_Tuketim_kWh",
    "kojen": "Kojen_Uretim_kWh",
    "sogutma": "Toplam_Sogutma_Tuketim_kWh",
    "chiller": "Chiller_Tuketim_kWh",
    "mcc": "MCC_Tuketim_kWh",
    "vrf": "VRF_Split_Tuketim_kWh",
    "kojen_gaz": "Kojen_Dogalgaz_m3",
    "kazan_gaz": "Kazan_Dogalgaz_m3",
    "su": "Su_Tuketimi_m3",
    "dis_hava": "Dis_Hava_Sicakligi_C",
    "chiller_set": "Chiller_Set_Temp_C",
    "chiller_yuk": "Chiller_Load_Percent",
}


def _calculate_chiller_cop(load_percent: float) -> float:
    """2000 KW Chiller Performans Eğrisi — doğrusal interpolasyon."""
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
    return round(y0 + (y1 - y0) * (p - x0) / (x1 - x0), 2)


def _sayi(v) -> Optional[float]:
    try:
        v = float(v)
        return None if v != v else v
    except (TypeError, ValueError):
        return None


# ─── Veri Yükleme ───
def load_energy_data() -> pd.DataFrame:
    """energy_data.csv'den enerji verilerini yükle."""
    if not os.path.exists(DATA_FILE):
        return pd.DataFrame()
    df = pd.read_csv(DATA_FILE)
    if "Tarih" in df.columns:
        df["Tarih"] = pd.to_datetime(df["Tarih"], format="%Y-%m-%d", errors="coerce").dt.date
    return df


def load_hvac_history() -> pd.DataFrame:
    """HVAC analiz geçmişini yükle."""
    try:
        from monthly_report.hvac_history import HVACHistoryManager
        mgr = HVACHistoryManager()
        df = mgr.load_history()
        if not df.empty and "Tarih" in df.columns:
            df["Tarih"] = pd.to_datetime(df["Tarih"], format="%Y-%m-%d", errors="coerce").dt.date
        return df
    except Exception:
        return pd.DataFrame()


def load_building_area() -> float:
    """Hastane m² bilgisini settings'ten yükle."""
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return float(data.get("BUILDING_AREA_M2", 0))
    except Exception:
        pass
    return 0.0


def load_last_analysis() -> List[Dict]:
    """Son HVAC analiz sonuçlarını yükle."""
    try:
        results_file = yollar.yol("configs/last_analysis.json", BASE_DIR)
        if os.path.exists(results_file):
            with open(results_file, "r", encoding="utf-8") as f:
                return json.load(f)
    except Exception:
        pass
    return []


class DailyReportGenerator:

    def __init__(self):
        os.makedirs(REPORTS_DIR, exist_ok=True)

    def generate(self, target_date: date = None) -> str:
        """Günlük rapor PDF'i oluştur (varsayılan: dün); dosya yolunu döndürür."""
        if target_date is None:
            target_date = date.today() - timedelta(days=1)
        icerik = self.rapor_bytes(target_date)
        filepath = os.path.join(REPORTS_DIR, f"gunluk_rapor_{target_date.strftime('%Y%m%d')}.pdf")
        with open(filepath, "wb") as f:
            f.write(icerik)
        return filepath

    def rapor_bytes(self, target_date: date, df: pd.DataFrame = None, hvac_df: pd.DataFrame = None,
                    building_area: float = None, bakim_notu: Optional[str] = "oku") -> bytes:
        from monthly_report.kurumsal_pdf import (KurumsalPDF, kiyas_karti, tr_sayi, tr_yuzde,
                                                 ARDUVAZ, KIRMIZI, YESIL, SOLUK)
        df = load_energy_data() if df is None else df
        hvac_df = load_hvac_history() if hvac_df is None else hvac_df
        area = load_building_area() if building_area is None else building_area
        if bakim_notu == "oku":
            try:
                from bakim_durum import rapor_notu
                bakim_notu = rapor_notu()
            except Exception:
                bakim_notu = None

        dun = target_date - timedelta(days=1)
        r = self._get_day_data(df, target_date)
        c = self._get_day_data(df, dun)
        hvac = self._get_hvac_day(hvac_df, target_date)
        tarih_txt = f"{target_date:%d.%m.%Y} {GUNLER[target_date.weekday()]}"
        olusturma = datetime.now().strftime("%d.%m.%Y %H:%M")

        pdf = KurumsalPDF(alt_bilgi=f"{KURUM} · Günlük Enerji Raporu · {target_date:%d.%m.%Y}")
        pdf.add_page()
        pdf.kapak(f"{KURUM} · {SISTEM}", "Günlük Enerji Raporu",
                  [("Tarih:", tarih_txt), ("Oluşturma:", olusturma)])

        # ── 1. Özet göstergeler ──
        pdf.bolum("1. Özet Göstergeler")
        if not r:
            pdf.paragraf(f"{target_date:%d.%m.%Y} için enerji verisi girilmemiş.", 9, KIRMIZI)
        once = f"{dun:%d.%m}"
        k = lambda et, an, bir, yon="dusuk_iyi", ond=0, der=False: kiyas_karti(
            et, r.get(an), c.get(an), bir, ond, yon, once, derece=der)
        kutular = [
            k("Hastane Toplam", "hastane", "kWh"),
            k("Şebeke", "sebeke", "kWh"),
            k("Kojen Üretimi", "kojen", "kWh", "notr"),
            k("Soğutma", "sogutma", "kWh"),
            k("MCC", "mcc", "kWh"),
        ]
        if (r.get("vrf") or 0) > 0 or (c.get("vrf") or 0) > 0:
            kutular.append(k("VRF / Split", "vrf", "kWh"))
        kutular += [
            k("Kojen Doğalgazı", "kojen_gaz", "m³", "notr"),
            k("Kazan Doğalgazı", "kazan_gaz", "m³"),
            k("Su", "su", "m³"),
            k("Dış Hava", "dis_hava", "°C", "notr", 1, True),
            k("Chiller Set", "chiller_set", "°C", "yuksek_iyi", 1, True),
        ]
        pdf.kpi_izgara(kutular, sutun=4, yukseklik=24)
        pdf.paragraf(f"Kartların altında önceki günün ({dun:%d.%m.%Y}) değeri ve değişim yazar; yeşil iyileşme, "
                     "kırmızı kötüleşme demektir. Kojen kalemleri tek başına iyi/kötü sayılmaz.", 8, SOLUK)

        if area and area > 0 and r.get("hastane"):
            pdf.alt_baslik(f"Metrekare Başına Tüketim ({tr_sayi(area)} m²)")
            m2 = lambda v: tr_sayi((v or 0) / area, 3)
            pdf.kpi_izgara([
                {"etiket": "Toplam kWh/m²", "deger": m2(r.get("hastane"))},
                {"etiket": "Soğutma kWh/m²", "deger": m2(r.get("sogutma"))},
                {"etiket": "Isıtma kWh/m² (kazan gazı)", "deger": m2((r.get("kazan_gaz") or 0) * GAS_TO_KWH)},
            ], sutun=3, yukseklik=17)

        # ── 2. Son 7 gün ──
        gunler = [target_date - timedelta(days=i) for i in range(6, -1, -1)]
        bu = [self._get_day_data(df, g).get("hastane") for g in gunler]
        gecen = [self._get_day_data(df, g - timedelta(days=7)).get("hastane") for g in gunler]
        if sum(v is not None for v in bu) >= 2:
            pdf.bolum("2. Son 7 Gün")
            pdf.paragraf("Hastane toplam tüketimi (kWh); açık çubuk bir önceki haftanın aynı günü.", 8.5, SOLUK)
            pdf.cubuk_grafik([f"{g:%d.%m}" for g in gunler], gecen, bu, "Önceki hafta", "Bu hafta",
                             yukseklik=50)

        # ── 3. HVAC performansı ──
        pdf.bolum("3. HVAC Performansı")
        if hvac:
            kritik, uyari = hvac.get("critical", 0), hvac.get("warning", 0)
            saglik = max(0, 100 - (kritik * 15) - (uyari * 5))
            pdf.kpi_izgara([
                {"etiket": "Kritik", "deger": str(kritik), "deger_renk": KIRMIZI if kritik else None},
                {"etiket": "Uyarı", "deger": str(uyari)},
                {"etiket": "Optimal", "deger": str(hvac.get("optimal", 0))},
                {"etiket": "Toplam Ekipman", "deger": str(hvac.get("total_eq", 0))},
                {"etiket": "Sağlık Skoru", "deger": f"%{saglik}",
                 "vurgu": "İyi" if saglik >= 80 else "Dikkat" if saglik >= 50 else "Kritik",
                 "vurgu_renk": YESIL if saglik >= 80 else ARDUVAZ if saglik >= 50 else KIRMIZI},
            ], sutun=5, yukseklik=20.5)
            kap_renk = {"YETERLI": YESIL, "NORMAL": ARDUVAZ, "DIKKAT": ARDUVAZ, "YETERSIZ": KIRMIZI}
            def kap(ad, durum, vana):
                return [ad, {"metin": str(durum), "renk": kap_renk.get(str(durum)), "kalin": True},
                        f"%{tr_sayi(vana, 1)}" if _sayi(vana) is not None else "—"]
            pdf.tablo(["AHU kapasitesi", "Durum", "Ortalama vana açıklığı"], [
                kap("Soğutma", hvac.get("cooling_capacity"), hvac.get("cooling_valve_avg")),
                kap("Isıtma", hvac.get("heating_capacity"), hvac.get("heating_valve_avg")),
            ], [40, 30, 30], ["L", "L", "R"])
            pdf.paragraf("Sağlık skoru = 100 − (kritik × 15 + uyarı × 5). Ortalama skor: "
                         + (f"{tr_sayi(hvac['avg_score'], 1)} / 10" if hvac.get('avg_score') is not None else "—")
                         + " (düşük daha iyi).", 8, SOLUK)
        else:
            pdf.paragraf("Bu gün için HVAC analiz kaydı bulunamadı.", 9, SOLUK)

        # ── 4. Değerlendirme ──
        pdf.bolum("4. Değerlendirme")
        for bas, metin in self._degerlendirme(r, c, hvac, area, tr_sayi, tr_yuzde):
            pdf.madde(metin, bas)

        notlar = []
        if bakim_notu:
            notlar.append(("Aylık bakım:", bakim_notu))
        notlar.append((None, f"Bu rapor {SISTEM} tarafından {olusturma} tarihinde otomatik oluşturulmuştur."))
        pdf.ln(2)
        pdf.not_kutusu(notlar)
        return bytes(pdf.output())

    def _get_day_data(self, df: pd.DataFrame, d: date) -> Dict:
        """Belirli bir günün enerji verileri (yalnız dolu alanlar)."""
        if df is None or df.empty or "Tarih" not in df.columns:
            return {}
        rows = df[df["Tarih"] == d]
        if rows.empty:
            return {}
        row = rows.iloc[-1]
        out = {}
        for an, sut in _SUTUN.items():
            v = _sayi(row.get(sut))
            if v is not None:
                out[an] = v
        if (out.get("chiller_yuk") or 0) <= 0:
            out.pop("chiller_yuk", None)
        if (out.get("chiller_set") or 0) <= 0:
            out.pop("chiller_set", None)
        return out

    def _get_hvac_day(self, df: pd.DataFrame, d: date) -> Dict:
        """HVAC analiz geçmişinden günlük özet."""
        if df is None or df.empty or "Tarih" not in df.columns:
            return {}
        rows = df[df["Tarih"] == d]
        if rows.empty:
            return {}
        row = rows.iloc[-1]  # Son analiz
        return {
            "critical": int(_sayi(row.get("Kritik_Sorun_Adet")) or 0),
            "warning": int(_sayi(row.get("Uyari_Adet")) or 0),
            "optimal": int(_sayi(row.get("Optimal_Adet")) or 0),
            "total_eq": int(_sayi(row.get("Toplam_Ekipman")) or 0),
            "avg_score": _sayi(row.get("Ort_Skor")),   # eski kayıtlarda yok → "—"
            "cooling_capacity": row.get("AHU_Sogutma_Kapasite") or "VERİ YOK",
            "heating_capacity": row.get("AHU_Isitma_Kapasite") or "VERİ YOK",
            "cooling_valve_avg": row.get("AHU_Ort_Sogutma_Vana"),
            "heating_valve_avg": row.get("AHU_Ort_Isitma_Vana"),
        }

    def _degerlendirme(self, r: Dict, c: Dict, hvac: Dict, area: float, tr_sayi, tr_yuzde) -> List:
        m = []
        t, ct = r.get("hastane") or 0, c.get("hastane") or 0
        if t and ct:
            f = (t - ct) / ct * 100
            if f < -5:
                m.append(("Tüketim azaldı:", f"Hastane toplam tüketimi önceki güne göre {tr_yuzde(f)} değişti."))
            elif f > 5:
                m.append(("Tüketim arttı:", f"Hastane toplam tüketimi önceki güne göre {tr_yuzde(f)} değişti; "
                                             "nedeninin incelenmesi önerilir."))
            else:
                m.append(("Tüketim benzer:", f"Hastane toplam tüketimi önceki günle benzer ({tr_yuzde(f)})."))
        else:
            m.append(("Karşılaştırma:", "Önceki gün verisi bulunmadığından karşılaştırma yapılamadı."))
        if t and r.get("sogutma") is not None:
            m.append(("Soğutma payı:", f"Soğutmanın hastane toplamındaki payı {tr_yuzde(r['sogutma'] / t * 100, 1, False)}."))
        if r.get("chiller_yuk"):
            m.append(("Chiller COP:", f"Yük %{tr_sayi(r['chiller_yuk'], 1)} için hesaplanan COP "
                                      f"{tr_sayi(_calculate_chiller_cop(r['chiller_yuk']), 2)}."))
        if area and area > 0 and t:
            m.append(("Metrekare:", f"Metrekare başına {tr_sayi(t / area, 3)} kWh ({tr_sayi(area)} m² üzerinden)."))
        if hvac:
            kritik, uyari = hvac.get("critical", 0), hvac.get("warning", 0)
            saglik = max(0, 100 - kritik * 15 - uyari * 5)
            if saglik >= 80:
                m.append(("HVAC:", f"Sistem sağlığı iyi (%{saglik})."))
            elif saglik >= 50:
                m.append(("HVAC:", f"Sistem sağlığı dikkat gerektiriyor (%{saglik}): {kritik} kritik, {uyari} uyarı."))
            else:
                m.append(("HVAC:", f"Sistem sağlığı kritik seviyede (%{saglik}): {kritik} kritik sorun acil müdahale bekliyor."))
        return m


# ─── Doğrudan çalıştırma ───
if __name__ == "__main__":
    gen = DailyReportGenerator()
    path = gen.generate()
    print(f"Rapor olusturuldu: {path}")
