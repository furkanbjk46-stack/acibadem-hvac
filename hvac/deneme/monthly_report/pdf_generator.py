# pdf_generator.py
# Aylık Birleşik Tasarruf Raporu PDF oluşturucu
# Kurumsal görünüm (10.12.2026): kurumsal_pdf.KurumsalPDF — bölümler (verisi olmayan atlanır, numara kaymaz):
#   1. Özet göstergeler ve yıllık karşılaştırma
#   2. Chiller yükü ve hesaplanan COP (birlesik.chiller_bolumu çıktısı)
#   3. Chiller ve kazan çalışması (analiz_ozet.cihazlar çıktısı)
#   4. Çok yıllık trend ve tüketim tahmini (grafik PDF içinde çizilir)
#   5. Tüketim alışkanlıkları ve santral davranışı (tasarruf/rapor.aylik_bolum çıktısı)
#   6. Öncelikli aksiyonlar ve önceki önerilerin takibi
# Giriş / çıkış öncekiyle aynı: generate(...) → PDF bytes.

from __future__ import annotations

import re
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from .kurumsal_pdf import (KurumsalPDF, ARDUVAZ, KIRMIZI, SOLUK, TURUNCU, YESIL,
                           temizle, tr_kucuk, tr_sayi, tr_yuzde)

KURUM = "Acıbadem Hastanesi"
SISTEM = "HVAC Enerji Yönetim Sistemi"
RAPOR_ADI = "Aylık Birleşik Tasarruf Raporu"


def _durum_renk(status: Optional[str]):
    return {"positive": YESIL, "negative": KIRMIZI}.get(status or "", None)


def _tasarruf_araligi(s: str) -> str:
    """'5-10%' → '%5–10' ; '3-5%' → '%3–5'."""
    s = temizle(s)
    m = re.fullmatch(r"%?\s*([\d.,]+)\s*[-–]\s*([\d.,]+)\s*%?", s)
    if m:
        return f"%{m.group(1)}–{m.group(2)}"
    m = re.fullmatch(r"%?\s*([\d.,]+)\s*%?", s)
    return f"%{m.group(1)}" if m else s


def _cumle(s: str) -> str:
    s = s.strip()
    return s if not s or s[-1] in ".!?:)" else s + "."


def _oneri_parcala(mesaj: str) -> Tuple[str, str]:
    """Kural mesajını (gövde, önerilen aksiyon) olarak ayırır. İlk satır ünlemli başlıksa atılır
    (başlık zaten kural adı); 'ÖNERİ' / büyük harfli 'X VE ÖNERİLER:' satırından sonrası aksiyondur."""
    satirlar = [temizle(s) for s in str(mesaj or "").splitlines()]
    satirlar = [s for s in satirlar if s]
    if satirlar and satirlar[0].endswith("!") and len(satirlar) > 1:
        satirlar = satirlar[1:]
    govde, aksiyon, hedef = [], [], None
    for s in satirlar:
        bas = re.match(r"^(ÖNERİ(LER)?|ÖNERI)\s*:?\s*(.*)$", s)
        buyuk = s.endswith(":") and s[:-1].upper() == s[:-1] and len(s) > 4
        if hedef is None and (bas or buyuk):
            hedef = aksiyon
            if bas and bas.group(3):
                aksiyon.append(bas.group(3))
            continue
        s = re.sub(r"^[-•*]\s*", "", s)
        s = re.sub(r"^Karşılaştırma:\s*", "", s)
        (hedef if hedef is not None else govde).append(_cumle(s))
    return " ".join(govde), " ".join(aksiyon)


def _kalin_bas(satir: str, sinir: int = 95) -> Tuple[Optional[str], str]:
    """'Başlık (ayrıntı): metin' → ('Başlık (ayrıntı):', 'metin'); iki nokta yoksa (None, satır)."""
    i = satir.find(":")
    if 0 < i <= sinir and not satir[:i].strip().isdigit():
        return satir[:i + 1], satir[i + 1:].strip()
    return None, satir


