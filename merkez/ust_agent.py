# -*- coding: utf-8 -*-
"""
ÜST AGENT · RAPORLAYICI — sürüm 1 (kural tabanlı)
================================================

Portal agent'larının (şimdilik yalnızca Enerji) veritabanına yazdığı bulguları
toplar, her biri için numaralı rapor (iş emri) açar, takip eder ve kapatır.
Raporlar Synapse > Yönetim > Agent katmanları'nda görünür.

Nerede çalışır: thapps. Merkez portal sürecinin içinde arka plan iş parçacığı
olarak başlar (baslat_arka_plan); ileride ayrı servise taşınırsa aynı dosya
`python ust_agent.py` ile kendi başına çalışır — kod değişmez.

KURALLAR (her turda, sırayla)
  1. Topla   : açık bulgular, açık raporlar, agent turları okunur.
  2. Rapor   : açık bulgu için o açılışa ait rapor yoksa yeni rapor açılır
               (RPR-YYYY-AAGG-NNN). Bulgu 3. kez açılıyorsa "tekrarlayan sorun"
               işaretlenir ve önemi yükseltilir (kod incelemesi önerilir). Sonraki
               açılışlarda yeni rapor AÇILMAZ: aynı "kök neden" raporu yeniden açılır.
  3. Takip   : bulgu kapandıysa rapor kapanır:
                 - sen düzeltip yamayı gönderdiysen → "agent tekrar kontrolü geçti"
                 - kimse dokunmadıysa → "sorun kendiliğinden geçti"
               Yamadan sonra (DOGRULAMA_PAYI_DK geçince) bulgu hâlâ görülüyorsa
               → "düzeltme tutmadı", rapor yeniden açılır, deneme sayısı artar.
               Yamadan sonra geçip YENİDEN çıkan sorun da "tutmadı" sayılır.
               Tekrarlayan sorun, agent onu GOZLEM_SAAT boyunca hiç görmeden kapanmaz.
               Yama ve deneme sayıları bulguya aittir, yeni raporda sıfırlanmaz;
               AZAMI_DENEME düzeltme tutmadıysa rapor kilitlenir (22.12.2026).
  4. Çapraz  : turunu bitirmeyen (susan) agent ayrı rapor açar; agent yeniden
               tur atınca kapanır.
  5. Yama sonrası: lokasyonun son yamasından (24 sa) sonraki ilk turda Enerji (8501)
               ya da Mekanik Zeka (8005) açılmadıysa rapor; portallar açılınca kapanır.

SÜRÜM 1 SINIRLARI
  * Yalnızca agent_raporlar'a ve kendi tur satırına yazar. Bulgulara, enerji
    verisine, lokasyonlara ve yama kuyruğuna DOKUNMAZ.
  * Düzeltme ve yama her zaman insandan gelir (Synapse'teki düğmeler).
"""
import json
import logging
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

SURUM = "1.0"
TUR_SN = 120
SUSMA_DK = 45                 # portal agent'ı 15 dk'da bir tur atar; 3 tur kaçırırsa susmuş sayılır
DOGRULAMA_PAYI_DK = 60        # yama sahaya ulaşıp agent tekrar kontrol edene kadar EN AZ bekleme
IST = timezone(timedelta(hours=3))
# Doğrulama penceresi kontrolün verisinin ne zaman yenilendiğine göre: günde bir yeni
# veri alan kontroller ancak bir sonraki okumadan sonra doğrulanabilir. Bu saate kadar
# sorun sürse de "düzeltme tutmadı" denmez (11.11.2026, RPR-2026-1110-003 dersi).
GECE_OKUMA_KONTROLLERI = {"sayac_erisimi"}            # sayaçlar 23:59'da okunur → 00:30
GUNLUK_KONTROLLER = {"gunluk_dongu", "donmus_veri", "veri_kalitesi", "diyagram_toplami",
                     "yerel_bulut", "hava_durumu"}    # köprü 00:05, BACnet 07:05, eşitleme 08:00 → 09:00
TEKRAR_ESIGI = 3              # bulgu bu kadar kez açıldıysa tekrarlayan sorun
GOZLEM_SAAT = 24              # tekrarlayan sorun bu kadar saat görülmezse kapanır
AZAMI_DENEME = 2              # bu kadar düzeltme tutmadıysa iş emri kilitlenir (karar insanda)
OLAY_SINIRI = 60              # yeniden açılan raporun geçmişi sınırsız büyümesin
ONEM = {"kritik": "yuksek", "uyari": "orta", "bilgi": "dusuk"}
AGENT_AD = {"aylik_rapor": "Aylık rapor agent'ı", "enerji": "Enerji Portal Agent'ı", "mekanik_zeka": "Mekanik Zeka Agent'ı",
            "synapse": "Synapse Agent'ı", "ust": "Üst agent"}
