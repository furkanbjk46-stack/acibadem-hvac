# -*- coding: utf-8 -*-
"""
LOKASYON DONANIMI PANELİ — Enerji portalı sekmesi (Streamlit). Çekirdek: donanim.py.

İki yol, aynı akış:
  • Excel: boş şablonu / mevcut listeyi indir → doldur → yükle
  • Panel: tabloda satır ekle / düzenle / sil
  → Kontrol (hata varsa kayıt yok) → önizleme (eklenen / silinen / değişen) → onay → yedek + kayıt
  → program yeniden başlar (analizör listesi açılışta okunur).

Şifre: ilk açılışta belirlenir; yalnız bu bilgisayarda özet olarak durur (ayar/panel_sifresi.json,
merkeze gitmez). Unutulursa o dosya silinip yeniden belirlenir.
"""
import os
import time
from datetime import datetime

import pandas as pd
import streamlit as st

import donanim as D

BURASI = os.path.dirname(os.path.abspath(__file__))
_ON = "don_"          # session_state anahtar öneki


def _ss():
    return st.session_state


def _df(tur, satirlar, karsilik=None):
    sutunlar = D.SUTUNLAR[tur]
    df = pd.DataFrame([{a: s.get(a) for a in sutunlar} for s in satirlar], columns=sutunlar)
    for a in sutunlar:
        if a in D.TAMSAYI:
            df[a] = pd.to_numeric(df[a], errors="coerce").astype("Int64")
        elif a == "Çarpan" or a in D.SALON_SINIR:
            df[a] = pd.to_numeric(df[a], errors="coerce")             # NumberColumn: boş = NaN
        else:
            df[a] = df[a].astype(object).where(df[a].notna(), "")     # boş hücre "None" yazmasın
    df.insert(0, SIL, False)
    if tur == "bms" and karsilik is not None:
        df["Sistem karşılığı"] = [karsilik.get(s.get("Point Name"))
                                  or ("oto-set yazar" if s.get("Durum") == D.YAZILABILIR else None)
                                  for s in satirlar]
    return df


def _sutun_ayari(tur):
    cc = st.column_config
    sil = {SIL: cc.CheckboxColumn("🗑 Sil", default=False, width="small",
                                  help="İşaretlenen satır kaydedince silinir (önizlemede 'silinen' görünür)")}
    return dict(sil, **_sutun_ayari_tur(tur))


