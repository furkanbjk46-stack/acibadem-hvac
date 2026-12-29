# kurumsal_pdf.py
# Kurumsal PDF görünümü (10.12.2026): lacivert başlık çizgisi, serif bölüm başlıkları,
# ince çizgili KPI ızgarası, açık gri başlıklı tablolar, sayfa altı "Sayfa x / y".
#
# Yazı tipi: lokasyon PC'sine yamayla font dosyası gönderilemez (yama yalnız metin taşır).
# Bu yüzden önce Windows'un her kurulumda gelen fontları (gövde: Segoe UI, başlık: Georgia)
# kullanılır; bulunmazsa programla birlikte gelen fonts/DejaVuSans*.ttf'ye düşülür.
# Bir fontta olmayan karakter (ör. sembol) için DejaVu yedek font olarak eklenir.
# Grafikler dış kütüphane (matplotlib / kaleido) gerektirmeden PDF çizim komutlarıyla çizilir.

from __future__ import annotations

import math
import os
import re
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from fpdf import FPDF

import logging
logging.getLogger("fontTools.subset").setLevel(logging.ERROR)   # Segoe UI'nin MERG tablosu uyarısı (zararsız)

Renk = Tuple[int, int, int]

LACIVERT: Renk = (22, 37, 61)
ARDUVAZ: Renk = (52, 72, 102)        # alt başlık
ETIKET: Renk = (96, 116, 142)        # KPI etiketi
SOLUK: Renk = (112, 126, 146)        # açıklama / alt yazı
METIN: Renk = (38, 46, 58)
CIZGI: Renk = (220, 226, 233)
ZEMIN: Renk = (245, 247, 250)
KIRMIZI: Renk = (170, 30, 30)
YESIL: Renk = (21, 115, 62)
TURUNCU: Renk = (176, 82, 8)
GRAFIK_ACIK: Renk = (213, 222, 233)

_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D\u2B50\u2B55\u231A-\u231B\u23E9-\u23FA]")


def temizle(metin) -> str:
    """Emoji ve görünmez birleştiricileri atar; Türkçe ve tipografik karakterler korunur."""
    if metin is None:
        return ""
    s = _EMOJI.sub("", str(metin)).replace("\u00a0", " ")
    return re.sub(r"[ \t]{2,}", " ", s).strip()


def md_kacis(metin: str) -> str:
    """fpdf2 markdown işaretlerini (**, __, --) metnin kendisinde etkisizleştirir."""
    return metin.replace("**", "*\u200b*").replace("__", "_\u200b_").replace("--", "-\u200b-")


def tr_buyuk(metin: str) -> str:
    return metin.replace("i", "İ").replace("ı", "I").upper()


def tr_kucuk(metin: str) -> str:
    return metin.replace("I", "ı").replace("İ", "i").lower()


def tr_sayi(v, ondalik: int = 0) -> str:
    """1851847.0 → '1.851.847' ; ondalik=1 → '1.851.847,0'."""
    if v is None:
        return "—"
    try:
        s = f"{float(v):,.{ondalik}f}"
    except (TypeError, ValueError):
        return str(v)
    return s.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def tr_yuzde(v, ondalik: int = 1, isaret: bool = True) -> str:
    """3.27 → '+%3,3' ; -26.77 → '-%26,8'."""
    if v is None:
        return "—"
    v = float(v)
    s = tr_sayi(abs(v), ondalik)
    on = ("+" if v > 0 else "-" if v < 0 else "") if isaret else ("-" if v < 0 else "")
    return f"{on}%{s}"


def _font_adaylari():
    win = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
    yerel = Path(__file__).resolve().parent.parent / "fonts"
    linux = Path("/usr/share/fonts/truetype/dejavu")
    dejavu = {
        "": [yerel / "DejaVuSans.ttf", win / "DejaVuSans.ttf", linux / "DejaVuSans.ttf"],
        "B": [yerel / "DejaVuSans-Bold.ttf", win / "DejaVuSans-Bold.ttf", linux / "DejaVuSans-Bold.ttf"],
    }
    govde = {"": [win / "segoeui.ttf"], "B": [win / "segoeuib.ttf"], "I": [win / "segoeuii.ttf"]}
    baslik = {"": [win / "georgia.ttf"], "B": [win / "georgiab.ttf"]}
    return govde, baslik, dejavu


