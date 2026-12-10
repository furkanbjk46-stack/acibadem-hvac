# -*- coding: utf-8 -*-
# bakim_raporu.py
# Aylık Bakım Raporu PDF üretici — otomatik (ayın 5'i 17:00, önceki ay).
#
# BİÇİM (10.12.2026, kurumsal görünüm): Dijital Bakım Kartı ekranından elle üretilen PDF ile
# AYNI kalıp (static/index.html → exportMaintenanceReportPDF):
#   Kapak: "Dijital Bakım ve Bileşen Durum Raporu"
#   1. Özet               — beş gösterge kutusu
#   2. Santral × Bileşen Durumu — her hücre bileşenin durumu + özet + öncelik rozeti, lejant
#   3. Bileşen Bazında Dağılım  — her bileşen kaç santralde arızalı / bakımda / sağlam
#   4. Arıza ve Bakım Detayı    — bileşen adları, not, son güncelleme
#   Sayfa altı: kaynak + "Sayfa x / y"
# Aylık rapora özgü bilgi (ay bakım işareti ve denetim izi) Özet bölümünde tablo olarak durur —
# elle üretilen raporda bu bilgi yoktur, kaybolmasın.
#
# İki yerde ayrı ayrı bakım PDF'i çizilir (burada fpdf2, ekranda jsPDF). Biçim
# değişikliği YALNIZCA ikisinde birden yapılır; test_bakim_raporu.py iki kalıbın
# da aynı başlıkları/sütunları ürettiğini doğrular.

import yollar  # dosya yolları (ayar/ durum/ veri/; Faz 1)
import os
import json
import datetime
import logging

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CARDS_FILE = yollar.yol("configs/maintenance_cards.json", BASE_DIR)
TAKVIM_FILE = yollar.yol("configs/bakim_takvimi.json", BASE_DIR)
AUDIT_FILE = yollar.yol("configs/bakim_audit_log.jsonl", BASE_DIR)
OUT_DIR = yollar.yol("monthly_reports_summary", BASE_DIR)

# Bileşen sırası ekrandaki ile AYNI (index.html → components)
BILESENLER = ["heating_valve_body", "heating_valve_signal",
              "cooling_valve_body", "cooling_valve_signal",
              "supply_sensor", "return_sensor", "pressure_sensor"]

BILESEN_ETIKET = {
    "heating_valve_body":   "Isıtma Vanası Gövde",
    "heating_valve_signal": "Isıtma Vanası 0-10V",
    "cooling_valve_body":   "Soğutma Vanası Gövde",
    "cooling_valve_signal": "Soğutma Vanası 0-10V",
    "supply_sensor":        "Üfleme Sensörü",
    "return_sensor":        "Emiş Sensörü",
    "pressure_sensor":      "Basınç Sensörü",
}

# Tablo başlığında iki satır (ekrandaki compHead ile aynı)
BILESEN_BASLIK = {
    "heating_valve_body":   "Isıtma Vana\nGövde",
    "heating_valve_signal": "Isıtma Vana\n0-10V",
    "cooling_valve_body":   "Soğutma Vana\nGövde",
    "cooling_valve_signal": "Soğutma Vana\n0-10V",
    "supply_sensor":        "Üfleme\nSensörü",
    "return_sensor":        "Emiş\nSensörü",
    "pressure_sensor":      "Basınç\nSensörü",
}

# Renkler (RGB) — kurumsal palet, ekrandaki PDF ile birebir
LACIVERT = (22, 37, 61)
KIRMIZI  = (170, 30, 30)
TURUNCU  = (176, 82, 8)
YESIL    = (21, 115, 62)
GRI      = (150, 158, 170)
OK_ZEMIN = (233, 244, 236)
YOK_ZEMIN = (240, 242, 245)

KAYNAK = "Synergy — Mekanik Zeka · Dijital Bakım Kartları"
AY_TR = ["", "Ocak", "Şubat", "Mart", "Nisan", "Mayıs", "Haziran",
         "Temmuz", "Ağustos", "Eylül", "Ekim", "Kasım", "Aralık"]


