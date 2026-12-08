@echo off
chcp 65001 >nul
title HVAC & Enerji Portal Launcher
color 0A

echo.
echo ====================================================
echo    ACIBADEM HVAC ^& ENERJI PORTAL SISTEMI
echo ====================================================
echo.
echo Sunucular baslatiliyor...
echo.

cd /d "%~dp0"
cd deneme

REM Python: KURULUM.bat'in sectigi 3.13 (python_yolu.txt); yoksa PATH'teki python
set "PY=python"
if exist "%~dp0python_yolu.txt" set /p PY=<"%~dp0python_yolu.txt"

REM Portlar: deneme\ayar\portlar.json (kurulumda secilir); yoksa 8005 / 8501
set "MZ_PORT=8005"
set "EN_PORT=8501"
for /f "usebackq tokens=1,2" %%A in (`call "%PY%" -c "import portlar;p=portlar.yukle();print(p['mekanik_zeka'],p['enerji'])" 2^>nul`) do (set "MZ_PORT=%%A" & set "EN_PORT=%%B")

echo Tarayici aciliyor (5 saniye bekleniyor)...
timeout /t 5 /nobreak > nul
start "" "http://127.0.0.1:%MZ_PORT%"

echo.
echo ====================================================
echo    PORTAL ADRESLERI
echo ====================================================
echo.
echo    HVAC Portal:   http://127.0.0.1:%MZ_PORT%
echo    Enerji Portal: http://localhost:%EN_PORT%
echo.
echo    Uzaktan guncelleme alindiktan sonra sistem
echo    otomatik olarak yeniden baslatilacak.
echo.
echo ====================================================
echo.
echo Bu pencereyi kapatmayin! Kapatirsaniz sunucular durur.
echo.

REM Python kontrolu
"%PY%" --version >nul 2>&1
if errorlevel 1 (
    echo [HATA] Python bulunamadi! Lutfen KURULUM.bat calistirin.
    pause
    exit /b 1
)

REM portal_watchdog.py var mi?
if not exist "portal_watchdog.py" (
    echo [HATA] portal_watchdog.py bulunamadi!
    echo Bulunulan klasor:
    cd
    echo Klasor icerigi:
    dir *.py
    pause
    exit /b 1
)

REM Watchdog portalları başlatır ve güncelleme sonrası yeniden başlatır
"%PY%" portal_watchdog.py
if errorlevel 1 (
    echo.
    echo [HATA] Portal baslatma basarisiz oldu!
    pause
)
