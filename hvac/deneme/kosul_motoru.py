# -*- coding: utf-8 -*-
"""KOŞUL MOTORU — santral ve chiller özel kurallarını kural Excel'inin "Koşullar" sayfasından çalıştırır (22.12.2026).

Excel'deki her grup (aynı "Sıra" numaralı satırlar) bir kuraldır: grubun bütün koşulları sağlanırsa kural tetiklenir.
Gruplar sıra numarasına göre denenir, İLK TUTAN kazanır (eski check_special_conditions zinciriyle aynı:
ağır kural önce, "Önce Konforu Sağlayın" en sonda). Sonuç {"action", "reason", "rule"} sözlüğüdür; öncelik ve
skor ahu_oncelik.py'de aynen eskisi gibi uygulanır.

Satır biçimi:  Değer | Karşılaştırma | Sınır
  Değer        DEGERLER'deki adlardan biri (program her santral için hesaplar; listede yoksa kural Excel'i aktarılmaz)
  Karşılaştırma  <  <=  >  >=  =  dolu  boş
  Sınır        sayı, eşik adı (Eşikler / Sabit Sınırlar), değer adı ya da "A - B" / "A + B" (A, B: bunlardan biri)
Okunamayan (boş) bir değer hiçbir karşılaştırmayı sağlamaz ("boş" dışında).

Eylem ve neden metinleri Excel'den gelir; {ad} ya da {ad:.1f} biçiminde değer ve eşik adları kullanılabilir.

Bu modül kuralların MANTIĞINI Excel'e açar; önem, skor ve talimat metni yine "Kurallar" sayfasından gelir.
Kapılar (santral kapalı, fan, bakım, sensör), ΔT bandı, üfleme kontrolü ve öncelik kuralları kodda kalır.
"""
import re
import string

# Program her santral için bu değerleri hesaplar. (ad: (açıklama, birim)) — Excel'in "Değerler" sayfası bundan üretilir.
DEGERLER = {
    "sogutma_vanasi": ("Soğutma vanası açıklığı (okunamıyorsa 0)", "%"),
    "isitma_vanasi": ("Isıtma vanası açıklığı (okunamıyorsa 0)", "%"),
    "mod_vanasi": ("Çalışma moduna ait vana: ısıtmada ısıtma, değilse soğutma vanası", "%"),
    "ufleme": ("Üfleme sıcaklığı (SAT noktası, yoksa üfleme noktası)", "°C"),
    "serpantin_cikisi": ("Serpantin çıkış havası (üfleme noktası, yoksa SAT noktası)", "°C"),
    "emis": ("Emiş sıcaklığı (emiş noktası, yoksa mahal)", "°C"),
    "mahal": ("Mahal sıcaklığı (mahal noktası, yoksa emiş; emiş güvenilmezse boş)", "°C"),
    "set": ("Mahal set değeri", "°C"),
    "sapma": ("Mahal ile set arasındaki fark, mutlak (emiş güvenilmezse boş)", "°C"),
    "hava_dt": ("Hava ΔT: soğutmada emiş − üfleme, ısıtmada üfleme − emiş", "°C"),
    "su_girisi": ("Serpantine giren su sıcaklığı (yoksa tesis gidiş suyu)", "°C"),
    "yaklasim": ("Yaklaşım: serpantin çıkış havası − giren su", "°C"),
    "su_dt": ("Su ΔT (chiller, kollektör, kazan)", "°C"),
    "ufleme_isitma_siniri": ("Santralin ısıtmada üfleme alt sınırı (santrale özel, yoksa SAT_HEATING_MIN)", "°C"),
    "ufleme_isitma_alt_siniri": ("ufleme_isitma_siniri − SAT_TOLERANS", "°C"),
    "calisiyor": ("Santral çalışıyor mu (1 evet, 0 hayır)", ""),
    "ufleme_guvenilir": ("Üfleme sensörü bakım kartında arızalı / bakımda değil (1 evet, 0 hayır)", ""),
    "emis_guvenilir": ("Emiş sensörü güvenilir: kartta arızalı değil, değeri inandırıcı (1 evet, 0 hayır)", ""),
    "emis_inandirici": ("Emiş değeri bir iç ortam için inandırıcı (1 evet, 0 hayır)", ""),
}
KARSILASTIRMA = ("<", "<=", ">", ">=", "=", "dolu", "boş")
EKIPMAN = ("AHU", "Chiller", "Tümü")
MOD = ("Soğutma", "Isıtma", "Tümü")    # Soğutma = ısıtma dışındaki her mod (eski kuralla aynı)
_TERIM = r"[A-Za-z_][A-Za-z0-9_]*|-?\d+(?:[.,]\d+)?"
_SINIR = re.compile(r"^\s*(%s)\s*(?:([+-])\s*(%s))?\s*$" % (_TERIM, _TERIM))