def _sutun_ayari_tur(tur):
    cc = st.column_config
    if tur == "analizorler":
        return {
            "AD": cc.TextColumn("AD", required=True, help="Tekil ve kalıcı: geçmiş veri bu adla tutulur"),
            "IP ADRESI": cc.TextColumn("IP ADRESI", help="Boşsa sayaç bekleyen listede durur, okunmaz"),
            "BİNA": cc.TextColumn("BİNA"),
            "MARKA": cc.SelectboxColumn("MARKA", options=list(D.MARKALAR)),
            "TÜR": cc.SelectboxColumn("TÜR", options=list(D.TURLER),
                                      help="trafo · sebeke · uretim (kojen) · chiller · alt_sayac (MCC, kule…) · "
                                           "kontrol (okunur, hiçbir toplama girmez) · su_ana → Su Tüketimi · "
                                           "gaz_kazan → Kazan Doğalgaz · gaz_kojen → Kojen Doğalgaz · su_alt / "
                                           "gaz_alt / isi yalnız kendi sütunu"),
            "BİRİM": cc.SelectboxColumn("BİRİM", options=list(D.BIRIMLER), width="small",
                                        help="kWh = enerji · m³ = su / doğalgaz. Boş = türün birimi. m³ sayacı "
                                             "elektrik toplamlarına girmez; TÜR su / gaz türü ya da kontrol olmalı"),
            "KRİTİK": cc.SelectboxColumn("KRİTİK", options=list(D.EVET_HAYIR),
                                         help="Evet: okunamazsa agent kritik sorun sayar"),
            "DİYAGRAM": cc.SelectboxColumn("DİYAGRAM", options=list(D.DIYAGRAM_YERLERI),
                                           help="Enerji Diyagramı'ndaki yeri. Boş = otomatik: trafo → Bina Genel, "
                                                "chiller → Bina Mekanik; GRUP yazılmışsa o grubun tarafı (yeni grup → "
                                                "Bina Mekanik); diğerleri 'Diğer sayaçlar'da kalır. Listeye yeni ad eklenmez: "
                                                "yeni kart için adını GRUP sütununa yazın"),
            "GRUP": cc.TextColumn("GRUP (kart adı)", width="medium",
                                  help="Trafo dışındaki sayacın diyagramdaki grubu (ör. MCC PANOLARI, SOĞUTMA "
                                       "KULELERİ). Yeni bir ad yazınca kartı kendiliğinden çizilir; aynı grubu "
                                       "yazan sayaçlar bir arada görünür; boş = türün grubu. "
                                       "m³ sayacında da kart küredeki m³ yüzünde çizilir (ör. KOJEN DOĞALGAZ)"),
            "NOT": cc.TextColumn("NOT", width="large"),
        }
    if tur == "salon":
        return dict({a: cc.NumberColumn(a + (" (Pa)" if a.startswith("Fark") else " (m³/h)"), min_value=0.0, format="%g",
                                        help="Boş = genel sınır (Mekanik Zeka → Ayarlar → Ameliyathane)")
                     for a in D.SALON_SINIR},
                    **{"Bina": cc.TextColumn("Bina", required=True), "Salon": cc.TextColumn("Salon", required=True),
                       "Santral": cc.TextColumn("Santral", required=True,
                                                help="Salona hava veren santral — AHU noktaları sekmesindeki adıyla"),
                       "Not": cc.TextColumn("Not", width="large")})
    tam = {a: cc.NumberColumn(a, step=1, format="%d", min_value=0) for a in D.TAMSAYI}
    if tur == "bms":
        return dict(tam, **{
            "Gateway IP": cc.TextColumn("Gateway IP"),
            "MAC (DADR)": cc.TextColumn("MAC (DADR)", help="0x ile onaltılı, ör. 0x011C"),
            "Point Name": cc.TextColumn("Point Name", width="medium", required=True),
            "Durum": cc.SelectboxColumn("Durum", options=list(D.DURUMLAR), required=True,
                                        help="okunan değer = program okur · yazılabilir değer = oto-set yazar "
                                             "(bu panel değiştirmez) · okunacak = henüz okunmuyor"),
            "Nokta Türü": cc.SelectboxColumn("Nokta Türü", options=list(D.NOKTA_TURLERI),
                                             help="sayaç = su / doğalgaz / ısı ya da BMS'ten okunan elektrik sayacı "
                                                  "(günlük farkı alınır, toplamlara girer) · ölçüm · durum · set · "
                                                  "diğer (okunur, hesaba girmez)"),
            "Sayaç Türü": cc.SelectboxColumn("Sayaç Türü", options=list(D.SAYAC_TURLERI),
                                             help="Yalnız Nokta Türü = sayaç. su_ana → Su Tüketimi · gaz_kazan → "
                                                  "Kazan Doğalgaz · gaz_kojen → Kojen Doğalgaz · su_alt / gaz_alt / "
                                                  "isi yalnız kendi sütunu · elektrik: analizör türleri"),
            "Çarpan": cc.NumberColumn("Çarpan", min_value=0.0, format="%g",
                                      help="Değeri türün birimine çevirir (boş = 1). BMS birimi bildiriyorsa "
                                           "(MWh, litre) çevirme kendiliğinden yapılır; çarpan onun üstüne uygulanır"),
            "Sistem karşılığı": cc.TextColumn("Sistem karşılığı", disabled=True, width="medium"),
        })
    kim, tipler = ("Santral", D.NOKTA_TIPLERI) if tur == "ahu" else ("Salon", D.SALON_NOKTA_TIPLERI)
    return dict(tam, **{
        "Bina": cc.TextColumn("Bina", required=True),
        kim: cc.TextColumn(kim, required=True),
        "Nokta Tipi": cc.SelectboxColumn("Nokta Tipi", options=list(tipler), required=True),
        "Gateway IP": cc.TextColumn("Gateway IP"),
        "MAC (DADR)": cc.TextColumn("MAC (DADR)", help="0x ile onaltılı, ör. 0x0101"),
    })


SIL = "Sil"


def _kayitlar(df, tur):
    """Tablodaki satırlar; 'Sil' işaretli olanlar çıkarılır (önizlemede 'silinen' görünür)."""
    return [{a: r.get(a) for a in D.SUTUNLAR[tur]} for r in df.to_dict("records")
            if not (r.get(SIL) == True)]  # noqa: E712  (numpy bool da olabilir)