def _oku(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def _tarih_tr(iso):
    if not iso:
        return "—"
    try:
        s = str(iso).replace("Z", "+00:00")
        d = datetime.datetime.fromisoformat(s)
        if d.tzinfo is not None:
            d = d.astimezone()          # UTC kaydı yerel saate (ekrandaki PDF ile aynı)
        return d.strftime("%d.%m.%Y %H:%M")
    except Exception:
        return "—"


def santral_ozetleri(cards):
    """Kartları ekrandaki PDF ile AYNI özet yapısına çevirir.

    Dönen her kayıt: santral adı, bileşen durumları, arızalı/bakımdaki bileşen
    adları, özet metni ve öncelik rozeti. Sıra: önce arızalılar, sonra
    bakımdakiler, sonra ada göre (ekrandaki summary.sort ile aynı)."""
    toplam = len(BILESENLER)
    ozetler = []
    for ad, kart in (cards or {}).items():
        durumlar, arizali, bakimda = {}, [], []
        for comp in BILESENLER:
            val = kart.get(comp) or "OK"
            durumlar[comp] = val
            if val == "FAULTY":
                arizali.append(BILESEN_ETIKET[comp])
            elif val == "MAINTENANCE":
                bakimda.append(BILESEN_ETIKET[comp])
        f, m = len(arizali), len(bakimda)
        saglam = sum(1 for c in BILESENLER if durumlar[c] == "OK")
        if f:
            rozet, rozet_renk = "KRİTİK / ACİL", KIRMIZI
        elif m:
            rozet, rozet_renk = "ORTA", TURUNCU
        else:
            rozet, rozet_renk = "DÜŞÜK", GRI
        if m == toplam:
            ozet = "Santral bakımda\n(%d / %d bileşen)" % (toplam, toplam)
        elif f + m == 0:
            ozet = "Sağlam %d / %d" % (saglam, toplam)
        else:
            ozet = "\n".join([s for s in ("%d arızalı" % f if f else "",
                                          "%d bakımda" % m if m else "") if s])
        ozetler.append({
            "ad": ad, "durumlar": durumlar, "arizali": arizali, "bakimda": bakimda,
            "f": f, "m": m, "saglam": saglam, "ozet": ozet,
            "rozet": rozet, "rozet_renk": rozet_renk,
            "notlar": (kart.get("notes") or kart.get("not") or "").strip(),
            "guncel": kart.get("_updated_at"),
        })
    ozetler.sort(key=lambda s: (0 if s["f"] else 1, 0 if s["m"] else 1, s["ad"]))
    return ozetler


def bilesen_dagilimi(ozetler):
    """Her bileşen için [etiket, arızalı, bakımda, sağlam, yok] (ekrandaki tabloyla aynı)."""
    satirlar = []
    for comp in BILESENLER:
        say = {"FAULTY": 0, "MAINTENANCE": 0, "OK": 0, "N/A": 0}
        for s in ozetler:
            v = s["durumlar"].get(comp, "OK")
            say[v if v in say else "OK"] += 1
        satirlar.append([BILESEN_ETIKET[comp], say["FAULTY"], say["MAINTENANCE"], say["OK"], say["N/A"]])
    return satirlar


def veri_var(year: int = None, month: int = None) -> bool:
    """Raporlanacak bir şey var mı: bakım kartı, o ayın takvim işareti ya da o ayın denetim kaydı.

    Otomatik aylık bakım raporu hiçbiri yoksa ÜRETİLMEZ (yeni kurulan lokasyonda boş rapor; 13.11.2026
    kurulum provası). Elle üretim etkilenmez.
    """
    if year is None or month is None:
        onceki = datetime.datetime.now().replace(day=1) - datetime.timedelta(days=1)
        year, month = onceki.year, onceki.month
    ay_str = "%04d-%02d" % (year, month)
    try:
        if _oku(CARDS_FILE).get("cards") or _oku(TAKVIM_FILE).get(ay_str):
            return True
        with open(AUDIT_FILE, "r", encoding="utf-8") as f:
            for satir in f:
                try:
                    if str(json.loads(satir).get("ts", "")).startswith(ay_str):
                        return True
                except ValueError:
                    continue
        return False
    except FileNotFoundError:
        return False
    except Exception:
        return True                      # emin değilsek eski davranış: rapor üretilir


def _matris(pdf, ozetler):
    """Santral × bileşen matrisi (kurumsal görünüm; ekrandaki autoTable ile aynı sütunlar)."""
    from monthly_report.kurumsal_pdf import ZEMIN, CIZGI, METIN
    HUCRE = {
        "FAULTY":      ("ARIZALI", KIRMIZI, (255, 255, 255)),
        "MAINTENANCE": ("BAKIMDA", TURUNCU, (255, 255, 255)),
        "OK":          ("✓", OK_ZEMIN, YESIL),
        "N/A":         ("—", YOK_ZEMIN, GRI),
    }
    W = pdf.W
    sabit = [32, 34, 38]                       # santral, özet, öncelik (mm)
    cw = (W - sum(sabit)) / len(BILESENLER)
    gen = [sabit[0]] + [cw] * len(BILESENLER) + sabit[1:]
    bas = ["Santral"] + [BILESEN_BASLIK[c] for c in BILESENLER] + ["Özet", "Öncelik"]

    def cizgi(x1, y1, x2, y2, renk=CIZGI, k=0.25):
        pdf.set_draw_color(*renk)
        pdf.set_line_width(k)
        pdf.line(x1, y1, x2, y2)

    def baslik(y0):
        h = 11.0
        pdf.set_fill_color(*ZEMIN)
        pdf.rect(pdf.SOL, y0, W, h, "F")
        cizgi(pdf.SOL, y0, pdf.SOL + W, y0, LACIVERT, 0.5)
        x = pdf.SOL
        for i, b in enumerate(bas):
            satir = b.split("\n")
            pdf.yazi("B", 7.6, LACIVERT)
            ty = y0 + (h - len(satir) * 3.6) / 2
            for s in satir:
                pdf.set_xy(x, ty)
                pdf.cell(gen[i], 3.6, s, align="L" if i == 0 else "C")
                ty += 3.6
            x += gen[i]
        cizgi(pdf.SOL, y0 + h, pdf.SOL + W, y0 + h, LACIVERT, 0.3)
        return y0 + h

    pdf.yer_ac(26)
    y = baslik(pdf.get_y())
    for s in ozetler:
        ozet_satir = s["ozet"].split("\n")
        h = max(9.0, len(ozet_satir) * 3.8 + 3.0)
        if y + h > pdf.page_break_trigger:
            pdf.add_page()
            y = baslik(pdf.get_y())
        x = pdf.SOL
        pdf.yazi("B", 8, METIN)
        pdf.set_xy(x + 1.5, y)
        pdf.cell(gen[0] - 2, h, s["ad"])
        x += gen[0]
        for i, comp in enumerate(BILESENLER):
            yazi, zemin, renk = HUCRE.get(s["durumlar"][comp], HUCRE["OK"])
            pdf.set_fill_color(*zemin)
            pdf.rect(x + 0.6, y + 0.6, gen[1 + i] - 1.2, h - 1.2, "F")
            pdf.yazi("B", 7.4 if yazi in ("ARIZALI", "BAKIMDA") else 10, renk)
            pdf.set_xy(x, y)
            pdf.cell(gen[1 + i], h, yazi, align="C")
            x += gen[1 + i]
        gi = len(BILESENLER) + 1
        pdf.yazi("B", 7.6, KIRMIZI if s["f"] else (TURUNCU if s["m"] else YESIL))
        ty = y + (h - len(ozet_satir) * 3.8) / 2
        for satir in ozet_satir:
            pdf.set_xy(x, ty)
            pdf.cell(gen[gi], 3.8, satir, align="C")
            ty += 3.8
        x += gen[gi]
        pdf.yazi("B", 7.2, (255, 255, 255))
        bw, bh = pdf.get_string_width(s["rozet"]) + 6, 5.2
        bx, by = x + (gen[gi + 1] - bw) / 2, y + (h - bh) / 2
        pdf.set_fill_color(*s["rozet_renk"])
        pdf.rect(bx, by, bw, bh, "F", round_corners=True, corner_radius=2.4)
        pdf.set_xy(bx, by)
        pdf.cell(bw, bh, s["rozet"], align="C")
        y += h
        cizgi(pdf.SOL, y, pdf.SOL + W, y)
    cizgi(pdf.SOL, y, pdf.SOL + W, y, LACIVERT, 0.5)
    pdf.set_y(y + 4)

    # Lejant
    pdf.yer_ac(8)
    lx, ly = pdf.SOL, pdf.get_y()
    for renk, yazi in ((KIRMIZI, "ARIZALI — müdahale gerekli"),
                       (TURUNCU, "BAKIMDA — bakım sürüyor"),
                       (YESIL, "✓ Sağlam"),
                       (GRI, "— Bu santralde yok (N/A)")):
        pdf.set_fill_color(*renk)
        pdf.rect(lx, ly + 0.8, 3, 3, "F")
        pdf.yazi("", 8, METIN)
        pdf.set_xy(lx + 4.5, ly)
        tw = pdf.get_string_width(yazi)
        pdf.cell(tw + 1, 4.6, yazi)
        lx += tw + 12
    pdf.set_y(ly + 8)


def rapor_bytes(year: int, month: int, now: datetime.datetime = None) -> bytes:
    """Aylık bakım raporunun PDF içeriği."""
    from monthly_report.kurumsal_pdf import KurumsalPDF, SOLUK

    now = now or datetime.datetime.now()
    ay_str = "%04d-%02d" % (year, month)
    ay_adi = "%s %d" % (AY_TR[month], year)

    cards = (_oku(CARDS_FILE).get("cards") or {})
    takvim_kayit = _oku(TAKVIM_FILE).get(ay_str) or {}
    ozetler = santral_ozetleri(cards)

    # Denetim izi: bu ay elle susturma sayısı + hâlâ aktif susturmalar
    elle_susturma = 0
    try:
        with open(AUDIT_FILE, "r", encoding="utf-8") as f:
            for satir in f:
                try:
                    k = json.loads(satir)
                    if k.get("neden") == "elle susturma" and str(k.get("ts", "")).startswith(ay_str):
                        elle_susturma += 1
                except Exception:
                    pass
    except Exception:
        pass
    simdi_iso = now.isoformat(timespec="seconds")
    aktif_susturma = [f"{ad} · {BILESEN_ETIKET[k]}"
                      for ad, c in cards.items() for k in BILESENLER
                      if ((c.get(k + "_meta") or {}).get("suppressed_until") or "") > simdi_iso]

    pdf = KurumsalPDF(alt_bilgi=f"{KAYNAK} · {ay_adi}", yatay=True)
    pdf.add_page()
    pdf.kapak("Acıbadem Hastanesi · Mekanik Zeka", "Dijital Bakım ve Bileşen Durum Raporu",
              [("Dönem:", ay_adi), ("Kapsam:", "Tüm Santraller"),
               ("Oluşturma:", now.strftime("%d.%m.%Y %H:%M"))])

    # ── 1. Özet ──
    pdf.bolum("1. Özet")
    arizali_santral = sum(1 for s in ozetler if s["f"])
    bakimda_santral = sum(1 for s in ozetler if not s["f"] and s["m"])
    arizali_bilesen = sum(s["f"] for s in ozetler)
    bakimda_bilesen = sum(s["m"] for s in ozetler)
    pdf.kpi_izgara([
        {"etiket": "Santral", "deger": str(len(ozetler))},
        {"etiket": "Arızalı Santral", "deger": str(arizali_santral), "deger_renk": KIRMIZI if arizali_santral else None},
        {"etiket": "Bakımdaki Santral", "deger": str(bakimda_santral), "deger_renk": TURUNCU if bakimda_santral else None},
        {"etiket": "Arızalı Bileşen", "deger": str(arizali_bilesen), "deger_renk": KIRMIZI if arizali_bilesen else None},
        {"etiket": "Bakımdaki Bileşen", "deger": str(bakimda_bilesen), "deger_renk": TURUNCU if bakimda_bilesen else None},
    ], sutun=5, yukseklik=17)

    # Aylık rapora özgü: bakım işareti ve denetim izi
    if takvim_kayit.get("yapildi"):
        isaret = {"metin": "%s santral bakımları YAPILDI olarak işaretlendi (%s)"
                           % (ay_adi, takvim_kayit.get("tarih", "")), "renk": YESIL, "kalin": True}
    else:
        isaret = {"metin": "%s ayında santral bakımları YAPILMAMIŞTIR (aylık bakım işareti girilmedi)."
                           % ay_adi, "renk": KIRMIZI, "kalin": True}
    sus_renk = KIRMIZI if (elle_susturma or aktif_susturma) else None
    pdf.tablo(["Aylık kontrol", "Durum"], [
        ["Aylık bakım işareti", isaret],
        ["Denetim izi", {"metin": "Bu ay %d elle susturma" % elle_susturma, "renk": sus_renk}],
        ["Aktif susturulmuş bileşen", {"metin": ", ".join(aktif_susturma) if aktif_susturma else "Yok",
                                       "renk": sus_renk}],
    ], [28, 100], ["L", "L"])

    if not ozetler:
        pdf.paragraf("Bakım kartı kaydı bulunamadı.", 10, SOLUK)
        return bytes(pdf.output())

    # ── 2. Santral × bileşen matrisi ──
    pdf.bolum("2. Santral × Bileşen Durumu")
    _matris(pdf, ozetler)

    # ── 3. Bileşen bazında dağılım ──
    pdf.bolum("3. Bileşen Bazında Dağılım")
    satirlar = []
    for et, f, m, ok, yok in bilesen_dagilimi(ozetler):
        satirlar.append([et, {"metin": str(f), "renk": KIRMIZI if f else None, "kalin": bool(f)},
                         {"metin": str(m), "renk": TURUNCU if m else None, "kalin": bool(m)},
                         str(ok), str(yok)])
    pdf.tablo(["Bileşen", "Arızalı", "Bakımda", "Sağlam", "Yok (N/A)"], satirlar,
              [40, 15, 15, 15, 15], ["L", "R", "R", "R", "R"], boyut=8.6, dolgu=2.4)

    # ── 4. Arıza ve bakım detayı ──
    detay = [s for s in ozetler if s["f"] or s["m"] or s["notlar"]]
    if detay:
        pdf.bolum("4. Arıza ve Bakım Detayı")
        satirlar = []
        for d in detay:
            bakim_txt = ("Tüm bileşenler\n(santral bakımda)" if d["m"] == len(BILESENLER)
                         else ("\n".join(d["bakimda"]) if d["bakimda"] else "—"))
            satirlar.append([
                d["ad"],
                {"metin": "\n".join(d["arizali"]) if d["arizali"] else "—",
                 "renk": KIRMIZI if d["arizali"] else GRI, "kalin": bool(d["arizali"])},
                {"metin": bakim_txt, "renk": TURUNCU if bakim_txt != "—" else GRI, "kalin": bakim_txt != "—"},
                {"metin": d["notlar"] or "—", "renk": None if d["notlar"] else GRI},
                _tarih_tr(d["guncel"]),
            ])
        pdf.tablo(["Santral", "Arızalı Bileşenler", "Bakımdaki Bileşenler", "Not", "Son Güncelleme"],
                  satirlar, [30, 50, 50, 90, 30], ["L", "L", "L", "L", "L"])
    return bytes(pdf.output())


def generate(year: int = None, month: int = None) -> str:
    """Bakım raporu PDF'ini üret ve dosya yolunu döndür.
    year/month verilmezse: önceki ay (aylık enerji raporuyla aynı kapsam)."""
    now = datetime.datetime.now()
    if year is None or month is None:
        onceki = (now.replace(day=1) - datetime.timedelta(days=1))
        year, month = onceki.year, onceki.month
    icerik = rapor_bytes(year, month, now)
    os.makedirs(OUT_DIR, exist_ok=True)
    dosya = os.path.join(OUT_DIR, "bakim_raporu_%04d%02d.pdf" % (year, month))
    with open(dosya, "wb") as f:
        f.write(icerik)
    logging.info("Aylık bakım raporu oluşturuldu: %s", dosya)
    return dosya