def sinir_coz(sinir):
    """'set - TALEP_MAHAL_FARK' → ('set', '-', 'TALEP_MAHAL_FARK'); sayı → (sayı, None, None). Bozuksa ValueError."""
    if isinstance(sinir, (int, float)) and not isinstance(sinir, bool):
        return (float(sinir), None, None)
    m = _SINIR.match(str(sinir or ""))
    if not m:
        raise ValueError("sınır anlaşılamadı: %r (sayı, ad ya da 'A - B' / 'A + B' olmalı)" % (sinir,))
    a, isaret, b = m.groups()

    def terim(t):
        if t is None:
            return None
        try:
            return float(t.replace(",", "."))
        except ValueError:
            return t
    return (terim(a), isaret, terim(b))


def _terim_degeri(t, degerler, esik):
    if t is None or isinstance(t, float):
        return t
    if t in degerler:
        return degerler[t]
    return esik(t)


def sinir_degeri(sinir, degerler, esik):
    a, isaret, b = sinir_coz(sinir)
    va = _terim_degeri(a, degerler, esik)
    if isaret is None:
        return va
    vb = _terim_degeri(b, degerler, esik)
    if va is None or vb is None:
        return None
    return va - vb if isaret == "-" else va + vb


def kosul_saglanir(deger, karsilastirma, sinir, degerler, esik):
    v = degerler.get(deger)
    if karsilastirma == "dolu":
        return v is not None
    if karsilastirma == "boş":
        return v is None
    s = sinir_degeri(sinir, degerler, esik)
    if v is None or s is None:
        return False
    return {"<": v < s, "<=": v <= s, ">": v > s, ">=": v >= s, "=": v == s}[karsilastirma]


class _Bicim(string.Formatter):
    """Metinde {ad:.1f}: değer yoksa '—' yazar, metin hiç bozulmaz."""

    def __init__(self, esik):
        self._esik = esik

    def get_value(self, key, args, kwargs):
        if key in kwargs:
            return kwargs[key]
        try:
            return self._esik(key)
        except KeyError:
            return None

    def format_field(self, value, spec):
        if value is None:
            return "—"
        try:
            return format(value, spec)
        except (ValueError, TypeError):
            return str(value)


def metin(sablon, degerler, esik):
    try:
        return _Bicim(esik).format(sablon or "", **degerler)
    except (ValueError, IndexError, KeyError):
        return sablon or ""


def ilk_tutan(tablo, ekipman, isitma, degerler, esik):
    """Sıraya göre ilk tutan grup (ya da None)."""
    for _, g in sorted(tablo.items(), key=lambda x: float(x[0])):
        if g["ekipman"] != "Tümü" and g["ekipman"] != ekipman:
            continue
        if (g["mod"] == "Isıtma" and not isitma) or (g["mod"] == "Soğutma" and isitma):
            continue
        if all(kosul_saglanir(d, k, s, degerler, esik) for d, k, s in g["kosullar"]):
            return g
    return None


