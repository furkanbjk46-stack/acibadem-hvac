@echo off
chcp 65001 >nul
setlocal EnableDelayedExpansion

echo.
echo ╔══════════════════════════════════════════════════════╗
echo ║   HVAC Enerji Yönetim Sistemi — Güvenli Güncelleme  ║
echo ╚══════════════════════════════════════════════════════╝
echo.

:: === ADIM 0: Yeni kod klasörü yolunu al ===
if "%~1"=="" (
    set /p KAYNAK="Yeni kod klasörünün yolunu girin (ör: E:\acibadem): "
) else (
    set "KAYNAK=%~1"
)

:: Sondaki \ varsa kaldır
if "!KAYNAK:~-1!"=="\" set "KAYNAK=!KAYNAK:~0,-1!"

if not exist "!KAYNAK!" (
    echo [HATA] Klasör bulunamadı: !KAYNAK!
    pause
    exit /b 1
)

:: === ADIM 1: Yedek klasörü oluştur ===
for /f "tokens=2 delims==" %%I in ('wmic os get localdatetime /value 2^>nul') do set "DT=%%I"
set "YEDEK=_yedek_!DT:~0,8!_!DT:~8,4!"

echo [1/5] Yedek klasörü: !YEDEK!\
mkdir "!YEDEK!" 2>nul

:: === ADIM 2: VERİ dosyalarını yedekle (SADECE VERİ, KOD DEĞİL) ===
echo [2/5] Kullanıcı verileri yedekleniyor...
set "SAYAC=0"

:: ─── Kök dizindeki veri dosyaları ───
for %%F in (energy_data.csv ml_training_data.json hvac_analysis_history.csv savings_training_data.json) do (
    if exist "%%F" (
        copy /Y "%%F" "!YEDEK!\%%F" >nul
        echo       ✓ %%F
        set /a SAYAC+=1
    )
)

:: ─── configs klasöründeki KULLANICI VERİLERİ (JSON ayarlar) ───
:: configs klasörünün TAMAMI yedeklenir (26.10.2026). Eskiden yalnız 4 dosya
:: korunuyordu; lokasyona özel ayarlar (lokasyon_profili, BACnet okuma şablonu,
:: chiller/FCU ayarları, tahmin ayarı...) paketteki geliştirme kopyasıyla ezilirdi.
if exist "configs" (
    xcopy /E /I /Y /Q "configs" "!YEDEK!\configs" >nul
    echo       ✓ configs\ (tamamı)
    set /a SAYAC+=1
)

:: ─── monthly_report klasöründeki SADECE VERİ dosyaları ───
:: NOT: .py dosyaları (kod) YEDEKLENMEZ — bunlar güncellenecek
mkdir "!YEDEK!\monthly_report" 2>nul
for %%F in (monthly_report\*.csv monthly_report\*.json) do (
    if exist "%%F" (
        copy /Y "%%F" "!YEDEK!\%%F" >nul
        echo       ✓ %%F
        set /a SAYAC+=1
    )
)

:: ─── Rapor çıktı klasörleri (tamamı veri) ───
for %%D in (daily_reports monthly_reports_summary) do (
    if exist "%%D" (
        xcopy /E /I /Y /Q "%%D" "!YEDEK!\%%D" >nul
        echo       ✓ %%D\
        set /a SAYAC+=1
    )
)



:: ─── static\outputs (analiz çıktıları) ───
if exist "static\outputs" (
    mkdir "!YEDEK!\static\outputs" 2>nul
    xcopy /E /I /Y /Q "static\outputs" "!YEDEK!\static\outputs" >nul
    echo       ✓ static\outputs\
    set /a SAYAC+=1
)

:: ─── Faz 1 klasör düzeni: ayar\ durum\ veri\ (tamamı; 12.11.2026) ───
:: Lokasyon ayarı, çalışma durumu ve veri bu klasörlerdedir. Pakette OLMAMALIDIR;
:: olsa bile lokasyonun kendi hâli geri yüklenir (lokasyon kazanır).
for %%D in (ayar durum veri) do (
    if exist "%%D" (
        xcopy /E /I /Y /Q "%%D" "!YEDEK!\%%D" >nul
        echo       ✓ %%D\ (tamamı)
        set /a SAYAC+=1
    )
)