def _ilk(yollar: Sequence[Path]) -> Optional[str]:
    for p in yollar:
        try:
            if p.exists():
                return str(p)
        except OSError:
            continue
    return None


class KurumsalPDF(FPDF):
    """A4 dikey, kurumsal görünüm. ``alt_bilgi`` her sayfanın altında solda yazılır."""

    SOL = 17.0
    SAG = 17.0

    def __init__(self, alt_bilgi: str = "", yatay: bool = False):
        super().__init__(orientation="L" if yatay else "P", unit="mm", format="A4")
        self.alt_bilgi = alt_bilgi
        self.set_margins(self.SOL, 15, self.SAG)
        self.set_auto_page_break(auto=True, margin=20)
        self.alias_nb_pages("{nb}")
        self.G, self.B = self._fontlari_kur()
        self.W = self.w - self.SOL - self.SAG

    # ─── Yazı tipleri ───
    def _fontlari_kur(self) -> Tuple[str, str]:
        govde, baslik, dejavu = _font_adaylari()
        dj_n, dj_b = _ilk(dejavu[""]), _ilk(dejavu["B"])
        if dj_n:
            self.add_font("dejavu", "", dj_n)
            self.add_font("dejavu", "B", dj_b or dj_n)
            self.add_font("dejavu", "I", dj_n)
        g_n, g_b = _ilk(govde[""]), _ilk(govde["B"])
        if g_n and g_b:
            self.add_font("govde", "", g_n)
            self.add_font("govde", "B", g_b)
            self.add_font("govde", "I", _ilk(govde["I"]) or g_n)
            g = "govde"
        else:
            g = "dejavu" if dj_n else "helvetica"
        b_n, b_b = _ilk(baslik[""]), _ilk(baslik["B"])
        if b_n and b_b:
            self.add_font("baslik", "", b_n)
            self.add_font("baslik", "B", b_b)
            b = "baslik"
        else:
            b = g
        if dj_n and g != "dejavu":
            self.set_fallback_fonts(["dejavu"])
        return g, b

    @property
    def font_ozeti(self) -> str:
        return "%s / %s" % ({"govde": "Segoe UI"}.get(self.G, self.G), {"baslik": "Georgia"}.get(self.B, self.B))

    def yazi(self, stil: str = "", boyut: float = 9, renk: Renk = METIN, aile: Optional[str] = None):
        self.set_font(aile or self.G, stil, boyut)
        self.set_text_color(*renk)

    def footer(self):
        self.set_y(-13)
        self.set_draw_color(*CIZGI)
        self.yazi("", 8, SOLUK)
        self.set_x(self.SOL)
        self.cell(self.W - 30, 5, self.alt_bilgi)
        self.yazi("B", 8, LACIVERT)
        self.cell(30, 5, f"Sayfa {self.page_no()} / {{nb}}", align="R")

    # ─── Yerleşim yardımcıları ───
    def yer_ac(self, h: float):
        """h mm sığmıyorsa yeni sayfa."""
        if self.get_y() + h > self.page_break_trigger:
            self.add_page()

    def yatay_cizgi(self, y: float, renk: Renk = CIZGI, kalinlik: float = 0.25):
        self.set_draw_color(*renk)
        self.set_line_width(kalinlik)
        self.line(self.SOL, y, self.SOL + self.W, y)

    def kapak(self, ust: str, baslik: str, sag: List[Tuple[str, str]]):
        """İlk sayfanın başı: kalın lacivert çizgi, küçük üst etiket, serif başlık, sağda dönem bilgisi."""
        self.set_fill_color(*LACIVERT)
        self.rect(self.SOL, 12, self.W, 1.1, "F")
        self.set_xy(self.SOL, 18)
        self.yazi("B", 8, ETIKET)
        self.set_char_spacing(0.6)
        self.cell(self.W * 0.62, 4, tr_buyuk(ust))
        self.set_char_spacing(0)
        self.set_xy(self.SOL, 23.5)
        self.yazi("B", 19, LACIVERT, self.B)
        self.cell(self.W * 0.66, 10, baslik)
        y = 32.5 - 5 * len(sag)          # 2 satır: 22,5 ; 3 satır: 17,5
        for etiket, deger in sag:
            self.yazi("", 9, ARDUVAZ)
            dw = self.get_string_width(deger)
            self.yazi("B", 9, LACIVERT)
            ew = self.get_string_width(etiket + " ")
            self.set_xy(self.SOL + self.W - dw - ew, y)
            self.cell(ew, 5, etiket + " ")
            self.yazi("", 9, ARDUVAZ)
            self.cell(dw, 5, deger)
            y += 5
        self.yatay_cizgi(36.5, CIZGI, 0.3)
        self.set_y(42)

    def bolum(self, baslik: str):
        self.yer_ac(26)
        if self.get_y() > (45 if self.page == 1 else self.t_margin + 1):     # kapağın / sayfa başının altında boşluk var
            self.ln(5)
        self.set_x(self.SOL)
        self.yazi("B", 13.5, LACIVERT, self.B)
        self.cell(self.W, 8, baslik)
        self.ln(8.5)
        self.yatay_cizgi(self.get_y(), LACIVERT, 0.45)
        self.ln(4)

    def alt_baslik(self, metin: str, bosluk: float = 2.0):
        self.yer_ac(14)
        self.ln(bosluk)
        self.set_x(self.SOL)
        self.yazi("B", 10, ARDUVAZ)
        self.cell(self.W, 6, metin)
        self.ln(6.5)

    def paragraf(self, metin: str, boyut: float = 9, renk: Renk = METIN, satir: float = 4.6,
                 girinti: float = 0.0, hiza: str = "L", md: bool = False):
        self.set_x(self.SOL + girinti)
        self.yazi("", boyut, renk)
        self.multi_cell(self.W - girinti, satir, metin if md else temizle(metin), align=hiza, markdown=md,
                        new_x="LMARGIN", new_y="NEXT")

    def madde(self, metin: str, kalin_bas: Optional[str] = None, boyut: float = 9, renk: Renk = METIN):
        """Madde işaretli satır; kalin_bas verilirse başta kalın yazılır."""
        metin = md_kacis(temizle(metin))
        govde = (f"**{md_kacis(temizle(kalin_bas))}** {metin}" if kalin_bas else metin)
        self.yer_ac(9)
        y = self.get_y()
        self.yazi("", boyut, renk)
        self.set_xy(self.SOL + 2.2, y)
        self.cell(3, 4.7, "•")
        self.set_xy(self.SOL + 6, y)
        self.multi_cell(self.W - 6, 4.7, govde, markdown=True, align="L", new_x="LMARGIN", new_y="NEXT")
        self.ln(0.9)

    # ─── KPI ızgarası ───
    def kpi_izgara(self, kutular: List[Dict], sutun: int = 4, yukseklik: float = 20.5):
        """kutular: {etiket, deger, alt, vurgu, vurgu_renk, deger_renk}. alt + vurgu yan yana yazılır."""
        if not kutular:
            return
        gw = self.W / sutun
        satirlar = [kutular[i:i + sutun] for i in range(0, len(kutular), sutun)]
        self.yer_ac(yukseklik * min(2, len(satirlar)) + 2)
        y0 = self.get_y()
        self.yatay_cizgi(y0)
        for s_i, satir in enumerate(satirlar):
            self.yer_ac(yukseklik + 1)
            y = self.get_y() if s_i else y0
            for k_i, k in enumerate(satir):
                x = self.SOL + k_i * gw
                if k_i:
                    self.set_draw_color(*CIZGI)
                    self.set_line_width(0.25)
                    self.line(x, y, x, y + yukseklik)
                self.set_xy(x + 3.5, y + 3)
                self.yazi("B", 8.3, ETIKET)
                self.cell(gw - 6, 4, temizle(k.get("etiket", "")))
                self.set_xy(x + 3.5, y + 8)
                self.yazi("B", 13, k.get("deger_renk") or LACIVERT)
                deger = temizle(k.get("deger", ""))
                while self.get_string_width(deger) > gw - 6 and self.font_size_pt > 9:
                    self.set_font_size(self.font_size_pt - 0.5)
                self.cell(gw - 6, 6, deger)
                self.set_xy(x + 3.5, y + 14.5)
                alt = temizle(k.get("alt", ""))
                vurgu = temizle(k.get("vurgu", ""))
                self.yazi("B", 8, METIN)
                vw = self.get_string_width(vurgu)
                self.yazi("", 8, SOLUK)
                aw = self.get_string_width(alt + " ")
                alt_satira = bool(vurgu and alt and aw + vw > gw - 6)   # sığmıyorsa fark ikinci satıra
                self.cell(aw + 0.1 if vurgu and not alt_satira else gw - 6, 4, alt)
                if vurgu:
                    if alt_satira:
                        self.set_xy(x + 3.5, y + 18.5)
                    self.yazi("B", 8, k.get("vurgu_renk") or METIN)
                    self.cell(gw - 6, 4, vurgu)
            self.set_y(y + yukseklik)
            self.yatay_cizgi(self.get_y())
        self.ln(3)

    # ─── Tablo ───
    def tablo(self, basliklar: Sequence[str], satirlar: Sequence[Sequence], genislik: Sequence[float],
              hiza: Optional[Sequence[str]] = None, ilk_kalin: bool = True, boyut: float = 8.8,
              dolgu: float = 4.0):
        """Hücre: metin ya da {metin, renk, kalin}. Uzun metin hücre içinde alt satıra geçer."""
        olcek = self.W / float(sum(genislik))
        gw = [g * olcek for g in genislik]
        hiza = list(hiza or ["L"] * len(gw))
        bh, ic = 8.0, 2.2
        satir_y = 4.4 if dolgu >= 3 else 3.8

        def hucre(v):
            if isinstance(v, dict):
                return temizle(v.get("metin", "")), v.get("renk"), v.get("kalin", False)
            return temizle(v), None, False

        def baslik_ciz():
            y = self.get_y()
            self.set_fill_color(*ZEMIN)
            self.rect(self.SOL, y, self.W, bh, "F")
            self.yatay_cizgi(y, LACIVERT, 0.5)
            x = self.SOL
            self.yazi("B", boyut, LACIVERT)
            for i, b in enumerate(basliklar):
                self.set_xy(x + ic, y)
                self.cell(gw[i] - 2 * ic, bh, b, align=hiza[i])
                x += gw[i]
            self.set_y(y + bh)
            self.yatay_cizgi(self.get_y(), LACIVERT, 0.3)

        self.yer_ac(bh + 9)
        baslik_ciz()
        for r_i, satir in enumerate(satirlar):
            hucreler = [hucre(v) for v in satir]
            yuks = []
            for i, (m, _, kalin) in enumerate(hucreler):
                self.yazi("B" if (kalin or (ilk_kalin and i == 0)) else "", boyut)
                yuks.append(len(self.multi_cell(gw[i] - 2 * ic, satir_y, m or " ", dry_run=True,
                                                output="LINES")))
            h = max(yuks) * satir_y + dolgu
            if self.get_y() + h > self.page_break_trigger:
                self.add_page()
                baslik_ciz()
            y = self.get_y()
            x = self.SOL
            for i, (m, renk, kalin) in enumerate(hucreler):
                self.yazi("B" if (kalin or (ilk_kalin and i == 0)) else "", boyut, renk or METIN)
                self.set_xy(x + ic, y + dolgu / 2)
                self.multi_cell(gw[i] - 2 * ic, satir_y, m, align=hiza[i], new_x="RIGHT", new_y="TOP")
                x += gw[i]
            self.set_y(y + h)
            son = r_i == len(satirlar) - 1
            self.yatay_cizgi(self.get_y(), LACIVERT if son else CIZGI, 0.5 if son else 0.25)
        self.ln(3)

    # ─── Aksiyon maddesi ───
    def aksiyon(self, baslik: str, etiket: str, etiket_renk: Renk, paragraflar: List[Tuple[Optional[str], str]]):
        """paragraflar: [(kalın baş ya da None, metin)]. Altına ince ayırıcı çizgi çekilir."""
        self.yer_ac(24)
        y = self.get_y()
        self.yazi("B", 8.5, etiket_renk)
        etiket = tr_buyuk(temizle(etiket))
        ew = min(self.get_string_width(etiket) + 2.5, self.W * 0.6)
        self.set_xy(self.SOL + self.W - ew, y)
        self.multi_cell(ew, 5, etiket, align="R", new_x="LMARGIN", new_y="NEXT")
        y_etiket = self.get_y()
        self.set_xy(self.SOL, y)
        self.yazi("B", 10, LACIVERT)
        self.multi_cell(self.W - ew - 4, 5, temizle(baslik), align="L", new_x="LMARGIN", new_y="NEXT")
        self.set_y(max(self.get_y(), y_etiket) + 1.2)
        for bas, metin in paragraflar:
            if not temizle(metin):
                continue
            govde = md_kacis(temizle(metin))
            if bas:
                govde = f"**{md_kacis(temizle(bas))}** {govde}"
            self.yer_ac(6)
            self.yazi("", 9, METIN)
            self.multi_cell(self.W, 4.7, govde, markdown=True, align="L", new_x="LMARGIN", new_y="NEXT")
            self.ln(1.2)
        self.ln(1)
        self.yatay_cizgi(self.get_y())
        self.ln(4)

    # ─── Gri not kutusu ───
    def not_kutusu(self, paragraflar: List[Tuple[Optional[str], str]], boyut: float = 8.8):
        govdeler = []
        for bas, metin in paragraflar:
            g = md_kacis(temizle(metin))
            govdeler.append(f"**{md_kacis(temizle(bas))}** {g}" if bas else g)
        if not govdeler:
            return
        self.yazi("", boyut, METIN)
        ic = 4.0
        satirlar = sum(len(self.multi_cell(self.W - 2 * ic, 4.7, g, markdown=True, align="L", dry_run=True, output="LINES"))
                       for g in govdeler)
        h = satirlar * 4.7 + (len(govdeler) - 1) * 1.8 + 2 * ic
        self.yer_ac(h + 2)
        y = self.get_y()
        self.set_fill_color(*ZEMIN)
        self.rect(self.SOL, y, self.W, h, "F")
        self.yatay_cizgi(y + h)
        self.set_y(y + ic)
        for i, g in enumerate(govdeler):
            self.set_x(self.SOL + ic)
            self.yazi("", boyut, METIN)
            self.multi_cell(self.W - 2 * ic, 4.7, g, markdown=True, align="L", new_x="LMARGIN", new_y="NEXT")
            if i < len(govdeler) - 1:
                self.ln(1.8)
        self.set_y(y + h + 4)

    # ─── Çubuk grafik (dış kütüphane yok) ───
    def cubuk_grafik(self, kategoriler: Sequence[str], seri_a: Sequence[Optional[float]],
                     seri_b: Sequence[Optional[float]], ad_a: str, ad_b: str,
                     etiketler: Sequence[Optional[Tuple[str, Renk]]] = (), yukseklik: float = 62.0,
                     eksen_bicim: Callable[[float], str] = None):
        """Kategori başına iki çubuk (açık: seri_a, lacivert: seri_b), üstte etiket, sağ üstte lejant."""
        degerler = [v for v in list(seri_a) + list(seri_b) if v is not None]
        if not degerler:
            return
        self.yer_ac(yukseklik + 19)
        ust = max(degerler) * 1.08
        adim = _guzel_adim(ust / 5.0)
        ust = adim * math.ceil(ust / adim - 1e-9)
        x0 = self.SOL + 18
        gw = self.W - 22
        y0 = self.get_y() + 9
        alt = y0 + yukseklik
        bicim = eksen_bicim or (lambda v: tr_sayi(v))
        # ızgara ve eksen
        self.yazi("", 7.5, SOLUK)
        v = 0.0
        while v <= ust + 1e-9:
            y = alt - v / ust * yukseklik
            self.set_draw_color(*(CIZGI if v else (180, 190, 204)))
            self.set_line_width(0.2)
            self.line(x0, y, x0 + gw, y)
            self.set_xy(self.SOL, y - 2)
            self.cell(16, 4, bicim(v), align="R")
            v += adim
        n = len(kategoriler)
        grup = gw / max(n, 1)
        cw = min(grup * 0.33, 9.0)
        for i, ad in enumerate(kategoriler):
            gx = x0 + i * grup + grup / 2
            for j, (seri, renk) in enumerate(((seri_a, GRAFIK_ACIK), (seri_b, LACIVERT))):
                val = seri[i] if i < len(seri) else None
                if val is None:
                    continue
                h = max(0.0, float(val)) / ust * yukseklik
                self.set_fill_color(*renk)
                self.rect(gx - cw + j * cw, alt - h, cw, h, "F")
            tepe = max([s[i] for s in (seri_a, seri_b) if i < len(s) and s[i] is not None] or [0])
            if i < len(etiketler) and etiketler[i]:
                metin, renk = etiketler[i]
                self.yazi("B", 7, renk)
                self.set_xy(gx - grup / 2, alt - tepe / ust * yukseklik - 5)
                self.cell(grup, 4, metin, align="C")
            self.yazi("B", 8, LACIVERT)
            self.set_xy(gx - grup / 2, alt + 1.5)
            self.cell(grup, 4, ad, align="C")
        # lejant
        self.yazi("", 7.5, METIN)
        lx = x0 + gw
        for ad, renk in ((ad_b, LACIVERT), (ad_a, GRAFIK_ACIK)):
            lw = self.get_string_width(ad)
            lx -= lw
            self.set_xy(lx, y0 - 8)
            self.cell(lw, 4, ad)
            lx -= 7
            self.set_fill_color(*renk)
            self.rect(lx, y0 - 7.2, 5, 2.6, "F")
            lx -= 6
        self.set_y(alt + 9)


