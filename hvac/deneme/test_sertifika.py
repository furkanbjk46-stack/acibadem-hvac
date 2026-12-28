# -*- coding: utf-8 -*-
"""Kök sertifika listesi (yollar.sertifika_hazirla) — 28.12.2026 Maslak kesintisi.

Synapse'in sertifikası yeni bir köke geçince, Windows deposunda o kök olmayan internetsiz lokasyonda
urllib kullanan bağlantılar kaldı. Burada ağ KULLANILMAZ: Windows deposu boşmuş gibi gösterilir ve
varsayılan bağlantının yine de güncel kök listesiyle kurulduğu denetlenir.
Çalıştır: python test_sertifika.py
"""
import os
import re
import ssl
import subprocess
import sys

BURASI = os.path.dirname(os.path.abspath(__file__))
gecti = basarisiz = 0


def c(ad, kosul, ek=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print("PASS", ad)
    else:
        basarisiz += 1
        print("FAIL", ad, ek)


def calistir(kod, **ortam):
    """Kodu temiz bir süreçte çalıştırır (SSL_CERT_FILE bu süreçten sızmasın)."""
    o = {k: v for k, v in os.environ.items() if k != "SSL_CERT_FILE"}
    o.update(ortam, PYTHONUTF8="1")
    r = subprocess.run([sys.executable, "-c", kod], cwd=BURASI, env=o, capture_output=True, text=True,
                       encoding="utf-8", timeout=60)
    return (r.stdout + r.stderr).strip()


if os.name != "nt":
    c("Linux'ta ortam değiştirilmez",
      calistir("import yollar, os; print(os.environ.get('SSL_CERT_FILE'))") == "None")
else:
    # Windows deposu boş (internetsiz bilgisayarda yeni kök hiç gelmemiş)
    BOS = "import ssl; ssl.enum_certificates = lambda depo: []\n"
    KOK = "print(any('GlobalSign Root R46' in str(k) for k in ssl.create_default_context().get_ca_certs()))"
    c("yollar yüklenmeden: eksik kök bulunamaz (kesintinin nedeni)", calistir(BOS + KOK) == "False", calistir(BOS + KOK))
    c("yollar yüklenince: eksik kök certifi listesinden gelir",
      calistir(BOS + "import yollar\n" + KOK) == "True", calistir(BOS + "import yollar\n" + KOK))
    c("Windows deposu yine kullanılır (liste yalnız eklenir)", calistir(
        "import ssl; asil = ssl.enum_certificates; sayac = []\n"
        "ssl.enum_certificates = lambda d: (sayac.append(d), asil(d))[1]\n"
        "import yollar; ssl.create_default_context(); print('ROOT' in sayac)") == "True")
    c("sertifika doğrulaması kapatılmaz", calistir(
        "import yollar, ssl; b = ssl.create_default_context()\n"
        "print(b.verify_mode == ssl.CERT_REQUIRED and b.check_hostname)") == "True")
    c("bilgisayarda tanımlı liste korunur", calistir(
        "import yollar, os; print(os.environ['SSL_CERT_FILE'])", SSL_CERT_FILE=os.path.abspath(__file__))
      == os.path.abspath(__file__))
    c("olmayan bir liste tanımlıysa certifi kullanılır", "certifi" in calistir(
        "import yollar, os; print(os.environ['SSL_CERT_FILE'])", SSL_CERT_FILE=r"C:\yok\liste.pem"))
    c("certifi yoksa program yine açılır", "acildi None" in calistir(
        "import sys; sys.modules['certifi'] = None\nimport yollar, os; print('acildi', os.environ.get('SSL_CERT_FILE'))"
    ))
    c("alt süreçlere geçer", calistir(
        "import yollar, subprocess, sys; print(subprocess.run([sys.executable, '-c',"
        " \"import os; print('certifi' in os.environ.get('SSL_CERT_FILE', ''))\"], capture_output=True, text=True).stdout)")
      == "True")

# Synapse'e urllib ile bağlanan her program yollar'ı (doğrudan ya da ortak çekirdekten) yükler
# (portal_ekran.py kendisi bağlanmaz: agent'ın alt sürecinde app_portal'ı açar, liste ondan ve ortamdan gelir)
eksik = []
for ad in sorted(os.listdir(BURASI)):
    if ad.endswith(".py") and not ad.startswith(("test_", "_test")):
        m = open(os.path.join(BURASI, ad), encoding="utf-8", errors="replace").read()
        if "urlopen(" in m and not re.search(r"^\s*(import yollar|import enerji_agent)", m, re.M):
            eksik.append(ad)
c("urllib kullanan her program kök listesini yükler", not eksik or eksik == ["portal_ekran.py"], eksik)

print("\n%d/%d PASS" % (gecti, gecti + basarisiz))
sys.exit(1 if basarisiz else 0)