ACIK_DURUMLAR = ("acik", "duzeltiliyor", "dogrulaniyor")

logger = logging.getLogger("ust_agent")


def simdi_utc():
    return datetime.now(timezone.utc)


def zaman(m):
    """ISO metin → UTC'li datetime (saat dilimsiz değer UTC kabul edilir; tablolar timestamptz)."""
    if not m:
        return None
    try:
        z = datetime.fromisoformat(str(m).replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return z if z.tzinfo else z.replace(tzinfo=timezone.utc)


def dogrulama_siniri(kontrol, yama_zamani):
    """Yamadan sonra sorunun hâlâ görülmesinin "tutmadı" sayılacağı en erken an (UTC)."""
    en_erken = yama_zamani.astimezone(IST) + timedelta(minutes=DOGRULAMA_PAYI_DK)
    if kontrol in GECE_OKUMA_KONTROLLERI:
        saat, dakika = 0, 30
    elif kontrol in GUNLUK_KONTROLLER:
        saat, dakika = 9, 0
    else:
        return en_erken.astimezone(timezone.utc)
    t = en_erken.replace(hour=saat, minute=dakika, second=0, microsecond=0)
    if t < en_erken:
        t += timedelta(days=1)
    return t.astimezone(timezone.utc)


def olay(an, kod, metin):
    return {"zaman": an.isoformat(timespec="seconds"), "olay": kod, "metin": metin}


def _acilma(r):
    return (r.get("icerik") or {}).get("acilma", 1) or 1


def _tutmadi(ic, olaylar, an, metin):
    """Son yama tutmadı: deneme artar, doğrulama düşer, sınır dolduysa iş emri kilitlenir."""
    ic["deneme"] = (ic.get("deneme") or 0) + 1
    ic["yama_sayisi"] = max(ic.get("yama_sayisi") or 0, ic["deneme"])
    olaylar.append(olay(an, "tutmadi", "%s (%d. deneme tutmadı)" % (metin, ic["deneme"])))
    ic.pop("dogrulama_zamani", None)
    ic.pop("dogrulama_sinir", None)
    if ic["deneme"] >= AZAMI_DENEME and not ic.get("kilit"):
        ic["kilit"] = True
        olaylar.append(olay(an, "kilit", "%d düzeltme tutmadı → kilitlendi, kök neden insan tarafından "
                                         "incelenmeli" % ic["deneme"]))


def _dogrulama_siniri(ic):
    dz = zaman(ic.get("dogrulama_zamani"))
    return zaman(ic.get("dogrulama_sinir")) or (dogrulama_siniri(ic.get("kontrol"), dz) if dz else None)


def _yeniden_cikti(ic, olaylar, an):
    """Sorun geçip yeniden çıktı: önceki yama tutmadı mı? Dönüş: raporun yeni durumu.

    Doğrulama sınırı dolmadıysa yama sahaya henüz ulaşmamış olabilir → doğrulama sürer."""
    ic.pop("gozlem_baslangic", None)
    if not ic.get("dogrulama_zamani"):
        return "acik"
    if an <= _dogrulama_siniri(ic):
        return "dogrulaniyor"
    _tutmadi(ic, olaylar, an, "Yamadan sonra geçen sorun yeniden çıktı")
    return "acik"


def _son_tur(turlar, r):
    """Raporun agent'ının son turu (önce aynı lokasyon; synapse agent'ı merkezde tur atar)."""
    t = [x for x in turlar if x.get("agent") == r.get("agent")]
    t = [x for x in t if x.get("lokasyon_id") == r.get("lokasyon_id")] or t
    return max((z for z in (zaman(x.get("tur_zamani")) for x in t) if z), default=None)


# ══════════════════════════════════════════════════════════════════════════
# KARAR — saf fonksiyon: veriden yapılacak işler (test edilir, ağ yok)
# ══════════════════════════════════════════════════════════════════════════
def kararlar(bulgular, raporlar, turlar, an=None, gecmis=None, yamalar=None):
    """Dönüş: {"yeni": [rapor satırı], "guncelle": [(id, alanlar)]}.

    bulgular : agent_bulgular satırları (açık olanlar + raporu açık olanların bulguları)
    raporlar : kapanmamış agent_raporlar satırları
    turlar   : agent_turlar satırları
    gecmis   : açık bulgulara ait KAPANMIŞ raporlar. Aynı açılış için kapanmış rapor
               varsa yenisi açılmaz: elle kapatılan iş emri, sorun gerçekten geçip
               yeniden çıkana (açılma sayısı artana) kadar sessiz kalır.
               Yama / deneme sayıları ve kök neden raporu da buradan bulunur.
    yamalar  : son 24 saatte "tamamlandi" olan yamalar (guncellemeler: id, versiyon, hedef, created_at)
    """
    an = an or simdi_utc()
    yeni, guncelle = [], []
    bulgu_id = {b["id"]: b for b in bulgular}
    rapor_bulgu = {}
    for r in gecmis or []:
        if r.get("bulgu_id") is not None:
            rapor_bulgu[(r["bulgu_id"], (r.get("icerik") or {}).get("acilma", 1))] = r
    bulgu_raporlari = {}                               # bulgu → bütün raporları (açılış sırasıyla)
    for r in sorted(list(gecmis or []) + list(raporlar), key=_acilma):
        if r.get("bulgu_id") is not None:
            bulgu_raporlari.setdefault(r["bulgu_id"], []).append(r)
    capraz = {}
    for r in raporlar:
        ic = r.get("icerik") or {}
        if r.get("bulgu_id") is not None:
            rapor_bulgu[(r["bulgu_id"], ic.get("acilma", 1))] = r
        if ic.get("capraz"):
            capraz[ic["capraz"]] = r

    # 2) Açık bulgu → rapor
    for b in bulgular:
        if b.get("durum") != "acik" or b.get("onem") == "bilgi":
            continue                                   # "bilgi" bulgusu iş emri açmaz
        acilma = b.get("acilma_sayisi") or 1
        if (b["id"], acilma) in rapor_bulgu:
            continue
        tekrar = acilma >= TEKRAR_ESIGI
        onceki = bulgu_raporlari.get(b["id"], [])
        kok = [r for r in onceki if (r.get("icerik") or {}).get("tekrarlayan")]
        if tekrar and kok:
            kok = kok[-1]
            if kok.get("durum") in ACIK_DURUMLAR:
                continue                               # açık kök neden raporu: 3. adımda güncellenir
            guncelle.append((kok["id"], _kok_yeniden_ac(kok, b, an)))
            continue
        icerik = {
            "agent_ad": AGENT_AD.get(b.get("agent"), b.get("agent")),
            "lokasyon": b.get("lokasyon_id"), "bolum": b.get("bolum"), "kontrol": b.get("kontrol"),
            "anahtar": b.get("anahtar"),               # is_emri_eleme: kime gidecek
            "beklenen": b.get("beklenen"), "bulunan": b.get("bulunan"), "denenen": b.get("denenen"),
            "tekrar_adimi": b.get("tekrar_adimi"), "olasi_yer": b.get("olasi_yer"),
            "ilk_gorulme": b.get("ilk_gorulme"), "son_gorulme": b.get("son_gorulme"),
            "gorulme_sayisi": b.get("gorulme_sayisi") or 1, "acilma": acilma, "deneme": 0,
        }
        olaylar = [olay(an, "acildi", "%s bildirdi" % icerik["agent_ad"])]
        durum = "acik"
        if onceki:                                     # sayaçlar bulguya ait: yeni raporda sıfırlanmaz
            oic = [r.get("icerik") or {} for r in onceki]
            icerik["deneme"] = max(i.get("deneme") or 0 for i in oic)
            icerik["yama_sayisi"] = max(i.get("yama_sayisi") or 0 for i in oic)
            if any(i.get("kilit") for i in oic):
                icerik["kilit"] = True
            for a in ("dogrulama_zamani", "dogrulama_sinir"):
                if oic[-1].get(a):
                    icerik[a] = oic[-1][a]
            durum = _yeniden_cikti(icerik, olaylar, an)
        if tekrar:
            icerik["tekrarlayan"] = True
            olaylar.append(olay(an, "tekrarlayan",
                                "%d. kez açıldı → kod incelemesi önerilir" % acilma))
        yeni.append({"bulgu_id": b["id"], "lokasyon_id": b.get("lokasyon_id"), "agent": b.get("agent"),
                     "tur": "ariza", "onem": "yuksek" if tekrar else ONEM.get(b.get("onem"), "orta"),
                     "durum": durum, "baslik": b.get("baslik"), "icerik": icerik, "olaylar": olaylar})

    # 3) Takip: bulguya bağlı açık raporlar
    for r in raporlar:
        if r.get("bulgu_id") is None or r.get("durum") not in ACIK_DURUMLAR:
            continue
        b = bulgu_id.get(r["bulgu_id"])
        if b is None:
            continue
        ic = dict(r.get("icerik") or {})
        olaylar = list(r.get("olaylar") or [])
        bu_acilma = (b.get("acilma_sayisi") or 1) == ic.get("acilma", 1)
        kok = bool(ic.get("tekrarlayan"))
        if b.get("onem") == "bilgi" and b.get("durum") == "acik" and (bu_acilma or kok):
            # Bulgu sonradan "bilgi" seviyesine indirildi: iş emri gerekmez
            cozum = "Bulgu bilgi seviyesine indirildi (veri doğru, yalnız yerel kayıt eski); iş emri gerekmez."
            olaylar.append(olay(an, "bilgi", cozum))
            guncelle.append((r["id"], {"durum": "kapandi", "kapanma": an.isoformat(), "cozum": cozum,
                                       "olaylar": olaylar, "guncelleme": an.isoformat()}))
            continue
        if kok and b.get("durum") == "acik" and not bu_acilma:
            guncelle.append((r["id"], _kok_yeniden_ac(r, b, an)))      # gözlemde yeniden çıktı
            continue
        if kok and b.get("durum") == "kapandi":
            # Gidip gelen sorun: bir tur görülmemesi yetmez. Süre agent'ın turuyla ölçülür:
            # susan agent "görmedi" sayılmaz.
            bas = zaman(ic.get("gozlem_baslangic"))
            if bas is None:
                bas = max(zaman(b.get("kapanma")) or an, zaman(ic.get("dogrulama_zamani")) or zaman(b.get("kapanma")) or an)
                ic["gozlem_oncesi"] = r["durum"]
                ic["gozlem_baslangic"] = bas.isoformat()
                olaylar.append(olay(an, "gozlem", "Sorun bu turda görülmedi → %d saat gözlemde" % GOZLEM_SAAT))
                guncelle.append((r["id"], {"durum": "dogrulaniyor", "icerik": ic, "olaylar": olaylar,
                                           "guncelleme": an.isoformat()}))
                continue
            son = _son_tur(turlar, r)
            if son is None or son - bas < timedelta(hours=GOZLEM_SAAT):
                continue
        if b.get("durum") == "kapandi" or not bu_acilma:
            # Bulgu kapandı (ya da kapanıp yeni bir açılışa geçti): bu rapor kapanır
            if kok and not ic.get("dogrulama_zamani"):
                cozum, kod = ("Sorun %d saat boyunca görülmedi (düzeltme kaydı yok)." % GOZLEM_SAAT, "kendiliginden")
            elif r["durum"] == "dogrulaniyor":
                cozum, kod = "Düzeltme sahada doğrulandı: agent tekrar kontrolü geçti.", "dogrulandi"
            elif r["durum"] == "duzeltiliyor":
                cozum, kod = ("Sorun düzeltme işaretlenmeden geçti; agent tekrar kontrolü geçti.",
                              "kendiliginden")
            else:
                cozum, kod = "Sorun kendiliğinden geçti: agent sonraki turda görmedi.", "kendiliginden"
            olaylar.append(olay(an, kod, cozum))
            guncelle.append((r["id"], {"durum": "kapandi", "kapanma": an.isoformat(), "cozum": (
                (r.get("cozum") + " · " if r.get("cozum") else "") + cozum),
                "olaylar": olaylar, "guncelleme": an.isoformat()}))
            continue

        degisti = False
        # Yamadan sonra sorun sürüyor → düzeltme tutmadı
        sg = zaman(b.get("son_gorulme"))
        sinir = _dogrulama_siniri(ic)
        if r["durum"] == "dogrulaniyor" and sinir and sg and sg > sinir:
            _tutmadi(ic, olaylar, an, "Yama sonrası agent sorunu yine gördü → rapor yeniden açıldı")
            guncelle.append((r["id"], {"durum": "acik", "icerik": dict(ic, son_gorulme=b.get("son_gorulme"),
                                                                        gorulme_sayisi=b.get("gorulme_sayisi"),
                                                                        bulunan=b.get("bulunan")),
                                       "olaylar": olaylar, "guncelleme": an.isoformat()}))
            continue
        # Kanıt tazelensin (son görülme, sayaç, son bulunan değer)
        for a, k in (("son_gorulme", "son_gorulme"), ("gorulme_sayisi", "gorulme_sayisi"), ("bulunan", "bulunan")):
            if b.get(k) is not None and ic.get(a) != b.get(k):
                ic[a] = b.get(k)
                degisti = True
        if degisti:
            guncelle.append((r["id"], {"icerik": ic, "guncelleme": an.isoformat()}))

    # 4) Çapraz: susan agent
    for t in turlar:
        if t.get("agent") == "ust":
            continue
        anahtar = "susan:%s:%s" % (t.get("lokasyon_id"), t.get("agent"))
        tz = zaman(t.get("tur_zamani"))
        sustu = tz is not None and (an - tz) > timedelta(minutes=SUSMA_DK)
        r = capraz.get(anahtar)
        if sustu and r is None:
            ad = AGENT_AD.get(t.get("agent"), t.get("agent"))
            yeni.append({"bulgu_id": None, "lokasyon_id": t.get("lokasyon_id"), "agent": t.get("agent"),
                         "tur": "capraz", "onem": "yuksek", "durum": "acik",
                         "baslik": "%s susuyor (%s)" % (ad, t.get("lokasyon_id")),
                         "icerik": {"capraz": anahtar, "agent_ad": "Üst agent", "lokasyon": t.get("lokasyon_id"),
                                    "bolum": "Agent'ların kendisi", "kontrol": "agent %d dk içinde tur atar" % SUSMA_DK,
                                    "beklenen": "son tur ≤ %d dk önce" % SUSMA_DK,
                                    "bulunan": "son tur: %s" % t.get("tur_zamani"),
                                    "tekrar_adimi": "Lokasyon PC'sinde enerji_agent.log dosyasına bak",
                                    "olasi_yer": "PC kapalı / watchdog / enerji_agent.py çöktü / ağ"},
                         "olaylar": [olay(an, "acildi", "Üst agent: %s turunu bitirmedi" % ad)]})
        elif not sustu and r is not None and r.get("durum") in ACIK_DURUMLAR:
            olaylar = list(r.get("olaylar") or []) + [olay(an, "kendiliginden", "Agent yeniden tur attı.")]
            guncelle.append((r["id"], {"durum": "kapandi", "kapanma": an.isoformat(),
                                       "cozum": "Agent yeniden tur attı.", "olaylar": olaylar,
                                       "guncelleme": an.isoformat()}))
    # 5) Çapraz: yama sonrası — lokasyonun son yamasından sonra iki portal da açıldı mı
    durumlar = yama_sonrasi(turlar, yamalar or [], an, bulgular)
    for t in turlar:
        if t.get("agent") in PORTAL_KONTROLU and t.get("lokasyon_id") not in durumlar:
            durumlar[t.get("lokasyon_id")] = None
    for lok, d in sorted(durumlar.items()):
        anahtar = "yama_sonrasi:%s" % lok
        r = capraz.get(anahtar)
        if d and r is None:
            yeni.append({"bulgu_id": None, "lokasyon_id": lok, "agent": d["agent"], "tur": "capraz",
                         "onem": "yuksek", "durum": "acik",
                         "baslik": "Yama %s sonrası %s %s (%s)" % (d["versiyon"], d["portal"], d["sonuc"], lok),
                         "icerik": {"capraz": anahtar, "agent_ad": "Üst agent", "lokasyon": lok,
                                    "bolum": "Yama sonrası", "kontrol": "yamadan sonra iki portal da açılır",
                                    "beklenen": "yamadan sonraki ilk turda portal kontrolü geçer",
                                    "bulunan": d["bulunan"], "yama": d["versiyon"],
                                    "tekrar_adimi": "Lokasyonda %s portalını aç; watchdog penceresine bak" % d["portal"],
                                    "olasi_yer": "yama %s ile gelen dosyalar (gerekirse önceki sürüme dön)" % d["versiyon"]},
                         "olaylar": [olay(an, "acildi", "Üst agent: yama %s sonrası %s"
                                          % (d["versiyon"], d["bulunan"]))]})
        elif not d and r is not None and r.get("durum") in ACIK_DURUMLAR:
            olaylar = list(r.get("olaylar") or []) + [olay(an, "kendiliginden", "Portallar yeniden açık.")]
            guncelle.append((r["id"], {"durum": "kapandi", "kapanma": an.isoformat(),
                                       "cozum": "Yamadan sonra portallar açıldı.", "olaylar": olaylar,
                                       "guncelleme": an.isoformat()}))
    return {"yeni": yeni, "guncelle": guncelle}


def _kok_yeniden_ac(r, b, an):
    """Tekrarlayan sorunun tek raporu yeni açılışla yeniden açılır (ikinci iş emri doğmaz)."""
    ic, olaylar = dict(r.get("icerik") or {}), list(r.get("olaylar") or [])
    ic["acilma"] = b.get("acilma_sayisi") or 1
    ic["acilis"], ic["anahtar"] = an.isoformat(), b.get("anahtar") or ic.get("anahtar")
    olaylar.append(olay(an, "yeniden", "%d. kez açıldı → aynı iş emri yeniden açıldı" % ic["acilma"]))
    durum = _yeniden_cikti(ic, olaylar, an)
    if durum == "acik" and "duzeltiliyor" in (r.get("durum"), ic.get("gozlem_oncesi")):
        durum = "duzeltiliyor"                         # başlanmış düzeltme gözlem yüzünden unutulmasın
    ic.pop("gozlem_oncesi", None)
    for a in ("bulunan", "ilk_gorulme", "son_gorulme", "gorulme_sayisi"):
        if b.get(a) is not None:
            ic[a] = b[a]
    if len(olaylar) > OLAY_SINIRI:
        olaylar = olaylar[:1] + olaylar[-(OLAY_SINIRI - 1):]
    return {"durum": durum, "kapanma": None, "cozum": None, "baslik": b.get("baslik") or r.get("baslik"),
            "icerik": ic, "olaylar": olaylar, "guncelleme": an.isoformat()}


# Yama sonrası çapraz kontrol: her portal agent'ının "portal açık mı" kontrolü
# agent: (kontrol, ekrandaki ad, "portal yanıt vermiyor" bulgusunun anahtarı)
PORTAL_KONTROLU = {"enerji": ("portal_sagligi", "Enerji portalı (8501)", "portal_sagligi:8501"),
                   "mekanik_zeka": ("portal_api", "Mekanik Zeka (8005)", "portal_api:8005")}
YAMA_PENCERE_SA = 24          # bu kadar saatten eski yama izlenmez
YAMA_UYGULAMA_DK = 5          # lokasyon yamayı ~2 dk'da alır; tur bundan sonra sayılır


def yama_sonrasi(turlar, yamalar, an, bulgular=()):
    """{lokasyon: None | {agent, portal, sonuc, versiyon, bulunan}} — son yamadan sonraki turda portal
    yanıt vermiyorsa ya da kontrol çalışamadıysa sorun. Yamadan sonra henüz tur yoksa karar verilmez
    (susan agent kontrolü ayrıca yakalar).

    Aynı kontrolün öteki bulguları (eşitleme kaydındaki hatalar, tek bir API ucu) portalın kapalı olduğunu
    göstermez; onların kendi iş emri vardır (28.12.2026: yamadan ÖNCEKİ hatalar "portal açılmadı" sayılmıştı)."""
    kapali = {(b.get("lokasyon_id"), b.get("agent"), b.get("anahtar")) for b in bulgular if b.get("durum") == "acik"}
    sonuc = {}
    lokasyonlar = {t.get("lokasyon_id") for t in turlar if t.get("agent") in PORTAL_KONTROLU}
    son_yama = {}
    for y in yamalar:
        z = zaman(y.get("created_at"))
        if z is None or an - z > timedelta(hours=YAMA_PENCERE_SA):
            continue
        hedefler = lokasyonlar if y.get("hedef") in ("all", "hepsi") else {y.get("hedef")}
        for lok in hedefler:
            if lok not in son_yama or z > son_yama[lok][0]:
                son_yama[lok] = (z, y)
    for lok, (z, y) in son_yama.items():
        sorun = []
        for t in turlar:
            if t.get("lokasyon_id") != lok or t.get("agent") not in PORTAL_KONTROLU:
                continue
            tz = zaman(t.get("tur_zamani"))
            if tz is None or tz < z + timedelta(minutes=YAMA_UYGULAMA_DK):
                continue                               # yamadan sonra henüz tur yok
            kod, ad, anahtar = PORTAL_KONTROLU[t["agent"]]
            k = next((k for k in t.get("kontroller") or [] if k.get("kod") == kod), None)
            if k and (k.get("durum") == "hata" or (k.get("durum") == "sorun" and (lok, t["agent"], anahtar) in kapali)):
                sorun.append((t["agent"], ad, k.get("mesaj") or k.get("durum"), k["durum"]))
        if sorun:
            sonuc[lok] = {"agent": sorun[0][0], "portal": " ve ".join(s[1] for s in sorun),
                          "sonuc": "açılmadı" if any(s[3] == "sorun" for s in sorun) else "kontrol edilemedi",
                          "versiyon": y.get("versiyon"),
                          "bulunan": "; ".join("%s: %s" % (s[1], s[2]) for s in sorun)}
    return sonuc


# ══════════════════════════════════════════════════════════════════════════
# VERİTABANI (PostgREST, service_role)
# ══════════════════════════════════════════════════════════════════════════
class Db:
    def __init__(self, url, key, http=None):
        self.taban = url.rstrip("/") + "/rest/v1/"
        self.key = key
        self.http = http or self._http

    def _http(self, url, yontem="GET", govde=None, ek=None):
        h = {"apikey": self.key, "Authorization": "Bearer " + self.key, "Content-Type": "application/json"}
        h.update(ek or {})
        istek = urllib.request.Request(url, method=yontem, headers=h,
                                       data=json.dumps(govde, ensure_ascii=False).encode("utf-8")
                                       if govde is not None else None)
        try:
            with urllib.request.urlopen(istek, timeout=20) as c:
                metin = c.read().decode("utf-8")
                return c.status, (json.loads(metin) if metin.strip() else None)
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode("utf-8", "replace")[:300]

    def oku(self, yol):
        kod, veri = self.http(self.taban + yol)
        if kod != 200:
            raise RuntimeError("okuma %s: %s %s" % (yol.split("?")[0], kod, veri))
        return veri or []

    def ekle(self, tablo, satir):
        kod, veri = self.http(self.taban + tablo, "POST", satir, {"Prefer": "return=representation"})
        if kod not in (200, 201):
            raise RuntimeError("ekleme %s: %s %s" % (tablo, kod, veri))
        return veri

    def degistir(self, tablo, filtre, alanlar):
        kod, veri = self.http(self.taban + tablo + "?" + filtre, "PATCH", alanlar, {"Prefer": "return=minimal"})
        if kod not in (200, 204):
            raise RuntimeError("güncelleme %s: %s %s" % (tablo, kod, veri))

    def ust_tur_yaz(self, ozet, an):
        kod, veri = self.http(self.taban + "agent_turlar?on_conflict=lokasyon_id,agent", "POST",
                              {"lokasyon_id": "merkez", "agent": "ust", "tur_zamani": an.isoformat(),
                               "surum": SURUM, "ozet": ozet, "kontroller": []},
                              {"Prefer": "resolution=merge-duplicates,return=minimal"})
        if kod not in (200, 201, 204):
            raise RuntimeError("tur: %s %s" % (kod, veri))


def rapor_no(db, an):
    """RPR-YYYY-AAGG-NNN (İstanbul günü)."""
    gun = an.astimezone(timezone(timedelta(hours=3)))
    onek = "RPR-%s-%s-" % (gun.strftime("%Y"), gun.strftime("%m%d"))
    mevcut = db.oku("agent_raporlar?select=rapor_no&rapor_no=like.%s*" % urllib.parse.quote(onek))
    n = max([int(r["rapor_no"].rsplit("-", 1)[1]) for r in mevcut if r.get("rapor_no")] or [0]) + 1
    return "%s%03d" % (onek, n)


SERVIS_TAZE_DK = 5             # servis bu kadar dk içinde tur attıysa merkezdeki yedek kopya çalışmaz


def servis_aktif(db, an=None):
    """Ayrı agent servisi (agent_servisi.py) son SERVIS_TAZE_DK dakikada tur attı mı?"""
    an = an or simdi_utc()
    try:
        r = db.oku("agent_turlar?select=tur_zamani,ozet&lokasyon_id=eq.merkez&agent=eq.ust")
    except Exception:
        return False
    if not r or (r[0].get("ozet") or {}).get("kaynak") != "servis":
        return False
    z = zaman(r[0].get("tur_zamani"))
    return bool(z and an - z < timedelta(minutes=SERVIS_TAZE_DK))


def tur(db, an=None, kaynak="merkez"):
    """Tek üst agent turu. Dönüş: {"acilan": [...], "guncellenen": n, "ozet": {...}}.

    kaynak: "servis" (agent_servisi.py) ya da "merkez" (portal içindeki yedek kopya)."""
    an = an or simdi_utc()
    raporlar = db.oku("agent_raporlar?select=*&durum=in.(acik,duzeltiliyor,dogrulaniyor)")
    acik_bulgu = db.oku("agent_bulgular?select=*&durum=eq.acik")
    gerekli = {r["bulgu_id"] for r in raporlar if r.get("bulgu_id") is not None} - {b["id"] for b in acik_bulgu}
    ek = db.oku("agent_bulgular?select=*&id=in.(%s)" % ",".join(str(i) for i in sorted(gerekli))) if gerekli else []
    turlar = db.oku("agent_turlar?select=lokasyon_id,agent,tur_zamani,kontroller")
    try:
        yamalar = db.oku("guncellemeler?select=id,versiyon,hedef,created_at&durum=eq.tamamlandi&created_at=gte.%s"
                         % (an - timedelta(hours=YAMA_PENCERE_SA)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    except Exception as e:                         # yetki / ağ: yalnız bu çapraz kontrol atlanır
        logger.warning("Yama listesi okunamadı: %s", e)
        yamalar = []
    acik_id = sorted({b["id"] for b in acik_bulgu})
    gecmis = db.oku("agent_raporlar?select=id,bulgu_id,icerik,durum,baslik,olaylar&durum=eq.kapandi&bulgu_id=in.(%s)"
                    % ",".join(str(i) for i in acik_id)) if acik_id else []
    k = kararlar(acik_bulgu + ek, raporlar, turlar, an, gecmis, yamalar)

    acilan = []
    for satir in k["yeni"]:
        satir = dict(satir, rapor_no=rapor_no(db, an), olusturma=an.isoformat(), guncelleme=an.isoformat())
        db.ekle("agent_raporlar", satir)
        acilan.append(satir["rapor_no"])
        logger.info("Rapor açıldı %s: %s", satir["rapor_no"], satir["baslik"])
    for rid, alanlar in k["guncelle"]:
        db.degistir("agent_raporlar", "id=eq.%d" % rid, alanlar)
    ozet = {"acik_bulgu": len(acik_bulgu), "acik_rapor": len(raporlar) + len(acilan)
            - sum(1 for _, a in k["guncelle"] if a.get("durum") == "kapandi"),
            "acilan": len(acilan), "guncellenen": len(k["guncelle"]), "kaynak": kaynak}
    db.ust_tur_yaz(ozet, an)
    return {"acilan": acilan, "guncellenen": len(k["guncelle"]), "ozet": ozet}


# ══════════════════════════════════════════════════════════════════════════
# İNSAN EYLEMLERİ (Synapse düğmeleri) — sürüm 1'de düzelten sensin
# ══════════════════════════════════════════════════════════════════════════
EYLEMLER = {
    "baslat": ("duzeltiliyor", "Düzeltmeye başlandı"),
    "yama": ("dogrulaniyor", "Düzeltildi, yama gönderildi; agent tekrar kontrol edecek"),
    "kapat": ("kapandi", "Elle kapatıldı"),
}


def eylem_alanlari(rapor, eylem, kim, not_=None, an=None, testler=None):
    """Bir rapora düğmeyle yapılan işlemin yazılacak alanları.

    testler: yamadan önce koşan test paketleri (ör. "test_enerji_agent 57/57") — "yama"da yazılır."""
    an = an or simdi_utc()
    durum, metin = EYLEMLER[eylem]
    ic = dict(rapor.get("icerik") or {})
    olaylar = list(rapor.get("olaylar") or [])
    testler = (testler or "").strip()
    olaylar.append(olay(an, eylem, metin + (" — " + not_.strip() if not_ and not_.strip() else "")
                       + (" · testler: " + testler if eylem == "yama" and testler else "")
                       + " (%s)" % kim))
    alanlar = {"durum": durum, "olaylar": olaylar, "duzelten": kim, "guncelleme": an.isoformat()}
    if eylem == "yama":
        ic["yama_sayisi"] = max(ic.get("yama_sayisi") or 0, ic.get("deneme") or 0) + 1
        ic.pop("gozlem_baslangic", None)               # yeni yama: temiz süre baştan sayılır
        ic["dogrulama_zamani"] = an.isoformat()
        ic["dogrulama_sinir"] = dogrulama_siniri(ic.get("kontrol"), an).isoformat()
        if testler:
            ic["testler"] = testler
        alanlar["icerik"] = ic
    if eylem == "kapat":
        alanlar["kapanma"] = an.isoformat()
        alanlar["cozum"] = "Elle kapatıldı" + (": " + not_.strip() if not_ and not_.strip() else "")
    elif not_ and not_.strip():
        alanlar["cozum"] = not_.strip()
    return alanlar


# ══════════════════════════════════════════════════════════════════════════
# ÇALIŞTIRMA — merkez sürecinde arka plan (tek kopya) ya da kendi başına
# ══════════════════════════════════════════════════════════════════════════
_ARKA = {"thread": None, "son": None, "hata": None}
_ARKA_KILIT = threading.Lock()


def _dongu(url, key, bekle=TUR_SN):
    """Merkez portalının içindeki YEDEK kopya: ayrı servis çalışıyorsa hiçbir şey yapmaz."""
    db = Db(url, key)
    while True:
        try:
            if servis_aktif(db):
                _ARKA["son"], _ARKA["hata"] = simdi_utc(), None
                time.sleep(bekle)
                continue
            s = tur(db)
            _ARKA["son"], _ARKA["hata"] = simdi_utc(), None
            if s["acilan"] or s["guncellenen"]:
                logger.info("Üst agent turu: %d rapor açıldı, %d güncellendi", len(s["acilan"]), s["guncellenen"])
        except Exception as e:                          # tablo yok, ağ, yetki: döngü sürer
            _ARKA["hata"] = "%s: %s" % (type(e).__name__, e)
            logger.warning("Üst agent turu tamamlanamadı: %s", _ARKA["hata"])
        time.sleep(bekle)


def baslat_arka_plan(url, key):
    """Merkez portal sürecinde TEK kopya arka plan döngüsü başlatır. True: çalışıyor."""
    if not url or not key or os.environ.get("SYNAPSE_UST_AGENT", "1") == "0":
        return False
    with _ARKA_KILIT:
        t = _ARKA["thread"]
        if t is not None and t.is_alive():
            return True
        t = threading.Thread(target=_dongu, args=(url, key), name="ust_agent", daemon=True)
        t.start()
        _ARKA["thread"] = t
        logger.info("Üst agent arka planda başladı (her %d sn)", TUR_SN)
        return True


def arka_plan_durumu():
    t = _ARKA["thread"]
    return {"calisiyor": bool(t and t.is_alive()), "son": _ARKA["son"], "hata": _ARKA["hata"]}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [UST] %(message)s")
    u, k = os.environ.get("SYNAPSE_URL", ""), os.environ.get("SYNAPSE_SERVICE_KEY", "")
    if not u or not k:
        sys.exit("SYNAPSE_URL ve SYNAPSE_SERVICE_KEY ortam değişkenleri gerekli.")
    if "--tek" in sys.argv:
        print(json.dumps(tur(Db(u, k)), ensure_ascii=False, indent=1))
    else:
        _dongu(u, k)
