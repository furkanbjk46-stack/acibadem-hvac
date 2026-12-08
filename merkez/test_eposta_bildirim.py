# -*- coding: utf-8 -*-
"""E-posta bildirimi (012): çevrim dışı / tekrar çevrim içi kararı, tekrar etmeme, alıcı kapsamı,
SMTP hatasında yeniden deneme, Yönetim sekmesi. Ağ ve gerçek SMTP yok."""
import os
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass
import eposta_bildirim as E  # noqa: E402
import bildirim_yonetim as BY  # noqa: E402

gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, " ", str(ek)[:300])


SIMDI = datetime(2026, 12, 8, 16, 0, tzinfo=E.IST)


def iso(dk_once):
    return (SIMDI - timedelta(minutes=dk_once)).isoformat()


class SahteDb:
    def __init__(self, loklar, alicilar):
        self.loklar, self.alicilar, self.gonderim = [dict(l) for l in loklar], alicilar, []
        self.okunan = []

    def oku(self, yol):
        self.okunan.append(yol)
        if yol.startswith("lokasyonlar"):
            return [dict(l) for l in self.loklar]
        if yol.startswith("bildirim_gonderimleri"):
            return [g for g in reversed(self.gonderim) if g["durum"] in ("gonderildi", "alici_yok")]
        if yol.startswith("bildirim_alicilari"):
            return [a for a in self.alicilar if a.get("aktif", True)]
        raise AssertionError(yol)

    def ekle(self, tablo, satir):
        assert tablo == "bildirim_gonderimleri"
        self.gonderim.append(dict(satir))
        return [satir]