def _sifre_kapisi(base) -> bool:
    ss = _ss()
    if ss.get(_ON + "acik"):
        return True
    kart = st.container(key="kart_donanim_giris")       # portalın beyaz kartı (portal_tasarim)
    if not D.sifre_var(base):
        kart.info("Panel bu bilgisayarda ilk kez açılıyor — bir **panel şifresi** belirleyin. Şifre yalnız bu "
                  "bilgisayarda (özet olarak) durur, merkeze gönderilmez. Unutulursa `ayar/panel_sifresi.json` "
                  "silinip yeniden belirlenir.")
        with kart.form(_ON + "sifre_belirle"):
            s1 = st.text_input("Yeni şifre (en az 6 karakter)", type="password")
            s2 = st.text_input("Şifre tekrar", type="password")
            if st.form_submit_button("Şifreyi belirle ve paneli aç"):
                if s1 != s2:
                    st.error("İki şifre aynı değil.")
                else:
                    try:
                        D.sifre_belirle(s1, base)
                        ss[_ON + "acik"] = True
                        st.rerun()
                    except ValueError as e:
                        st.error(str(e))
        return False
    kart.caption("Analizör ve BMS (BACnet) listeleri bu panelden değiştirilir. Değişiklik programın okuduğu "
               "ayar dosyalarına yazılır; panel şifrelidir.")
    with kart.form(_ON + "giris"):
        s = st.text_input("Panel şifresi", type="password")
        if st.form_submit_button("Paneli aç"):
            if D.sifre_dogru(s, base):
                ss[_ON + "acik"] = True
                st.rerun()
            else:
                time.sleep(1.5)
                st.error("Şifre yanlış.")
    return False


def _excel_yukle(yuklenen, base, mevcut):
    ss = _ss()
    kimlik = getattr(yuklenen, "file_id", None) or (yuklenen.name, yuklenen.size)
    if ss.get(_ON + "son_dosya") == kimlik:
        return
    ss[_ON + "son_dosya"] = kimlik
    try:
        okunan = D.excel_oku(yuklenen.getvalue())
    except Exception as e:
        ss[_ON + "notlar"] = ["Excel okunamadı: %s" % e]
        return
    tablolar = {k: okunan[k] for k in D.SUTUNLAR if k in okunan}
    notlar = list(okunan.get("_uyari") or []) + D.tamamla(tablolar, mevcut)
    taslak = ss.get(_ON + "taslak") or {k: list(v) for k, v in mevcut.items()}
    taslak.update(tablolar)
    ss[_ON + "taslak"] = taslak
    ss[_ON + "surum"] = ss.get(_ON + "surum", 0) + 1
    ss[_ON + "notlar"] = notlar + (["Yüklenen tablolar aşağıda taslak olarak açıldı; kontrol edip kaydedin. "
                                    "Dosyada olmayan tablolar değişmez."] if tablolar else [])


def _onizleme(f):
    for tur, d in f.items():
        if not (d["eklenen"] or d["silinen"] or d["degisen"]):
            continue
        st.markdown("**%s** — %d eklenen · %d silinen · %d değişen" % (
            D.TABLO_ADI[tur], len(d["eklenen"]), len(d["silinen"]), len(d["degisen"])))
        if d["eklenen"]:
            st.markdown("➕ " + " · ".join(d["eklenen"][:40]) + (" …" if len(d["eklenen"]) > 40 else ""))
        if d["silinen"]:
            st.markdown("➖ " + " · ".join(d["silinen"][:40]) + (" …" if len(d["silinen"]) > 40 else ""))
        for etiket, alanlar in d["degisen"][:40]:
            st.markdown("✏️ %s: %s" % (etiket, "; ".join("%s %s → %s" % (a, e if e is not None else "—",
                                                                         y if y is not None else "—")
                                                        for a, e, y in alanlar)))
        if len(d["degisen"]) > 40:
            st.caption("… ve %d değişiklik daha" % (len(d["degisen"]) - 40))