class MonthlyReportPDFGenerator:
    """Aylık Birleşik Tasarruf Raporu PDF oluşturucu (kurumsal görünüm)."""

    AYLAR = {1: "Ocak", 2: "Şubat", 3: "Mart", 4: "Nisan", 5: "Mayıs", 6: "Haziran",
             7: "Temmuz", 8: "Ağustos", 9: "Eylül", 10: "Ekim", 11: "Kasım", 12: "Aralık"}
    AY_KISA = {1: "Oca", 2: "Şub", 3: "Mar", 4: "Nis", 5: "May", 6: "Haz",
               7: "Tem", 8: "Ağu", 9: "Eyl", 10: "Eki", 11: "Kas", 12: "Ara"}

    def __init__(self):
        self.pdf: Optional[KurumsalPDF] = None

    def generate(self, year: int, month: int,
                 unified_data: Dict,
                 yoy_analysis: Dict,
                 recommendations: List[Dict],
                 charts: Dict[str, bytes] = None,
                 forecast_data: Dict = None,
                 aliskanlik: Dict = None,
                 chiller: Dict = None,
                 veri_notlari: List[str] = None,
                 cihazlar: Dict = None) -> bytes:
        """PDF rapor oluştur. ``charts`` (portalın plotly görselleri) kurumsal düzende kullanılmaz;
        uyumluluk için parametre olarak kalır."""
        ay_adi = self.AYLAR.get(month, str(month))
        self.yil, self.ay = year, month
        self.donem = f"{ay_adi} {year}"
        self.olusturma = datetime.now().strftime("%d.%m.%Y %H:%M")
        self.pdf = KurumsalPDF(alt_bilgi=f"{KURUM} · {RAPOR_ADI} ({self.donem})")
        self.pdf.add_page()
        self.pdf.kapak(f"{KURUM} · {SISTEM}", RAPOR_ADI,
                       [("Dönem:", self.donem), ("Oluşturma:", self.olusturma)])

        summary = (unified_data or {}).get("summary", {}) or {}
        yoy_analysis = yoy_analysis or {}
        from .birlesik import set_onerisini_birlestir
        recommendations = set_onerisini_birlestir(recommendations or [], aliskanlik)

        self.bolum_no = 0
        self._bolum_ozet(summary, yoy_analysis, veri_notlari or [], ay_adi)
        self._bolum_chiller(chiller)
        self._bolum_cihazlar(cihazlar)
        if forecast_data:
            self._bolum_tahmin(year, forecast_data)
        self._bolum_aliskanlik(aliskanlik)
        self._bolum_aksiyonlar(recommendations, aliskanlik, summary)

        self.pdf.ln(2)
        self.pdf.paragraf(f"Bu rapor {SISTEM} tarafından {self.olusturma} tarihinde otomatik oluşturulmuştur.",
                          boyut=8, renk=SOLUK, hiza="C")
        return bytes(self.pdf.output())

    def _bolum_basligi(self, metin: str):
        self.bolum_no += 1
        self.pdf.bolum(f"{self.bolum_no}. {metin}")

    # ─── Özet ───
    def _bolum_ozet(self, s: Dict, yoy: Dict, veri_notlari: List[str], ay_adi: str):
        p = self.pdf
        self._bolum_basligi("Özet Göstergeler ve Yıllık Karşılaştırma")
        comp = yoy.get("comparisons", {}) or {}
        onceki = yoy.get("previous_summary", {}) or {}
        onceki_yil = yoy.get("previous_year") or (self.yil - 1)

        def kutu(etiket, anahtar, birim, ondalik=0, yon="lower_better", derece=False):
            """Bu ayın değeri; altında geçen yılın aynı ayı ve farkı (°C'de fark derece, diğerlerinde yüzde)."""
            cur = s.get(anahtar)
            d = comp.get(anahtar) or {}
            prev = d.get("previous", onceki.get(anahtar))
            if anahtar in ("total_cogen_gas", "total_water_consumption") and not cur and prev:
                cur = None                       # girilmemiş sayaç "0 tüketim" değildir
            k = dict(etiket=etiket, deger=f"{tr_sayi(cur, ondalik)} {birim}".strip() if cur is not None else "Veri yok")
            if cur is None or prev is None:
                k["alt"] = f"{ay_adi} {onceki_yil}: veri yok"
                return k
            k["alt"] = f"{ay_adi} {onceki_yil}: {tr_sayi(prev, ondalik)}"
            if derece:
                fark = float(cur) - float(prev)
                k["vurgu"] = ("+" if fark > 0 else "") + f"{tr_sayi(fark, 1)} °C"
            elif prev:
                fark = (float(cur) - float(prev)) / float(prev) * 100
                k["vurgu"] = tr_yuzde(fark)
            else:
                return k
            # ekranda 0,0 görünen fark ve hiç gaz kaydı olmayan ay renklenmez
            if yon == "neutral" or abs(fark) < 0.05 or (anahtar == "total_boiler_gas" and not cur):
                k["vurgu_renk"] = ARDUVAZ
            else:
                iyi = (fark < 0) if yon == "lower_better" else (fark > 0)
                k["vurgu_renk"] = YESIL if iyi else KIRMIZI
            return k

        sapma = s.get("model_sapma_pct")
        beklenen = dict(etiket="Beklenene Göre Tüketim", deger=tr_yuzde(sapma) if sapma is not None else "Veri yok",
                        alt="hava ve takvime göre" if sapma is not None else "ay bitince hesaplanır",
                        deger_renk=None if not sapma else (KIRMIZI if sapma > 0 else YESIL))
        kutular = [
            kutu("Hastane Toplam", "total_hospital_consumption", "kWh"),
            kutu("Şebeke Tüketimi", "total_grid_consumption", "kWh"),
            kutu("Soğutma Tüketimi", "total_cooling_consumption", "kWh"),
            kutu("MCC Tüketimi", "total_mcc_consumption", "kWh"),
            kutu("Kojen Üretimi", "total_cogen_production", "kWh", yon="neutral"),
            kutu("Kojen Doğalgazı", "total_cogen_gas", "m³", yon="neutral"),
            kutu("Kazan Doğalgazı", "total_boiler_gas", "m³"),
            kutu("Su Tüketimi", "total_water_consumption", "m³"),
            beklenen,
            kutu("Ort. Chiller Set", "avg_chiller_set_temp", "°C", 1, "higher_better", derece=True),
            kutu("Ort. Dış Hava", "avg_outdoor_temp", "°C", 1, "neutral", derece=True),
        ]
        if (s.get("total_vrf_consumption") or 0) > 0:
            kutular.append(kutu("VRF / Split Tüketimi", "total_vrf_consumption", "kWh"))
        p.kpi_izgara(kutular, sutun=4, yukseklik=24)
        p.paragraf(f"Kutuların altında geçen yılın aynı ayı ({ay_adi} {onceki_yil}) ve farkı yer alır; "
                   "yeşil iyileşme, kırmızı kötüleşmedir. Beklenene göre tüketim: gerçekleşenin, tahmin modelinin "
                   "aynı hava ve takvim için hesapladığı tüketimden farkıdır.", boyut=8, renk=SOLUK)
        for n in veri_notlari:
            p.madde(n, "Veri notu:", boyut=8.5)
        if veri_notlari:
            p.ln(1.5)

    # ─── Chiller yükü ───
    def _bolum_chiller(self, c: Optional[Dict]):
        if not c or not c.get("ozet"):
            return
        from .birlesik import chiller_kaynak_metni
        p, o = self.pdf, c["ozet"]
        self._bolum_basligi("Chiller Yükü ve Hesaplanan COP")
        gun = lambda t: t.strftime("%d.%m.%Y")
        p.kpi_izgara([
            dict(etiket="En Düşük Yük", deger=tr_yuzde(o["min"], 0, isaret=False), alt=gun(o["min_tarih"])),
            dict(etiket="Ortalama Yük", deger=tr_yuzde(o["ort"], 0, isaret=False), alt=f"{o['gun']} gün"),
            dict(etiket="En Yüksek Yük", deger=tr_yuzde(o["max"], 0, isaret=False), alt=gun(o["max_tarih"])),
            dict(etiket="Hesaplanan COP", deger=tr_sayi(o["cop"], 2), alt="ay ortalaması"),
        ], sutun=4)
        if len(c.get("aylar") or []) >= 2:
            satirlar = [[f"{self.AYLAR[a['ay']]} {a['yil']}", str(a["gun"]), tr_yuzde(a["min"], 0, isaret=False),
                         tr_yuzde(a["ort"], 0, isaret=False), tr_yuzde(a["max"], 0, isaret=False),
                         tr_sayi(a["adet"], 1), tr_sayi(a["cop"], 2)] for a in c["aylar"]]
            p.tablo(["Ay", "Gün", "En düşük", "Ortalama", "En yüksek", "Çalışan chiller", "Hesaplanan COP"], satirlar,
                    [34, 14, 22, 22, 22, 30, 32], ["L"] + ["R"] * 6)
        ust, alt = c["ust_gun"], c["alt_gun"]
        p.madde(f"yük {ust} gün %{c['ust_sinir']:g} sınırının üstüne çıktı; en az {c['alt_adet']:g} chiller çalışırken "
                f"{alt} gün %{c['alt_sinir']:g} sınırının altında kaldı."
                + (" Önerileri son bölümdedir." if ust or alt else " Sınır dışı gün yok."), "Kural sınırları:")
        p.yer_ac(14)                                   # açıklama iki sayfaya bölünmesin
        p.paragraf(chiller_kaynak_metni(o), boyut=8, renk=SOLUK)

    # ─── Chiller ve kazan çalışması ───
    def _bolum_cihazlar(self, c: Optional[Dict]):
        if not c or not c.get("satirlar"):
            return
        from .analiz_ozet import kaynak_metni, tablo_satirlari
        p = self.pdf
        self._bolum_basligi("Chiller ve Kazan Çalışması")
        bas, satirlar = tablo_satirlari(c)
        for s, r in zip(satirlar, c["satirlar"]):
            if r["kritik"] >= 1:                       # tek okumalık (birkaç dakika) sonuç vurgulanmaz
                s[4] = dict(metin=s[4], renk=KIRMIZI, kalin=True)
        p.tablo(bas, satirlar, [22, 26, 26, 24, 24, 24] + [28, 28] * (len(bas) > 6), ["L"] + ["R"] * (len(bas) - 1))
        p.yer_ac(18)                                   # açıklama iki sayfaya bölünmesin
        p.paragraf(kaynak_metni(c), boyut=8, renk=SOLUK)

    # ─── Trend ve tahmin ───
    def _bolum_tahmin(self, year: int, fc: Dict):
        p = self.pdf
        try:
            yillar = fc.get("yearly_summary") or []
            aylik = fc.get("monthly_forecast") or []
            tasarruf = fc.get("savings") or {}
            alan = fc.get("building_area") or 0
            if not yillar and not aylik:
                return
            self._bolum_basligi(f"Çok Yıllık Trend ve {year} Tüketim Tahmini")

            if len(yillar) >= 2:
                p.alt_baslik(f"Çok Yıllık Özet ({yillar[0]['year']} – {yillar[-1]['year']})", bosluk=0)
                bas = ["Yıl", "Gün", "Toplam (kWh)", "Şebeke (kWh)", "Chiller (kWh)"]
                gen, hiz = [16, 12, 30, 30, 30], ["L", "R", "R", "R", "R"]
                if alan > 0:
                    bas.append("kWh/m²")
                    gen.append(18)
                    hiz.append("R")
                satirlar = []
                for y in yillar:
                    r = [str(y["year"]), str(y["days"]), tr_sayi(y["total_kwh"]), tr_sayi(y["grid_kwh"]),
                         tr_sayi(y["chiller_kwh"])]
                    if alan > 0:
                        r.append(tr_sayi(y.get("kwh_per_m2"), 1))
                    satirlar.append(r)
                p.tablo(bas, satirlar, gen, hiz)

            if tasarruf.get("savings_total_kwh") is not None:
                y_bu, y_on, fark = tasarruf["year"], tasarruf["prev_year"], float(tasarruf["savings_total_kwh"])
                r = YESIL if fark >= 0 else KIRMIZI          # pozitif: tasarruf
                gun = f"kWh ({tasarruf['ortak_gun']} gün)" if tasarruf.get("ortak_gun") else "kWh"
                p.kpi_izgara([
                    dict(etiket=f"{y_on} Tüketimi", deger=tr_sayi(tasarruf["expected_total"]), alt=gun),
                    dict(etiket=f"{y_bu} Tüketimi", deger=tr_sayi(tasarruf["curr_total"]), alt=gun),
                    dict(etiket="Toplam Tasarruf" if fark >= 0 else "Toplam Artış", deger=f"{tr_sayi(abs(fark))} kWh",
                         deger_renk=r, alt=f"{y_on} yılına göre:", vurgu=tr_yuzde(-tasarruf["savings_total_pct"]),
                         vurgu_renk=r),
                ], sutun=3)
                if tasarruf.get("ortak_gun"):
                    p.paragraf(f"İki yılın aynı günleri karşılaştırılmıştır: 01.01 – {tasarruf['son_gun']}, iki yılda da "
                               f"tüketimi bilinen {tasarruf['ortak_gun']} gün.", boyut=8, renk=SOLUK)

            if aylik:
                p.yer_ac(62 + 19 + 24)                     # başlık, açıklama ve grafik aynı sayfada kalsın
                p.alt_baslik(f"{year} Aylık Tüketim Tahmini ve Sapma Analizi", bosluk=0)
                notu = re.sub(r"^Tahmin:\s*", "", temizle(fc.get("yontem_notu") or ""))
                if notu:
                    p.paragraf(notu[:1].replace("i", "İ").upper() + notu[1:], renk=SOLUK)
                # rapor ayından sonraki aylar (ör. Kasım raporunda yarım Aralık) grafiğe girmez
                if year == self.yil:
                    aylik = [a for a in aylik if (a.get("month") or 0) <= self.ay]
                gercekli = [a for a in aylik if a.get("actual_total") is not None]
                gosterilen = gercekli or aylik
                kat, tah, ger, etk = [], [], [], []
                kismi = False
                for a in gosterilen:
                    ad = self.AY_KISA.get(a.get("month"), str(a.get("month_name", ""))[:3])
                    if a.get("is_partial"):
                        ad += "*"
                        kismi = True
                    kat.append(ad)
                    tah.append(a.get("forecast_total"))
                    ger.append(a.get("actual_total"))
                    sap = a.get("deviation_total_pct")
                    etk.append((tr_yuzde(sap), KIRMIZI if sap > 0 else YESIL) if sap is not None else None)
                buyuk = max([v for v in tah + ger if v is not None] or [0]) >= 1e6
                p.cubuk_grafik(kat, tah, ger, "Tahmin (kWh)", "Gerçekleşen (kWh)", etk,
                               eksen_bicim=(lambda v: tr_sayi(v / 1e6, 1) + "M") if buyuk else None)
                notlar = []
                if kismi:
                    notlar.append("* Ay henüz tamamlanmadı; gerçekleşen kısmi.")
                o = fc.get("olcut") or {}
                if o.get("MAPE") is not None:
                    notlar.append("Model doğruluğu: ortalama sapma %%%s, CV(RMSE) %%%s, NMBE %%%s%s." % (
                        tr_sayi(o["MAPE"], 1), tr_sayi(o.get("CVRMSE"), 1), tr_sayi(o.get("NMBE"), 1),
                        " (ASHRAE Guideline 14 sınırları içinde)" if o.get("ashrae_g14") else ""))
                if notlar:
                    p.paragraf(" ".join(notlar), boyut=8, renk=SOLUK)
        except Exception:
            pass  # Tahmin hatası PDF akışını durdurmasın

    # ─── Alışkanlıklar ───
    def _bolum_aliskanlik(self, m: Optional[Dict]):
        if not m:
            return
        p = self.pdf
        self._bolum_basligi("Tüketim Alışkanlıkları ve Santral Davranışı (Son 12 Ay)")
        if m.get("pencere"):
            p.paragraf(f"Analiz dönemi: {m['pencere'][0]} – {m['pencere'][1]} ({m.get('gun', 0)} gün). "
                       "Bayram ve tatil günleri ayrı değerlendirilir.", renk=SOLUK)
            p.ln(1.5)
        if m.get("ritim"):
            anahtarlar = list(m["ritim"][0].keys())
            ad = {"Ölçüt": "Günlük Ortalama Ölçüt", "Bayram/tatil": "Bayram / Tatil"}
            satirlar = []
            for r in m["ritim"]:
                # Kazan doğalgazı gün tipine göre kıyaslanmaz: kojenin çalışıp çalışmamasına bağlıdır
                if "kazan" in tr_kucuk(str(r[anahtarlar[0]])):
                    continue
                satir = [r[anahtarlar[0]]]
                taban = _sayi(r.get(anahtarlar[1])) if len(anahtarlar) > 1 else None
                for k in anahtarlar[1:]:
                    v = _sayi(r.get(k))
                    sapan = taban and v is not None and k != anahtarlar[1] and abs(v / taban - 1) >= 0.5
                    satir.append(dict(metin=r.get(k, ""), kalin=bool(sapan)))
                satirlar.append(satir)
            p.tablo([ad.get(k, k) for k in anahtarlar], satirlar,
                    [52] + [24] * (len(anahtarlar) - 1), ["L"] + ["R"] * (len(anahtarlar) - 1))

        maddeler = list(m.get("aliskanliklar") or []) + list(m.get("ogrenme") or [])
        if maddeler:
            p.alt_baslik("Öne Çıkan Operasyonel Bulgular", bosluk=0)
            for satir in maddeler:
                bas, govde = _kalin_bas(temizle(satir))
                p.madde(govde, bas)

        gun_ici = list(m.get("gun_ici") or [])
        if gun_ici:
            p.alt_baslik("Gün İçi Santral Davranışı (AHU Okumaları)")
            if gun_ici[0].startswith("Gün içi santral verisi"):
                p.paragraf("Veri aralığı" + gun_ici[0][len("Gün içi santral verisi"):], renk=SOLUK)
                p.ln(1.5)
                gun_ici = gun_ici[1:]
            for satir in gun_ici:
                bas, govde = _kalin_bas(temizle(satir))
                p.madde(govde, bas)

    # ─── Aksiyonlar ve takip ───
    def _bolum_aksiyonlar(self, recs: List[Dict], m: Optional[Dict], s: Dict):
        p = self.pdf
        m = m or {}
        self._bolum_basligi("Öncelikli Aksiyonlar ve Önceki Önerilerin Takibi")
        no = 0
        for r in recs:
            no += 1
            sev = r.get("severity", "INFO")
            etiket, renk = {"CRITICAL": ("Kritik", KIRMIZI), "WARNING": ("Uyarı", TURUNCU)}.get(
                sev, ("Bilgi", ARDUVAZ))
            baslik = temizle(r.get("name", ""))
            if r.get("savings_potential"):
                ar = _tasarruf_araligi(r["savings_potential"])
                baslik += f" ({ar})" if "%" in ar else f" (tasarruf potansiyeli: {tr_kucuk(ar)})"
            govde, aksiyon = _oneri_parcala(r.get("message", ""))
            p.aksiyon(f"{no}. {baslik}", etiket, renk,
                      [(None, govde), ("Önerilen Aksiyon:", aksiyon)])

        for b in m.get("bulgular") or []:
            no += 1
            etiket = b.get("durum", "")
            if b.get("kayit_durum"):
                etiket += " · " + b["kayit_durum"]
            p.aksiyon(f"{no}. {b.get('baslik', '')}", etiket, ARDUVAZ, [
                (None, b.get("kanit", "")),
                ("Önerilen Aksiyon:", b.get("oneri", "")),
                ("Tahmini Tasarruf:", b.get("tasarruf") or ""),
                (None, b.get("olculebilirlik") or ""),
                (None, b.get("guven") or ""),
            ])
        if not no:
            p.paragraf("Bu dönem için öncelikli aksiyon bulunmamaktadır.", renk=SOLUK)
            p.ln(2)
        if m.get("alt_bulgular"):
            p.paragraf("Düşük öncelikli bulgular: " + "; ".join(b["baslik"] for b in m["alt_bulgular"]) + ".",
                       boyut=8.5, renk=SOLUK)
            p.ln(2)

        if m.get("sonuclar"):
            p.alt_baslik("Önceki Önerilerin Takip Tablosu")
            satirlar = []
            for r in m["sonuclar"]:
                tahmin = r.get("Tahmin edilen") or "—"
                satirlar.append([r.get("Öneri", ""), r.get("Uygulama", ""),
                                 "—" if tahmin.strip() in ("-", "") else tahmin, r.get("Sonuç", "")])
            p.tablo(["Öneri", "Uygulama", "Tahmini Etki", "Ölçüm Durumu"], satirlar,
                    [52, 22, 24, 60], ["L", "L", "R", "L"])

        notlar: List[Tuple[Optional[str], str]] = []
        if s.get("total_ahu_analyzed"):
            hvac = (f"{s.get('hvac_days_with_data', 0)} gün analiz │ Günde ortalama {s['total_ahu_analyzed']} santral, "
                    f"{tr_sayi(s.get('total_critical_issues') or 0, 1)} kritik ve "
                    f"{tr_sayi(s.get('total_warning_issues') or 0, 1)} uyarı"
                    + (" (günün bütün analizleri)" if s.get("sorun_yontem") == "gun_boyu" else ""))
            if s.get("cooling_mode_percentage") is not None and s.get("heating_mode_percentage") is not None:
                hvac += (f" │ Soğutmada {tr_yuzde(s['cooling_mode_percentage'], 0, isaret=False)}, "
                         f"ısıtmada {tr_yuzde(s['heating_mode_percentage'], 0, isaret=False)}")
            if s.get("hvac_avg_delta_t") is not None:
                hvac += f" │ Ort. hava ΔT (üfleme–emiş): {tr_sayi(s['hvac_avg_delta_t'], 1)} °C"
        else:
            hvac = "Bu ay için HVAC analiz kaydı yok"
        notlar.append(("HVAC Santral Özeti:", hvac + "."))
        for k in m.get("kalite") or []:
            k = temizle(k)
            e = re.match(r"^\[(.+?)\]\s*(.*)$", k)
            if e:
                ic = e.group(1).replace("→", " → ")
                ic = " ".join(tr_kucuk(w).capitalize() if w.isalpha() else w for w in ic.split())
                notlar.append((f"Veri Kalitesi Notu ({ic}):", e.group(2)))
            else:
                notlar.append(("Veri Kalitesi Notu:", k))
        p.not_kutusu(notlar)


def _sayi(v) -> Optional[float]:
    try:
        return float(str(v).replace(".", "").replace(",", "."))
    except (TypeError, ValueError):
        return None