class SahteSmtp:
    giden, hata = [], None

    def __init__(self, host, port, timeout=None, local_hostname=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def ehlo(self):
        return (250, b"ok")

    def has_extn(self, ad):
        return False

    def send_message(self, m):
        if SahteSmtp.hata:
            raise SahteSmtp.hata
        SahteSmtp.giden.append((self.host, self.port, m))


ORTAM = {}                                    # varsayılanlar: kurum SMTP'si, canliizleme@ gönderen

# ── ayarlar ──
c("varsayılan: kurum SMTP'si 25", E.ayarlar({}) == ("smtp.acibadem.com.tr", 25, "canliizleme@acibadem.com.tr"))
c("ortam değişkeni varsayılanı ezer", E.ayarlar({"SMTP_HOST": "x", "SMTP_PORT": "587", "EPOSTA_GONDEREN": "a@b"})
  == ("x", 587, "a@b"))
c("EPOSTA_BILDIRIM=kapali → kapalı", E.ayarlar({"EPOSTA_BILDIRIM": "kapali"}) is None)
c("kapalıyken tur hiçbir şey okumaz", E.tur(SahteDb([], []), SIMDI, {"EPOSTA_BILDIRIM": "0"})["durum"] == "kapali")

# ── kararlar (saf) ──
L = [{"lokasyon_id": "maslak", "isim": "Maslak", "ping_zamani": iso(75)},
     {"lokasyon_id": "altunizade", "isim": "Altunizade", "ping_zamani": iso(2)},
     {"lokasyon_id": "atasehir", "isim": "Ataşehir", "ping_zamani": None},
     {"lokasyon_id": "kozyatagi", "isim": "Kozyatağı", "ping_zamani": iso(30)}]
k = E.kararlar(L, {}, SIMDI)
c("60 dk'yı geçen lokasyon çevrim dışı", [(x[0], x[2]) for x in k] == [("maslak", "cevrimdisi")], k)
c("hiç sinyal vermemiş lokasyon için e-posta yok", all(x[0] != "atasehir" for x in k))
c("30 dk gecikme henüz eşik altında", all(x[0] != "kozyatagi" for x in k))
c("aynı kesinti ikinci kez bildirilmez", E.kararlar(L, {"maslak": "cevrimdisi"}, SIMDI) == [])
c("geri gelen lokasyon 'tekrar çevrim içi'",
  [x[2] for x in E.kararlar(L, {"altunizade": "cevrimdisi"}, SIMDI) if x[0] == "altunizade"] == ["cevrimici"])
c("ara bölge (30 dk) iki yönde de karar vermez (salınım yok)",
  [x for x in E.kararlar(L, {"kozyatagi": "cevrimdisi"}, SIMDI) if x[0] == "kozyatagi"] == [])
c("saat dilimsiz ping İstanbul kabul edilir", E.zaman("2026-12-08 15:00:00") == SIMDI - timedelta(hours=1))
c("süre metni", (E.sure_metni(45), E.sure_metni(60), E.sure_metni(135), E.sure_metni(1500))
  == ("45 dakika", "1 saat", "2 saat 15 dakika", "1 gün 1 saat"))

# ── alıcı kapsamı ──
A = [{"eposta": "ben@acibadem.com.tr", "lokasyon_id": None},
     {"eposta": "maslak.sorumlu@acibadem.com.tr", "lokasyon_id": "maslak"},
     {"eposta": "eski@acibadem.com.tr", "lokasyon_id": None, "aktif": False}]
c("genel + lokasyona özel alıcı", E.alicilar_icin(A, "maslak") == ["ben@acibadem.com.tr", "maslak.sorumlu@acibadem.com.tr"])
c("başka lokasyonun sorumlusu almaz", E.alicilar_icin(A, "altunizade") == ["ben@acibadem.com.tr"])

# ── ileti ──
m = E.ileti("canliizleme@acibadem.com.tr", ["ben@acibadem.com.tr"], "maslak", "Maslak", "cevrimdisi",
            SIMDI - timedelta(minutes=75), SIMDI)
g = m.get_content()
c("konu Türkçe ve süreli", m["Subject"] == "[Canlı İzleme] Maslak çevrim dışı — 1 saat 15 dakika sinyal yok",
  m["Subject"])
c("gövdede gg.aa.yyyy son sinyal ve Synapse adresi",
  "08.12.2026 14:45" in g and E.SYNAPSE_ADRES in g and "Bildirimler" in g, g)
m2 = E.ileti("canliizleme@acibadem.com.tr", ["ben@acibadem.com.tr"], "maslak", "Maslak", "cevrimici",
             SIMDI - timedelta(minutes=2), SIMDI, kesinti_dk=190)
c("geri geldi iletisi kesinti süresini yazar", "tekrar çevrim içi" in m2["Subject"]
  and "3 saat 10 dakika" in m2.get_content())

# ── tur: uçtan uca ──
SahteSmtp.giden, SahteSmtp.hata = [], None
db = SahteDb([L[0], L[2]], A)      # Maslak + hiç sinyal vermemiş Ataşehir
s = E.tur(db, SIMDI, ORTAM, SahteSmtp)
c("tur: Maslak için bir e-posta", len(SahteSmtp.giden) == 1 and s["gonderilen"] and not s["hata"], s)
c("tur: kurum SMTP'sine 25'ten", SahteSmtp.giden[0][:2] == ("smtp.acibadem.com.tr", 25))
c("tur: alıcılar genel + Maslak sorumlusu",
  SahteSmtp.giden[0][2]["To"] == "ben@acibadem.com.tr, maslak.sorumlu@acibadem.com.tr")
c("tur: kayda adres yazılmaz, sayı yazılır",
  db.gonderim[-1]["durum"] == "gonderildi" and db.gonderim[-1]["alici_sayisi"] == 2
  and "eposta" not in db.gonderim[-1], db.gonderim)
E.tur(db, SIMDI + timedelta(minutes=5), ORTAM, SahteSmtp)
E.tur(db, SIMDI + timedelta(minutes=60), ORTAM, SahteSmtp)
c("servis yeniden başlasa da (kayıttan okunur) ikinci e-posta yok", len(SahteSmtp.giden) == 1, len(SahteSmtp.giden))
c("olay yokken alıcı listesi okunmaz",
  not any(y.startswith("bildirim_alicilari") for y in db.okunan[-2:]), db.okunan[-3:])

# geri gelir
db.loklar[0]["ping_zamani"] = (SIMDI + timedelta(minutes=118)).isoformat()
E.tur(db, SIMDI + timedelta(minutes=120), ORTAM, SahteSmtp)
c("geri gelince bir 'tekrar çevrim içi'", len(SahteSmtp.giden) == 2 and db.gonderim[-1]["olay"] == "cevrimici")
c("kesinti süresi son sinyalden hesaplanır (75 dk önce → 118 dk sonra = 3 saat 13 dakika)",
  "3 saat 13 dakika" in SahteSmtp.giden[-1][2].get_content(), SahteSmtp.giden[-1][2].get_content())
E.tur(db, SIMDI + timedelta(minutes=125), ORTAM, SahteSmtp)
c("geri geldi de bir kez", len(SahteSmtp.giden) == 2)

# SMTP hatası → kaydedilir, sonraki tur yeniden dener
SahteSmtp.giden, SahteSmtp.hata = [], OSError("bağlantı reddedildi")
db2 = SahteDb([dict(L[0])], A)
s = E.tur(db2, SIMDI, ORTAM, SahteSmtp)
c("SMTP hatası: kayıt 'hata', tur çökmez", s["hata"] and db2.gonderim[-1]["durum"] == "hata"
  and "bağlantı reddedildi" in db2.gonderim[-1]["hata"], s)
SahteSmtp.hata = None
E.tur(db2, SIMDI + timedelta(minutes=5), ORTAM, SahteSmtp)
c("hatadan sonraki turda yeniden denenir ve gider", len(SahteSmtp.giden) == 1 and db2.gonderim[-1]["durum"] == "gonderildi")

# alıcı yoksa: kaydedilir, tekrar denenmez
db3 = SahteDb([dict(L[0])], [])
SahteSmtp.giden = []
E.tur(db3, SIMDI, ORTAM, SahteSmtp)
E.tur(db3, SIMDI + timedelta(minutes=5), ORTAM, SahteSmtp)
c("alıcı yok: gönderim yok, bir kez 'alici_yok' kaydı", SahteSmtp.giden == []
  and [g["durum"] for g in db3.gonderim] == ["alici_yok"], db3.gonderim)

# ── servis ve Yönetim ──
_bur = os.path.dirname(os.path.abspath(__file__))
_srv = open(os.path.join(_bur, "agent_servisi.py"), encoding="utf-8").read()
c("agent servisi e-posta iş parçacığını başlatır",
  "import eposta_bildirim" in _srv and 'name="eposta_bildirim"' in _srv)
_yon = open(os.path.join(_bur, "pages", "yonetim.py"), encoding="utf-8").read()
c("Yönetim'de Bildirimler sekmesi", '"📧 Bildirimler"' in _yon and "_BY.ciz(st, url, key, HASTANELER)" in _yon)
import ekran_kontrol as EK  # noqa: E402
c("ekran kontrolü 5 Yönetim sekmesi bekler", EK.YONETIM_SEKME_SAYISI == 5)
c("bildirim sonuç kodları anlaşılır", BY.mesaj("eklendi")[0] == "ok" and BY.mesaj("gecersiz_adres")[0] == "hata"
  and BY.mesaj("sifre_yanlis")[0] == "hata" and BY.mesaj("hata: HTTP 404")[0] == "hata")
_c = []
BY._LY._rpc, _eski = (lambda u, k, ad, v: _c.append((ad, v)) or "eklendi"), BY._LY._rpc
BY.ekle("u", "k", "  Ben@acibadem.com.tr ", None, "s")
BY.kaldir("u", "k", "id-1", "s")
BY._LY._rpc = _eski
c("ekle / kaldır doğru RPC'yi şifreyle çağırır",
  _c == [("bildirim_alici_ekle", {"p_eposta": "Ben@acibadem.com.tr", "p_lokasyon": None, "p_sifre": "s"}),
         ("bildirim_alici_sil", {"p_alici": "id-1", "p_sifre": "s"})], _c)
_sql = open(os.path.join(os.path.dirname(_bur), "veritabani", "degisiklikler", "012_eposta_bildirim.sql"),
            encoding="utf-8").read()
c("012: yalnız @acibadem.com.tr, şifre denetimi, silme yok",
  "acibadem\\.com\\.tr$" in _sql and _sql.count("_lisans_sifre_denetle(p_sifre)") == 2 and "DELETE FROM" not in _sql)

print("\n%d geçti, %d başarısız" % (gecti, basarisiz))
sys.exit(1 if basarisiz else 0)
