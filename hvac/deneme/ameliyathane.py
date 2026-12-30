# -*- coding: utf-8 -*-
"""AMELİYATHANE ANALİZİ — Mekanik Zeka'nın üçüncü ekipman grubu (30.12.2026).

Salonlar ve onları besleyen santraller Lokasyon Donanımı panelinden girilir; bu dosyada hiçbir lokasyonun
adı ya da adresi yoktur. Salon tanımlanmamış lokasyonda hiçbir şey okunmaz, hiçbir kural çalışmaz.

  ayar/ameliyathaneler.json     salon → santral eşlemesi, salona özel debi / basınç sınırı
  ayar/bacnet_noktalari.json    BACnet noktaları (santrallerle aynı dosya; nokta tipiyle ayrılır)
  durum/ameliyathane_durum.json üst üste sayaçları, set ve kullanım değişimi, değişmeyen değerler

Akış: ahu_collector santrallerden SONRA salonları okur (oku) ve isteğe ekler (istek_satirlari); main_portal
bu satırları santrallerden ayırıp burada değerlendirir (analiz). Sonuçlar ekranda ayrı gruptadır; santrallerin
ortalama skoruna, geçmişine ve raporlarına karışmaz.

Kuralların önemi, skoru ve metni kural Excel'inden (Kurallar, 7. grup), sınırlar Eşikler sayfasından gelir;
lokasyon kendi sınırını Ayarlar'dan değiştirebilir. Mantık burada: kaynak ayrımı (salon mu, santral mi) aynı
santralin öbür salonlarına baktığı için Koşullar sayfasına sığmaz.
"""
import csv
import json
import logging
import os
import re
import time
from collections import defaultdict
from datetime import datetime, timedelta

import yollar

BURASI = os.path.dirname(os.path.abspath(__file__))
logger = logging.getLogger("ameliyathane")

SET, SICAKLIK, NEM = "Salon Set (°C)", "Salon Sıcaklığı (°C)", "Salon Nemi (%)"
UFLEME, EMIS = "Üfleme Debisi (m³/h)", "Emiş Debisi (m³/h)"
BASINC, BASINC_SET, KULLANIM = "Fark Basınç (Pa)", "Fark Basınç Seti (Pa)", "Salon Kullanımda"
NOKTA_TIPLERI = (SET, SICAKLIK, NEM, UFLEME, EMIS, BASINC, BASINC_SET, KULLANIM)
SINIR_ALANLARI = ("ufleme_min", "ufleme_max", "emis_min", "emis_max", "basinc_min")   # salona özel, boş olabilir
SALON_DOSYA = "ayar/ameliyathaneler.json"
DURUM_DOSYA = "durum/ameliyathane_durum.json"
TUR = "Ameliyathane"

# Okuma: cevap vermeyen nokta 30 sn bekletir. Aynı cihazda art arda bu kadar nokta susarsa cihazın kalanı o tur
# okunmaz, toplam süre dolunca da durulur; salonlar yüzünden santral analizi gecikmesin. Hemen dönen hata (adresi
# yanlış nokta) sessizlik değildir: bir salonun yanlış adresi aynı cihazdaki öbür salonları durdurmaz.
CIHAZ_KAYIP, OKUMA_SURE, SESSIZ_SN = 2, 240.0, 3.0
ARA_KOPUK_DK = 60               # son okuma bundan eskiyse "üst üste" sayaçları baştan başlar
SAKLA_GUN = 90


def salon_noktasi_mi(nokta: dict) -> bool:
    return nokta.get("nokta_tipi") in NOKTA_TIPLERI


def satir_mi(satir: dict) -> bool:
    return str(satir.get("Type") or "") == TUR and isinstance(satir.get("AML"), dict)


