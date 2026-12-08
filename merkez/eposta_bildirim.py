# -*- coding: utf-8 -*-
"""
E-POSTA BİLDİRİMİ — lokasyon çevrim dışı / tekrar çevrim içi (canliizleme-agent servisi; 08.12.2026)
====================================================================================================

Her 5 dakikada lokasyonların son sinyaline (lokasyonlar.ping_zamani) bakar:
  * ESIK_DK (60) dakikadır sinyal yoksa bir kez "ÇEVRİM DIŞI" e-postası,
  * lokasyon yeniden sinyal verince (GERI_DK içinde) bir kez "TEKRAR ÇEVRİM İÇİ" e-postası.
Aynı kesinti için ikinci e-posta gitmez: son başarılı olay bildirim_gonderimleri tablosundan okunur,
servis yeniden başlasa da tekrar etmez. Gönderilemeyen e-posta (SMTP hatası) bir sonraki turda
yeniden denenir. Hiç sinyal vermemiş (kurulmamış) lokasyon için e-posta gitmez.

Alıcılar: bildirim_alicilari (Synapse → Yönetim → Bildirimler; değiştirmek lisans onay şifresi ister).
Lokasyonu boş alıcı bütün lokasyonların, dolu olan yalnız o lokasyonun e-postasını alır.

Gönderim: kurum SMTP'si smtp.acibadem.com.tr:25 (thapps'ten kimlik doğrulamasız aktarım, STARTTLS),
gönderen canliizleme@acibadem.com.tr. İstenirse servis ortam dosyasıyla (/etc/canliizleme/ust_agent.env)
değiştirilir: SMTP_HOST, SMTP_PORT, EPOSTA_GONDEREN; EPOSTA_BILDIRIM=kapali bildirimi kapatır.
Alıcı listesi boşsa e-posta gitmez (kayda "alici_yok" yazılır).

Yalnız stdlib (smtplib). SMS / sesli arama: sağlayıcı netleşince gonder_* yanına eklenecek.
"""
import email.utils
import os
import smtplib
import socket
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

IST = timezone(timedelta(hours=3))
TUR_SN = 5 * 60
ESIK_DK = 60            # bu kadar dakika sinyal yoksa "çevrim dışı"
GERI_DK = 15            # son sinyal bu kadar yeniyse "tekrar çevrim içi"
SYNAPSE_ADRES = "https://thapps.acibadem.com.tr/canliizleme/"
VARSAYILAN_SMTP = "smtp.acibadem.com.tr"          # thapps'ten 25'te kimliksiz aktarım (08.12.2026 denendi)
VARSAYILAN_GONDEREN = "canliizleme@acibadem.com.tr"
OLAY_ADI ={"cevrimdisi": "ÇEVRİM DIŞI", "cevrimici": "TEKRAR ÇEVRİM İÇİ"}


def zaman(m):
    """ISO metin → İstanbul saatli datetime (saat dilimsiz ping_zamani İstanbul kabul edilir)."""
    if not m:
        return None
    try:
        z = datetime.fromisoformat(str(m).replace("Z", "+00:00").replace(" ", "T", 1))
    except ValueError:
        return None
    return (z if z.tzinfo else z.replace(tzinfo=IST)).astimezone(IST)


def tr(z):
    return z.astimezone(IST).strftime("%d.%m.%Y %H:%M") if z else "—"


def sure_metni(dk):
    dk = int(dk)
    if dk < 60:
        return "%d dakika" % dk
    s, d = divmod(dk, 60)
    if s < 24:
        return "%d saat %d dakika" % (s, d) if d else "%d saat" % s
    g, s = divmod(s, 24)
    return "%d gün %d saat" % (g, s) if s else "%d gün" % g


def ayarlar(ortam=None):
    """(host, port, gönderen) ya da None (EPOSTA_BILDIRIM=kapali → bildirim kapalı)."""
    o = os.environ if ortam is None else ortam
    if (o.get("EPOSTA_BILDIRIM") or "").strip().lower() in ("0", "kapali", "hayir", "false"):
        return None
    host = (o.get("SMTP_HOST") or "").strip() or VARSAYILAN_SMTP
    gonderen = (o.get("EPOSTA_GONDEREN") or "").strip() or VARSAYILAN_GONDEREN
    try:
        port = int((o.get("SMTP_PORT") or "25").strip())
    except ValueError:
        port = 25
    return host, port, gonderen


# ── karar (saf) ───────────────────────────────────────────────────────────────
def kararlar(lokasyonlar, son_olaylar, simdi):
    """lokasyonlar: [{lokasyon_id, isim, ping_zamani}]; son_olaylar: {lok: 'cevrimdisi'|'cevrimici'} (son
    BAŞARILI ya da alıcısız olay). → [(lok, isim, olay, son_sinyal, dakika)]"""
    cikti = []
    for l in lokasyonlar:
        lok = l.get("lokasyon_id")
        z = zaman(l.get("ping_zamani"))
        if not lok or z is None:
            continue                                  # hiç sinyal vermemiş: kurulmamış lokasyon
        dk = (simdi - z).total_seconds() / 60
        son = son_olaylar.get(lok)
        if dk >= ESIK_DK and son != "cevrimdisi":
            cikti.append((lok, l.get("isim") or lok, "cevrimdisi", z, dk))
        elif dk <= GERI_DK and son == "cevrimdisi":
            cikti.append((lok, l.get("isim") or lok, "cevrimici", z, dk))
    return cikti