def kiyas_karti(etiket: str, simdi, once, birim: str = "", ondalik: int = 0, yon: str = "dusuk_iyi",
                once_etiket: str = "", derece: bool = False) -> Dict:
    """Karşılaştırmalı KPI kutusu. yon: dusuk_iyi | yuksek_iyi | notr.
    derece=True → fark yüzde değil derece (°C) olarak yazılır."""
    def _f(v):
        try:
            v = float(v)
            return None if v != v else v
        except (TypeError, ValueError):
            return None
    s, o = _f(simdi), _f(once)
    ek = f" {birim}" if birim else ""
    k = {"etiket": etiket, "deger": (tr_sayi(s, ondalik) + ek) if s is not None else "—"}
    if o is None or s is None:
        k["alt"] = f"{once_etiket}: —" if once_etiket else ""
        return k
    k["alt"] = f"{once_etiket}: {tr_sayi(o, ondalik)}" if once_etiket else ""
    if derece:
        fark = s - o
        k["vurgu"] = ("+" if fark > 0 else "") + tr_sayi(fark, 1) + " °C"
    elif o > 0:
        fark = (s - o) / o * 100.0
        k["vurgu"] = tr_yuzde(fark)
    else:
        return k
    if yon == "notr" or abs(fark) < 1e-9:
        k["vurgu_renk"] = ARDUVAZ
    else:
        iyi = fark < 0 if yon == "dusuk_iyi" else fark > 0
        k["vurgu_renk"] = YESIL if iyi else KIRMIZI
    return k


def _guzel_adim(ham: float) -> float:
    if ham <= 0:
        return 1.0
    us = 10 ** int(f"{ham:e}".split("e")[1])
    for k in (1, 2, 2.5, 5, 10):
        if ham <= k * us:
            return k * us
    return 10 * us