echo       → !SAYAC! öğe yedeklendi

:: === ADIM 3: YENİ KLASÖRÜN TAMAMINI KOPYALA ===
echo [3/5] Yeni sürüm kopyalanıyor (tüm dosyalar)...
xcopy /E /Y /Q "!KAYNAK!\*" "." >nul
echo       ✓ Tüm dosyalar kopyalandı

:: === ADIM 4: VERİYİ GERİ YÜKLE (SADECE VERİ DOSYALARI) ===
echo [4/5] Kullanıcı verileri geri yükleniyor...

:: ─── Kök veri dosyaları ───
for %%F in (energy_data.csv ml_training_data.json hvac_analysis_history.csv savings_training_data.json) do (
    if exist "!YEDEK!\%%F" (
        copy /Y "!YEDEK!\%%F" "%%F" >nul
        echo       ✓ %%F (geri yüklendi)
    )
)

:: ─── configs: sadece kullanıcı ayar dosyaları ───
:: Lokasyonda ÖNCEDEN olan her ayar dosyası geri konur (lokasyonun ayarı kazanır);
:: pakette YENİ gelen ayar dosyaları yerinde kalır.
if exist "!YEDEK!\configs" (
    xcopy /E /I /Y /Q "!YEDEK!\configs" "configs" >nul
    echo       ✓ configs\ (lokasyon ayarları geri yüklendi)
)

:: ─── monthly_report: sadece veri dosyaları (.csv, .json) ───
:: .py dosyaları GERİ YÜKLENMEZ — yeni kod kalır!
for %%F in (monthly_report\*.csv monthly_report\*.json) do (
    if exist "!YEDEK!\%%F" (
        copy /Y "!YEDEK!\%%F" "%%F" >nul
        echo       ✓ %%F (geri yüklendi)
    )
)

:: ─── Rapor çıktı klasörleri ───
for %%D in (daily_reports monthly_reports_summary) do (
    if exist "!YEDEK!\%%D" (
        xcopy /E /I /Y /Q "!YEDEK!\%%D" "%%D" >nul
        echo       ✓ %%D\ (geri yüklendi)
    )
)

:: ─── static\outputs ───
if exist "!YEDEK!\static\outputs" (
    xcopy /E /I /Y /Q "!YEDEK!\static\outputs" "static\outputs" >nul
    echo       ✓ static\outputs\ (geri yüklendi)
)

:: ─── Faz 1 klasörleri: lokasyonun ayar\ durum\ veri\ hâli geri konur ───
for %%D in (ayar durum veri) do (
    if exist "!YEDEK!\%%D" (
        xcopy /E /I /Y /Q "!YEDEK!\%%D" "%%D" >nul
        echo       ✓ %%D\ (geri yüklendi)
    )
)



:: === ADIM 5: DOĞRULAMA RAPORU ===
echo [5/5] Doğrulama yapılıyor...
echo.

set "HATA=0"

:: Kritik KOD dosyası kontrolü
echo       ─────── Kod Dosyaları ───────
for %%F in (portal_watchdog.py main_portal.py kural_kodlari.py app_portal.py cloud_sync.py data_collector.py data_bridge.py ahu_collector.py oto_set.py on_kosul.py canli_guc.py bacnet_writer.py kilit.py lisans.py hava_durumu.py santral_grafik.py merkez_cihaz.py veri_alarm.py saha_teshis.py oz_test.py bakim_dosyasi.py ai_progress.py daily_report.py monthly_summary_report.py location_manager.py) do (
    if exist "%%F" (
        echo       ✅ %%F — mevcut
    ) else (
        echo       ❌ %%F — EKSİK!
        set "HATA=1"
    )
)