def alicilar_icin(alicilar, lok):
    return sorted({a["eposta"] for a in alicilar if a.get("aktif", True)
                   and (not a.get("lokasyon_id") or a.get("lokasyon_id") == lok)})


def ileti(gonderen, alicilar, lok, isim, olay, son_sinyal, simdi, kesinti_dk=None):
    m = EmailMessage()
    m["From"] = gonderen
    m["To"] = ", ".join(alicilar)
    m["Date"] = email.utils.format_datetime(simdi)
    m["Message-ID"] = email.utils.make_msgid(domain=gonderen.split("@")[-1])
    if olay == "cevrimdisi":
        dk = (simdi - son_sinyal).total_seconds() / 60
        m["Subject"] = "[Canlı İzleme] %s çevrim dışı — %s sinyal yok" % (isim, sure_metni(dk))
        govde = [
            "%s lokasyonundan %s sinyal gelmiyor." % (isim, sure_metni(dk)),
            "",
            "Son sinyal : %s" % tr(son_sinyal),
            "Bildirim   : %s" % tr(simdi),
            "",
            "Olası nedenler: lokasyon PC'si kapalı ya da yeniden başlıyor, HVAC / Enerji programı",
            "kapatıldı, lokasyonun ağ ya da internet bağlantısı kesildi.",
            "",
            "Lokasyon yeniden bağlanınca ayrıca \"tekrar çevrim içi\" e-postası gelir; bu kesinti",
            "için başka çevrim dışı e-postası gönderilmez.",
        ]
    else:
        m["Subject"] = "[Canlı İzleme] %s tekrar çevrim içi" % isim
        govde = ["%s lokasyonu yeniden sinyal veriyor." % isim, "", "Son sinyal : %s" % tr(son_sinyal)]
        if kesinti_dk is not None:
            govde.append("Kesinti    : yaklaşık %s" % sure_metni(kesinti_dk))
    govde += ["", "Synapse: %s" % SYNAPSE_ADRES, "",
              "Bu e-posta Canlı İzleme agent'ı tarafından otomatik gönderildi. Alıcı listesi:",
              "Synapse → Yönetim → Bildirimler."]
    m.set_content("\n".join(govde))
    return m


def gonder(ayar, m, smtp=None):
    """SMTP ile gönderir (kimlik doğrulamasız kurum aktarıcısı). Hata → istisna."""
    host, port, _ = ayar
    smtp = smtp or smtplib.SMTP
    with smtp(host, port, timeout=30, local_hostname=socket.getfqdn()) as s:
        try:
            s.ehlo()
            if s.has_extn("starttls"):
                s.starttls()
                s.ehlo()
        except smtplib.SMTPException:
            pass
        s.send_message(m)


# ── tur ───────────────────────────────────────────────────────────────────────
def tur(db, simdi=None, ortam=None, smtp=None):
    """db: ust_agent.Db benzeri (oku, ekle). Dönüş: {durum, gonderilen: [..], hata: [..]}"""
    ayar = ayarlar(ortam)
    if ayar is None:
        return {"durum": "kapali", "gonderilen": [], "hata": []}
    simdi = (simdi or datetime.now(IST)).astimezone(IST)
    loklar = db.oku("lokasyonlar?select=lokasyon_id,isim,ping_zamani")
    gecmis = db.oku("bildirim_gonderimleri?select=lokasyon_id,olay,durum,zaman,son_sinyal"
                    "&durum=in.(gonderildi,alici_yok)&order=zaman.desc&limit=500")
    son, kesinti_bas = {}, {}
    for g in gecmis:
        if g["lokasyon_id"] not in son:
            son[g["lokasyon_id"]] = g["olay"]
            if g["olay"] == "cevrimdisi":
                kesinti_bas[g["lokasyon_id"]] = zaman(g.get("son_sinyal"))
    yapilacak = kararlar(loklar, son, simdi)
    if not yapilacak:
        return {"durum": "acik", "gonderilen": [], "hata": []}
    alicilar = db.oku("bildirim_alicilari?select=eposta,lokasyon_id,aktif&aktif=is.true")
    sonuc = {"durum": "acik", "gonderilen": [], "hata": []}
    for lok, isim, olay, son_sinyal, dk in yapilacak:
        kime = alicilar_icin(alicilar, lok)
        kayit = {"lokasyon_id": lok, "olay": olay, "alici_sayisi": len(kime), "son_sinyal": son_sinyal.isoformat()}
        if not kime:
            kayit["durum"] = "alici_yok"
        else:
            kes = None
            if olay == "cevrimici" and kesinti_bas.get(lok):
                kes = (son_sinyal - kesinti_bas[lok]).total_seconds() / 60
            try:
                gonder(ayar, ileti(ayar[2], kime, lok, isim, olay, son_sinyal, simdi, kes), smtp)
                kayit["durum"] = "gonderildi"
                sonuc["gonderilen"].append("%s %s → %d alıcı" % (lok, olay, len(kime)))
            except Exception as e:
                kayit.update(durum="hata", hata=("%s: %s" % (type(e).__name__, e))[:300])
                sonuc["hata"].append("%s %s: %s" % (lok, olay, kayit["hata"]))
        try:
            db.ekle("bildirim_gonderimleri", kayit)
        except Exception as e:
            sonuc["hata"].append("%s kayıt yazılamadı: %s" % (lok, e))
    return sonuc