def _tesis_yapisi(base):
    """Trafo / kojen / chiller / kazan sayısı ve ısıtma-soğutma hatları (tesis_yapisi.py, 08.12.2026)."""
    import tesis_yapisi as T
    ss = _ss()
    y = T.yukle(base)
    st.caption("Enerji veri giriş ekranı bu yapıya göre açılır: olmayan trafo / kojen alanları gösterilmez. "
               "Üst sınırlar merkezdeki tablodan gelir (4 trafo, 4 kojen, 5 chiller).")
    if not y["tanimli"]:
        st.info("Tesis yapısı henüz tanımlanmadı; şu an varsayılan düzen kullanılıyor (%s)." % T.ozet(y))
    with st.form(_ON + "tesis_form"):
        k = st.columns(4)
        yeni = {}
        for kol, ad in zip(k, ("trafo", "kojen", "chiller", "kazan")):
            alt, ust = T.SINIR[ad]
            with kol:
                yeni[ad] = int(st.number_input("%s sayısı" % T.ETIKET[ad], min_value=alt, max_value=ust, step=1,
                                               value=min(ust, int(y[ad] if y[ad] is not None else 0))))
        h = st.columns([1, 1.5, 1.5])
        with h[0]:
            yeni["hat"] = st.radio("Isıtma / soğutma hattı", (1, 2), index=y["hat"] - 1, horizontal=True,
                                   format_func=lambda n: "Tek hat" if n == 1 else "Çift hat")
        adlar = (y["hat_adlari"] + ["", ""])[:2]
        with h[1]:
            ad1 = st.text_input("1. hat adı (çift hatta)", value=adlar[0], max_chars=20, placeholder="ör. ATA-1")
        with h[2]:
            ad2 = st.text_input("2. hat adı (çift hatta)", value=adlar[1], max_chars=20, placeholder="ör. ATA-2")
        yeni["hat_adlari"] = [ad1, ad2] if yeni["hat"] == 2 else []
        if y["hat"] == 2:
            st.caption("Tek hatta geçilirse hat sıcaklıkları (%s) artık yazılmaz; geçmiş veri silinmez."
                       % " / ".join(y["hat_adlari"]))
        kaydet = st.form_submit_button("💾 Tesis yapısını kaydet ve programı yeniden başlat", type="primary")
    if kaydet:
        hatalar = T.dogrula(yeni)
        if hatalar:
            st.error(" ".join(hatalar))
        else:
            try:
                r = T.kaydet(yeni, base, kullanici="ayar paneli")
            except Exception as e:
                st.error("Kaydedilemedi: %s" % e)
            else:
                ss[_ON + "tesis_sonuc"] = r
                st.rerun()
    r = ss.pop(_ON + "tesis_sonuc", None)
    if r is not None:
        if r["yazilan"]:
            st.success("Kaydedildi: %s. Program birkaç saniye içinde yeniden başlayacak." % ", ".join(r["yazilan"]))
        else:
            st.info("Değişiklik yoktu, bir şey yazılmadı.")