def salonlar(base: str = None) -> list:
    """[{"bina", "salon", "santral", "ufleme_min"?, …}] — tanım yoksa boş."""
    try:
        with open(yollar.yol(SALON_DOSYA, base or BURASI), encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return []
    return [s for s in (d.get("salonlar") if isinstance(d, dict) else d) or [] if s.get("salon")]


# ═══════════════════════════ okuma (ahu_collector) ═══════════════════════════
def oku(noktalar: list, oku_fn, sure: float = OKUMA_SURE, saat=time.monotonic) -> dict:
    """{(salon, bina): {nokta tipi: değer ya da None}} — noktalar bacnet_noktalari.json biçiminde."""
    sonuc, sessiz, bitis, kacan = {}, defaultdict(int), saat() + sure, []

    def bir(n, tekrar=False):
        cihaz = (n["gateway_ip"], n["dnet"], n["mac_hex"])
        deger = None
        bas = saat()
        if sessiz[cihaz] < CIHAZ_KAYIP and bas < bitis:
            deger = oku_fn(n["gateway_ip"], n["dnet"], n["mac_hex"], n["obj_type"], n["obj_inst"])
            sessiz[cihaz] = sessiz[cihaz] + 1 if deger is None and saat() - bas >= SESSIZ_SN else 0
            if deger is None and not tekrar:
                kacan.append(n)
        if deger == 0.0 and n["nokta_tipi"].endswith("°C)"):
            deger = None                                   # santraldeki gibi: 0 °C oda / set sensör arızasıdır
        sonuc.setdefault((n["ahu_adi"], n["lokasyon"]), {})[n["nokta_tipi"]] = deger

    for n in noktalar:
        bir(n)
    for n in list(kacan):                                  # cevabı kaçan nokta, cihazı çalışıyorsa bir kez daha
        bir(n, tekrar=True)
    ok = sum(v is not None for s in sonuc.values() for v in s.values())
    logger.info("Ameliyathane okuması: %d/%d nokta, %d salon", ok, len(noktalar), len(sonuc))
    return sonuc


def istek_satirlari(okunan: dict, tanim: list) -> list:
    """Analiz isteğine eklenen satırlar. Değerler tek "AML" alanında gider: sütun adı eşlemesi dokunmasın."""
    t = {(s["salon"], s.get("bina") or ""): s for s in tanim}
    satirlar = []
    for (salon, bina), deger in okunan.items():
        s = t.get((salon, bina or ""), {})
        satirlar.append({"Type": TUR, "Name": salon, "Location": bina, "AML": {
            "santral": s.get("santral"), "sinir": {a: s[a] for a in SINIR_ALANLARI if s.get(a) is not None},
            "deger": deger}})
    return satirlar


def okuma_kaydet(okunan: dict, base: str = None, simdi: datetime = None):
    """Salon değerleri günlük dosyaya eklenir (ahu_okuma_gecmis/ameliyathane_YYYYMMDD.csv, 90 gün)."""
    simdi = simdi or datetime.now()
    klasor = yollar.yol("ahu_okuma_gecmis", base or BURASI)
    os.makedirs(klasor, exist_ok=True)
    yol = os.path.join(klasor, "ameliyathane_%s.csv" % simdi.strftime("%Y%m%d"))
    yeni = not os.path.exists(yol)
    with open(yol, "a", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        if yeni:
            w.writerow(["Zaman", "Bina", "Salon"] + list(NOKTA_TIPLERI))
        for (salon, bina), d in okunan.items():
            w.writerow([simdi.strftime("%Y-%m-%d %H:%M"), bina, salon]
                       + ["" if d.get(t) is None else round(d[t], 2) for t in NOKTA_TIPLERI])
    if yeni:
        sinir = (simdi - timedelta(days=SAKLA_GUN)).strftime("%Y%m%d")
        for ad in os.listdir(klasor):
            m = re.fullmatch(r"ameliyathane_(\d{8})\.csv", ad)
            if m and m.group(1) < sinir:
                os.remove(os.path.join(klasor, ad))


# ═══════════════════════════ kurallar ═══════════════════════════
def _s(v, basamak=1):
    """Türkçe sayı: 20,5 — tam sayıysa ondalıksız. Binlik ayracı yok: ekran metindeki noktayı virgüle çevirir."""
    if v is None:
        return "—"
    v = round(float(v), basamak)
    m = "{:.{b}f}".format(v, b=0 if v == int(v) else basamak)
    return (m.rstrip("0") if "." in m else m).replace(".", ",")


def _zaman(m):
    try:
        return datetime.fromisoformat(m)
    except (TypeError, ValueError):
        return None


class _Salon:
    """Bir salonun bu okumadaki değerleri, sınırları ve bulguları."""

    def __init__(self, satir, cfg):
        a = satir["AML"]
        self.ad, self.bina, self.santral = satir.get("Name"), satir.get("Location") or "", a.get("santral")
        self.ham = a.get("deger") or {}
        self.v = dict(self.ham)
        oz = a.get("sinir") or {}
        self.sinir = {"ufleme_min": oz.get("ufleme_min", cfg["AML_UFLEME_DEBI_MIN"]),
                      "ufleme_max": oz.get("ufleme_max", cfg["AML_UFLEME_DEBI_MAX"]),
                      "emis_min": oz.get("emis_min", cfg["AML_EMIS_DEBI_MIN"]),
                      "emis_max": oz.get("emis_max", cfg["AML_EMIS_DEBI_MAX"]),
                      "basinc_min": oz.get("basinc_min", cfg["AML_BASINC_MIN"])}
        self.eksik = [t for t in NOKTA_TIPLERI if t in self.ham and self.ham[t] is None]
        self.arizali = {}                                  # nokta tipi → açıklama
        k = self.ham.get(KULLANIM)
        self.dolu = True if k is None else k >= 0.5        # okunamazsa salon kullanımda sayılır
        ps = self.ham.get(BASINC_SET)
        # Set noktası hiç tanımlı değilse salon pozitiftir; tanımlı ama okunamıyorsa yön bilinmez, kurallar durur
        self.yon = "+" if BASINC_SET not in self.ham else None if ps is None else "+" if ps >= 0 else "-"
        self.tutan, self.bulgu, self.notlar = {}, [], []   # kural → açıklama (tek okuma) · onaylanan bulgular
        self.kaynak = None

    @property
    def anahtar(self):
        return "%s|%s" % (self.bina, self.ad)

    def fark(self):
        a, b = self.v.get(SICAKLIK), self.v.get(SET)
        return None if a is None or b is None else round(a - b, 2)

    def var(self, *kurallar):
        return any(k in kurallar for k, _ in self.bulgu)


def _olasi(SABIT):
    """{nokta tipi: (alt, üst, birim)} — bunun dışındaki değer ölçüm değil, sensör arızasıdır."""
    return {SICAKLIK: (SABIT["AML_SICAKLIK_OLASI_MIN"], SABIT["AML_SICAKLIK_OLASI_MAX"], "°C"),
            SET: (SABIT["AML_SICAKLIK_OLASI_MIN"], SABIT["AML_SICAKLIK_OLASI_MAX"], "°C"),
            NEM: (SABIT["AML_NEM_OLASI_MIN"], SABIT["AML_NEM_OLASI_MAX"], "%"),
            UFLEME: (0, SABIT["AML_DEBI_OLASI_MAX"], "m³/h"), EMIS: (0, SABIT["AML_DEBI_OLASI_MAX"], "m³/h"),
            BASINC: (-SABIT["AML_BASINC_OLASI_MAX"], SABIT["AML_BASINC_OLASI_MAX"], "Pa"),
            BASINC_SET: (-SABIT["AML_BASINC_OLASI_MAX"], SABIT["AML_BASINC_OLASI_MAX"], "Pa")}


def _sensor(s, d, simdi, cfg, SABIT):
    """Olamayacak değer ya da uzun süre hiç değişmeyen değer → arızalı; o ölçüm öbür kurallara girmez."""
    aralik = _olasi(SABIT)
    eski, yeni = d.get("sabit") or {}, {}
    for t, (alt, ust, birim) in aralik.items():
        v = s.ham.get(t)
        if v is None:
            if t in eski:
                yeni[t] = eski[t]                          # cevapsız kalan okuma "değişti" sayılmaz
            continue
        if not alt <= v <= ust:
            s.arizali[t] = "%s olamayacak bir değer: %s %s" % (t.rsplit(" (", 1)[0], _s(v), birim)
            continue
        # Set elle verilir, değişmemesi arıza değildir; debi ve basınçta 0 (kapalı VAV, duran santral) da öyle
        if t in (SET, BASINC_SET) or (v == 0 and t in (UFLEME, EMIS, BASINC)):
            continue
        e = eski.get(t)
        beri = _zaman(e[1]) if e and e[0] == v else None
        yeni[t] = [v, e[1], e[2] + 1] if beri else [v, simdi.isoformat(timespec="seconds"), 1]
        if beri and yeni[t][2] >= cfg["TAKILI_OKUMA"] and simdi - beri >= timedelta(minutes=SABIT["TAKILI_EN_AZ_DK"]):
            s.arizali[t] = "%s %s saattir hiç değişmiyor: %s %s" % (
                t.rsplit(" (", 1)[0], _s((simdi - beri).total_seconds() / 3600, 0), _s(v), birim)
    d["sabit"] = yeni
    for t in s.arizali:
        s.v[t] = None
    if BASINC_SET in s.arizali:
        s.yon = None


def _tek_okuma(s, bekle, cfg):
    """Bu okumada tutan kurallar: {kural: açıklama}. Üst üste sayımı degerlendir yapar."""
    t, v, L = {}, s.v, s.sinir
    uf, em, p, nem, fark = v.get(UFLEME), v.get(EMIS), v.get(BASINC), v.get(NEM), s.fark()
    if s.yon == "+":                                       # negatifte sabit debi yok: salonu basınç kuralları izler
        if uf is not None and uf < L["ufleme_min"]:
            t["AML_UFLEME_DEBISI_DUSUK"] = "Üfleme debisi %s m³/h, en az %s olmalı." % (_s(uf, 0), _s(L["ufleme_min"], 0))
        elif uf is not None and uf > L["ufleme_max"]:
            t["AML_UFLEME_DEBISI_YUKSEK"] = "Üfleme debisi %s m³/h, en çok %s olmalı." % (_s(uf, 0), _s(L["ufleme_max"], 0))
        if em is not None and em > L["emis_max"]:
            t["AML_EMIS_DEBISI_YUKSEK"] = "Emiş debisi %s m³/h, en çok %s olmalı." % (_s(em, 0), _s(L["emis_max"], 0))
        elif em is not None and em < L["emis_min"]:
            t["AML_EMIS_DEBISI_DUSUK"] = "Emiş debisi %s m³/h, en az %s olmalı." % (_s(em, 0), _s(L["emis_min"], 0))
    if p is not None and s.yon == "+":
        if p <= 0:
            t["AML_BASINC_TERS"] = "Fark basınç %s Pa: salon pozitif olmalı, koridordan içeri hava giriyor." % _s(p)
        elif p < L["basinc_min"]:
            t["AML_BASINC_DUSUK"] = "Fark basınç %s Pa, en az %s olmalı." % (_s(p), _s(L["basinc_min"]))
        elif p > cfg["AML_BASINC_MAX"]:
            t["AML_BASINC_YUKSEK"] = "Fark basınç %s Pa, en çok %s olmalı." % (_s(p), _s(cfg["AML_BASINC_MAX"]))
    elif p is not None and s.yon == "-":
        ps, pay = v[BASINC_SET], cfg["AML_BASINC_SET_SAPMA"]
        zayif = (" Emiş üflemeden fazla değil: emiş yetersiz." if uf is not None and em is not None and em <= uf else "")
        if p >= 0:
            t["AML_BASINC_TERS"] = "Fark basınç %s Pa: salon negatif olmalı (set %s).%s" % (_s(p), _s(ps), zayif)
        elif p > ps + pay:
            t["AML_BASINC_DUSUK"] = "Negatif basınç zayıf: %s Pa, set %s.%s" % (_s(p), _s(ps), zayif)
        elif p < ps - pay:
            t["AML_BASINC_YUKSEK"] = "Negatif basınç fazla güçlü: %s Pa, set %s." % (_s(p), _s(ps))
    if nem is not None and nem > cfg["AML_NEM_MAX"]:
        t["AML_NEM_YUKSEK"] = "Salon nemi %%%s, en çok %%%s olmalı." % (_s(nem), _s(cfg["AML_NEM_MAX"]))
    elif nem is not None and nem < cfg["AML_NEM_MIN"]:
        t["AML_NEM_DUSUK"] = "Salon nemi %%%s, en az %%%s olmalı." % (_s(nem), _s(cfg["AML_NEM_MIN"]))
    if fark is not None and not bekle and abs(fark) >= cfg["AML_SICAKLIK_UYARI"]:
        m = "Salon %s °C, set %s °C: %s °C %s." % (_s(v[SICAKLIK]), _s(v[SET]), _s(abs(fark), 2),
                                                   "sıcak" if fark > 0 else "soğuk")
        t["AML_SICAKLIK_UYARISI"] = m
        if abs(fark) >= cfg["AML_SICAKLIK_KRITIK"]:
            t["AML_SICAKLIK_KRITIK"] = m
    return t


# Salon kurallarının önceliği (kural Excel'indeki sıra): neden en üsttekinden, önem en ağırından alınır
SIRA = ("AML_VERI_HATASI", "AML_SENSOR_ARIZALI", "AML_UFLEME_DEBISI_DUSUK", "AML_UFLEME_DEBISI_YUKSEK",
        "AML_EMIS_DEBISI_YUKSEK", "AML_EMIS_DEBISI_DUSUK", "AML_BASINC_TERS", "AML_BASINC_DUSUK",
        "AML_BASINC_YUKSEK", "AML_NEM_YUKSEK", "AML_NEM_DUSUK", "AML_SICAKLIK_KRITIK", "AML_SICAKLIK_UYARISI",
        "AML_SUREKLI_BOS")
SANTRAL_SIRA = ("SALONU_KARSILAMIYOR", "SALON_DEBILERI_YETERSIZ", "SALON_NEMI_TUTMUYOR")
_BASINC_BOZUK = ("AML_BASINC_TERS", "AML_BASINC_DUSUK")


def _durum_isle(s, d, simdi, cfg, SABIT):
    """Durum kaydını ilerletir, onaylanan bulguları s.bulgu'ya yazar."""
    son = _zaman(d.get("son"))
    ihlal = {} if son is None or simdi - son > timedelta(minutes=ARA_KOPUK_DK) else dict(d.get("ihlal") or {})
    damga = simdi.isoformat(timespec="seconds")
    d["son"] = damga
    # Set değişince ya da salon boştan kullanıma geçince sıcaklık kuralları bir süre susar
    st = s.v.get(SET)
    if st is not None:
        if d.get("set") is not None and abs(st - d["set"]) >= 0.05:
            d["set_z"] = damga
        d["set"] = st
    if s.dolu and d.get("dolu") is False:
        d["dolu_z"] = damga
    d["dolu"] = s.dolu
    d["bos_z"] = None if s.dolu else d.get("bos_z") or damga
    sure = timedelta(minutes=cfg["AML_SET_BEKLEME_DK"])
    s.bekle = any(z and simdi - z < sure for z in (_zaman(d.get("set_z")), _zaman(d.get("dolu_z"))))
    _sensor(s, d, simdi, cfg, SABIT)

    if s.eksik:                                            # bu ikisi salon boşken de çalışır, tek okuma yeter
        s.bulgu.append(("AML_VERI_HATASI", "Salondan hiç veri alınamadı." if len(s.eksik) == len(s.ham) else
                        "Okunamayan: %s." % ", ".join(t.rsplit(" (", 1)[0] for t in s.eksik)
                        + (" Salon pozitif mi negatif mi bilinmiyor, basınç ve debi kuralları durdu."
                           if BASINC_SET in s.eksik else "")))
    if s.arizali:
        s.bulgu.append(("AML_SENSOR_ARIZALI", ". ".join(s.arizali.values()) + "."))
    if s.dolu:
        s.tutan = _tek_okuma(s, s.bekle, cfg)
        d["ihlal"] = {k: ihlal.get(k, 0) + 1 for k in s.tutan}
        onayli = {k for k, n in d["ihlal"].items() if n >= cfg["AML_ONAY_OKUMA"]}
        if "AML_SICAKLIK_KRITIK" in onayli:
            onayli.discard("AML_SICAKLIK_UYARISI")
        s.bulgu += [(k, s.tutan[k]) for k in SIRA if k in onayli]
    else:
        d["ihlal"] = {}
        bos = _zaman(d["bos_z"])
        if simdi - bos >= timedelta(days=cfg["AML_SUREKLI_BOS_GUN"]):
            s.bulgu.append(("AML_SUREKLI_BOS", "Salon %d gündür hiç kullanımda görünmüyor; bu sürede kuralları susuyor."
                            % (simdi - bos).days))


def _karsilastir(grup, santral, cfg):
    """Kaynak ayrımı: aynı santralin dolu salonları birlikte bozuksa sorun santraldedir.
    → santral bulguları [(kural, açıklama)]; salonlara not ve kaynak yazar."""
    bulgu, dolu = [], [s for s in grup if s.dolu]
    sat, vana, alt = santral.get("sat"), santral.get("vana"), santral.get("alt")
    adlar = lambda l: ", ".join(s.ad for s in l)

    sicak = [s for s in dolu if s.var("AML_SICAKLIK_KRITIK", "AML_SICAKLIK_UYARISI") and s.fark() > 0]
    olculen = [s for s in dolu if s.fark() is not None and not s.bekle]
    hepsi_sicak = len(sicak) >= 2 and len(sicak) == len(olculen)
    ilgili, gereken = [], []
    for s in sicak:
        isitma = None if sat is None else s.v[SICAKLIK] - sat          # salonun havayı ısıtması
        debi = s.v.get(UFLEME)
        # Debi en çok değere çıkarsa beklenen salon sıcaklığı seti tutuyor mu? (negatif salonda sabit debi yok)
        beklenen = (sat + isitma * debi / s.sinir["ufleme_max"]
                    if None not in (isitma, debi) and isitma > 0 and s.yon == "+" else None)
        if hepsi_sicak:
            s.kaynak = "Santral"
            s.notlar.append("Santral kaynaklı: %s salonlarının hepsi sıcak." % santral["ad"])
        else:
            s.kaynak = "Salon" if sat is None or (beklenen is not None and beklenen <= s.v[SET]) else "Salon + Santral"
            s.notlar.append("Son ısıtıcının vanasını sahada kontrol edin (program izleyemiyor)."
                            + (" Santralin üflemesi okunamadığı için santral değerlendirilemedi." if sat is None else ""))
        if s.kaynak != "Salon":
            ilgili.append(s)
            if isitma is not None and isitma > 0:
                gereken.append((s.v[SET] - isitma, s))
    if ilgili:
        m = "%s salonu setten sıcak." % adlar(ilgili) if len(ilgili) == 1 else "%s salonları setten sıcak." % adlar(ilgili)
        if gereken:
            g, s = min(gereken, key=lambda x: x[0])
            m += " Üfleme %s °C; %s için gereken hava %s °C: %s." % (
                _s(sat), s.ad, _s(g),
                "santral vanası tam açık (%%%s), kapasite yetmiyor" % _s(vana, 0)
                if vana is not None and vana >= cfg["HIGH_VALVE_THRESHOLD"] else
                "gereken hava santralin alt sınırından (%s °C) düşük, salon seti gözden geçirilmeli" % _s(alt)
                if alt is not None and g < alt else "santralin üfleme seti düşürülebilir")
            santral["gereken"] = round(g, 1)
        elif sat is not None:
            m += " Santral salondan sıcak hava üflüyor: üfleme %s °C." % _s(sat)
        bulgu.append(("SALONU_KARSILAMIYOR", m + ("" if hepsi_sicak else
                                                  " Önce salonun son ısıtıcı vanasını sahada kontrol edin.")))
    for s in dolu:
        if s.var("AML_SICAKLIK_KRITIK", "AML_SICAKLIK_UYARISI") and s.fark() < 0:
            s.kaynak = "Salon"
            s.notlar.append("Salonu son ısıtıcı ısıtır: ısıtıcıya, VAV'a ve sensöre bakın.")

    pozitif = [s for s in dolu if s.yon == "+" and s.v.get(UFLEME) is not None]
    dusuk = [s for s in pozitif if s.var("AML_UFLEME_DEBISI_DUSUK")]
    if len(dusuk) >= 2 and len(dusuk) == len(pozitif):
        bulgu.append(("SALON_DEBILERI_YETERSIZ", "%s salonlarının hepsinde üfleme debisi en azın altında: %s." % (
            adlar(dusuk), ", ".join("%s m³/h" % _s(s.v[UFLEME], 0) for s in dusuk))))
        for s in dusuk:
            s.notlar.append("Debi santral kaynaklı: %s salonlarının hepsinde düşük." % santral["ad"])
    elif len(dusuk) == 1 and len(pozitif) == 1:
        dusuk[0].notlar.append("%s santralinin karşılaştırılacak başka dolu salonu yok; santralin fanına ve "
                               "filtresine de bakın." % santral["ad"])
    nemli = [s for s in dolu if s.v.get(NEM) is not None]
    for kural, yon in (("AML_NEM_YUKSEK", "yüksek"), ("AML_NEM_DUSUK", "düşük")):
        bozuk = [s for s in nemli if s.var(kural)]
        if len(bozuk) >= 2 and len(bozuk) == len(nemli):
            bulgu.append(("SALON_NEMI_TUTMUYOR", "%s salonlarının hepsinde nem %s: %s." % (
                adlar(bozuk), yon, ", ".join("%%%s" % _s(s.v[NEM]) for s in bozuk))))
            for s in bozuk:
                s.notlar.append("Nem santral kaynaklı: %s salonlarının hepsinde %s." % (santral["ad"], yon))
    return bulgu


_ONEM = {"CRITICAL": 2, "WARNING": 1}


def _satir(ad, bina, bulgu, notlar, kurallar, ek):
    """Tek alarm: neden en üst sıradaki kuraldan, önem ve skor en ağır olandan.
    Veri / sensör arızası, ölçülmüş KRİTİK bir bulgunun nedeni sayılmaz: o zaman kritik bulgu öne geçer."""
    kritik = [b for b in bulgu if kurallar[b[0]]["severity"] == "CRITICAL"]
    if kritik:
        bulgu = ([b for b in bulgu if b[0] not in ("AML_VERI_HATASI", "AML_SENSOR_ARIZALI")]
                 + [b for b in bulgu if b[0] in ("AML_VERI_HATASI", "AML_SENSOR_ARIZALI")])
    # Basıncı yükselten bulgu (fazla üfleme, az emiş) düşük basıncın nedeni olamaz: basınç kuralı öne geçer
    if any(b[0] in _BASINC_BOZUK for b in bulgu):
        bulgu.sort(key=lambda b: b[0] in ("AML_UFLEME_DEBISI_YUKSEK", "AML_EMIS_DEBISI_DUSUK"))
    agir = max(bulgu, key=lambda b: (_ONEM.get(kurallar[b[0]]["severity"], 0), kurallar[b[0]]["score"]))
    onem = kurallar[agir[0]]["severity"]
    basliklar = [kurallar[agir[0]]["title"]] + [kurallar[k]["title"] for k, _ in bulgu if k != agir[0]]
    return dict({
        "Location": bina, "Asset": "%s:%s" % (TUR, ad), "Type": TUR, "Name": ad, "Mode": "", "Status": bulgu[0][0],
        "Severity": onem, "Score": kurallar[agir[0]]["score"], "Rule": bulgu[0][0],
        "Action": {"CRITICAL": "KRİTİK: ", "WARNING": "UYARI: "}.get(onem, "") + " · ".join(basliklar),
        "Reason": " ".join([m for _, m in bulgu] + notlar), "Denetim": "", "Atlama Nedeni": "",
        "Field Experience Issues": [], "Field Experience Count": 0}, **ek)


def degerlendir(satirlar: list, santraller: dict, durum: dict, simdi: datetime, cfg: dict, SABIT: dict,
                kurallar: dict) -> tuple:
    """(sonuç satırları, yeni durum). santraller: {(bina, ad): {"sat", "vana", "alt"}} — bu turun okumaları."""
    durum = {k: dict(v) for k, v in (durum or {}).items()}
    liste = [_Salon(r, cfg) for r in satirlar]
    for s in liste:
        _durum_isle(s, durum.setdefault(s.anahtar, {}), simdi, cfg, SABIT)
    var = {s.anahtar for s in liste}
    durum = {k: v for k, v in durum.items() if k in var}   # listeden çıkarılan salonun kaydı kalmaz

    gruplar = defaultdict(list)
    for s in liste:
        if s.santral:
            gruplar[(s.bina, s.santral)].append(s)
    sonuc = []
    for (bina, ad), grup in gruplar.items():
        st = dict(santraller.get((bina, ad)) or {}, ad=ad)
        bulgu = _karsilastir(grup, st, cfg)
        if bulgu:
            sonuc.append(_satir(ad, bina, bulgu, [], kurallar, {
                "SAT (°C)": st.get("sat"), "Cool Valve (%)": st.get("vana"),
                "AML": {"tur": "santral", "salonlar": [s.ad for s in grup], "gereken": st.get("gereken")}}))
    for s in liste:
        ek = {"Room (°C)": s.ham.get(SICAKLIK), "Set (°C)": s.ham.get(SET), "Humidity (%)": s.ham.get(NEM),
              "AML": {"tur": "salon", "santral": s.santral, "dolu": s.dolu, "yon": s.yon, "kaynak": s.kaynak,
                      "fark": s.fark(), "ufleme": s.ham.get(UFLEME), "emis": s.ham.get(EMIS),
                      "basinc": s.ham.get(BASINC), "basinc_set": s.ham.get(BASINC_SET), "sinir": s.sinir}}
        if s.bulgu:
            r = _satir(s.ad, s.bina, s.bulgu, s.notlar, kurallar, ek)
            if r["Rule"] == "AML_SUREKLI_BOS":
                r["Status"] = "STANDBY"                    # ekranda boş salon gibi gri
        elif s.dolu:
            r = _satir(s.ad, s.bina, [("NORMAL", "Sıcaklık, nem, debi ve basınç sınırlar içinde." if not s.tutan else
                                       "%s Üst üste %d okumada sürerse alarm verilir." % (
                                           " ".join(s.tutan.values()), cfg["AML_ONAY_OKUMA"]))], [], kurallar, ek)
            if s.bekle:
                r["Reason"] += " Set ya da kullanım yeni değişti; sıcaklık kuralları %d dakika bekliyor." % cfg["AML_SET_BEKLEME_DK"]
        else:
            r = _satir(s.ad, s.bina, [("STANDBY", "Salon boş: sıcaklık, nem, debi ve basınç kuralları susuyor.")],
                       [], kurallar, ek)
            r["Action"] = "Salon boş"
        sonuc.append(r)
    return sonuc, durum


def analiz(satirlar: list, santral_satirlari: list, cfg: dict, SABIT: dict, kurallar: dict, alt_sinir=None,
           base: str = None, simdi: datetime = None) -> list:
    """main_portal'ın çağırdığı uç: santral değerlerini bağlar, durumu okuyup yazar, sonuç satırlarını verir."""
    def sayi(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return None
    santraller = {}
    for r in santral_satirlari:
        if str(r.get("Type") or "").upper() == "AHU":
            a = sayi(r.get("SAT (°C)"))
            k = (r.get("Location") or "", r.get("Name"))
            santraller[k] = {"sat": sayi(r.get("Supply (°C)")) if a is None else a, "vana": sayi(r.get("Cool Valve (%)")),
                             "alt": alt_sinir(*k) if alt_sinir else cfg.get("SAT_COOLING_MIN")}
    yol = yollar.yol(DURUM_DOSYA, base or BURASI)
    try:
        with open(yol, encoding="utf-8") as f:
            durum = json.load(f)
    except (OSError, ValueError):
        durum = {}
    sonuc, durum = degerlendir(satirlar, santraller, durum, simdi or datetime.now(), cfg, SABIT, kurallar)
    os.makedirs(os.path.dirname(yol), exist_ok=True)
    with open(yol + ".tmp", "w", encoding="utf-8") as f:
        json.dump(durum, f, ensure_ascii=False)
    os.replace(yol + ".tmp", yol)
    return sonuc


# ═══════════════════════════ Grafik Tablosu (santral_grafik) ═══════════════════════════
GRAFIK = (("t", SICAKLIK, 1), ("s", SET, 1), ("n", NEM, 0), ("vu", UFLEME, 0), ("ve", EMIS, 0), ("p", BASINC, 1),
          ("b", BASINC_SET, 1))
_ISARET = {"AML_UFLEME_DEBISI_DUSUK": 1, "AML_UFLEME_DEBISI_YUKSEK": 2, "AML_EMIS_DEBISI_DUSUK": 4,
           "AML_EMIS_DEBISI_YUKSEK": 8, "AML_BASINC_DUSUK": 16, "AML_BASINC_TERS": 16, "AML_BASINC_YUKSEK": 32}


def gecmis(base: str, bas: datetime, simdi: datetime) -> list:
    """okuma_kaydet'in yazdığı okumalar, eskiden yeniye: [(zaman, {(bina, salon): {nokta tipi: değer}})]"""
    klasor, d = yollar.yol("ahu_okuma_gecmis", base or BURASI), {}
    for n in range((simdi.date() - bas.date()).days + 1):
        yol = os.path.join(klasor, "ameliyathane_%s.csv" % (bas + timedelta(days=n)).strftime("%Y%m%d"))
        if not os.path.exists(yol):
            continue
        try:
            with open(yol, newline="", encoding="utf-8", errors="replace") as f:
                for r in csv.DictReader(f):
                    try:
                        z = datetime.strptime(r.get("Zaman") or "", "%Y-%m-%d %H:%M")
                        v = {t: float(r[t]) for t in NOKTA_TIPLERI if r.get(t)}
                    except ValueError:
                        continue                           # yarım yazılmış satır
                    if bas <= z <= simdi:
                        d.setdefault(z, {})[(r.get("Bina") or "", r.get("Salon") or "")] = v
        except (OSError, csv.Error) as e:
            logger.warning("Ameliyathane kaydı okunamadı (%s): %s", os.path.basename(yol), e)
    return sorted(d.items())


def genel_sinir(cfg: dict) -> dict:
    """Ayarlar'daki ortak aralıklar; salonun kendi sınırı yoksa bunlar geçerlidir."""
    return {"vu": [cfg["AML_UFLEME_DEBI_MIN"], cfg["AML_UFLEME_DEBI_MAX"]],
            "ve": [cfg["AML_EMIS_DEBI_MIN"], cfg["AML_EMIS_DEBI_MAX"]], "p": [cfg["AML_BASINC_MIN"], cfg["AML_BASINC_MAX"]]}


def grafik(okumalar: list, siralar: list, base: str, cfg: dict, SABIT: dict) -> list:
    """Salon başına 15 dakikalık diziler (siralar: dilim → okuma sıraları). GRAFIK'teki değerler ve
      o  kullanımda 1 / boş 0        m  basınç yönü 1 pozitif / -1 negatif
      x  aralık dışı işaretleri (_ISARET toplamı), 0 hepsi aralıkta, None bakılamadı
    Aralık, alarmın baktığı kurallarla (_tek_okuma) aynı yerden gelir; üst üste okuma ve bekleme burada aranmaz."""
    try:
        with open(yollar.yol("configs/ahu_nokta_konfig.json", base or BURASI), encoding="utf-8-sig") as f:
            noktalar = [n for n in json.load(f) if salon_noktasi_mi(n)]
    except (OSError, ValueError):
        noktalar = []
    tanimli = defaultdict(set)
    for n in noktalar:
        tanimli[(n.get("lokasyon") or "", n.get("ahu_adi") or "")].add(n["nokta_tipi"])
    sinir = {(s.get("bina") or "", s["salon"]): s for s in salonlar(base)}
    olasi = _olasi(SABIT)

    def salon(k, deger):
        s = sinir.get(k, {})
        return _Salon({"Name": k[1], "Location": k[0], "AML": {
            "sinir": {a: s[a] for a in SINIR_ALANLARI if s.get(a) is not None},
            "deger": dict({t: None for t in tanimli.get(k, ())}, **deger)}}, cfg)

    def sira(k):
        return [k[0]] + [int(p) if p.isdigit() else p for p in re.split(r"(\d+)", k[1])]

    cikan = []
    for k in sorted({k for _, o in okumalar for k in o}, key=sira):
        L = salon(k, {}).sinir
        c = {"tur": "aml", "l": k[0], "a": k[1], "sinir": {
            "vu": [L["ufleme_min"], L["ufleme_max"]], "ve": [L["emis_min"], L["emis_max"]],
            "p": [L["basinc_min"], cfg["AML_BASINC_MAX"]]}}
        c.update({a: [] for a, _, _ in GRAFIK}, o=[], m=[], x=[], d=[])
        for l in siralar:
            okunan = [salon(k, v) for v in (okumalar[n][1].get(k) for n in l) if v]
            # Dilim içinde salon boşaldıysa ya da basınç yönü döndüyse yalnız son duruma ait okumalar
            okunan = [s for s in okunan if (s.dolu, s.yon) == (okunan[-1].dolu, okunan[-1].yon)]
            v = {}
            for a, t, basamak in GRAFIK:
                q = [s.ham[t] for s in okunan if s.ham.get(t) is not None]
                v[t] = round(sum(q) / len(q), basamak) if q else None
                c[a].append(int(v[t]) if v[t] is not None and not basamak else v[t])
            s = okunan[-1] if okunan else None
            c["o"].append(int(s.dolu) if s else None)
            c["m"].append({"+": 1, "-": -1}.get(s.yon) if s else None)
            c["d"].append(None)
            x = None
            if s and s.dolu and s.yon:
                s.v = {t: q if q is None or olasi[t][0] <= q <= olasi[t][1] else None for t, q in v.items()}
                if s.v[BASINC] is not None or (s.yon == "+" and (s.v[UFLEME] is not None or s.v[EMIS] is not None)):
                    x = sum(_ISARET.get(a, 0) for a in _tek_okuma(s, True, cfg))
            c["x"].append(x)
        cikan.append(c)
    return cikan


def ozet(sonuc: list) -> dict:
    """Bildirim ve sayaçlar için: salon sayısı, kritik ve uyarı adedi."""
    return {"salon": sum(r["AML"]["tur"] == "salon" for r in sonuc),
            "crit": sum(r["Severity"] == "CRITICAL" for r in sonuc),
            "warn": sum(r["Severity"] == "WARNING" for r in sonuc)}