def santral_degerleri(az, mp, profile, delta_t, effective_mode, skip_sat, skip_return):
    """Bir ekipman için DEGERLER'deki bütün değerler (hesaplanamayan None)."""
    eq_type = az.classify_equipment_type(profile.type)
    _mode = effective_mode if effective_mode else profile.mode
    is_heating = az.utils.is_heating_mode(_mode)
    t, v = profile.temperatures, profile.valves
    cool_v = v.cooling if v.cooling is not None else 0.0
    heat_v = v.heating if v.heating is not None else 0.0
    d = dict.fromkeys(DEGERLER)
    d.update(sogutma_vanasi=cool_v, isitma_vanasi=heat_v, mod_vanasi=heat_v if is_heating else cool_v,
             su_dt=delta_t, set=t.setpoint,
             ufleme=t.sat if t.sat is not None else t.supply,
             ufleme_guvenilir=0 if skip_sat else 1)
    _ahu = eq_type == mp.EquipmentType.AHU
    if _ahu:
        supply_air = t.supply if t.supply is not None else t.sat
        return_air = t.return_ if t.return_ is not None else t.room
        water_in = az._serpantin_suyu(profile, is_heating)[0]
        if water_in is None:
            water_in = t.plant_supply
        heat_min = mp._ahu_sat_limit(profile.location, profile.name, "heating")
        if heat_min is None:
            heat_min = az.config.get("SAT_HEATING_MIN", 27.0)
        departure = az.calculate_departure(profile)
        if skip_return and t.room in (None, t.return_):
            departure = None
        _mahal = t.room if t.room is not None else t.return_
        emis_supheli = az._emis_supheli(profile)
        d.update(serpantin_cikisi=supply_air, emis=return_air,
                 hava_dt=az.calculate_air_delta_t(profile, effective_mode),
                 su_girisi=water_in,
                 yaklasim=(supply_air - water_in) if supply_air is not None and water_in is not None else None,
                 ufleme_isitma_siniri=heat_min,
                 ufleme_isitma_alt_siniri=heat_min - az.config.get("SAT_TOLERANS", 3.0),
                 sapma=departure,
                 mahal=None if (skip_return and _mahal == t.return_) else _mahal,
                 calisiyor=1 if az._cihaz_calisiyor(profile) else 0,
                 emis_guvenilir=0 if skip_return else 1,
                 emis_inandirici=0 if emis_supheli else 1)
    ekipman = "AHU" if _ahu else "Chiller" if eq_type == mp.EquipmentType.CHILLER else "Diğer"
    return ekipman, is_heating, d


def esik_okuyucu(az, mp):
    def esik(ad):
        if ad in az.config:
            return az.config[ad]
        if ad in mp.SABIT:
            return mp.SABIT[ad]
        raise KeyError(ad)
    return esik


def ozel_kural(az, mp, profile, delta_t, effective_mode=None, skip_sat=False, skip_return=False):
    """check_special_conditions'ın Excel'den çalışan hâli: {"action", "reason", "rule"}."""
    sonuc = {"action": "", "reason": "", "rule": ""}
    tablo = getattr(mp.kural_tanimlari, "KOSUL_TABLOSU", None) or {}
    ekipman, isitma, degerler = santral_degerleri(az, mp, profile, delta_t, effective_mode, skip_sat, skip_return)
    esik = esik_okuyucu(az, mp)
    g = ilk_tutan(tablo, ekipman, isitma, degerler, esik)
    if g is not None:
        sonuc.update(action=metin(g["eylem"], degerler, esik), reason=metin(g["neden"], degerler, esik),
                     rule=g["kural"])
    return sonuc