def ciz(base: str = None):
    base = base or BURASI
    ss = _ss()
    st.subheader("Lokasyon Donanımı")
    if not _sifre_kapisi(base):
        return

    mevcut = D.mevcut(base)
    taslak = ss.get(_ON + "taslak") or mevcut
    surum = ss.get(_ON + "surum", 0)
    try:
        import json
        import yollar
        with open(yollar.yol("ayar/lokasyon_profili.json", base), encoding="utf-8-sig") as fh:
            _p = json.load(fh)
        lok_adi = _p.get("ad") or _p.get("isim") or _p.get("lokasyon_id") or ""
    except Exception:
        lok_adi = ""

    ust = st.columns([1.2, 1.2, 2.6, 0.8])
    with ust[0]:
        st.download_button("⬇ Mevcut listeyi Excel indir", D.excel_yaz(mevcut, lok_adi, base),
                           file_name="Lokasyon_Donanimi_%s.xlsx" % datetime.now().strftime("%Y%m%d"),
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           use_container_width=True)
    with ust[1]:
        st.download_button("⬇ Boş şablon", D.excel_yaz(None), file_name="Lokasyon_Donanimi_Sablon.xlsx",
                           mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           use_container_width=True)
    with ust[2]:
        yuklenen = st.file_uploader("Doldurulmuş Excel'i yükle", type=["xlsx"], key=_ON + "yukle",
                                    label_visibility="collapsed")
        if yuklenen is not None:
            _excel_yukle(yuklenen, base, mevcut)
            taslak = ss.get(_ON + "taslak") or mevcut
            surum = ss.get(_ON + "surum", 0)
    with ust[3]:
        if st.button("🔒 Kilitle", use_container_width=True):
            for k in [k for k in ss.keys() if str(k).startswith(_ON)]:
                del ss[k]
            st.rerun()
    for n in ss.get(_ON + "notlar") or []:
        (st.warning if n.startswith("DİKKAT") or "okunamadı" in n else st.info)(n)

    karsilik = D.sistem_karsiligi(base)
    duzen = {}
    sekmeler = st.tabs(["Analizörler", "BMS okuma noktaları", "AHU noktaları", "Ameliyathane", "Tesis yapısı"])
    with sekmeler[4]:
        _tesis_yapisi(base)
    aciklama = {
        "analizorler": "Enerji analizörleri (Modbus). IP'si olmayan satır bekleyen listede durur, okunmaz. "
                       "Satır eklemek için tablonun sağ üstündeki + düğmesini kullanın; silmek için satırın "
                       "'🗑 Sil' kutusunu işaretleyin.",
        "bms": "Enerji / tesis BACnet noktaları. Yalnız 'okunan değer' satırları okunur. 'yazılabilir değer' "
               "noktaları oto-set'in kendi ayarındadır; bu panel onları yalnız listeler. Su / doğalgaz / ısı "
               "sayacı ya da BMS'ten okunan elektrik sayacı için Nokta Türü = sayaç ve Sayaç Türü seçin: nokta "
               "ENDEKS vermeli (sürekli artan toplam); günlük tüketim gece 23:59 okumalarının farkıdır.",
        "ahu": "Mekanik Zeka'nın okuduğu santral noktaları (Start/Stop ve Basınç dahil), santral santral sıralı. "
               "Bina + Santral + Nokta Tipi tekil olmalı. Silmek için '🗑 Sil' kutusunu işaretleyin.",
        "salon": "**Ameliyathaneler** — ameliyathanesi olmayan lokasyonda boş kalır. Her salon ve ona hava veren santral. "
                 "Debi ve basınç sınırı yalnız genel sınırdan farklı salonda yazılır (genel sınırlar: Mekanik Zeka → Ayarlar).",
        "salon_nokta": "**Ameliyathane noktaları** — her salon için sekiz BACnet noktası; santrallerden sonra okunur. Salon "
                       "Kullanımda: 1 / active = kullanımda. Salon boşken sıcaklık, nem, debi ve basınç kuralları susar.",
    }
    for sekme, tur in zip(list(sekmeler[:4]) + [sekmeler[3]], ("analizorler", "bms", "ahu", "salon", "salon_nokta")):
        with sekme:
            st.caption(aciklama[tur])
            satirlar = taslak.get(tur) or []
            if tur.startswith("salon"):
                satirlar = D.ahu_sirala(satirlar)
            if tur == "ahu":
                satirlar = D.ahu_sirala(satirlar)
                eksik = D.ahu_eksikler(satirlar)
                for t in ("Start/Stop", "Basınç (Pa)"):
                    if eksik.get(t):
                        st.warning("**%s** noktası olmayan santral (%d): %s — adresi biliniyorsa + ile ekleyin."
                                   % (t, len(eksik[t]), ", ".join(eksik[t])))
                diger = {t: v for t, v in eksik.items() if t not in ("Start/Stop", "Basınç (Pa)")}
                if diger:
                    st.info("Eksik diğer noktalar: " + " · ".join("%s: %s" % (t, ", ".join(v[:6]) + (" …" if len(v) > 6 else ""))
                                                                    for t, v in diger.items()))
            df = _df(tur, satirlar, karsilik if tur == "bms" else None)
            yeni_df = st.data_editor(df, key="%sed_%s_%d" % (_ON, tur, surum), num_rows="dynamic",
                                     hide_index=True, use_container_width=True, column_config=_sutun_ayari(tur),
                                     height=min(38 + 35 * (len(df) + 1), 560))
            duzen[tur] = _kayitlar(yeni_df, tur)
            okunan = [s for s in D.normalize({tur: duzen[tur]})[tur]]
            if tur == "analizorler":
                ip = sum(1 for s in okunan if s.get("IP ADRESI"))
                st.caption("%d analizör okunuyor · %d bekleyen (IP yok)" % (ip, len(okunan) - ip))
            elif tur == "bms":
                say = {d: sum(1 for s in okunan if s.get("Durum") == d) for d in D.DURUMLAR}
                st.caption("%d okunan · %d yazılabilir (oto-set) · %d okunacak · %d sayaç (23:59'da okunur)" % (
                    say[D.OKUNAN], say[D.YAZILABILIR], say[D.OKUNACAK], len(D.bms_sayac_satirlari(okunan))))
            elif tur == "salon":
                st.caption("%d salon · %d santral" % (len(okunan), len({(s.get("Bina"), s.get("Santral")) for s in okunan})))
            elif tur == "salon_nokta":
                st.caption("%d nokta · %d salon" % (len(okunan), len({(s.get("Bina"), s.get("Salon")) for s in okunan})))
            else:
                st.caption("%d nokta · %d santral" % (len(okunan), len({(s.get("Bina"), s.get("Santral"))
                                                                        for s in okunan})))

    yeni = D.normalize(duzen)
    yerlesen = D.diyagrama_yerlestir(yeni, mevcut)
    _m3 = {r.get("AD") for r in yeni.get("analizorler") or [] if r.get("BİRİM") == "m³"}   # kaydedilecek tablolar süzülmeden
    f = D.fark(mevcut, yeni)
    st.markdown("---")
    if not D.fark_var(f):
        st.caption("Kaydedilmemiş değişiklik yok.")
    else:
        yeni = {t: v for t, v in yeni.items() if D.fark_var({t: f[t]})}     # yalnız değişen tablolar
        hatalar, uyarilar = D.dogrula(yeni, base)
        st.markdown("#### Önizleme")
        _onizleme(f)
        for ad, grup, taraf in yerlesen:
            if ad in _m3:
                st.info("Diyagram — %s: küredeki m³ yüzünde, '%s' kartında görünecek." % (ad, grup))
                continue
            st.info("Diyagram — %s: '%s' kartında, %s tarafında görünecek. Yerini değiştirmek için DİYAGRAM "
                    "sütununu seçin." % (ad, grup, taraf))
        for u in D.tur_uyarilari(mevcut, yeni):
            st.warning("Tür etkisi — " + u)
        for u in uyarilar:
            st.warning(u)
        if hatalar:
            st.error("Kaydetmeden önce düzeltin (%d):\n\n" % len(hatalar)
                     + "\n".join("- " + h for h in hatalar[:30]) + ("\n- …" if len(hatalar) > 30 else ""))
        silinen = sum(len(d["silinen"]) for d in f.values())
        onay = True
        if silinen and not hatalar:
            onay = st.checkbox("%d kaydın silinmesini onaylıyorum" % silinen, key=_ON + "sil_onay_%d" % surum)
        k = st.columns([1.4, 1, 3])
        with k[0]:
            if st.button("💾 Kaydet ve programı yeniden başlat", type="primary",
                         disabled=bool(hatalar) or not onay, use_container_width=True):
                try:
                    r = D.kaydet(yeni, base, kullanici="ayar paneli")
                except Exception as e:
                    st.error("Kaydedilemedi: %s" % e)
                else:
                    for kk in [kk for kk in ss.keys() if str(kk).startswith(_ON) and kk != _ON + "acik"]:
                        del ss[kk]
                    ss[_ON + "sonuc"] = r
                    st.rerun()
        with k[1]:
            if st.button("↩ Değişiklikleri at", use_container_width=True):
                for kk in [kk for kk in ss.keys() if str(kk).startswith(_ON) and kk != _ON + "acik"]:
                    del ss[kk]
                st.rerun()

    r = ss.get(_ON + "sonuc")
    if r:
        if r.get("yazilan"):
            st.success("Kaydedildi: %s. Yedek: %s. Program birkaç saniye içinde yeniden başlayacak; sayfa "
                       "kendiliğinden yenilenir." % (", ".join(r["yazilan"]), os.path.relpath(r["yedek"], base)))
        else:
            st.info("Değişiklik yoktu, bir şey yazılmadı.")
    gecmis = D.son_kayitlar(base)
    if gecmis:
        with st.expander("Son kayıtlar"):
            for g in gecmis:
                oz = "; ".join("%s: +%d −%d ~%d" % (D.TABLO_ADI.get(t, t), o.get("eklenen", 0), o.get("silinen", 0),
                                                    o.get("degisen", 0)) for t, o in (g.get("ozet") or {}).items())
                st.markdown("- %s — %s (yedek: `%s`)" % (g.get("zaman", "").replace("T", " "), oz or "—",
                                                          g.get("yedek", "")))
