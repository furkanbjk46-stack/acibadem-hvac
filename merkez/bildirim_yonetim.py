# -*- coding: utf-8 -*-
"""
BİLDİRİM YÖNETİMİ — Synapse → Yönetim → Bildirimler (08.12.2026, veritabani 012_eposta_bildirim)
==============================================================================================

Lokasyon 60 dk sinyal vermezse canliizleme-agent servisi (eposta_bildirim.py) buradaki alıcılara
"çevrim dışı", geri gelince "tekrar çevrim içi" e-postası gönderir. Alıcı ekleme / kaldırma LİSANS ONAY
ŞİFRESİ ister (lokasyonlar da aynı ortak anahtarı kullandığından); yalnız @acibadem.com.tr adresleri.
"""
from datetime import datetime, timedelta, timezone

import lisans_yonetim as _LY

IST = timezone(timedelta(hours=3))
TUM = "Tüm lokasyonlar"
SONUC_MESAJ = {
    "eklendi": ("ok", "Alıcı eklendi."),
    "zaten_var": ("hata", "Bu adres bu lokasyon için zaten listede."),
    "gecersiz_adres": ("hata", "Geçersiz adres — yalnız @acibadem.com.tr adresleri eklenebilir."),
    "gecersiz_lokasyon": ("hata", "Geçersiz lokasyon."),
    "silindi": ("ok", "Alıcı listeden kaldırıldı."),
    "alici_yok": ("hata", "Alıcı bulunamadı (zaten kaldırılmış olabilir); sayfayı yenileyin."),
}
OLAY_ADI = {"cevrimdisi": "🔴 Çevrim dışı", "cevrimici": "🟢 Tekrar çevrim içi"}
DURUM_ADI = {"gonderildi": "gönderildi", "hata": "GÖNDERİLEMEDİ", "alici_yok": "alıcı yok"}


def mesaj(kod):
    return SONUC_MESAJ.get(kod) or _LY.mesaj(kod)


def alicilari_oku(url, key):
    """Aktif alıcılar; tablo yoksa (012 uygulanmamış) / hata → None."""
    try:
        return _LY._istek(url, key, "bildirim_alicilari?select=id,eposta,lokasyon_id,eklenme&aktif=is.true"
                                    "&order=lokasyon_id.asc.nullsfirst,eposta.asc")
    except Exception:
        return None


def gonderimleri_oku(url, key, adet=30):
    try:
        return _LY._istek(url, key, "bildirim_gonderimleri?select=*&order=zaman.desc&limit=%d" % adet)
    except Exception:
        return None


def ekle(url, key, eposta, lokasyon, sifre):
    return _LY._rpc(url, key, "bildirim_alici_ekle",
                    {"p_eposta": (eposta or "").strip(), "p_lokasyon": lokasyon or None, "p_sifre": sifre or ""})


def kaldir(url, key, alici_id, sifre):
    return _LY._rpc(url, key, "bildirim_alici_sil", {"p_alici": alici_id, "p_sifre": sifre or ""})


def _zaman(s):
    try:
        z = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return (z if z.tzinfo else z.replace(tzinfo=IST)).astimezone(IST).strftime("%d.%m.%Y %H:%M")
    except (ValueError, TypeError):
        return "—"


def ciz(st, url, key, hastaneler):
    """Yönetim → Bildirimler sekmesi."""
    alicilar = alicilari_oku(url, key)
    if alicilar is None:
        st.info("Bildirim tabloları bu sunucuda henüz yok (veritabanı değişikliği 012 uygulanmamış).")
        return

    sonuc = st.session_state.pop("bildirim_sonuc", None)
    if sonuc:
        (st.success if sonuc[0] == "ok" else st.error)(sonuc[1])

    st.caption("Bir lokasyondan **60 dakika** sinyal gelmezse aşağıdaki adreslere bir kez **çevrim dışı** e-postası "
               "gider; lokasyon yeniden bağlanınca bir kez **tekrar çevrim içi** e-postası gider. Gönderim agent "
               "servisinden kurum e-posta sunucusuyla yapılır (5 dk'da bir bakılır). Alıcı ekleme ve kaldırma "
               "**lisans onay şifresi** ister; yalnız @acibadem.com.tr adresleri kabul edilir.")
    sifre = st.text_input("Lisans onay şifresi", type="password", key="bildirim_sifre")

    def _isle(kod):
        st.session_state["bildirim_sonuc"] = mesaj(kod)
        st.rerun()

    isimler = {lok: (h or {}).get("isim") or lok for lok, h in (hastaneler or {}).items()}

    st.markdown("#### Alıcı ekle")
    c1, c2, c3 = st.columns([3, 2, 1])
    adres = c1.text_input("E-posta adresi", key="bildirim_adres", placeholder="ad.soyad@acibadem.com.tr")
    secenek = [TUM] + sorted(isimler, key=lambda l: isimler[l])
    lok = c2.selectbox("Lokasyon", secenek, key="bildirim_lok",
                       format_func=lambda l: l if l == TUM else isimler.get(l, l),
                       help="Tüm lokasyonlar: her lokasyonun e-postasını alır (ör. sen). "
                            "Tek lokasyon: yalnız o lokasyonun e-postasını alır (ör. lokasyon sorumlusu).")
    c3.markdown("<div style='height:28px'></div>", unsafe_allow_html=True)
    if c3.button("➕ Ekle", key="bildirim_ekle", type="primary", use_container_width=True):
        _isle(ekle(url, key, adres, None if lok == TUM else lok, sifre))

    st.markdown("#### Alıcılar (%d)" % len(alicilar))
    if not alicilar:
        st.warning("Alıcı yok — lokasyon çevrim dışı olsa da e-posta gitmez.")
    for a in alicilar:
        k1, k2 = st.columns([5, 1])
        kapsam = isimler.get(a.get("lokasyon_id"), a.get("lokasyon_id")) if a.get("lokasyon_id") else TUM
        k1.markdown("📧 **%s** — %s · eklenme %s" % (a.get("eposta"), kapsam, _zaman(a.get("eklenme"))))
        if k2.button("Kaldır", key="bildirim_sil_%s" % a["id"], use_container_width=True):
            _isle(kaldir(url, key, a["id"], sifre))

    gon = gonderimleri_oku(url, key) or []
    st.markdown("#### Son bildirimler")
    if not gon:
        st.caption("Henüz bildirim yok.")
        return
    st.dataframe([{"Zaman": _zaman(g.get("zaman")),
                   "Lokasyon": isimler.get(g.get("lokasyon_id"), g.get("lokasyon_id")),
                   "Olay": OLAY_ADI.get(g.get("olay"), g.get("olay")),
                   "Durum": DURUM_ADI.get(g.get("durum"), g.get("durum")),
                   "Alıcı": g.get("alici_sayisi"),
                   "Son sinyal": _zaman(g.get("son_sinyal")),
                   "Hata": g.get("hata") or ""} for g in gon],
                 hide_index=True, use_container_width=True)