def tablo_denetimi(tablo, kurallar, esikler, sabitler):
    """Koşullar tablosundaki hatalar (kural_excel.py ve testler). Boş liste = sorun yok."""
    sorun, adlar = [], set(DEGERLER) | set(esikler) | set(sabitler)
    for sira, g in tablo.items():
        yer = "Koşullar sıra %s (%s)" % (sira, g.get("kural", "?"))
        if g.get("kural") not in kurallar:
            sorun.append("%s: '%s' Kurallar sayfasında yok" % (yer, g.get("kural")))
        if g.get("ekipman") not in EKIPMAN:
            sorun.append("%s: Ekipman %s olmalı (%r)" % (yer, " / ".join(EKIPMAN), g.get("ekipman")))
        if g.get("mod") not in MOD:
            sorun.append("%s: Mod %s olmalı (%r)" % (yer, " / ".join(MOD), g.get("mod")))
        if not g.get("kosullar"):
            sorun.append("%s: hiç koşul yok" % yer)
        if not g.get("eylem"):
            sorun.append("%s: Eylem metni boş" % yer)
        for d, k, s in g.get("kosullar", []):
            if d not in DEGERLER:
                sorun.append("%s: '%s' programın hesapladığı bir değer değil (Değerler sayfası)" % (yer, d))
            if k not in KARSILASTIRMA:
                sorun.append("%s: karşılaştırma %s olmalı (%r)" % (yer, " ".join(KARSILASTIRMA), k))
            if k in ("dolu", "boş"):
                continue
            try:
                a, _, b = sinir_coz(s)
            except ValueError as e:
                sorun.append("%s: %s" % (yer, e))
                continue
            for t in (a, b):
                if isinstance(t, str) and t not in adlar:
                    sorun.append("%s: sınırdaki '%s' değer, eşik ya da sabit sınır değil" % (yer, t))
        for alan in ("eylem", "neden"):
            try:
                istenen = {x for _, x, _, _ in string.Formatter().parse(g.get(alan) or "") if x}
            except ValueError as e:
                sorun.append("%s: %s metnindeki süslü parantez bozuk (%s)" % (yer, alan, e))
                continue
            for x in sorted(istenen - adlar):
                sorun.append("%s: %s metnindeki {%s} değer ya da eşik değil" % (yer, alan, x))
        celiski = _celiski(g, esikler, sabitler)
        if celiski:
            sorun.append("%s: koşullar birbiriyle çelişiyor, kural hiçbir zaman tutmaz (%s)" % (yer, celiski))
    sorun += _golgede_kalan(tablo)
    return sorun


def _sabit_sinir(s, esikler, sabitler):
    """Sınır tek bir sayı ya da eşik / sabit adıysa değeri; değere bağlıysa (ör. 'set - X') None."""
    try:
        a, isaret, _ = sinir_coz(s)
    except ValueError:
        return None
    if isaret is not None:
        return None
    if isinstance(a, float):
        return a
    v = esikler.get(a, sabitler.get(a))
    return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else None


def _celiski(g, esikler, sabitler):
    """Aynı değer için sabit sınırlar bir aralık bırakmıyorsa açıklama (ör. 'vana > 90 ve vana < 50')."""
    aralik = {}                                   # değer → [alt, alt dahil, üst, üst dahil]
    for d, k, s in g.get("kosullar", []):
        if k in ("dolu", "boş"):
            if k == "boş" and any(x[0] == d and x[1] not in ("boş",) for x in g["kosullar"]):
                return "%s hem boş hem dolu / sayı isteniyor" % d
            continue
        v = _sabit_sinir(s, esikler, sabitler)
        if v is None or k not in KARSILASTIRMA:
            continue
        a = aralik.setdefault(d, [float("-inf"), True, float("inf"), True])
        if k in (">", ">=", "=") and (v > a[0] or (v == a[0] and k == ">")):
            a[0], a[1] = v, k != ">"
        if k in ("<", "<=", "=") and (v < a[2] or (v == a[2] and k == "<")):
            a[2], a[3] = v, k != "<"
    for d, (alt, alt_d, ust, ust_d) in aralik.items():
        if alt > ust or (alt == ust and not (alt_d and ust_d)):
            return "%s için alt sınır %g, üst sınır %g" % (d, alt, ust)
    return ""


def _golgede_kalan(tablo):
    """Önceki bir grup aynı ekipman / modda ve koşulları bu grubunkilerin alt kümesiyse bu grup asla seçilmez."""
    sorun, sirali = [], sorted(tablo.items(), key=lambda x: float(x[0]))
    for i, (s2, g2) in enumerate(sirali):
        k2 = {tuple(map(str, x)) for x in g2.get("kosullar", [])}
        for s1, g1 in sirali[:i]:
            k1 = {tuple(map(str, x)) for x in g1.get("kosullar", [])}
            if (k1 and k1 <= k2 and g1.get("ekipman") in ("Tümü", g2.get("ekipman"))
                    and g1.get("mod") in ("Tümü", g2.get("mod"))):
                sorun.append("Koşullar sıra %s (%s): sıra %s (%s) aynı koşullarla daha önce tutar, bu kural hiç seçilmez"
                             % (s2, g2.get("kural"), s1, g1.get("kural")))
                break
    return sorun