:: monthly_report kod dosyaları kontrolü
for %%F in (monthly_report\pdf_generator.py monthly_report\kurumsal_pdf.py monthly_report\enerji_donem_pdf.py monthly_report\savings_engine.py monthly_report\data_merger.py monthly_report\hvac_history.py monthly_report\yoy_analyzer.py monthly_report\daily_comparison.py monthly_report\training_data.py) do (
    if exist "%%F" (
        echo       ✅ %%F — mevcut
    ) else (
        echo       ❌ %%F — EKSİK!
        set "HATA=1"
    )
)

:: rules klasörü kod dosyaları kontrolü
for %%F in (rules\location_config.py rules\temperature_cascade.py) do (
    if exist "%%F" (
        echo       ✅ %%F — mevcut
    ) else (
        echo       ❌ %%F — EKSİK!
        set "HATA=1"
    )
)

:: Kritik klasör kontrolü
:: configs\ ve tuketim_tahmin\ Faz 1'de ayar\ durum\ veri\ altına taşınır; artık zorunlu değil.
if not exist "yollar.py" (
    echo       ❌ yollar.py — EKSİK! (dosya yolları modülü)
    set "HATA=1"
)
for %%D in (rules static .streamlit monthly_report fonts) do (
    if exist "%%D" (
        echo       ✅ %%D\ — mevcut
    ) else (
        echo       ❌ %%D\ — EKSİK!
        set "HATA=1"
    )
)

:: Font dosyaları kontrolü (PDF Türkçe karakter desteği)
echo       ─────── Font Dosyaları ───────
for %%F in (fonts\DejaVuSans.ttf fonts\DejaVuSans-Bold.ttf fonts\DejaVuSans-Oblique.ttf) do (
    if exist "%%F" (
        echo       ✅ %%F — mevcut
    ) else (
        echo       ⚠️ %%F — EKSİK (PDF Türkçe karakter sorunu olabilir)
    )
)

:: Korunan veri dosyaları kontrolü
echo       ─────── Korunan Veriler ───────
for %%F in (veri\energy_data.csv veri\maintenance_cards.json ayar\supabase_config.json ayar\lokasyon_profili.json ayar\bacnet_noktalari.json) do (
    if exist "%%F" (
        echo       💾 %%F — korundu ✓
    )
)
:: Taşınmamış (eski düzen) kurulum için eski yerler:
for %%F in (energy_data.csv ml_training_data.json hvac_analysis_history.csv) do (
    if exist "%%F" (
        echo       💾 %%F — korundu ✓
    ) else (
        echo       ⚠️  %%F — bulunamadı
    )
)
for %%F in (configs\hvac_settings.json configs\maintenance_cards.json configs\lokasyon_profili.json configs\hedefli_okuma_sablonu_2.xlsx configs\chiller_fcu_ayarlari.json) do (
    if exist "%%F" (
        echo       💾 %%F — korundu ✓
    ) else (
        echo       ⚠️  %%F — bulunamadı
    )
)
for %%D in (daily_reports monthly_reports_summary) do (
    if exist "%%D" (
        echo       💾 %%D\ — korundu ✓
    ) else (
        echo       ⚠️  %%D\ — bulunamadı
    )
)

echo.
if "!HATA!"=="1" (
    echo ╔══════════════════════════════════════════════════════╗
    echo ║   ⚠️  UYARI: Bazı dosyalar eksik!                   ║
    echo ║   USB klasöründe tüm dosyalar var mı kontrol edin.  ║
    echo ║   Yedek: !YEDEK!\                                   ║
    echo ╚══════════════════════════════════════════════════════╝
) else (
    echo ╔══════════════════════════════════════════════════════╗
    echo ║   ✅ GÜNCELLEME BAŞARILI!                            ║
    echo ║                                                      ║
    echo ║   • Tüm kod dosyaları güncellendi (.py)              ║
    echo ║   • Kullanıcı verileri korundu (.csv, .json)         ║
    echo ║   • monthly_report kodu güncellendi                  ║
    echo ║   • configs ayarları korundu                         ║
    echo ║                                                      ║
    echo ║   Yedek: !YEDEK!\                                   ║
    echo ╚══════════════════════════════════════════════════════╝
)
echo.
pause
