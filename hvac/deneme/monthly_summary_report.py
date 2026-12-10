# monthly_summary_report.py
# Aylık Özet PDF Raporu Oluşturucu
# Her ayın 1'inde önceki ayın verilerini derleyerek kurumsal PDF rapor üretir.
# 10.12.2026: rapor içeriği monthly_report/enerji_donem_pdf.py'de; Enerji portalının
# "PDF Rapor" sekmesi de aynı fonksiyonu çağırır (iki yoldan aynı ay = aynı rapor).

from __future__ import annotations
import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)

import os
import json
from datetime import date, timedelta
from typing import Dict

import pandas as pd
# ─── Sabitler ───
BASE_DIR = os.path.dirname(os.path.abspath(__file__))

# Lokasyon bazlı dosya yolları (fallback: eski hardcoded yollar)
try:
    from location_manager import get_manager as _get_loc_mgr
    _lm = _get_loc_mgr()
    DATA_FILE = _lm.get_data_path("energy_data.csv")
    SETTINGS_FILE = _lm.get_data_path("configs/hvac_settings.json")
    REPORTS_DIR = _lm.get_data_path("monthly_reports_summary")
except Exception:
    DATA_FILE = yollar.yol("energy_data.csv", BASE_DIR)
    SETTINGS_FILE = yollar.yol("configs/hvac_settings.json", BASE_DIR)
    REPORTS_DIR = yollar.yol("monthly_reports_summary", BASE_DIR)
GAS_TO_KWH = 10.64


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


AYLAR = {
    1: "Ocak", 2: "Subat", 3: "Mart", 4: "Nisan",
    5: "Mayis", 6: "Haziran", 7: "Temmuz", 8: "Agustos",
    9: "Eylul", 10: "Ekim", 11: "Kasim", 12: "Aralik"
}


# ─── Veri Yükleme ───
def load_energy_data() -> pd.DataFrame:
    if not os.path.exists(DATA_FILE):
        return pd.DataFrame()
    df = pd.read_csv(DATA_FILE)
    if "Tarih" in df.columns:
        df["Tarih"] = pd.to_datetime(df["Tarih"], format="%Y-%m-%d", errors="coerce").dt.date
    return df


def load_hvac_history() -> pd.DataFrame:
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
    try:
        if os.path.exists(SETTINGS_FILE):
            with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                return float(data.get("BUILDING_AREA_M2", 0))
    except Exception:
        pass
    return 0.0



def ay_araligi(year: int, month: int):
    bas = date(year, month, 1)
    return bas, (bas.replace(day=28) + timedelta(days=4)).replace(day=1)


# ─── Ana Rapor Üretici ───
def onceki_ay():
    """(yıl, ay) — otomatik raporun ayı (bugünün bir önceki ayı)."""
    prev = date.today().replace(day=1) - timedelta(days=1)
    return prev.year, prev.month


def ay_verisi_var(year: int = None, month: int = None) -> bool:
    """O ay için en az bir günlük enerji satırı var mı (varsayılan: önceki ay).

    Otomatik aylık rapor veri yoksa ÜRETİLMEZ: yeni kurulan lokasyonda ilk açılışta içi boş bir rapor
    üretilip "1 rapor hazır" bildirimi çıkıyordu (13.11.2026 kurulum provası). Elle üretim etkilenmez.
    """
    if year is None or month is None:
        year, month = onceki_ay()
    try:
        return MonthlyReportGenerator._get_month_data(None, load_energy_data(), year, month)["days"] > 0
    except Exception:
        return True                      # emin değilsek eski davranış: rapor üretilir


def donem_bytes(bas: date, bit_haric: date) -> bytes:
    """[bas, bit_haric) dönem raporunun PDF içeriği. Otomatik aylık rapor ve portalın
    PDF Rapor sekmesi bunu kullanır: veri, HVAC geçmişi, alan ve bakım notu aynı yerden okunur."""
    from monthly_report.enerji_donem_pdf import donem_raporu_pdf
    bakim = None
    if bas.day == 1 and bit_haric == ay_araligi(bas.year, bas.month)[1]:
        try:
            from bakim_durum import rapor_notu
            bakim = rapor_notu(ay=f"{bas.year:04d}-{bas.month:02d}")
        except Exception:
            bakim = None
    return donem_raporu_pdf(load_energy_data(), bas, bit_haric,
                            hvac_df=load_hvac_history(), alan=load_building_area(), bakim_notu=bakim)


def rapor_bytes(year: int, month: int) -> bytes:
    """Aylık raporun PDF içeriği."""
    return donem_bytes(*ay_araligi(year, month))


class MonthlyReportGenerator:

    def __init__(self):
        os.makedirs(REPORTS_DIR, exist_ok=True)

    def generate(self, year: int = None, month: int = None) -> str:
        """Aylık rapor PDF'i oluştur (varsayılan: önceki ay); dosya yolunu döndürür."""
        if year is None or month is None:
            year, month = onceki_ay()
        icerik = rapor_bytes(year, month)
        ay_adi = AYLAR.get(month, str(month))
        filepath = os.path.join(REPORTS_DIR, f"aylik_rapor_{year}_{month:02d}_{ay_adi}.pdf")
        with open(filepath, "wb") as f:
            f.write(icerik)
        return filepath

    def _get_month_data(self, df: pd.DataFrame, year: int, month: int) -> Dict:
        """Ayın gün sayısı ve toplamı (ay_verisi_var bunu kullanır)."""
        if df is None or df.empty or "Tarih" not in df.columns:
            return {"total": 0, "days": 0}
        mask = df["Tarih"].apply(lambda d: bool(d) and d.year == year and d.month == month)
        mdf = df[mask]
        return {"total": float(pd.to_numeric(mdf.get("Toplam_Hastane_Tuketim_kWh", pd.Series(dtype=float)),
                                             errors="coerce").fillna(0).sum()),
                "days": int(len(mdf))}


if __name__ == "__main__":
    gen = MonthlyReportGenerator()
    path = gen.generate()
    print(f"Rapor olusturuldu: {path}")