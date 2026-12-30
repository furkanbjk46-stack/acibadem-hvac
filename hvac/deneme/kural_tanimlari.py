# -*- coding: utf-8 -*-
"""Kural tanımları — OTOMATİK ÜRETİLİR, ELLE DÜZENLEMEYİN.

Kaynak: Mekanik_Zeka_Kurallari.xlsx (geliştirici PC'si) → python araclar/kural_excel.py --uygula
"""

# Talimat rehberi: önem, en düşük skor, metinler (iç kod → tanım)
KURALLAR = {'SIMUL_HEAT_COOL': {'severity': 'CRITICAL',
                     'score': 10.0,
                     'title': 'Eşzamanlı Isıtma + Soğutma',
                     'description': 'Soğutma ve ısıtma vanaları aynı anda açık (her ikisi de ≥5%). Bu enerji israfı '
                                    've kontrol sistemi arızasıdır.',
                     'steps': ['BMS kontrol panelinde ekipmanın modunu kontrol edin',
                               'Soğutma veya ısıtma modlarından birini devre dışı bırakın',
                               'Otomasyon programını kontrol edin - mod geçişi hatası olabilir',
                               'Vana aktüatörlerini manuel test edin - sıkışma olabilir'],
                     'causes': ['BMS programlama hatası',
                                'Mod geçiş arızası (yaz/kış)',
                                'Vana aktüatörü arızası',
                                'Manuel komut']},
 'FAN_BASMIYOR': {'severity': 'CRITICAL',
                  'score': 9.0,
                  'title': 'Fan Basınç Üretmiyor (Start Açık)',
                  'description': 'BMS start komutu AÇIK ve basınç sensörü geçerli okuma veriyor, ancak kanal fark '
                                 'basıncı ≤ 20 Pa (2 ardışık okuma ile doğrulandı). Fan komut almasına rağmen hava '
                                 'basmıyor — mekanik veya elektriksel fan arızası. Bu santral analiz edilemedi; '
                                 'alarm fan arızasına aittir.',
                  'steps': ['Sahada fanın fiilen dönüp dönmediğini kontrol edin',
                            'Kayış kontrolü yapın - kopuk veya gevşek olabilir',
                            'MCC panosunda termik/sigorta atmış mı kontrol edin',
                            'Frekans invertörü arıza kodu var mı bakın',
                            'Emiş/üfleme damperleri tam kapalı kalmış olabilir - damper konumlarını kontrol edin',
                            "Basınç sensörünün hortum bağlantılarını kontrol edin (hortum çıkmışsa okuma 0'a yakın "
                            'kalır)',
                            'Arıza giderildikten sonra santralin analize otomatik döndüğünü bir sonraki turda '
                            'doğrulayın'],
                  'causes': ['Kayış kopması/kayması',
                             'Termik atması veya elektrik besleme sorunu',
                             'Fan motoru arızası',
                             'Frekans invertörü arızası veya lokalde durdurulmuş',
                             'Damperler kapalı kalmış',
                             'Basınç sensörü hortumu çıkmış (yanlış alarm ihtimali)']},
 'NOT_COOLING': {'severity': 'CRITICAL',
                 'score': 8.0,
                 'title': 'Üfleme Soğutmuyor',
                 'description': 'Soğutma modunda üfleme sıcaklığı (SAT) hedefin belirgin üstünde. AHU tetiği: SAT > '
                                'soğutma üst sınırı (varsayılan 18°C) + tolerans ve soğutma vanası en az tam açık '
                                'eşiğinde (varsayılan %90). Sistem soğutma yapamıyor.',
                 'steps': ['Üfleme sıcaklığını kontrol edin - oda sıcaklığından düşük olmalı',
                           'Soğutma vanası açık mı kontrol edin',
                           'Su sıcaklığını kontrol edin - yeterince soğuk mu?',
                           'Chiller çalışıyor mu kontrol edin',
                           'Coil temiz mi kontrol edin',
                           'Fan çalışıyor mu ve yeterli devirde mi?',
                           "Setpoint'leri kontrol edin - çok yüksek olabilir"],
                 'causes': ['Soğutma küresel vanası kapalı',
                            'Chiller çalışmıyor',
                            'Su sıcaklığı çok yüksek',
                            'Coil kirli',
                            'Fan arızası',
                            'Setpoint çok yüksek']},
 'NOT_HEATING': {'severity': 'CRITICAL',
                 'score': 8.0,
                 'title': 'Üfleme Isıtmıyor',
                 'description': 'Isıtma modunda üfleme sıcaklığı (SAT) hedefin belirgin altında. AHU tetiği: SAT < '
                                'ısıtma alt sınırı (varsayılan 27°C) − tolerans ve ısıtma vanası en az tam açık '
                                'eşiğinde (varsayılan %90). Sistem ısıtma yapamıyor.',
                 'steps': ['Üfleme sıcaklığını kontrol edin - oda sıcaklığından yüksek olmalı',
                           'Isıtma vanası açık mı kontrol edin',
                           'Su sıcaklığını kontrol edin - yeterince sıcak mı?',
                           'Kazan/ısıtıcı çalışıyor mu kontrol edin',
                           'Coil temiz mi kontrol edin',
                           'Fan çalışıyor mu ve yeterli devirde mi?',
                           "Setpoint'leri kontrol edin - çok düşük olabilir"],
                 'causes': ['Isıtma vanası kapalı',
                            'Kazan çalışmıyor',
                            'Su sıcaklığı çok düşük',
                            'Coil kirli veya havası var',
                            'Fan arızası',
                            'Setpoint çok düşük']},
 'CHILLER_BYPASS': {'severity': 'CRITICAL',
                    'score': 8.0,
                    'title': 'Chiller Bypass / Arıza',
                    'description': 'Chiller ΔT < 1.0°C. Chiller çalışıyor gibi görünüyor ama su soğutmuyor.',
                    'steps': ['Kompresör çalışıyor mu? Akım değerlerini okuyun',
                              'Evaporatör giriş/çıkış sıcaklıklarını manuel termometre ile doğrulayın',
                              'Chiller alarm panelini kontrol edin',
                              'Soğutucu gaz basınçlarını kontrol edin'],
                    'causes': ['Kompresör arızası',
                               'Soğutucu gaz kaçağı',
                               'Evaporatör tıkanıklığı',
                               'Sensör arızası']},
 'TERS_DT': {'severity': 'CRITICAL',
             'score': 8.0,
             'title': 'Ters ΔT — Soğutmada Üfleme Emişten Sıcak',
             'description': 'Soğutma modunda üfleme sıcaklığı emiş sıcaklığından yüksek (hava ΔT negatif, eşik < '
                            '-1.0°C). Santral soğutmak yerine havayı ısıtıyor. Ya ısıtma tarafı devrede/kaçırıyor, '
                            'ya sensörler karışık, ya da mod ataması yanlış. Enerji israfı + konfor kaybı aynı anda.',
             'steps': ['Üfleme ve emiş sensörlerinin fiziksel yerlerini doğrulayın (etiket/bağlantı karışıklığı en '
                       'sık neden)',
                       "Isıtma vanası kapalı görünürken coil'e giden boruyu elle kontrol edin - sıcaksa vana "
                       'kaçırıyor',
                       'Isıtma vanası aktüatörünü %0 komutla test edin - tam kapanıyor mu',
                       "BMS'de santralin mod atamasını kontrol edin (ısıtma/soğutma karışıklığı)",
                       'Taze hava karışım oranını kontrol edin - dış hava sıcakken yüksek taze hava benzer tablo '
                       'yapabilir',
                       'Plakalı eşanjör/ısı geri kazanım varsa bypass damperini kontrol edin'],
             'causes': ['Üfleme/emiş sensörleri ters bağlanmış veya yer değiştirmiş',
                        'Isıtma vanası kaçırıyor (aktüatör tam kapatmıyor)',
                        'Mod ataması yanlış (ısıtma modunda soğutma beklentisi)',
                        "Isı geri kazanım bypass'ı yanlış konumda",
                        'Yüksek taze hava oranı + sıcak dış hava']},
 'SEASONAL_CHILLER_TRANSITION': {'severity': 'WARNING',
                                 'score': 6.0,
                                 'title': 'Mevsimsel Chiller Geçiş Uyarısı',
                                 'description': 'Dış hava 10°C altında iken Chiller yüksek kapasitede ve düşük '
                                                'verimle zorlanarak çalışıyor. Free-Cooling fırsatı '
                                                'değerlendirilemiyor.',
                                 'steps': ["AHU'larda %100 taze hava moduna geçerek Free-Cooling yapın",
                                           'Taze hava damperlerini tam açın — soğuk dış hava doğal soğutma sağlar',
                                           "Chiller yükü düşmüyorsa ana kollektör setpoint'ini düşürün",
                                           "Eğer tek Chiller hala %80 üzerinde zorlanıyorsa 2. Chiller'i devreye "
                                           'alın',
                                           'Free-Cooling sonrası Chiller yükünü tekrar izleyin',
                                           'Chiller COP değerini takip edin — düşük COP enerji israfına işaret eder'],
                                 'causes': ['Free-Cooling damperlerinin kapalı veya kısmi açık olması',
                                            "AHU'ların taze hava modunda çalışmaması",
                                            "Ana kollektör setpoint'inin çok yüksek ayarlanmış olması",
                                            'Tek Chiller ile karşılanamayan aşırı soğutma talebi',
                                            'Mevsimsel geçiş programının devreye girmemesi'],
                                 'setpoint_chain': 'Dış Hava (<10°C) → AHU %100 Taze Hava (Free-Cooling) → Kollektör '
                                                   'Setpoint Düşür → 2. Chiller Devreye Al'},
 'COMFORT_CAPACITY_FAULT': {'severity': 'WARNING',
                            'score': 5.0,
                            'title': 'Konfor Sağlanamıyor — Kapasite Yetersiz',
                            'description': 'Oda-set sapması >6°C ve ilgili vana ≥%90 açık. Santral tam kapasitede '
                                           'ama mahal konforu sağlanamıyor.',
                            'steps': ['Su giriş sıcaklığını ve debisini kontrol edin (kollektör/chiller/kazan)',
                                      'Coil ve filtre kirliliğini kontrol edin',
                                      'Fan debisi ve kanal basıncını kontrol edin',
                                      'Mahal yükü (kapı/pencere, cihaz ısısı) arttı mı kontrol edin',
                                      'Sürekli ise ek kapasite değerlendirin'],
                            'causes': []},
 'COMFORT_CONTROL_FAULT': {'severity': 'WARNING',
                           'score': 5.0,
                           'title': 'Konfor Sağlanamıyor — Kontrol/Set Sorunu',
                           'description': "Oda-set sapması >6°C ama ilgili vana %90'ın altında. Kapasite "
                                          'kullanılmıyor: kontrol döngüsü, set değeri veya vana aktüatörü sorunu.',
                           'steps': ["BMS'te santral set değerini ve modunu kontrol edin",
                                     'Vana aktüatörünün komutu takip ettiğini sahada doğrulayın',
                                     'Oda/emiş sensörünün doğru okuduğunu kontrol edin',
                                     'PID/kontrol döngüsü ayarlarını ve manuel override olup olmadığını kontrol '
                                     'edin'],
                           'causes': []},
 'COOL_EFF_LOW': {'severity': 'CRITICAL',
                  'score': 7.0,
                  'title': 'Soğutma Etkisi Düşük',
                  'description': 'Soğutma vanası çok açık (≥90%) ama üfleme havası sıcak (approach >10°C).',
                  'steps': ["AHU SAT setpoint'i düşürün (örn. 15-16°C; soğutmada üfleme alt sınırı 15°C)",
                            "Kolektör/Transfer gidiş setpoint'i düşürün",
                            "Chiller setpoint'i düşürün (örn. 6-7°C)",
                            'Chiller çalışıyor mu ve hedef sıcaklıkta mı kontrol edin',
                            'Soğutma suyu sıcaklığını manuel termometre ile doğrulayın',
                            'Soğutma vanası gerçekten açık mı? Manuel kontrol edin',
                            'Coil kirli olabilir - temizlik planlayın',
                            'Pompa debisini kontrol edin'],
                  'causes': ["Setpoint'ler çok yüksek ayarlanmış",
                             'Chiller yetersiz kapasitede',
                             'Soğutma vanası arızası',
                             'Coil kirliliği',
                             'Düşük debi'],
                  'setpoint_chain': 'Chiller (6-7°C) → Kolektör (8-10°C) → AHU SAT (12-14°C) → Oda (22-24°C)'},
 'HEAT_EFF_LOW': {'severity': 'CRITICAL',
                  'score': 7.0,
                  'title': 'Isıtma Etkisi Düşük',
                  'description': 'Isıtma vanası çok açık (≥90%) ama üfleme havası soğuk (santralin ısıtma alt sınırı '
                                 '− SAT toleransının altında).',
                  'steps': ["AHU SAT setpoint'i yükseltin (örn. 30-35°C)",
                            "Kolektör/Transfer gidiş setpoint'i yükseltin",
                            "Kazan setpoint'i yükseltin",
                            'Kazan çalışıyor mu ve hedef sıcaklıkta mı kontrol edin',
                            'Isıtma suyu sıcaklığını manuel termometre ile doğrulayın',
                            'Isıtma vanası gerçekten açık mı? Manuel kontrol edin',
                            "Coil'de hava olabilir - havalandırın",
                            'Pompa debisini kontrol edin'],
                  'causes': ["Setpoint'ler çok düşük ayarlanmış",
                             'Kazan arızası veya düşük sıcaklık',
                             'Isıtma vanası arızası',
                             "Coil'de hava",
                             'Düşük debi'],
                  'setpoint_chain': 'Kazan (70-80°C) → Kolektör (50-60°C) → AHU SAT (30-35°C) → Oda (20-22°C)'},
 'LOKAL_CALISMA': {'severity': 'WARNING',
                   'score': 5.0,
                   'title': 'Kumanda Dışı Çalışma (Lokal)',
                   'description': 'BMS start komutu KAPALI olmasına rağmen kanal fark basıncı > 20 Pa — santral '
                                  'fiilen çalışıyor. Birisi santrali sahada elle (lokal) çalıştırmış. Santral BMS '
                                  'kontrolü dışında; enerji optimizasyonu ve program bu santralde etkisiz.',
                   'steps': ['MCC panosunda AUTO/LOKAL anahtar konumunu kontrol edin',
                             'Santrali lokale alan personeli ve gerekçesini tespit edin',
                             "Gerekçe geçerliyse (bakım/test) işlem bitince AUTO'ya aldırın",
                             'BMS start komut noktasının doğru noktaya eşlendiğini doğrulayın (yanlış eşleme de aynı '
                             'tabloyu verir)',
                             'Mesai dışı çalışma varsa enerji israfını raporlayın'],
                   'causes': ['Pano anahtarı LOKAL konumda bırakılmış',
                              "Bakım/test sonrası AUTO'ya alınmamış",
                              'Bilinçli manuel müdahale (konfor şikayeti vb.)',
                              'BMS komut noktası yanlış eşlenmiş',
                              'Kontaktör köprülenmiş/bypass edilmiş']},
 'CHILLER_LOW_DT': {'severity': 'WARNING',
                    'score': 5.0,
                    'title': 'Düşük ΔT Sendromu (Chiller)',
                    'description': 'Chiller ΔT < 3.0°C. Chiller çalışıyor ama verimli değil.',
                    'steps': ['Chiller yükünü kontrol edin - çok düşük yükte çalışıyor olabilir ( < %30 )',
                              'Primer pompa debisini azaltın (VFD varsa)',
                              'Bypass vanası kısmen açık olabilir - kontrol edin',
                              "Chiller setpoint'i kontrol edin",
                              'Evaporatör temizliği gerekebilir',
                              'Birden fazla chiller varsa, bir tanesini kapatın'],
                    'causes': ['Aşırı debi (over-pumping)', 'Kısmi bypass', 'Düşük yük', 'Evaporatör kirliliği']},
 'HIGH_DT': {'severity': 'WARNING',
             'score': 5.0,
             'title': 'Yüksek ΔT',
             'description': "ΔT hedefin üstünde. Bu kural AHU'da çalışır ve AHU'da ΔT = HAVA ΔT'sidir (Return − "
                            'SAT): hava akışı düşük olabilir.',
             'steps': ["AHU'da önce HAVA tarafını kontrol edin: fan devri, hava filtreleri, damper konumları",
                       "Pompa VFD'si varsa devri artırın",
                       'Filtre tıkanıklığını kontrol edin'],
             'causes': ['Yetersiz debi / basınç seti', 'Filtre tıkanıklığı']},
 'MISSING_DATA': {'severity': 'WARNING',
                  'score': 5.0,
                  'title': 'Veri Eksik',
                  'description': 'ΔT hesaplanamadı. Önem cihazın durumuna göre değişir: cihaz ÇALIŞIYORKEN (start=1, '
                                 "kanal basıncı var veya vana açık) veri gelmemesi KRİTİK'tir (skor 7.5); cihaz "
                                 "kapalı/boştayken UYARI'dır (skor 5.0) çünkü veri olmaması beklenen durumdur.",
                  'steps': ['Sensörleri kontrol edin arıza varsa değiştirin',
                            "BMS'de sensör bağlantılarını doğrulayın",
                            'Sensör kalibrasyonunu kontrol edin',
                            'Veri toplama sistemini kontrol edin'],
                  'causes': ['Sensör arızası',
                             'Bağlantı kopukluğu',
                             'BMS iletişim hatası',
                             'Veri toplama sistemi arızası']},
 'SAT_HIGH': {'severity': 'WARNING',
              'score': 5.0,
              'title': 'SAT Yüksek',
              'description': 'Üfleme sıcaklığı hedefin üstünde. Aşırı ısıtma yapıyor.',
              'steps': ['Isıtma küresel vanasını kontrol edin',
                        "SAT setpoint'ini düşürün",
                        'Su sıcaklığını kontrol edin - çok yüksek olabilir',
                        'Kazan/ısıtıcı sıcaklığını düşürün'],
              'causes': ['Vana çok açık', 'Setpoint çok yüksek', 'Kazan sıcaklığı çok yüksek', 'Baypass açık']},
 'SAT_LOW': {'severity': 'WARNING',
             'score': 5.0,
             'title': 'SAT Düşük (Donma Riski)',
             'description': 'Üfleme sıcaklığı (SAT) soğutma alt sınırının tolerans kadar altına düştü (varsayılan '
                            '15°C − 3°C = 12°C; lokasyon ayarına göre değişir). Aşırı soğutma yapılıyor, coil donma '
                            'riski var.',
             'steps': ['⚠️ ACİL: Soğutma vanasını kontrol edin',
                       'Chiller ve kollektor set sıcaklığını yükseltin (6-7°C altına düşmesin)',
                       "SAT setpoint'ini 15°C üzerine çıkaracak şekilde artırın",
                       'Oda sıcaklığını kontrol edin — aşırı soğumuş olabilir'],
             'causes': ['Soğutma vanası çok açık kalmış',
                        'Chiller set sıcaklığı çok düşük ayarlanmış',
                        'Otomasyon hatası']},
 'SAT_WARNING': {'severity': 'WARNING',
                 'score': 5.0,
                 'title': 'SAT Uyarısı',
                 'description': "Üfleme sıcaklığı ideal aralığın dışında. AHU'da tipik bağlam: vana orta seviyede "
                                '(vana analiz eşiği ile tam açık eşiği arası; varsayılan %30–%90) iken SAT bant dışı '
                                '— vana artmaya devam ederse kritikleşir (SOĞUTMUYOR/ISITMIYOR öncesi erken uyarı).',
                 'steps': ["SAT setpoint'ini kontrol edin",
                           'Vana açıklığını kontrol edin',
                           'Su sıcaklığını kontrol edin',
                           'Hava debisini kontrol edin'],
                 'causes': ['Setpoint yanlış ayarlanmış', 'Vana sorunu', 'Su sıcaklığı problemi']},
 'TALEP_DISI': {'severity': 'WARNING',
                'score': 5.0,
                'title': 'Gereksiz Soğutma / Isıtma',
                'description': 'Vana açık ve santral çalışıyor ama mahalin buna ihtiyacı yok: mahal set sıcaklığının '
                               'altındayken soğutuluyor ya da üstündeyken ısıtılıyor. Enerji boşa harcanır, konfor '
                               'bozulur.',
                'steps': ['Nem alma için bilerek soğutuluyor mu? (ameliyathane vb.) Öyleyse sorun yoktur',
                          'Set değerini ve otomasyonun hangi sıcaklığa göre vanayı açtığını kontrol edin',
                          "Vana BMS'te elle (manuel) açık bırakılmış mı bakın",
                          'Vana gerçekten o konumda mı, sahada doğrulayın',
                          'Emiş sensörünü elle termometre ile karşılaştırın'],
                'causes': ['Vana elle açık bırakılmış',
                           'Set değeri otomasyonda farklı',
                           'Nem alma çalışması',
                           'Vana aktüatörü takılı']},
 'AMBIGUOUS': {'severity': 'WARNING',
               'score': 5.0,
               'title': 'Mod Belirsiz',
               'description': 'AUTO modda hem ısıtma hem soğutma vanası yüksek açık (her ikisi ≥%15) — çalışma modu '
                              'güvenle belirlenemiyor.',
               'steps': ["BMS'de ekipmanın mod programını kontrol edin (yaz/kış geçişi)",
                         'Vana pozisyonlarını sahada doğrulayın — aktüatör sıkışması olabilir',
                         'Eşzamanlı ısıtma+soğutma sürüyorsa ES_ZAMANLI_VANA_ORANI talimatını uygulayın'],
               'causes': ['Mod geçiş programı hatası', 'Vana aktüatörü sıkışması', 'Sensör/sinyal hatası']},
 'AIR_DT_LOW_COOL': {'severity': 'WARNING',
                     'score': 5.0,
                     'title': 'Hava ΔT Düşük (Soğutma)',
                     'description': 'Soğutma vanası çok açık (≥%90) ama hava ΔT <3.0°C. Hava yeterince soğumuyor.',
                     'steps': ["AHU SAT setpoint'i ve sensörlerini kontrol edin",
                               'Return ve supply hava sensörlerini kalibre edin',
                               'Su tarafı setpoint zincirini kontrol edin',
                               'Hava filtreleri tıkalı olabilir',
                               'Fan devri düşük olabilir',
                               'Coil kirliliğini kontrol edin'],
                     'causes': ['Sensör hatası',
                                'Saha setpoint problemleri',
                                'Hava tarafı tıkanıklık',
                                'Coil kirliliği']},
 'TAKILI_SENSOR': {'severity': 'WARNING',
                   'score': 4.0,
                   'title': 'Takılı Sensör Şüphesi',
                   'description': 'Sensör 12 ardışık okumada (~6 saat) hiç değişmedi (±0.05°C bandında sabit). Canlı '
                                  'bir HVAC sisteminde sıcaklık bu kadar uzun süre kılı kılına sabit kalmaz — sensör '
                                  "donmuş/takılı veya bayat veri geliyor olabilir. Değer 'makul' göründüğü için "
                                  'aralık kontrolüne yakalanmaz; bu kural o boşluğu kapatır. Dijital bakım kartına '
                                  'otomatik işaret düşülmüştür.',
                   'steps': ["BMS'de sensörün anlık değerini canlı izleyin - hiç oynamıyor mu",
                             'Sensöre fiziksel etki testi yapın (elle ısıtma) - değer tepki veriyor mu',
                             'Tepki yoksa sensör kablosunu ve pano giriş kartı kanalını kontrol edin',
                             'Giriş kartı kanalı donmuşsa kartı resetleyin/değiştirin',
                             'Sensör arızalıysa değiştirin',
                             'Değer tekrar canlanınca bakım kartındaki otomatik işaretin 3 geçerli okuma sonrası '
                             'kalktığını doğrulayın'],
                   'causes': ['Sensör elemanı arızası',
                              'IO nokta arızası',
                              'İletişim katmanından bayat/önbellek değer geliyor olabilir',
                              'Kablo kısa devre veya gevşek klemens']},
 'COMFORT_OVERRIDE': {'severity': 'WARNING',
                      'score': 4.0,
                      'title': 'Konfor Öncelikli',
                      'description': "Oda sıcaklığı setpoint'ten çok uzak (>3°C). Konfor öncelikli, enerji "
                                     'optimizasyonu bekleyebilir.',
                      'steps': ['Önce konforu sağlayın - ΔT optimizasyonu şimdilik bekleyebilir',
                                "Oda setpoint'i gerçekçi mi kontrol edin",
                                'Oda sensörü doğru mu? Manuel termometre ile karşılaştırın',
                                'Sistem kapasitesi yeterli mi?',
                                'Dış hava sıcaklığı aşırı mı?',
                                'Konfor sağlandıktan sonra ΔT optimizasyonuna dönün'],
                      'causes': ['Yetersiz kapasite',
                                 'Aşırı yük (çok sıcak/soğuk hava)',
                                 'Setpoint çok agresif',
                                 'Sensör hatası']},
 'LOW_DT': {'severity': 'WARNING',
            'score': 4.0,
            'title': 'Düşük ΔT',
            'description': "ΔT hedefin altında. Bu kural AHU'da çalışır ve AHU'da ΔT = HAVA ΔT'sidir (Return − SAT): "
                           'coil ısı aktaramıyor veya yük düşük olabilir.',
            'steps': ["AHU'da önce HAVA tarafını kontrol edin: coil kirliliği, SAT/Return sensör doğruluğu, düşük "
                      'yük',
                      "Pompa VFD'si varsa devri azaltın",
                      'Balans vanasını kısmen kapatın',
                      'Bypass vanası açık mı kontrol edin',
                      'Sistemde yeterli yük var mı kontrol edin',
                      'Birden fazla pompa varsa birini kapatın'],
            'causes': ['Aşırı debi', 'Bypass vanası açık', 'Düşük yük/talep', 'Balans vanası çok açık']},
 'BAND_HIGH': {'severity': 'WARNING',
               'score': 3.0,
               'title': 'ΔT Hedef Üstünde',
               'description': 'ΔT hedefin üstünde. Yeterince su akmıyor.',
               'steps': ["Pompa VFD'si varsa devri artırın",
                         'Filtre tıkanıklığını kontrol edin',
                         'Pompa kapasitesi yeterli mi kontrol edin',
                         'Ek pompa devreye alın (varsa)'],
               'causes': ['Yetersiz debi',
                          'Filtre tıkanıklığı',
                          'Pompa kapasitesi yetersiz',
                          'Balans vanası çok kapalı']},
 'BAND_LOW': {'severity': 'WARNING',
              'score': 3.0,
              'title': 'ΔT Hedef Altında',
              'description': 'ΔT hedefin altında. Çok fazla su akıyor, verimlilik düşük.',
              'steps': ["Pompa VFD'si varsa devri azaltın",
                        "Setpoint'leri kontrol edin - çok düşük olabilir",
                        'Birden fazla pompa varsa birini kapatın'],
              'causes': ['Aşırı debi', "Setpoint'ler çok düşük", 'Düşük yük']},
 'SENSOR_FAULT': {'severity': 'WARNING',
                  'score': 3.0,
                  'title': 'Sensör Arızalı - Analiz Kısıtlı',
                  'description': 'Bakım kartında üfleme/emiş sensörü arızalı işaretli ya da emiş sıcaklığı bir iç '
                                 'ortam için inandırıcı değil (ör. 8 °C veya 38 °C). Bu sensöre dayanan alarmlar '
                                 'güvenilmez olacağı için bastırıldı; nedeni satırda yazar.',
                  'steps': ['Arızalı sensörü değiştirin veya kalibre edin',
                            'Onarım sonrası bakım kartında bileşeni OK yapın — analiz tam kapsamda devam eder',
                            'Sensör arızası süresince cihazı sahada gözle takip edin'],
                  'causes': ['Sensör arızası (bakım kartında kayıtlı)',
                             'Emiş sensörü dış/taze hava tarafında ya da yanlış noktaya bağlı']},
 'SKIP_SENSOR_ARIZA': {'severity': 'WARNING',
                       'score': 3.0,
                       'title': 'Analiz Dışı — Sensör Arızası',
                       'description': 'Üfleme veya emiş sensörü fiziksel olarak mümkün olmayan bir değer okuyor '
                                      '(aralık dışı). Hatalı sensörle yapılan analiz yanlış alarm üretir; bu yüzden '
                                      'santral analiz dışı bırakıldı ve dijital bakım kartına otomatik arıza işareti '
                                      'düşüldü.',
                       'steps': ['Bakım kartında işaretlenen sensörü (üfleme / emiş) sahada kontrol edin',
                                 "Sensör kablosu, klemens ve BMS'deki ölçek/offset ayarını doğrulayın",
                                 'Sensör değiştirildiyse bakım kartındaki arıza işaretini kaldırın — analiz otomatik '
                                 'devreye girer'],
                       'causes': ['Sensör arızalı veya kopuk',
                                  'Kablo/klemens temassızlığı',
                                  "BMS'de yanlış ölçek/offset tanımı"]},
 'SKIP_BASINC_SENSOR_ARIZA': {'severity': 'WARNING',
                              'score': 3.0,
                              'title': 'Analiz Dışı — Basınç Sensörü Arızası',
                              'description': 'Kanal basınç sensörü tutarsız/aralık dışı değer okuyor. Fanın çalışıp '
                                             'çalışmadığı basınçla doğrulandığı için bu sensör olmadan santralin '
                                             'gerçekten hava bastığı onaylanamaz; analiz dışı bırakıldı ve bakım '
                                             'kartına işaret düşüldü.',
                              'steps': ['Kanal basınç sensörünü ve hortum bağlantılarını kontrol edin (tıkanma, '
                                        'kopma)',
                                        "BMS'deki basınç ölçeğini ve birimini (Pa) doğrulayın",
                                        'Sensör onarılınca bakım kartındaki arıza işaretini kaldırın'],
                              'causes': ['Basınç hortumu kopuk/tıkalı', 'Sensör arızalı', 'BMS ölçek/birim hatası']},
 'SKIP_VERI_YOK': {'severity': 'WARNING',
                   'score': 2.0,
                   'title': 'Analiz Dışı — Veri Alınamadı',
                   'description': 'Bu santralin BACnet okuması başarısız oldu (iletişim sorunu). Santral arızalı '
                                  'demek DEĞİLDİR; yalnızca veri gelmediği için analiz yapılamadı. Sorun sürerse '
                                  'santral izlenemez hâle gelir.',
                   'steps': ['BMS/gateway bağlantısını ve ilgili cihazın çevrimiçi olduğunu kontrol edin',
                             'Okuma şablonundaki nokta adreslerinin (DNET/MAC/nesne) değişmediğini doğrulayın',
                             "Aynı gateway'e bağlı diğer santrallerde de veri yoksa ağ/gateway arızası olabilir",
                             'Gün sayısı uzuyorsa (eskalasyon süresini aşarsa; Ayarlar → eskalasyon günü) otomasyon '
                             'firmasına bildirin'],
                   'causes': ['Gateway / BACnet ağı iletişim kesintisi',
                              'Kontrol paneli kapalı veya yeniden başlıyor',
                              'Nokta adresi değişmiş / şablon güncel değil']},
 'NORMAL': {'severity': 'OPTIMAL',
            'score': 0.0,
            'title': 'Normal Çalışma',
            'description': 'Sistem normal parametreler içinde çalışıyor.',
            'steps': ['Sistem normal çalışıyor, müdahale gerekmiyor',
                      'Rutin bakım planına devam edin',
                      'Trend verilerini izlemeye devam edin'],
            'causes': []},
 'IN_BAND': {'severity': 'OPTIMAL',
             'score': 0.0,
             'title': 'Normal Çalışma',
             'description': 'Ekipman hedef band içinde çalışıyor. Müdahale gerekmez.',
             'steps': ['Sistem normal çalışıyor',
                       'Rutin bakım planına devam edin',
                       'Trend verilerini izlemeye devam edin'],
             'causes': []},
 'STANDBY': {'severity': 'OPTIMAL',
             'score': 0.0,
             'title': 'Bekleme Modu',
             'description': 'Ekipman AUTO modda talep beklerken vanalar kapalı. Analiz yapılmıyor — bu bir arıza '
                            'değildir.',
             'steps': ['Müdahale gerekmez — ekipman talep gelince otomatik devreye girer',
                       "Uzun süre beklemede kalması beklenmiyorsa BMS'de mod ve program kontrolü yapın",
                       'Konfor şikayeti varsa ekipmanın kapalı kalma nedenini araştırın'],
             'causes': []},
 'MAINTENANCE': {'severity': 'OPTIMAL',
                 'score': 0.0,
                 'title': 'Bakımda',
                 'description': 'Dijital bakım kartında en az bir bileşen ARIZALI ya da BAKIMDA işaretli (personel). '
                                'Kart düzeltilene kadar santral analiz edilmez, alarm üretilmez. Sistemin otomatik '
                                'koyduğu sensör arıza işareti santrali analiz dışına almaz.',
                 'steps': ['Bakım / onarım tamamlanınca bakım kartında bileşeni OK olarak güncelleyin — analiz '
                           'otomatik devam eder',
                           'Bakım uzadıysa kartı ve saha durumunu kontrol edin'],
                 'causes': []},
 'SKIP_STOP': {'severity': 'OPTIMAL',
               'score': 0.0,
               'title': 'Analiz Dışı — Santral Kapalı (STOP)',
               'description': 'BMS start komutu KAPALI ve kanal basıncı yok: santral bilerek kapatılmış. Kapalı '
                              'santralde ΔT/üfleme analizi anlamsız olduğu için analiz yapılmadı. Arıza DEĞİLDİR. '
                              'Aynı santral günlerce kapalı görünüyorsa kapatmanın bilinçli olduğunu doğrulayın.',
               'steps': ['Santralin kapalı olması planlı mı (mahal kullanım dışı, bakım, mevsimsel) doğrulayın',
                         "Kapalı olmaması gerekiyorsa BMS'de start komutu ve zaman programını kontrol edin",
                         'Satırdaki gün sayısı uzuyorsa (eskalasyon süresini aşarsa; Ayarlar → eskalasyon günü) '
                         'santral sahibine bilgi verin'],
               'causes': ['Planlı kapatma / mahal kullanım dışı',
                          'BMS zaman programı santrali kapatıyor',
                          'Bakım için elle durdurulmuş']},
 'AML_VERI_HATASI': {'severity': 'WARNING',
                     'score': 5.0,
                     'title': 'Salon Verisi Eksik',
                     'description': 'Salonun tanımlı BACnet noktalarından en az biri okunamıyor. O değeri kullanan '
                                    'kurallar bu okumada çalışmaz, salon izlenmeden kalır.',
                     'steps': ['Noktayı BMS ekranında kontrol edin',
                               'Adresi Lokasyon Donanımı → Ameliyathane noktalarıyla karşılaştırın'],
                     'causes': ['BACnet noktası yanıt vermiyor', 'Nokta adresi yanlış']},
 'AML_SENSOR_ARIZALI': {'severity': 'WARNING',
                        'score': 3.0,
                        'title': 'Salon Sensörü Arızalı',
                        'description': 'Salon sensörü gerçek olamayacak bir değer gösteriyor ya da saatlerdir hiç '
                                       'değişmiyor. Arızalı değer öbür salon kurallarına katılmaz.',
                        'steps': ['Sahada ölçü aletiyle karşılaştırın', 'Basınç sensörünün hortumunu kontrol edin'],
                        'causes': ['Sensör arızası ya da kablo kopukluğu', 'Basınç hortumu çıkmış']},
 'AML_UFLEME_DEBISI_DUSUK': {'severity': 'WARNING',
                             'score': 6.0,
                             'title': 'Üfleme Debisi Düşük',
                             'description': 'Salona giren temiz hava en az debinin altında. Hava değişimi azalır, '
                                            'salon basıncı ve sıcaklığı tutmayabilir.',
                             'steps': ['Aynı santralin diğer salonuna bakın',
                                       'VAV komutu ile gerçek debiyi karşılaştırın',
                                       'HEPA ve santral filtre basınçlarını kontrol edin'],
                             'causes': ['VAV damperi ya da motoru arızalı',
                                        'Filtre kirli',
                                        'Santralin kanal basıncı düşük (diğer salon da düşükse)']},
 'AML_UFLEME_DEBISI_YUKSEK': {'severity': 'WARNING',
                              'score': 4.0,
                              'title': 'Üfleme Debisi Yüksek',
                              'description': 'Salona gereğinden çok hava veriliyor. Enerji harcar, fark basıncı '
                                             'yükseltebilir.',
                              'steps': ['VAV setini ve damper konumunu kontrol edin'],
                              'causes': ['VAV damperi açık kalmış', 'Debi ölçümü hatalı']},
 'AML_EMIS_DEBISI_YUKSEK': {'severity': 'WARNING',
                            'score': 6.0,
                            'title': 'Emiş Debisi Yüksek',
                            'description': 'Salondan gereğinden çok hava çekiliyor. Pozitif basıncı düşürür, '
                                           'koridordan hava girebilir.',
                            'steps': ['Emiş VAV setini kontrol edin', 'Fark basıncın düşüp düşmediğine bakın'],
                            'causes': ['Emiş VAV damperi açık kalmış', 'Egzoz fanı devri yüksek']},
 'AML_EMIS_DEBISI_DUSUK': {'severity': 'WARNING',
                           'score': 4.0,
                           'title': 'Emiş Debisi Düşük',
                           'description': 'Salondan yeterli hava çekilmiyor. Kirli hava atılamaz, fark basınç '
                                          'yükselebilir.',
                           'steps': ['Egzoz fanının çalıştığını doğrulayın', 'Menfezlerin önünü kontrol edin'],
                           'causes': ['Emiş VAV damperi kısık', 'Egzoz fanı duruyor', 'Emiş menfezi kapalı']},
 'AML_BASINC_TERS': {'severity': 'CRITICAL',
                     'score': 10.0,
                     'title': 'Salon Basıncı Ters',
                     'description': 'Salon basıncı olması gerekenin tersinde: hava yanlış yöne akıyor. Pozitif '
                                    'salonda koridorun havası içeri, negatif salonda salonun havası dışarı gider.',
                     'steps': ["BMS'ten hemen doğrulayın ve hijyen ekibine haber verin",
                               "Üfleme santralini ve VAV'ı kontrol edin"],
                     'causes': ['Koridordan salona hava giriyor', 'Üfleme durmuş, emiş çalışıyor']},
 'AML_BASINC_DUSUK': {'severity': 'CRITICAL',
                      'score': 9.0,
                      'title': 'Fark Basınç Düşük',
                      'description': 'Salon ile koridor arasındaki basınç farkı güvenli sınırın altında. Kapı '
                                     'açıldığında hava yönü bozulabilir.',
                      'steps': ['Kapıların kapalı olduğunu doğrulayın',
                                'Üfleme ve emiş debilerine bakın',
                                'Debiler normalse sızdırmazlığı ve sensörü kontrol edin'],
                      'causes': ['Kapı açık kalmış ya da contası bozuk',
                                 'Üfleme düşük ya da emiş yüksek',
                                 'Asma tavan / geçiş sızdırıyor']},
 'AML_BASINC_YUKSEK': {'severity': 'WARNING',
                       'score': 5.0,
                       'title': 'Fark Basınç Yüksek',
                       'description': 'Fark basınç gereğinden fazla. Kapılar zor açılır, hava dengesi bozuktur.',
                       'steps': ['Emiş debisini ve egzoz fanını kontrol edin'],
                       'causes': ['Emiş kısılmış', 'Üfleme fazla']},
 'AML_NEM_YUKSEK': {'severity': 'WARNING',
                    'score': 5.0,
                    'title': 'Salon Nemi Yüksek',
                    'description': 'Salon nemi üst sınırın üstünde. Yoğuşma ve hijyen riski oluşur.',
                    'steps': ['Santralin diğer salonuna bakın',
                              'Santralin üfleme sıcaklığını ve soğuk su sıcaklığını kontrol edin'],
                    'causes': ['Santral nemi alamıyor (diğer salon da yüksekse)',
                               'Soğutma suyu sıcak',
                               'Nem sensörü kaymış']},
 'AML_NEM_DUSUK': {'severity': 'WARNING',
                   'score': 5.0,
                   'title': 'Salon Nemi Düşük',
                   'description': 'Salon nemi alt sınırın altında. Statik elektrik ve doku kuruması riski oluşur.',
                   'steps': ['Santral nemlendiricisini kontrol edin'],
                   'causes': ['Nemlendirici çalışmıyor (kışın)', 'Nem sensörü kaymış']},
 'AML_SICAKLIK_UYARISI': {'severity': 'WARNING',
                          'score': 5.0,
                          'title': 'Sıcaklık Setten Uzak',
                          'description': 'Salon sıcaklığı setten uzaklaşmış.',
                          'steps': ['VAV debisine bakın',
                                    'Son ısıtıcının vanasını sahada kontrol edin (program izleyemiyor)',
                                    'Aynı santralin diğer salonuyla karşılaştırın'],
                          'causes': ['VAV yeterince açmıyor',
                                     'Son ısıtıcı açık kalmış',
                                     'Isı yükü fazla ya da sensör kaymış']},
 'AML_SICAKLIK_KRITIK': {'severity': 'CRITICAL',
                         'score': 8.0,
                         'title': 'Sıcaklık Setten Çok Uzak',
                         'description': 'Salon sıcaklığı setten çok uzaklaşmış; ameliyat koşulları sağlanmıyor.',
                         'steps': ['Salon kullanımdaysa ameliyathane ekibine hemen haber verin',
                                   'VAV debisine bakın',
                                   'Son ısıtıcının vanasını sahada kontrol edin (program izleyemiyor)',
                                   'Aynı santralin diğer salonuyla karşılaştırın'],
                         'causes': ['VAV yeterince açmıyor',
                                    'Son ısıtıcı açık kalmış',
                                    'Isı yükü fazla ya da sensör kaymış']},
 'SALONU_KARSILAMIYOR': {'severity': 'WARNING',
                         'score': 6.0,
                         'title': 'Salonu Karşılamıyor',
                         'description': 'Salon setten sıcak ve sebep yalnız salonda değil: santralin üflediği hava '
                                        "seti tutturmaya yetmiyor. Alarmda salonun ihtiyacı olan 'gereken hava' "
                                        'sıcaklığı yazar.',
                         'steps': ['Alarmda yazan "gereken hava" değerine bakın',
                                   'Vana tam açık değilse üfleme setini elle düşürüp salonu izleyin',
                                   'Vana tam açıksa soğuk su sıcaklığını, bataryayı ve filtreyi kontrol edin',
                                   'Yalnız bir salon sıcaksa önce son ısıtıcısının vanasını sahada kontrol edin'],
                         'causes': ['Üfleme seti salonun ihtiyacından yüksek',
                                    'Vana tam açıksa: soğuk su sıcak, batarya / filtre kirli ya da santralin gücü '
                                    'yetmiyor',
                                    'Yalnız bir salon sıcaksa: o salonun son ısıtıcısı açık kalmış olabilir']},
 'SALON_DEBILERI_YETERSIZ': {'severity': 'WARNING',
                             'score': 6.0,
                             'title': 'Santral Salonlara Yeterli Hava Vermiyor',
                             'description': 'Santralin beslediği dolu salonların hepsinde üfleme debisi düşük: sorun '
                                            "tek tek VAV'larda değil, santralde.",
                             'steps': ['Fan devrini ve kanal basıncını kontrol edin',
                                       'Santral filtrelerinin basıncına bakın'],
                             'causes': ['Fan devri düşük', 'Santral filtresi kirli', 'Kanal basıncı düşük']},
 'SALON_NEMI_TUTMUYOR': {'severity': 'WARNING',
                         'score': 5.0,
                         'title': 'Santral Salon Nemini Tutamıyor',
                         'description': 'Santralin beslediği dolu salonların hepsinde nem aynı yönde sınır dışında: '
                                        'sorun salonda değil, santralde.',
                         'steps': ['Soğuk su giriş sıcaklığını kontrol edin', 'Nemlendiriciyi kontrol edin'],
                         'causes': ['Nem yüksekse: soğutma suyu sıcak, üfleme yeterince soğuk değil',
                                    'Nem düşükse: nemlendirici çalışmıyor']},
 'AML_SUREKLI_BOS': {'severity': 'OPTIMAL',
                     'score': 0.0,
                     'title': 'Salon Sürekli Boş Görünüyor',
                     'description': 'Salon günlerdir kullanımda görünmüyor. Salon boşken kuralları sustuğu için '
                                    "'kullanımda' noktası takılı kaldıysa arıza gözden kaçar.",
                     'steps': ['Salonun kullanılıp kullanılmadığını sorun',
                               "Kullanılıyorsa noktayı BMS'te kontrol edin; takılı kaldığı sürece bu salonun "
                               'kuralları susar'],
                     'causes': ['Salon gerçekten kullanılmıyor',
                                '"Kullanımda" noktası takılmış ya da adresi yanlış']}}

# İç kod → sahanın gördüğü kod
GORUNEN_KOD = {'SIMUL_HEAT_COOL': 'ES_ZAMANLI_VANA_ORANI',
 'FAN_BASMIYOR': 'FAN_CALISMIYOR',
 'NOT_COOLING': 'SOĞUTMUYOR',
 'NOT_HEATING': 'ISITMIYOR',
 'CHILLER_BYPASS': 'CHILLER_BYPASS',
 'TERS_DT': 'TERS_ΔT',
 'SEASONAL_CHILLER_TRANSITION': 'MEVSIMSEL_CHILLER_GECIS_UYARISI',
 'COMFORT_CAPACITY_FAULT': 'KONFOR_SAĞLANAMIYOR_KAPASITE_YETERSIZ',
 'COMFORT_CONTROL_FAULT': 'KONFOR_SAĞLANAMIYOR',
 'COOL_EFF_LOW': 'SOĞUTMA_ETKISI_DUSUK',
 'HEAT_EFF_LOW': 'ISITMA_ETKISI_DUSUK',
 'LOKAL_CALISMA': 'MANUEL_CALISMA',
 'CHILLER_LOW_DT': 'CHILLER_ΔT_DUSUK',
 'HIGH_DT': 'YUKSEK_ΔT',
 'MISSING_DATA': 'VERI_HATASI',
 'SAT_HIGH': 'UFLEME_SICAKLIĞI_YUKSEK',
 'SAT_LOW': 'UFLEME_SICAKLIĞI_DUSUK',
 'SAT_WARNING': 'UFLEME_SICAKLIK_UYARISI',
 'TALEP_DISI': 'TALEP_DISI_CALISMA',
 'AMBIGUOUS': 'MOD_BELIRSIZ',
 'AIR_DT_LOW_COOL': 'HAVA_ΔT_DUSUK (Soğutma)',
 'TAKILI_SENSOR': 'TAKILI_SENSOR',
 'COMFORT_OVERRIDE': 'KONFOR_ONCELIKLI',
 'LOW_DT': 'DUSUK_ΔT',
 'BAND_HIGH': 'ΔT_HEDEF_USTUNDE',
 'BAND_LOW': 'ΔT_HEDEF_ALTINDA',
 'SENSOR_FAULT': 'SENSOR_ARIZALI',
 'SKIP_SENSOR_ARIZA': 'ANALIZ_DISI_SENSOR_ARIZASI',
 'SKIP_BASINC_SENSOR_ARIZA': 'ANALIZ_DISI_BASINC_SENSORU',
 'SKIP_VERI_YOK': 'ANALIZ_DISI_VERI_YOK',
 'NORMAL': 'NORMAL',
 'IN_BAND': 'HEDEF_BANTTA',
 'STANDBY': 'BEKLEMEDE',
 'MAINTENANCE': 'BAKIMDA',
 'SKIP_STOP': 'ANALIZ_DISI_KAPALI',
 'AML_VERI_HATASI': 'AML_VERI_HATASI',
 'AML_SENSOR_ARIZALI': 'AML_SENSOR_ARIZALI',
 'AML_UFLEME_DEBISI_DUSUK': 'AML_UFLEME_DEBISI_DUSUK',
 'AML_UFLEME_DEBISI_YUKSEK': 'AML_UFLEME_DEBISI_YUKSEK',
 'AML_EMIS_DEBISI_YUKSEK': 'AML_EMIS_DEBISI_YUKSEK',
 'AML_EMIS_DEBISI_DUSUK': 'AML_EMIS_DEBISI_DUSUK',
 'AML_BASINC_TERS': 'AML_BASINC_TERS',
 'AML_BASINC_DUSUK': 'AML_BASINC_DUSUK',
 'AML_BASINC_YUKSEK': 'AML_BASINC_YUKSEK',
 'AML_NEM_YUKSEK': 'AML_NEM_YUKSEK',
 'AML_NEM_DUSUK': 'AML_NEM_DUSUK',
 'AML_SICAKLIK_UYARISI': 'AML_SICAKLIK_UYARISI',
 'AML_SICAKLIK_KRITIK': 'AML_SICAKLIK_KRITIK',
 'SALONU_KARSILAMIYOR': 'SALONU_KARSILAMIYOR',
 'SALON_DEBILERI_YETERSIZ': 'SALON_DEBILERI_YETERSIZ',
 'SALON_NEMI_TUTMUYOR': 'SALON_NEMI_TUTMUYOR',
 'AML_SUREKLI_BOS': 'AML_SUREKLI_BOS'}

# Ayar varsayılanları; lokasyonun kendi ayar dosyası önceliklidir
ESIKLER = {'TARGET_AIR_DT_AHU_COOL': 5.0,
 'TARGET_AIR_DT_AHU_HEAT': 10.0,
 'VALVE_THRESHOLD': 30.0,
 'TARGET_DT_CHILLER': 5.0,
 'TARGET_DT_COLLECTOR': 10.0,
 'TARGET_DT_HEAT_EXCHANGER': 10.0,
 'TARGET_DT_HEAT': 15.0,
 'TARGET_DT_DEFAULT': 5.0,
 'TOLERANCE_NORMAL': 5.0,
 'TOLERANCE_CRITICAL': 2.0,
 'SAT_COOLING_MIN': 15.0,
 'SAT_COOLING_MAX': 18.0,
 'SAT_HEATING_MIN': 27.0,
 'SAT_HEATING_MAX': 30.0,
 'SAT_TOLERANS': 3.0,
 'HIGH_VALVE_THRESHOLD': 90,
 'VALVE_SIMUL_THRESHOLD': 5,
 'APPROACH_MAX': 10.0,
 'CHILLER_BYPASS_DT': 1.0,
 'CHILLER_LOW_DT_THRESHOLD': 3.0,
 'COMFORT_DEPARTURE': 3.0,
 'COMFORT_CRITICAL_DEPARTURE': 6.0,
 'COMFORT_CAPACITY_VALVE': 90.0,
 'OAT_BIAS_MAX': 2.0,
 'PRESSURE_RUN_MIN_PA': 20.0,
 'PRESSURE_FAULT_MAX_PA': 1500.0,
 'SENSOR_VALID_MIN_C': 1.0,
 'SENSOR_VALID_MAX_C': 50.0,
 'EMIS_MAKUL_MIN_C': 10.0,
 'EMIS_MAKUL_MAX_C': 35.0,
 'TAKILI_OKUMA': 12,
 'DEBOUNCE_OKUMA': 2,
 'DUZELME_OKUMA': 3,
 'MANUAL_SUPPRESS_HOURS': 24,
 'SKIP_ESKALASYON_GUN': 2,
 'ANALIZ_PERIYOT_DK': 120,
 'AML_UFLEME_DEBI_MIN': 3000,
 'AML_UFLEME_DEBI_MAX': 3500,
 'AML_EMIS_DEBI_MIN': 1500,
 'AML_EMIS_DEBI_MAX': 2500,
 'AML_BASINC_MIN': 5,
 'AML_BASINC_MAX': 15,
 'AML_BASINC_SET_SAPMA': 5,
 'AML_SICAKLIK_UYARI': 1,
 'AML_SICAKLIK_KRITIK': 1.5,
 'AML_NEM_MIN': 30,
 'AML_NEM_MAX': 60,
 'AML_ONAY_OKUMA': 2,
 'AML_SET_BEKLEME_DK': 60,
 'AML_SUREKLI_BOS_GUN': 3}

# Ayarın izin verilen aralığı
ARALIKLAR = {'TARGET_AIR_DT_AHU_COOL': (4.0, 8.0),
 'TARGET_DT_CHILLER': (2.0, 7.0),
 'SAT_COOLING_MIN': (12.0, 17.0),
 'SAT_COOLING_MAX': (16.0, 20.0),
 'VALVE_SIMUL_THRESHOLD': (1.0, 20.0),
 'COMFORT_DEPARTURE': (1.0, 6.0),
 'OAT_BIAS_MAX': (0.0, 3.0),
 'PRESSURE_RUN_MIN_PA': (10.0, 100.0),
 'PRESSURE_FAULT_MAX_PA': (1000.0, 3000.0),
 'SENSOR_VALID_MIN_C': (0.5, 5.0),
 'SENSOR_VALID_MAX_C': (45.0, 60.0),
 'MANUAL_SUPPRESS_HOURS': (1.0, 72.0),
 'ANALIZ_PERIYOT_DK': (5.0, 240.0),
 'AML_UFLEME_DEBI_MIN': (500.0, 10000.0),
 'AML_UFLEME_DEBI_MAX': (500.0, 10000.0),
 'AML_EMIS_DEBI_MIN': (200.0, 10000.0),
 'AML_EMIS_DEBI_MAX': (200.0, 10000.0),
 'AML_BASINC_MIN': (1.0, 30.0),
 'AML_BASINC_MAX': (5.0, 60.0),
 'AML_BASINC_SET_SAPMA': (1.0, 20.0),
 'AML_SICAKLIK_UYARI': (0.5, 5.0),
 'AML_SICAKLIK_KRITIK': (0.5, 8.0),
 'AML_NEM_MIN': (10.0, 50.0),
 'AML_NEM_MAX': (40.0, 80.0),
 'AML_ONAY_OKUMA': (1.0, 10.0),
 'AML_SET_BEKLEME_DK': (0.0, 240.0),
 'AML_SUREKLI_BOS_GUN': (1.0, 30.0)}

# Ayar anahtarı → Türkçe ad
PARAMETRE_ADI = {'TARGET_AIR_DT_AHU_COOL': 'AHU_SOĞUTMA_HAVA_DT_HEDEFI',
 'TARGET_AIR_DT_AHU_HEAT': 'AHU_ISITMA_HAVA_DT_HEDEFI',
 'VALVE_THRESHOLD': 'VANA_ESIĞI',
 'TARGET_DT_CHILLER': 'CHILLER_HEDEF_DT',
 'TARGET_DT_COLLECTOR': 'KOLLEKTOR_HEDEF_DT',
 'TARGET_DT_HEAT_EXCHANGER': 'KAZAN_ESANJOR_HEDEF_DT',
 'TARGET_DT_HEAT': 'ISITMA_HEDEF_DT',
 'TARGET_DT_DEFAULT': 'DEFAULT_HEDEF_DT',
 'TOLERANCE_NORMAL': 'HEDEF_DT_TOLERANSI',
 'TOLERANCE_CRITICAL': 'HEDEF_DT_KRITIK_TOLERANSI',
 'SAT_COOLING_MIN': 'SOĞUTMA_MIN_UFLEME',
 'SAT_COOLING_MAX': 'SOĞUTMA_MAX_UFLEME',
 'SAT_HEATING_MIN': 'ISITMA_MIN_UFLEME',
 'SAT_HEATING_MAX': 'ISITMA_MAX_UFLEME',
 'SAT_TOLERANS': 'UFLEME_TOLERANS',
 'HIGH_VALVE_THRESHOLD': 'VANA_TAM_ACIK_ESIĞI',
 'VALVE_SIMUL_THRESHOLD': 'ES_ZAMANLI_VANA_ESIĞI',
 'APPROACH_MAX': 'YAKLASIM_MAX',
 'CHILLER_BYPASS_DT': 'CHILLER_BYPASS_DT',
 'CHILLER_LOW_DT_THRESHOLD': 'CHILLER_DUSUK_DT_ESIĞI',
 'COMFORT_DEPARTURE': 'KONFOR_SAPMA',
 'COMFORT_CRITICAL_DEPARTURE': 'KONFOR_KRITIK_SAPMA',
 'COMFORT_CAPACITY_VALVE': 'COMFORT_CAPACITY_VANA',
 'OAT_BIAS_MAX': 'DISHAVA_BIAS_MAX',
 'PRESSURE_RUN_MIN_PA': 'BASINC_RUN_MIN_PA',
 'PRESSURE_FAULT_MAX_PA': 'BASINC_FAULT_MAX_PA',
 'SENSOR_VALID_MIN_C': 'SENSOR_SINIR_MIN_C',
 'SENSOR_VALID_MAX_C': 'SENSOR_SINIR_MAX_C',
 'EMIS_MAKUL_MIN_C': 'EMIS_MAKUL_MIN_C',
 'EMIS_MAKUL_MAX_C': 'EMIS_MAKUL_MAX_C',
 'TAKILI_OKUMA': 'TAKILI_OKUMA',
 'DEBOUNCE_OKUMA': 'ARDISIK_OKUMA',
 'DUZELME_OKUMA': 'DUZELME_OKUMA',
 'MANUAL_SUPPRESS_HOURS': 'ELLE_SUSTURMA_SAATI',
 'SKIP_ESKALASYON_GUN': 'ANALIZ_DISI_ESKALASYON_GUN',
 'ANALIZ_PERIYOT_DK': 'ANALIZ_PERIYOT_DK',
 'AML_UFLEME_DEBI_MIN': 'AML_UFLEME_EN_AZ',
 'AML_UFLEME_DEBI_MAX': 'AML_UFLEME_EN_COK',
 'AML_EMIS_DEBI_MIN': 'AML_EMIS_EN_AZ',
 'AML_EMIS_DEBI_MAX': 'AML_EMIS_EN_COK',
 'AML_BASINC_MIN': 'AML_BASINC_EN_AZ',
 'AML_BASINC_MAX': 'AML_BASINC_EN_COK',
 'AML_BASINC_SET_SAPMA': 'AML_BASINC_SET_SAPMA',
 'AML_SICAKLIK_UYARI': 'AML_SICAKLIK_UYARI',
 'AML_SICAKLIK_KRITIK': 'AML_SICAKLIK_KRITIK',
 'AML_NEM_MIN': 'AML_NEM_EN_AZ',
 'AML_NEM_MAX': 'AML_NEM_EN_COK',
 'AML_ONAY_OKUMA': 'AML_ONAY_OKUMA',
 'AML_SET_BEKLEME_DK': 'AML_SET_BEKLEME_DK',
 'AML_SUREKLI_BOS_GUN': 'AML_SUREKLI_BOS_GUN'}

# Her lokasyonda aynı olan, Ayarlar ekranında bulunmayan sınırlar
SABIT = {'VANA_KAPALI': 0.5,
 'FIILEN_CALISMA_FARK': 2.0,
 'TERS_DT_SINIR': 2.0,
 'HAVA_DT_DUSUK': 3.0,
 'TALEP_MAHAL_FARK': 3.0,
 'TALEP_UFLEME_FARK': 5.0,
 'AHU_HEDEF_DT_MIN': 4.0,
 'AHU_HEDEF_DT_MAX': 8.0,
 'OAT_SERIN': 15.0,
 'OAT_SICAK': 25.0,
 'ESANJOR_ISITMA_HEDEF': 8.0,
 'MOD_VANA': 15.0,
 'MOD_UFLEME_FARK': 5.0,
 'MOD_OAT_ISITMA': 15.0,
 'MOD_OAT_SOGUTMA': 25.0,
 'SU_ISITMA_SINIRI': 30,
 'SU_SOGUTMA_SINIRI': 20,
 'MEVSIM_DIS_HAVA': 10.0,
 'MEVSIM_CHILLER_YUK': 80.0,
 'CIHAZ_CALISMA_DT': 0.5,
 'SICRAMA_ESIK_C': 15.0,
 'TAKILI_TOLERANS': 0.05,
 'TAKILI_EN_AZ_DK': 360,
 'SU_ISITMA_HEDEF': 60.0,
 'SU_SOGUTMA_HEDEF': 13.0,
 'SU_TOLERANS': 2.0,
 'ONERI_SOGUTMA_ADIM': 2.0,
 'ONERI_YAKLASIM': 7.0,
 'ONERI_ISITMA_ADIM': 3.0,
 'ONERI_ISITMA_SET_PAYI': 2.0,
 'SKOR_SAPMA_CARPANI': 2.0,
 'SKOR_SAPMA_TAVAN': 6.0,
 'SKOR_VANA_ESIK': 80.0,
 'SKOR_VANA_CARPANI': 1.2,
 'SKOR_UFLEME_EK': 2.0,
 'SKOR_UYARI_TAVAN': 6.9,
 'SKOR_NORMAL_TAVAN': 4.9,
 'SKOR_VERI_YOK_KRITIK': 7.5,
 'SKOR_EMIS_SUPHELI': 5.0,
 'TEKRAR_SKOR': 7.0,
 'TEKRAR_GUN': 5,
 'AML_SICAKLIK_OLASI_MIN': 10,
 'AML_SICAKLIK_OLASI_MAX': 40,
 'AML_NEM_OLASI_MIN': 5,
 'AML_NEM_OLASI_MAX': 99,
 'AML_DEBI_OLASI_MAX': 10000,
 'AML_BASINC_OLASI_MAX': 100}

# Aylık rapordaki tasarruf kuralları
TASARRUF = {'CHILLER_SET_LOW': {'etkin': True,
                     'ad': 'Chiller Set Sıcaklığı Düşük',
                     'onem': 'WARNING',
                     'kategori': 'Chiller',
                     'potansiyel': '3-5%',
                     'mesaj': 'Chiller set sıcaklığı geçen yıla göre düşürülmüş.\n'
                              'Geçen yıl: {prev_chiller_set:.1f}°C → Bu yıl: {cur_chiller_set:.1f}°C\n'
                              'Her 1°C düşüş yaklaşık %3-5 enerji artışına neden olur.\n'
                              "ÖNERİ: Konfor koşulları izin veriyorsa set sıcaklığını {prev_chiller_set:.1f}°C'ye "
                              'yükseltin.',
                     'sinir': {'SET_DUSUS': 0.3}},
 'MCC_SPIKE': {'etkin': True,
               'ad': 'MCC Tüketim Anomalisi',
               'onem': 'CRITICAL',
               'kategori': 'MCC',
               'potansiyel': '5-10%',
               'mesaj': 'MCC tüketiminde anormal artış tespit edildi!\n'
                        'Geçen yıl: {prev_mcc:,.0f} kWh → Bu yıl: {cur_mcc:,.0f} kWh ({change_pct:+.1f}%)\n'
                        'ÖNERİ: Mevsimsel setleri ve cihaz ayarlarını kontrol edin.\n'
                        'Olası sebepler: Cihaz ayarları ve setler değiştirilmiş veya manuel cihazlar olabilir.',
               'sinir': {'ARTIS_PCT': 50}},
 'SIMUL_HEAT_COOL': {'etkin': True,
                     'ad': 'Eş Zamanlı Isıtma-Soğutma',
                     'onem': 'WARNING',
                     'kategori': 'HVAC',
                     'potansiyel': '2-5%',
                     'mesaj': 'Aynı dönemde hem ısıtma hem soğutma tespit edildi!\n'
                              'Soğutma modu: %{cooling_pct:.0f} | Isıtma modu: %{heating_pct:.0f}\n'
                              'Bu durum enerji israfına yol açar.\n'
                              'ÖNERİ: Dead-band ayarlarını kontrol edin (min 2-3°C aralık bırakın).\n'
                              'Oda termostatlarını gözden geçirin.',
                     'sinir': {'MOD_PCT': 30}},
 'LOW_DELTA_T': {'etkin': True,
                 'ad': 'Düşük Su ΔT Değeri',
                 'onem': 'INFO',
                 'kategori': 'HVAC',
                 'potansiyel': '2-5%',
                 'mesaj': 'Ortalama Su ΔT değeri düşük: {avg_delta_t:.1f}°C\n'
                          'Hedef Su ΔT: 5-8°C (Soğutma) veya 8-12°C (Isıtma)\n'
                          'Düşük Su ΔT, pompanın verimsiz çalıştığını veya vana sorununu gösterir.\n'
                          'ÖNERİ: Pompa hızlarını ve vana açıklıklarını kontrol edin.',
                 'sinir': {'DT_SINIR': 3}},
 'HIGH_CRITICAL_COUNT': {'etkin': True,
                         'ad': 'Yüksek Kritik Sorun Sayısı',
                         'onem': 'CRITICAL',
                         'kategori': 'HVAC',
                         'potansiyel': '2-5%',
                         'mesaj': 'Bu ay günde ortalama {critical_count:.1f} kritik HVAC sorunu tespit edildi.\n'
                                  'Geçen yıla göre: {change_text}.\n'
                                  'ÖNERİ: Bakım planını gözden geçirin, arızalı ekipmanları tespit edin.',
                         'sinir': {'KRITIK_ADET': 10}},
 'TOTAL_CONSUMPTION_INCREASE': {'etkin': True,
                                'ad': 'Toplam Tüketim Artışı',
                                'onem': 'WARNING',
                                'kategori': 'Enerji',
                                'potansiyel': '10-15%',
                                'mesaj': 'Toplam hastane tüketimi geçen yıla göre arttı.\n'
                                         'Geçen yıl: {prev_total:,.0f} kWh → Bu yıl: {cur_total:,.0f} kWh '
                                         '({change_pct:+.1f}%)\n'
                                         'ÖNERİ: Tüketim artışının nedenini araştırın.\n'
                                         '- Yeni ekipman mı eklendi?\n'
                                         '- Çalışma saatleri mi uzadı?\n'
                                         '- Verimlilik kaybı mı var?',
                                'sinir': {'ARTIS_PCT': 10}},
 'CHILLER_HIGH_DELTA_LOW': {'etkin': True,
                            'ad': 'Chiller Tüketimi ↑ + Su ΔT ↓ = Pompa/Vana Sorunu',
                            'onem': 'CRITICAL',
                            'kategori': 'HVAC + Enerji',
                            'potansiyel': '10-20%',
                            'mesaj': 'Kritik Harmanlama Analizi: Chiller tüketimi yüksek ama Su ΔT düşük!\n'
                                     '🔹 Chiller Tüketimi: {chiller_consumption:,.0f} kWh (Geçen yıla göre '
                                     '+{chiller_change:.1f}%)\n'
                                     '🔹 Ortalama Su ΔT: {avg_delta_t:.1f}°C (Hedef: 5-8°C)\n'
                                     '\n'
                                     'Bu durum pompanın verimsiz çalıştığını veya vana sorununu gösterir.\n'
                                     'Chiller soğuk su üretiyor ama sistem bu kapasiteyi kullanamıyor!\n'
                                     '\n'
                                     'ÖNERİ:\n'
                                     '1. Pompa hızlarını kontrol edin (VFD ayarları)\n'
                                     '2. Vana açıklıklarını ve aktüatörleri kontrol edin\n'
                                     '3. Borularda tıkanıklık/kirlenme kontrolü yapın\n'
                                     '4. Basınç farkını ölçün\n'
                                     '5. Chiller rem seti kontrol edin',
                            'sinir': {'DT_SINIR': 4, 'ARTIS_PCT': 10}},
 'CHILLER_SET_VS_CONSUMPTION': {'etkin': True,
                                'ad': 'Chiller Set ↓ + Tüketim ↑ = Set Sıcaklığı Optimizasyonu',
                                'onem': 'WARNING',
                                'kategori': 'HVAC + Enerji',
                                'potansiyel': '5-10%',
                                'mesaj': 'Harmanlama Analizi: Chiller set sıcaklığı düşük, tüketim artmış!\n'
                                         '🔹 Chiller Set: {cur_chiller_set:.1f}°C (Geçen yıl: '
                                         '{prev_chiller_set:.1f}°C)\n'
                                         '🔹 Soğutma Tüketimi Değişimi: {consumption_change:+.1f}%\n'
                                         '\n'
                                         'Her 1°C düşüş yaklaşık %3-5 enerji artışına neden olur.\n'
                                         "Tahminî tasarruf: Set sıcaklığını {prev_chiller_set:.1f}°C'ye "
                                         'yükseltirseniz yıllık {estimated_savings:,.0f} kWh tasarruf!\n'
                                         '\n'
                                         'ÖNERİ:\n'
                                         '1. Konfor şikayetleri var mı kontrol edin\n'
                                         '2. Yoksa set sıcaklığını kademeli olarak yükseltin\n'
                                         '3. İç ortam sıcaklıklarını kontrol edin',
                                'sinir': {'SET_DUSUS': 0.3, 'ARTIS_PCT': 5, 'TASARRUF_PCT': 4}},
 'SIMUL_HEAT_COOL_HIGH_CONSUMPTION': {'etkin': True,
                                      'ad': 'Isıtma-Soğutma Eşzamanlı + Yüksek Tüketim = Dead-band Ayarı',
                                      'onem': 'CRITICAL',
                                      'kategori': 'HVAC + Enerji',
                                      'potansiyel': '15-25%',
                                      'mesaj': 'Kritik Harmanlama Analizi: Eşzamanlı ısıtma-soğutma + yüksek '
                                               'tüketim!\n'
                                               '🔹 Soğutma Modu: %{cooling_pct:.0f} | Isıtma Modu: '
                                               '%{heating_pct:.0f}\n'
                                               '🔹 Toplam Tüketim Değişimi: {consumption_change:+.1f}%\n'
                                               '🔹 Eşzamanlı gün sayısı: {simul_days} gün\n'
                                               '\n'
                                               'Aynı anda hem ısıtma hem soğutma yapılıyor ve tüketim artmış!\n'
                                               'Bu çok ciddi enerji israfı demektir.\n'
                                               '\n'
                                               'ÖNERİ:\n'
                                               '1. Dead-band ayarlarını kontrol edin (min 3°C aralık olmalı)\n'
                                               '2. Oda termostatlarını kalibre edin\n'
                                               '3. BMS set değerlerini gözden geçirin\n'
                                               '4. Mevsim geçişlerinde sistemi kontrol edin',
                                      'sinir': {'MOD_PCT': 30, 'ARTIS_PCT': 5}},
 'SAT_OPTIMIZATION': {'etkin': True,
                      'ad': 'Üfleme Sıcaklığı (SAT) Optimizasyonu',
                      'onem': 'WARNING',
                      'kategori': 'HVAC',
                      'potansiyel': '5-15%',
                      'mesaj': 'SAT Optimizasyon Fırsatı Tespit Edildi!\n'
                               'Günde ortalama {sat_issues:.0f} santralde SAT iyileştirmesi yapılabilir.\n'
                               'Bu santrallerde üfleme sıcaklığı set değerleri optimize edilerek:\n'
                               '1. Isıtmada/Soğutmada aşırı tüketim önlenebilir\n'
                               '2. Konfor artırılabilir\n'
                               '3. Enerji tasarrufu sağlanabilir\n'
                               '\n'
                               'ÖNERİ: HVAC Analiz sayfasındaki "Önerilen Üfleme" değerlerini uygulayın.\n'
                               'Potansiyel tasarruf: %5-15 (sistem verimliliğine bağlı)',
                      'sinir': {'SORUN_ADET': 5}},
 'CHILLER_SET_DYNAMIC': {'etkin': False,
                         'ad': 'Dinamik Chiller Set Optimizasyonu',
                         'onem': 'INFO',
                         'kategori': 'Chiller',
                         'potansiyel': '3-5%',
                         'mesaj': 'Dış Hava Bazlı Chiller Set Optimizasyonu!\n'
                                  '🌡️ Ortalama Dış Hava: {outdoor_temp:.1f}°C\n'
                                  '❄️ Mevcut Chiller Set: {chiller_set:.1f}°C\n'
                                  '✅ Önerilen Chiller Set: {recommended_set:.1f}°C{capacity_note}\n'
                                  '\n'
                                  "Dış hava sıcaklığına göre set sıcaklığını {recommended_set:.1f}°C'ye {action}.\n"
                                  'Her 1°C değişim yaklaşık %3-5 {benefit} sağlar.\n'
                                  '\n'
                                  '📊 Dış Hava - Set Sıcaklığı Tablosu:\n'
                                  '{tablo}\n'
                                  '\n'
                                  'ÖNERİ: Konfor şikayetlerini izleyerek kademeli geçiş yapın.',
                         'sinir': {'DIS_HAVA_1': 5,
                                   'DIS_HAVA_2': 15,
                                   'DIS_HAVA_3': 25,
                                   'SET_1': 8,
                                   'SET_2': 7.5,
                                   'SET_3': 7,
                                   'SET_4': 6.5,
                                   'TOLERANS': 0.5}},
 'VRF_BYPASS_DETECTED': {'etkin': True,
                         'ad': 'VRF/Split Merkezi Sistemi Bypass Ediyor',
                         'onem': 'CRITICAL',
                         'kategori': 'Enerji',
                         'potansiyel': '10-20%',
                         'mesaj': 'Kritik Enerji Kaçağı Tespit Edildi!\n'
                                  '📊 VRF/Split Tüketimi: {vrf_consumption:,.0f} kWh (Geçen yıla göre '
                                  '{vrf_change:+.1f}%)\n'
                                  '🏭 Chiller Tüketimi: {chiller_consumption:,.0f} kWh\n'
                                  '\n'
                                  'VRF/Split sistemler merkezi soğutmayı bypass ediyor olabilir!\n'
                                  'Bu durum hem enerji israfına hem de konfor dengesizliğine yol açar.\n'
                                  '\n'
                                  'ÖNERİ:\n'
                                  '1. Sahada açık kalan split klimaları tespit edin\n'
                                  '2. VRF/Split kullanım politikası belirleyin\n'
                                  '3. Merkezi sistem yeterliliğini kontrol edin',
                         'sinir': {'ARTIS_PCT': 15}},
 'FREE_COOLING_POTENTIAL': {'etkin': True,
                            'ad': 'Free Cooling Fırsatı',
                            'onem': 'WARNING',
                            'kategori': 'HVAC + Enerji',
                            'potansiyel': '10-15%',
                            'mesaj': 'Ücretsiz Soğutma Fırsatı Kaçırılıyor!\n'
                                     '🌡️ Ortalama Dış Hava: {outdoor_temp:.1f}°C\n'
                                     '❄️ Soğutma Modunda Santral: %{cooling_pct:.0f}\n'
                                     '\n'
                                     'Dış hava yeterince serin ama mekanik soğutma kullanılıyor!\n'
                                     "Free cooling ile Chiller'lar kapatılıp dış hava ile soğutma "
                                     'yapılabilir.(nem/entalpi koşulları uygunsa)\n'
                                     '\n'
                                     'ÖNERİ:\n'
                                     '1. Taze hava damperlerini kontrol edin\n'
                                     '2. Free cooling set noktalarını gözden geçirin\n'
                                     "3. Dış hava <15°C'de mekanik soğutmayı gözden geçirin\n"
                                     '4. Mevsimsel geçiş sistemini uygulayın',
                            'sinir': {'DIS_HAVA': 15, 'SOGUTMA_PCT': 30}},
 'EFFICIENCY_INDEX_DROP': {'etkin': True,
                           'ad': 'Beklenenin Üstünde Tüketim',
                           'onem': 'WARNING',
                           'kategori': 'Enerji',
                           'potansiyel': '5-10%',
                           'mesaj': '⚠️ Verimlilik Kaybı Tespit Edildi!\n'
                                    '\n'
                                    '📊 Karşılaştırma: Tüketim, aynı hava ve takvim koşulları için beklenenden '
                                    '%{index_change:.0f} daha fazla!\n'
                                    '(Gerçekleşen: {gerceklesen:,.0f} kWh | Beklenen: {beklenen:,.0f} kWh)\n'
                                    '\n'
                                    '🔍 OLASI SEBEPLER VE ÖNERİLER:\n'
                                    '{dynamic_advice}',
                           'sinir': {'ARTIS_PCT': 10, 'KRITIK_ADET': 5, 'SET_DUSUS': 0.5, 'TUKETIM_PCT': 15}},
 'MAS_IMBALANCE': {'etkin': True,
                   'ad': 'Merkez Santral Sıcaklık Dengesizliği',
                   'onem': 'INFO',
                   'kategori': 'HVAC',
                   'potansiyel': '1-3%',
                   'mesaj': 'Santral Sıcaklık Dengesizliği Tespit Edildi!\n'
                            '{hat_satirlari}\n'
                            '📏 Fark: {temp_diff:.1f}°C\n'
                            '\n'
                            'Santraller arasında dengesiz yük dağılımı var.\n'
                            'Bu, bir santralin fazla çalışmasına ve enerji israfına neden olur.\n'
                            '\n'
                            'ÖNERİ:\n'
                            '1. Yük dağılım ayarlarını kontrol edin\n'
                            '2. Boru hattı balansını gözden geçirin\n'
                            '3. Santral kapasitelerini eşitleyin',
                   'sinir': {'FARK': 5}},
 'WATER_CONSUMPTION_ANOMALY': {'etkin': True,
                               'ad': 'Su Tüketim Anomalisi',
                               'onem': 'CRITICAL',
                               'kategori': 'Enerji',
                               'potansiyel': '5-10%',
                               'mesaj': 'Su Tüketiminde Anormal Artış!\n'
                                        '💧 Su Tüketimi: {water_consumption:,.0f} m³ (Geçen yıla göre '
                                        '{water_change:+.1f}%)\n'
                                        '❄️ Soğutma Tüketimi Değişimi: {cooling_change:+.1f}%\n'
                                        '\n'
                                        'Su tüketimi artmış ama soğutma tüketimi aynı/azalmış!\n'
                                        'Bu soğutma kulesi verimsizliği veya su kaçağı olabilir.\n'
                                        '\n'
                                        'ÖNERİ:\n'
                                        '1. Kule local modda olabilir kontrol edin\n'
                                        '2. Su kaçağı tespiti yapın\n'
                                        '3. Kule pompalarını kontrol edin\n'
                                        '4. Bahçe sulama hatlarını kontrol edin',
                               'sinir': {'SU_ARTIS_PCT': 20, 'SOGUTMA_PCT': 5}},
 'MEVSIMSEL_CHILLER': {'etkin': True,
                       'ad': 'Mevsimsel Chiller Geçiş Uyarısı (KURAL 8)',
                       'onem': 'WARNING',
                       'kategori': 'Chiller',
                       'potansiyel': 'Orta',
                       'mesaj': 'Bu dönemde {gun} gün; dış hava <{dis_hava_sinir:g}°C iken Chiller >%{yuk_sinir:g} '
                                'kapasitede çalışmıştır. Free-Cooling potansiyelini artırın ve 2. Chiller devreye '
                                'alınmasını değerlendirin.',
                       'sinir': {'DIS_HAVA': 10, 'CHILLER_YUK': 80}},
 'CHILLER_SET_DIS_HAVA': {'etkin': True,
                          'ad': 'Chiller Set Sıcaklığı Optimizasyonu',
                          'onem': 'WARNING',
                          'kategori': 'Chiller',
                          'potansiyel': 'Orta',
                          'mesaj': 'Bu dönemde ortalama dış hava sıcaklığı {dis_hava:.1f}°C iken ortalama chiller '
                                   'set sıcaklığı {chiller_set:.1f}°C olarak uygulanmış. Dış hava aralığına göre '
                                   "önerilen set {onerilen_set:.1f}°C'dir (uygulanan değer {fark:.1f}°C {yon} "
                                   'girişli). Chiller set sıcaklığını önerilen değere ayarlayarak enerji '
                                   'verimliliğini artırabilirsiniz.',
                          'sinir': {'DIS_HAVA_1': 7,
                                    'DIS_HAVA_2': 23,
                                    'DIS_HAVA_3': 26,
                                    'SET_1': 8,
                                    'SET_2': 7.5,
                                    'SET_3': 7,
                                    'SET_4': 6.5,
                                    'FARK': 0.4,
                                    'KRITIK_FARK': 1}},
 'CHILLER_YUK_YUKSEK': {'etkin': True,
                        'ad': 'Chiller Yükü Yüksek',
                        'onem': 'WARNING',
                        'kategori': 'Chiller',
                        'potansiyel': 'Orta',
                        'mesaj': 'Chiller yükü {gun} gün %{yuk_sinir:g} sınırının üstüne çıktı (en yüksek '
                                 "%{en_yuksek:.0f}, {tarih}). Yüksek yükte chiller'ın verimi (COP) düşer.\n"
                                 'ÖNERİ: {oneri}',
                        'sinir': {'YUK_UST': 80, 'SURE_SAAT': 2}},
 'CHILLER_YUK_DUSUK': {'etkin': True,
                       'ad': 'Chiller Yükü Düşük',
                       'onem': 'WARNING',
                       'kategori': 'Chiller',
                       'potansiyel': 'Düşük',
                       'mesaj': 'En az {adet_sinir:g} chiller çalışırken yük {gun} gün %{yuk_sinir:g} sınırının '
                                "altında kaldı (en düşük %{en_dusuk:.0f}, {tarih}). Yük birden çok chiller'a "
                                'bölününce verim (COP) düşer, pompalar boşuna çalışır.\n'
                                'ÖNERİ: {oneri}',
                       'sinir': {'YUK_ALT': 40, 'CHILLER_ADET': 2, 'SURE_SAAT': 2}}}

# Aylık rapordaki alışkanlık bulguları (tasarruf/aliskanlik.py, gun_ici.py)
ALISKANLIK = {'HAFTA_SONU_ISITMA': {'etkin': True,
                       'ad': '{gun} günleri kazan gazı hafta içinden yüksek',
                       'oneri': '{gun} ısıtma düzenini (poliklinik ve idari katların set/saatleri, kazan sıralaması) '
                                'gözden geçirin. Fark kısmen iç ısı kazancının (insan, cihaz) düşmesinden de '
                                'olabilir.',
                       'sinir': {'ISITMA_HAVA_UST': 16,
                                 'HAVA_PAYI': 1.5,
                                 'GUN_UZAKLIGI': 45,
                                 'EN_AZ_ESLESME': 3,
                                 'EN_AZ_GUN': 6,
                                 'FARK_PCT': 5,
                                 'TUTARLI_GUN_PCT': 60}},
 'SET_DIS_HAVA': {'etkin': True,
                  'ad': 'Chiller seti dış havaya göre değişmiyor',
                  'oneri': 'Dış hava 18 °C altındayken seti 1 °C yükseltmeyi değerlendirin (nem ve ameliyathane '
                           'koşulları izin veriyorsa; oto-set ayarlarıyla birlikte).',
                  'sinir': {'BANT_EN_AZ_GUN': 10, 'SET_FARKI': 1, 'SERIN_SET_UST': 7.5, 'SET_ETKISI_PCT': 2.5}},
 'ES_ZAMANLI_ISITMA_SOGUTMA': {'etkin': True,
                               'ad': 'Aynı gün hem ısıtma hem soğutma yüksek',
                               'oneri': 'Ara mevsimde santrallerde ısıtma ve soğutma vanalarının aynı anda açık olup '
                                        'olmadığı santral (AHU) okumalarıyla doğrulanmalı. Doğrulanmadan tasarruf '
                                        'hesaplanmaz.',
                               'oneri_santral': 'Çakışma görülen günlerde şu santrallerin vana sıralamasını ve set '
                                                'değerlerini kontrol edin: {santraller}.',
                               'sinir': {'KIS_HAVA': 10,
                                         'EN_AZ_KIS_GUN': 20,
                                         'GAZ_PCT': 30,
                                         'SOGUTMA_KAT': 1.5,
                                         'EN_AZ_GUN': 10,
                                         'SANTRAL_VERI_GUN': 5}},
 'VANA_CAKISMASI': {'etkin': True,
                    'ad': 'Aynı santralde ısıtma ve soğutma vanası birlikte açık',
                    'oneri': 'Bu santrallerde vana sıralamasını (ısıtma ve soğutma arasında ölü bant), set '
                             'değerlerini ve vana/aktüatör arızasını kontrol edin. Ameliyathane veya nem kontrollü '
                             "santrallerde soğutup yeniden ısıtma bilinçli olabilir; bunlar için 'uygulanamaz' "
                             'seçin.',
                    'sinir': {'VANA_ACIK': 10, 'GUNLUK_SAAT': 1, 'EN_AZ_OKUMA': 2, 'GUN_PCT': 30}},
 'GECE_SUREKLI_CALISMA': {'etkin': True,
                          'ad': 'Santraller gece de sürekli çalışıyor',
                          'oneri': '7/24 hizmet vermeyen alanlara (poliklinik, idari, eğitim) bakan santraller için '
                                   'gece ve hafta sonu çalışma programı ya da düşük devir tanımlayın. Yoğun bakım, '
                                   "ameliyathane, acil gibi alanlar için 'uygulanamaz' seçin.",
                          'sinir': {'GECE_BASLANGIC': 22, 'GECE_BITIS': 6, 'OKUMA_PCT': 90, 'GUN_PCT': 80}},
 'SU_ARTISI': {'etkin': True,
               'ad': 'Su tüketimi {gun} günlerinde arttı',
               'oneri': 'Kaçak, soğutma kulesi blöf ayarı ve sulama programını kontrol edin.',
               'sinir': {'ARTIS_PCT': 15, 'OLAGAN_KAT': 1.5, 'ONCE_EN_AZ_GUN': 20, 'AY_EN_AZ_GUN': 3}}}

# Alışkanlık bulgularının veri yeterliliği, öğrenme ve ölçüm sınırları
ALISKANLIK_ORTAK = {'ORTAK': {'PENCERE_AY': 12,
           'EN_AZ_GUN': 60,
           'DOLULUK_PCT': 70,
           'DONMUS_SAYAC_GUN': 5,
           'KIRILMA_PCT': 25,
           'SOGUTMA_TABANI': 18,
           'SANTRAL_EN_AZ_GUN': 5},
 'OGRENME': {'YUKSEK_GUVEN_PCT': 65,
             'DUSUK_GUVEN_PCT': 35,
             'DUSUK_EN_AZ_BASARISIZ': 2,
             'SUSTUR_GUVEN_PCT': 25,
             'SUSTUR_EN_AZ_BASARISIZ': 3,
             'SINIR_ARTIS_KATI': 1.25,
             'EN_FAZLA_KAT': 3,
             'EN_FAZLA_BULGU': 5,
             'RED_SUSTURMA_GUN': 182,
             'AYNI_NEDEN_RED_GUN': 365,
             'YENIDEN_SORMA_GUN': 182},
 'OLCUM': {'OLCUM_GUN': 28,
           'GECERLI_GUN_PCT': 80,
           'EN_AZ_GECMIS_GUN': 365,
           'YEREL_GUN': 56,
           'DENEME_SAYISI': 6,
           'HATA_KATI': 2.5,
           'HATA_PAYI_ALT_PCT': 2,
           'HATA_PAYI_UST_PCT': 50,
           'KOJEN_DEGISIM_PCT': 30,
           'SANTRAL_OLCUM_GUN': 14,
           'SANTRAL_EN_AZ_GUN': 7,
           'SANTRAL_AZALMA_PCT': 50}}

# Veri girişi uyarıları (app_portal.py) ve veri toplama alarmları (veri_alarm.py)
VERI_UYARI = {'GUNLUK_ARTIS_KRITIK': {'etkin': True,
                         'ad': 'Dünküne göre kritik artış',
                         'mesaj': '⚠️ KRİTİK: {olcum} dünkü değere göre %{degisim:.1f} arttı!\n'
                                  'Dün: {eski:,.0f} → Bugün: {yeni:,.0f}\n'
                                  'Olası nedenler:\n'
                                  '  • Değer yanlış girilmiş olabilir\n'
                                  '  • Sahada unutulmuş/açık kalan cihaz olabilir\n'
                                  '  • Anormal operasyon durumu olabilir',
                         'onem': 'CRITICAL',
                         'sinir': {'ARTIS_PCT': 25}},
 'GUNLUK_ARTIS_UYARI': {'etkin': True,
                        'ad': 'Dünküne göre artış',
                        'mesaj': '⚡ UYARI: {olcum} dünkü değere göre %{degisim:.1f} arttı.\n'
                                 'Dün: {eski:,.0f} → Bugün: {yeni:,.0f}\n'
                                 'Lütfen değeri kontrol edin.',
                        'onem': 'WARNING',
                        'sinir': {'ARTIS_PCT': 15}},
 'GUNLUK_DUSUS': {'etkin': True,
                  'ad': 'Dünküne göre düşüş',
                  'mesaj': '📉 {olcum} dünkü değere göre %{degisim:.1f} düştü.',
                  'onem': 'INFO',
                  'sinir': {'DUSUS_PCT': 25}},
 'GECEN_YIL_ARTIS': {'etkin': True,
                     'ad': 'Geçen yılın aynı gününe göre artış',
                     'mesaj': '📊 BİLGİ: {olcum} geçen yıl aynı güne göre %{degisim:.1f} arttı.\n'
                              'Geçen yıl: {eski:,.0f} → Bu yıl: {yeni:,.0f}',
                     'onem': 'INFO',
                     'sinir': {'ARTIS_PCT': 20}},
 'SAYAC_BAGLANTI': {'etkin': True,
                    'ad': 'Sayaç okunamadı',
                    'mesaj': '{grup} bağlantı hatası: {cihazlar}',
                    'onem': 'CIHAZ',
                    'sinir': {}},
 'SAYAC_VERI_YOK': {'etkin': True,
                    'ad': 'Sayaç okundu, günlük tüketim hesaplanamadı',
                    'mesaj': '{grup} günlük verisi boş: {cihazlar}',
                    'onem': 'CIHAZ',
                    'sinir': {}},
 'BACNET_BAYAT': {'etkin': True,
                  'ad': 'BACnet günlük okuması yapılmıyor',
                  'mesaj': 'BACnet günlük okuması yapılmıyor (son okuma: {son_okuma}) — dış hava, chiller ve kazan '
                           'değerleri güncellenmiyor',
                  'onem': 'CRITICAL',
                  'sinir': {'SAAT': 26}},
 'DONMUS_DEGER': {'etkin': True,
                  'ad': 'BACnet değeri donmuş',
                  'mesaj': 'BACnet değerleri donmuş: {nokta} {gun} gündür {deger}',
                  'onem': 'WARNING',
                  'sinir': {'GUN': 4}},
 'SENSOR_SICAKLIK': {'etkin': True,
                     'ad': 'Dış hava sıcaklık sensörü tutarsız',
                     'mesaj': 'Dış hava sensörü internetteki hava ile {tutmayan}/{gun} gün tutmuyor (son: {son})',
                     'onem': 'WARNING',
                     'sinir': {'GUN': 5, 'TUTMAYAN_GUN': 3, 'PAY': 4}},
 'SENSOR_NEM': {'etkin': True,
                'ad': 'Dış hava nem sensörü tutarsız',
                'mesaj': 'Dış hava nem sensörü internetteki nem ile {tutmayan}/{gun} gün tutmuyor (son: {son})',
                'onem': 'WARNING',
                'sinir': {'GUN': 5, 'TUTMAYAN_GUN': 3, 'PAY': 30}}}

# Santral ve chiller özel kurallarının koşulları (kosul_motoru.py); sıraya göre ilk tutan kazanır
KOSUL_TABLOSU = {'10': {'kural': 'SIMUL_HEAT_COOL',
        'ekipman': 'AHU',
        'mod': 'Tümü',
        'eylem': 'KRİTİK: Isıtma ve Soğutma Aynı Anda Açık',
        'neden': 'Soğutma ({sogutma_vanasi:.0f}%) ve ısıtma ({isitma_vanasi:.0f}%) vanaları aynı anda açık (Eşik: '
                 '%{VALVE_SIMUL_THRESHOLD:g})',
        'kosullar': [['sogutma_vanasi', '>=', 'VALVE_SIMUL_THRESHOLD'],
                     ['isitma_vanasi', '>=', 'VALVE_SIMUL_THRESHOLD']]},
 '20': {'kural': 'COOL_EFF_LOW',
        'ekipman': 'AHU',
        'mod': 'Soğutma',
        'eylem': 'KRİTİK: Soğutma Etkisi Düşük (Üfleme Sıcak)',
        'neden': 'Cool valve yüksek (%{sogutma_vanasi:.0f}) ama üfleme {serpantin_cikisi:.1f}°C. Giren su '
                 '{su_girisi:.1f}°C → Approach {yaklasim:.1f}°C (limit ~{APPROACH_MAX:.1f}°C). Setpoint zinciri: AHU '
                 'SAT setpoint ↓ → Kolektör/Transfer gidiş seti ↓ → Chiller seti ↓.',
        'kosullar': [['ufleme_guvenilir', '=', 1.0],
                     ['sogutma_vanasi', '>=', 'HIGH_VALVE_THRESHOLD'],
                     ['yaklasim', '>', 'APPROACH_MAX']]},
 '30': {'kural': 'AIR_DT_LOW_COOL',
        'ekipman': 'AHU',
        'mod': 'Soğutma',
        'eylem': 'UYARI: Soğutma Etkisi Zayıf (Hava ΔT düşük)',
        'neden': 'Cool valve yüksek (%{sogutma_vanasi:.0f}) ama hava ΔT düşük ({hava_dt:.1f}°C). Return {emis:.1f}°C '
                 '→ Supply {serpantin_cikisi:.1f}°C. Önce AHU SAT setpoint ve sensörleri doğrula; sonra su tarafı '
                 'setpoint zincirini kontrol et.',
        'kosullar': [['ufleme_guvenilir', '=', 1.0],
                     ['emis_guvenilir', '=', 1.0],
                     ['sogutma_vanasi', '>=', 'HIGH_VALVE_THRESHOLD'],
                     ['hava_dt', '<', 'HAVA_DT_DUSUK'],
                     ['serpantin_cikisi', 'dolu', ''],
                     ['emis', 'dolu', '']]},
 '40': {'kural': 'HEAT_EFF_LOW',
        'ekipman': 'AHU',
        'mod': 'Isıtma',
        'eylem': 'KRİTİK: Isıtma Etkisi Düşük (Üfleme Soğuk)',
        'neden': 'Heat valve yüksek (%{isitma_vanasi:.0f}) ama üfleme {serpantin_cikisi:.1f}°C '
                 '(<{ufleme_isitma_alt_siniri:g}°C = alt sınır {ufleme_isitma_siniri:g}°C − tolerans). Setpoint '
                 'zinciri: AHU SAT setpoint ↑ → Kolektör/Transfer gidiş seti ↑ → Kazan seti ↑.',
        'kosullar': [['ufleme_guvenilir', '=', 1.0],
                     ['emis_inandirici', '=', 1.0],
                     ['isitma_vanasi', '>=', 'HIGH_VALVE_THRESHOLD'],
                     ['serpantin_cikisi', '<', 'ufleme_isitma_alt_siniri']]},
 '50': {'kural': 'CHILLER_BYPASS',
        'ekipman': 'Chiller',
        'mod': 'Tümü',
        'eylem': 'KRİTİK: Chiller Bypass / Arıza',
        'neden': 'ΔT çok düşük ({su_dt:.1f}°C). Bypass açık veya kompresör yük almıyor.',
        'kosullar': [['su_dt', '<', 'CHILLER_BYPASS_DT']]},
 '60': {'kural': 'CHILLER_LOW_DT',
        'ekipman': 'Chiller',
        'mod': 'Tümü',
        'eylem': 'Düşük ΔT Sendromu (Chiller)',
        'neden': 'Chiller ΔT düşük ({su_dt:.1f}°C). Hedef ~{TARGET_DT_CHILLER:.1f}°C.',
        'kosullar': [['su_dt', '<', 'CHILLER_LOW_DT_THRESHOLD']]},
 '70': {'kural': 'COMFORT_CAPACITY_FAULT',
        'ekipman': 'AHU',
        'mod': 'Tümü',
        'eylem': 'UYARI: Konfor Sağlanamıyor — Kapasite Yetersiz',
        'neden': 'Oda-Setpoint sapması {sapma:.1f}°C, vana %{mod_vanasi:.0f} (tam açık). Santral kapasitesi '
                 'yetmiyor.',
        'kosullar': [['sapma', '>', 'COMFORT_CRITICAL_DEPARTURE'],
                     ['calisiyor', '=', 1.0],
                     ['mod_vanasi', '>=', 'COMFORT_CAPACITY_VALVE']]},
 '80': {'kural': 'COMFORT_CONTROL_FAULT',
        'ekipman': 'AHU',
        'mod': 'Tümü',
        'eylem': 'UYARI: Konfor Sağlanamıyor — Kontrol/Set Sorunu',
        'neden': 'Oda-Setpoint sapması {sapma:.1f}°C ama vana yalnız %{mod_vanasi:.0f}. Kontrol döngüsü/set/vana '
                 'aktüatörü kontrol edilmeli.',
        'kosullar': [['sapma', '>', 'COMFORT_CRITICAL_DEPARTURE'], ['calisiyor', '=', 1.0]]},
 '90': {'kural': 'TALEP_DISI',
        'ekipman': 'AHU',
        'mod': 'Tümü',
        'eylem': 'UYARI: Gereksiz Soğutma — Mahal Setin Altında',
        'neden': 'Mahal {mahal:.1f}°C, set {set:.1f}°C ama soğutma vanası %{sogutma_vanasi:.0f} açık, üfleme '
                 '{ufleme:.1f}°C. Nem alma için değilse set ve vana kumandası kontrol edilmeli.',
        'kosullar': [['ufleme_guvenilir', '=', 1.0],
                     ['calisiyor', '=', 1.0],
                     ['sogutma_vanasi', '>=', 'VALVE_THRESHOLD'],
                     ['mahal', '<=', 'set - TALEP_MAHAL_FARK'],
                     ['ufleme', '<', 'mahal - TALEP_UFLEME_FARK']]},
 '100': {'kural': 'TALEP_DISI',
         'ekipman': 'AHU',
         'mod': 'Tümü',
         'eylem': 'UYARI: Gereksiz Isıtma — Mahal Setin Üstünde',
         'neden': 'Mahal {mahal:.1f}°C, set {set:.1f}°C ama ısıtma vanası %{isitma_vanasi:.0f} açık, üfleme '
                  '{ufleme:.1f}°C. Set ve vana kumandası kontrol edilmeli.',
         'kosullar': [['ufleme_guvenilir', '=', 1.0],
                      ['calisiyor', '=', 1.0],
                      ['isitma_vanasi', '>=', 'VALVE_SIMUL_THRESHOLD'],
                      ['mahal', '>=', 'set + TALEP_MAHAL_FARK'],
                      ['ufleme', '>', 'mahal + TALEP_UFLEME_FARK']]},
 '110': {'kural': 'COMFORT_OVERRIDE',
         'ekipman': 'AHU',
         'mod': 'Tümü',
         'eylem': 'Önce Konforu Sağlayın',
         'neden': 'Oda-Setpoint sapması yüksek ({sapma:.1f}°C). ΔT optimizasyonu ertelendi.',
         'kosullar': [['sapma', '>', 'COMFORT_DEPARTURE']]}}

# Koşul metinleri; program okumaz, Excel'de koşul değişince fark edilsin diye durur
KOSULLAR = {'Kurallar': {'SIMUL_HEAT_COOL': 'Isıtma ve soğutma vanası aynı anda ≥ %5',
              'FAN_BASMIYOR': 'Start AÇIK, kanal basıncı 0–20 Pa arası (2 ardışık okuma)',
              'NOT_COOLING': "Soğutmada vana ≥ %90, SAT > 18 + 3 °C ve üfleme emişten 2 °C'den fazla soğuk değil "
                             '(santrale özel üst sınır varsa o kullanılır)',
              'NOT_HEATING': "Isıtmada vana ≥ %90, SAT < 27 − 3 °C ve üfleme emişten 2 °C'den fazla sıcak değil "
                             '(santrale özel alt sınır varsa o kullanılır)',
              'CHILLER_BYPASS': "Chiller su ΔT'si < 1 °C",
              'TERS_DT': 'Soğutmada vana açıkken hava ΔT < −1 °C (üfleme emişten sıcak). Nedeni iki vananın birlikte '
                         'açık olması ya da gereksiz ısıtmaysa satırda o kural yazar',
              'SEASONAL_CHILLER_TRANSITION': 'Dış hava < 10 °C iken chiller yükü > %80. Otomatik analizde çalışan '
                                             'chillerların ortalama yükü, elle analizde girilen yük kullanılır',
              'COMFORT_CAPACITY_FAULT': 'Çalışan santralde mahal-set sapması > 6 °C ve vana ≥ %90',
              'COMFORT_CONTROL_FAULT': 'Çalışan santralde mahal-set sapması > 6 °C ve vana < %90',
              'COOL_EFF_LOW': 'Soğutma vanası ≥ %90 ve approach (SAT − su girişi) > 10 °C',
              'HEAT_EFF_LOW': 'Isıtma vanası ≥ %90 ve SAT < santral ısıtma sınırı (yoksa 27) − 3 = 24 °C',
              'LOKAL_CALISMA': 'Start KAPALI ama kanal basıncı > 20 Pa. Santral yine analiz edilir; daha ağır bulgu '
                               'varsa satırda o kural yazar, lokal çalışma nedene eklenir',
              'CHILLER_LOW_DT': "Chiller su ΔT'si 1–3 °C arasında",
              'HIGH_DT': "AHU hava ΔT'si > hedef + 5 °C. Skor sapmayla yükselse de önem Uyarı kalır",
              'MISSING_DATA': 'ΔT hesaplanamıyor: santralde üfleme ve emiş, merkezi ekipmanda su sıcaklıkları yok '
                              '(cihaz çalışıyorsa KRİTİK, skor 7,5)',
              'SAT_HIGH': 'Isıtmada vana ≥ %30 ve SAT > 33 °C (30 + 3)',
              'SAT_LOW': 'Soğutmada vana ≥ %30 ve SAT < 12 °C (15 − 3)',
              'SAT_WARNING': 'a) Vana %30–%89 iken üfleme santralin çalışma aralığının dışında: soğutmada > 30 °C '
                             '(27 + 3), ısıtmada < 12 °C (15 − 3). Bu aralıktaki üfleme kısmi yük sayılır, uyarı '
                             'verilmez\n'
                             'b) Vana ≥ %90, santral ısıtıyor/soğutuyor ama SAT hedefe ulaşmıyor\n'
                             'c) Mahal setten ≥ 2 °C uzak ama iki vana da kapalı\n'
                             'd) Mahal ısıtma isterken üfleme mahalden soğuk',
              'TALEP_DISI': "a) Mahal setin en az 0,5 °C altında, soğutma vanası ≥ %30 ve üfleme mahalden 2 °C'den "
                            'fazla soğuk\n'
                            "b) Mahal setin en az 0,5 °C üstünde, ısıtma vanası ≥ %5 ve üfleme mahalden 2 °C'den "
                            'fazla sıcak',
              'AMBIGUOUS': 'AUTO modda ısıtma ve soğutma vanası ikisi de ≥ %15. Bu durumda satırda '
                           'ES_ZAMANLI_VANA_ORANI yazar (eşiği daha düşük)',
              'AIR_DT_LOW_COOL': 'Soğutma vanası ≥ %90 ama hava ΔT < 3 °C',
              'TAKILI_SENSOR': '12 ardışık okuma ve en az 6 saat ±0,05 °C içinde sabit. Sonuç satırında kural olarak '
                               'çıkmaz; bakım kartına otomatik işaret düşer',
              'COMFORT_OVERRIDE': 'Mahal-set sapması > 3 °C',
              'LOW_DT': "AHU hava ΔT'si < hedef − 5 °C ve ilgili vana ≥ %30",
              'BAND_HIGH': "Chiller / kazan / kollektör: su ΔT'si > hedef + 5 °C. Sapma payı tavana ulaştığı için "
                           'satırda skor 6 görünür',
              'BAND_LOW': "Chiller / kazan / kollektör: su ΔT'si < hedef − 5 °C. Sapma payı tavana ulaştığı için "
                          'satırda skor 6 görünür',
              'SENSOR_FAULT': 'Sistem bakım kartında üfleme/emiş sensörünü arızalı işaretlemiş (skor 3) ya da emiş '
                              "10–35 °C dışında ve setten 6 °C'den fazla uzak (skor 5)",
              'SKIP_SENSOR_ARIZA': "Üfleme / emiş < 1 °C veya > 50 °C ya da bir önceki okumaya göre 15 °C'den fazla "
                                   'sıçrama (2 ardışık okuma)',
              'SKIP_BASINC_SENSOR_ARIZA': 'Kanal basıncı ≤ 0 Pa veya > 1500 Pa (2 ardışık okuma)',
              'SKIP_VERI_YOK': 'Start AÇIK ama basınç okunamadı ya da emiş geldiği hâlde üfleme sıcaklığı okunamadı',
              'NORMAL': "AHU hava ΔT'si hedef ± 5 °C içinde; vana < %30 iken düşük ΔT (kısmi yük); mahal setteyken "
                        'yalnız taze havanın ılıtılması',
              'IN_BAND': "Chiller / kazan / kollektör su ΔT'si hedef ± 5 °C içinde",
              'STANDBY': 'İki vana da kapalı (< %0,5) ve mahal sete yakın; mod OFF; ya da ön kontrol sonucu ardışık '
                         'okumayla teyit bekliyor',
              'MAINTENANCE': 'Personel bakım kartında en az bir bileşeni ARIZALI / BAKIMDA seçmiş',
              'SKIP_STOP': 'Start KAPALI ve kanal basıncı ≤ 20 Pa',
              'AML_VERI_HATASI': 'Tanımlı bir salon noktası okunamıyor (tek okuma yeter)',
              'AML_SENSOR_ARIZALI': 'Değer olamayacak kadar düşük / yüksek (sıcaklık 10–40 °C, nem %5–99, debi '
                                    '0–10.000 m³/h, basınç ±100 Pa dışı) ya da 12 okuma ve en az 6 saat hiç '
                                    'değişmedi',
              'AML_UFLEME_DEBISI_DUSUK': 'Pozitif sette: üfleme debisi salonun kendi sınırının altında (genel 3000 '
                                         'm³/h), 2 okuma üst üste',
              'AML_UFLEME_DEBISI_YUKSEK': 'Pozitif sette: üfleme debisi salonun kendi sınırının üstünde (genel 3500 '
                                          'm³/h), 2 okuma üst üste',
              'AML_EMIS_DEBISI_YUKSEK': 'Pozitif sette: emiş debisi salonun kendi sınırının üstünde (genel 2500 '
                                        'm³/h), 2 okuma üst üste',
              'AML_EMIS_DEBISI_DUSUK': 'Pozitif sette: emiş debisi salonun kendi sınırının altında (genel 1500 '
                                       'm³/h), 2 okuma üst üste',
              'AML_BASINC_TERS': 'Pozitif sette fark basınç ≤ 0 Pa, negatif sette ≥ 0 Pa, 2 okuma üst üste',
              'AML_BASINC_DUSUK': "Pozitif sette < 5 Pa; negatif sette setten 5 Pa'dan fazla zayıf (set −10 iken > "
                                  '−5 Pa), 2 okuma üst üste',
              'AML_BASINC_YUKSEK': "Pozitif sette > 15 Pa; negatif sette setten 5 Pa'dan fazla güçlü (set −10 iken < "
                                   '−15 Pa), 2 okuma üst üste',
              'AML_NEM_YUKSEK': 'Nem > %60, 2 okuma üst üste',
              'AML_NEM_DUSUK': 'Nem < %30, 2 okuma üst üste',
              'AML_SICAKLIK_UYARISI': '|salon sıcaklığı − set| ≥ 1 °C, 2 okuma üst üste, set değişeli ya da salon '
                                      'kullanıma geçeli 60 dakika geçmiş',
              'AML_SICAKLIK_KRITIK': '|salon sıcaklığı − set| ≥ 1,5 °C, 2 okuma üst üste, set değişeli ya da salon '
                                     'kullanıma geçeli 60 dakika geçmiş',
              'SALONU_KARSILAMIYOR': 'Salon setten sıcak ve: santralin dolu salonlarının hepsi sıcak ya da debi en '
                                     'çok değere çıksa da set tutmuyor (Ek Kontroller → Kaynak ayrımı)',
              'SALON_DEBILERI_YETERSIZ': 'Aynı santralin pozitif setli ve dolu salonlarının (en az 2) hepsinde '
                                         'Üfleme Debisi Düşük',
              'SALON_NEMI_TUTMUYOR': 'Aynı santralin dolu salonlarının (en az 2) hepsinde nem aynı yönde sınır '
                                     'dışında',
              'AML_SUREKLI_BOS': 'Salon 3 gün aralıksız boş görünüyor'},
 'Hedef ΔT': {'AHU — soğutma (hava)': 'Dinamik: emiş − 16,5 (4–8 °C bandı); emiş yoksa 5 °C; dış havaya göre en çok '
                                      '±2 °C',
              'AHU — ısıtma (hava)': '10 °C',
              'Chiller': '5 °C',
              'Kollektör': '10 °C (KOLLEKTOR_HEDEF_DT). Elle yüklenen dosyada ısıtma modu yazılırsa 15 °C '
                           '(ISITMA_HEDEF_DT)',
              'Kazan': '10 °C (KAZAN_ESANJOR_HEDEF_DT). Elle yüklenen dosyada tipi "Kazan" yazılırsa \'Diğer\' '
                       'sayılır: ısıtmada 15 °C (ISITMA_HEDEF_DT), değilse 5 °C (DEFAULT_HEDEF_DT)',
              'Eşanjör': '10 °C (KAZAN_ESANJOR_HEDEF_DT). Elle yüklenen dosyada ısıtma modu yazılırsa 8 °C '
                         '(ESANJOR_ISITMA_HEDEF, Sabit Sınırlar)',
              'Diğer': '5 °C (DEFAULT_HEDEF_DT)',
              'FCU': 'Analiz edilmez (16.12.2026)'},
 'Ek Kontroller': {'Üfleme Ayarlar aralığının dışında': 'Yalnız AHU. Üfleme, o moddaki ayarlı aralığın (± '
                                                        'UFLEME_TOLERANS) dışındaysa yazar. Vana kısıksa, kısmi '
                                                        'yükte, veri/sensör sorununda ve duran santralde bakılmaz',
                   'Su sıcaklığı hedeften uzak': 'Yalnız AHU. Açık olan vananın giriş suyu SU_ISITMA_HEDEF / '
                                                 "SU_SOGUTMA_HEDEF değerinden SU_TOLERANS'tan fazla sapıyorsa yazar",
                   'Çalışma modu nasıl bulunur': 'Sırayla: 1) BMS modu ya da dosyadaki Mode ısıtma/soğutma ise o '
                                                 '(vanası olmayan santral AUTO sayılır; kollektör, eşanjör ve '
                                                 "chiller'de yazılan mod kullanılır)  1b) AUTO'da santral dışı su "
                                                 'ekipmanı: su ≥ SU_ISITMA_SINIRI ısıtma, iki su da ≤ '
                                                 'SU_SOGUTMA_SINIRI soğutma (kollektör ve kazan kendi ΔT hedefini '
                                                 "kullanır)  2) AUTO'da iki vana da ≥ MOD_VANA → belirsiz  3) bir "
                                                 'vana tam açık → o vana  4) mahal-set farkı ≥ TALEP_MAHAL_FARK → '
                                                 'mahal sıcaksa soğutma, soğuksa ısıtma  5) açık olan vana  6) '
                                                 'üfleme-emiş farkı > MOD_UFLEME_FARK  7) dış hava (MOD_OAT_ISITMA / '
                                                 'MOD_OAT_SOGUTMA). Hiçbiri olmazsa üfleme kontrolü yapılmaz',
                   'Santralde hangi kural yazılır': '1) Bakım kartı  2) Ön kontrol: kapalı, fan, basınç, sensör, '
                                                    'veri yok  3) Veri eksik / inandırıcı olmayan emiş  4) Vana '
                                                    'kapalı / bekleme  5) ΔT kuralları (TERS_ΔT, DUSUK_ΔT, '
                                                    "YUKSEK_ΔT)  6) Üfleme kuralları ΔT'nin yerine geçer; TERS_ΔT "
                                                    'yalnız KRİTİK üfleme kuralına yer verir  7) Özel kurallar '
                                                    "'Koşullar' sayfasındaki sırayla denenir, ilk tutan yazılır "
                                                    '(bugün: ES_ZAMANLI_VANA_ORANI, SOĞUTMA_ETKISI_DUSUK, '
                                                    'HAVA_ΔT_DUSUK, ISITMA_ETKISI_DUSUK, CHILLER_BYPASS, '
                                                    'CHILLER_ΔT_DUSUK, KONFOR_SAĞLANAMIYOR (iki türü), '
                                                    'TALEP_DISI_CALISMA, KONFOR_ONCELIKLI). Özel kural SOĞUTMUYOR, '
                                                    "ISITMIYOR, TERS_ΔT ve VERI_HATASI'nın yerine geçmez; "
                                                    'istisnalar: ES_ZAMANLI_VANA_ORANI SOĞUTMUYOR, ISITMIYOR ve '
                                                    "TERS_ΔT'nin yerine geçer (eski teşhis nedende kalır), "
                                                    "TALEP_DISI_CALISMA TERS_ΔT'nin yerine geçer",
                   'Skor hesabı': "Kuralın 'Skor' değeri en düşük skordur. Ayrıca: |ΔT − hedef| × SKOR_SAPMA_CARPANI "
                                  '(en çok SKOR_SAPMA_TAVAN); vana > SKOR_VANA_ESIK ise × SKOR_VANA_CARPANI; üfleme '
                                  'sorunluysa + SKOR_UFLEME_EK. İkisinden büyük olan yazılır, en çok 10. Uyarı '
                                  "kuralı SKOR_UYARI_TAVAN'ı, normal satır SKOR_NORMAL_TAVAN'ı geçemez",
                   'Önerilen üfleme sıcaklığı': "Yalnız AHU, normal satırda yok. SOĞUTMUYOR ve ISITMIYOR'da ayarlı "
                                                'üfleme aralığının ortası. Soğutmada yaklaşım > ONERI_YAKLASIM ise '
                                                'üfleme − ONERI_SOGUTMA_ADIM. Isıtmada yalnız mahal setin altındaysa '
                                                've üfleme aralığa çıkmamışsa üfleme + ONERI_ISITMA_ADIM (en az set '
                                                '+ ONERI_ISITMA_SET_PAYI)',
                   'Tekrarlayan alarmlar': "Skoru TEKRAR_SKOR'un üstündeki alarm (santral + kural) günde bir "
                                           'sayılır; ay içinde TEKRAR_GUN güne ulaşınca arıza adayı olur',
                   'Analiz hatası satırı': 'Bir satır hesaplanırken program hatası oluşursa o ekipman için KRİTİK, '
                                           'skor 0, kural kodu boş satır yazılır; diğer satırlar sürer',
                   'K01 — her üretilen kuralın talimat açıklaması vardır': 'Sonuç bu doğruya uymuyorsa satır '
                                                                           '"Tutarsız" işaretlenir ve loga yazılır; '
                                                                           'sonuç değiştirilmez',
                   'K02 — önem değeri tanımlı kümededir': 'Sonuç bu doğruya uymuyorsa satır "Tutarsız" işaretlenir '
                                                          've loga yazılır; sonuç değiştirilmez',
                   "K03 — NORMAL/IN_BAND/STANDBY satırın önemi OPTIMAL'dir": 'Sonuç bu doğruya uymuyorsa satır '
                                                                             '"Tutarsız" işaretlenir ve loga '
                                                                             'yazılır; sonuç değiştirilmez',
                   'K04 — skor 0-10 aralığındadır': 'Sonuç bu doğruya uymuyorsa satır "Tutarsız" işaretlenir ve loga '
                                                    'yazılır; sonuç değiştirilmez',
                   'K05 — normal satırın skoru uyarı eşiğinin altındadır': 'Sonuç bu doğruya uymuyorsa satır '
                                                                           '"Tutarsız" işaretlenir ve loga yazılır; '
                                                                           'sonuç değiştirilmez',
                   'K06 — hedef ΔT pozitiftir': 'Sonuç bu doğruya uymuyorsa satır "Tutarsız" işaretlenir ve loga '
                                                'yazılır; sonuç değiştirilmez',
                   'K07 — mod ile kural çelişmez (ısıtmada soğutma alarmı yok)': 'Sonuç bu doğruya uymuyorsa satır '
                                                                                 '"Tutarsız" işaretlenir ve loga '
                                                                                 'yazılır; sonuç değiştirilmez',
                   'K08 — çalışmayan cihazda kritik alarm üretilmez': 'Sonuç bu doğruya uymuyorsa satır "Tutarsız" '
                                                                      'işaretlenir ve loga yazılır; sonuç '
                                                                      'değiştirilmez',
                   'K09 — veri eksikliği yalnızca çalışan cihazda kritiktir': 'Sonuç bu doğruya uymuyorsa satır '
                                                                              '"Tutarsız" işaretlenir ve loga '
                                                                              'yazılır; sonuç değiştirilmez',
                   'K10 — üfleme durumu OPTIMAL iken üfleme alarmı olmaz': 'Sonuç bu doğruya uymuyorsa satır '
                                                                           '"Tutarsız" işaretlenir ve loga yazılır; '
                                                                           'sonuç değiştirilmez',
                   'K11 — normal satırda kritik dili kullanılmaz': 'Sonuç bu doğruya uymuyorsa satır "Tutarsız" '
                                                                   'işaretlenir ve loga yazılır; sonuç değiştirilmez',
                   'K12 — soğutmada önerilen üfleme emişten sıcak olamaz': 'Sonuç bu doğruya uymuyorsa satır '
                                                                           '"Tutarsız" işaretlenir ve loga yazılır; '
                                                                           'sonuç değiştirilmez',
                   'K14 — kritik bulgunun skoru uyarı eşiğinin altında olmaz': 'Sonuç bu doğruya uymuyorsa satır '
                                                                               '"Tutarsız" işaretlenir ve loga '
                                                                               'yazılır; sonuç değiştirilmez',
                   'K15 — kural atanmışsa eylem metni doludur': 'Sonuç bu doğruya uymuyorsa satır "Tutarsız" '
                                                                'işaretlenir ve loga yazılır; sonuç değiştirilmez',
                   'K16 — skor kritik eşiğin üstündeyse önem de kritiktir': 'Sonuç bu doğruya uymuyorsa satır '
                                                                            '"Tutarsız" işaretlenir ve loga yazılır; '
                                                                            'sonuç değiştirilmez',
                   'K17 — ısıtmada (mahal setin altındayken) önerilen üfleme mahalden soğuk olamaz': 'Sonuç bu '
                                                                                                     'doğruya '
                                                                                                     'uymuyorsa '
                                                                                                     'satır '
                                                                                                     '"Tutarsız" '
                                                                                                     'işaretlenir ve '
                                                                                                     'loga yazılır; '
                                                                                                     'sonuç '
                                                                                                     'değiştirilmez',
                   'K18 — santral yalnız santral kurallarıyla, merkezi ekipman yalnız kendi kurallarıyla değerlendirilir': 'Sonuç '
                                                                                                                           'bu '
                                                                                                                           'doğruya '
                                                                                                                           'uymuyorsa '
                                                                                                                           'satır '
                                                                                                                           '"Tutarsız" '
                                                                                                                           'işaretlenir '
                                                                                                                           've '
                                                                                                                           'loga '
                                                                                                                           'yazılır; '
                                                                                                                           'sonuç '
                                                                                                                           'değiştirilmez',
                   'Hangi lokasyonda çalışır': "Yalnız Lokasyon Donanımı → Ameliyathane'ye salon ve nokta girilmiş "
                                               'lokasyonda. Salonlar santrallerden sonra okunur; tanımsız nokta için '
                                               'veri uyarısı verilmez, o değeri kullanan kural çalışmaz.',
                   'Salon boşken': "'Salon Kullanımda' boş gösterirken yalnız Salon Verisi Eksik, Salon Sensörü "
                                   'Arızalı ve Salon Sürekli Boş çalışır. Nokta okunamıyorsa salon dolu sayılır.',
                   'Pozitif / negatif salon': 'Yönü fark basınç seti belirler: eksi set = negatif salon. Negatifte '
                                              'sabit debi sınırı uygulanmaz, basınç setten AML_BASINC_SET_SAPMA '
                                              'kadar uzaklaşabilir. Set noktası tanımlı değilse salon pozitiftir; '
                                              'tanımlı ama okunamıyorsa basınç ve debi kuralları durur.',
                   'Kaynak ayrımı': 'Aynı santralin dolu salonları karşılaştırılır (en az 2). Hepsi sıcak, hepsinde '
                                    'debi düşük ya da hepsinde nem aynı yönde bozuksa kaynak santraldir. Yalnız biri '
                                    'sıcaksa: beklenen = üfleme + (salon − üfleme) × debi ÷ en çok debi; beklenen ≤ '
                                    'set ise kaynak salon, değilse salon + santral. Boş salon karşılaştırmaya '
                                    'girmez.',
                   'Gereken hava': 'Gereken hava = set − (salon sıcaklığı − santralin üflemesi). Vana ≥ '
                                   'VANA_TAM_ACIK_ESIĞI ise "kapasite yetmiyor", gereken hava santralin üfleme alt '
                                   'sınırının altındaysa "salon seti gözden geçirilmeli", yoksa "üfleme seti '
                                   'düşürülebilir" yazar.',
                   'Tek alarm': 'Salonda birden çok kural tutarsa tek satır çıkar: neden listede en üstteki '
                                'kuraldan, önem ve skor en ağırından alınır. Ölçülmüş kritik bir bulgu varken veri / '
                                'sensör uyarısı öne geçmez.',
                   'Skor': 'Salon satırının skoru kuralın skorudur; sapmaya göre yükselmez. Salonlar santrallerin '
                           'sayısına, ortalama risk skoruna ve geçmişine katılmaz.'},
 'Tasarruf Kuralları': {'CHILLER_SET_LOW': "Ortalama chiller seti geçen yılın aynı ayından SET_DUSUS °C'den fazla "
                                           'düşük',
                        'MCC_SPIKE': "Toplam MCC tüketimi geçen yılın aynı ayına göre ARTIS_PCT'den fazla artmış",
                        'SIMUL_HEAT_COOL': 'Ay ortalamasında hem soğutma hem ısıtma modundaki santral oranı '
                                           "MOD_PCT'den fazla",
                        'LOW_DELTA_T': 'Ay ortalaması su ΔT (su sıcaklıkları okunmuyorsa bakılmaz) < DT_SINIR',
                        'HIGH_CRITICAL_COUNT': 'Günde ortalama kritik bulgu sayısı > KRITIK_ADET',
                        'TOTAL_CONSUMPTION_INCREASE': 'Toplam hastane tüketimi geçen yılın aynı ayına göre '
                                                      "ARTIS_PCT'den fazla artmış",
                        'CHILLER_HIGH_DELTA_LOW': 'Ay ortalaması su ΔT (su sıcaklıkları okunmuyorsa bakılmaz) < '
                                                  "DT_SINIR ve soğutma tüketimi geçen yıla göre ARTIS_PCT'den fazla "
                                                  'artmış',
                        'CHILLER_SET_VS_CONSUMPTION': "Chiller seti geçen yıldan SET_DUSUS °C'den fazla düşük ve "
                                                      "soğutma tüketimi ARTIS_PCT'den fazla artmış. Tahmini "
                                                      'tasarruf: tüketim × set farkı × TASARRUF_PCT',
                        'SIMUL_HEAT_COOL_HIGH_CONSUMPTION': "Soğutma ve ısıtma modu oranı ikisi de MOD_PCT'den fazla "
                                                            "ve toplam tüketim ARTIS_PCT'den fazla artmış",
                        'SAT_OPTIMIZATION': 'Günde ortalama üfleme sorunlu santral sayısı > SORUN_ADET',
                        'CHILLER_SET_DYNAMIC': 'Ay ortalaması chiller seti, dış havaya göre önerilen setten '
                                               "TOLERANS'tan fazla farklı. Önerilen set: dış hava < DIS_HAVA_1 → "
                                               'SET_1; ≤ DIS_HAVA_2 → SET_2; ≤ DIS_HAVA_3 → SET_3; üstü → SET_4',
                        'VRF_BYPASS_DETECTED': "VRF/Split tüketimi geçen yıla göre ARTIS_PCT'den fazla artmış ve "
                                               'chiller de çalışmış',
                        'FREE_COOLING_POTENTIAL': 'Ay ortalaması dış hava < DIS_HAVA ve soğutma modundaki santral '
                                                  'oranı > SOGUTMA_PCT',
                        'EFFICIENCY_INDEX_DROP': 'Biten ayın tüketimi, günlük tahmin modelinin aynı hava ve takvim '
                                                 "için beklediğinden ARTIS_PCT'den fazla yüksek. Öneri maddeleri: "
                                                 'günde ortalama kritik bulgu > KRITIK_ADET; chiller seti geçen '
                                                 "yıldan SET_DUSUS °C'den fazla düşük; hastane tüketimi "
                                                 "TUKETIM_PCT'den fazla artmış; hiçbiri yoksa genel öneri",
                        'MAS_IMBALANCE': "Aynı sistemdeki hatların ay ortalaması arasında FARK °C'den fazla fark "
                                         '(önce soğutma, sonra ısıtma)',
                        'WATER_CONSUMPTION_ANOMALY': "Su tüketimi geçen yıla göre SU_ARTIS_PCT'den fazla artmış, "
                                                     "soğutma tüketimi ise SOGUTMA_PCT'den az değişmiş",
                        'MEVSIMSEL_CHILLER': 'Ay içinde dış hava < DIS_HAVA ve chiller yükü > CHILLER_YUK olan en az '
                                             'bir gün (günlük enerji kayıtlarından)',
                        'CHILLER_SET_DIS_HAVA': 'Ay ortalaması chiller seti, dış havaya göre önerilen setten en az '
                                                'FARK kadar farklı; KRITIK_FARK ve üstünde önem Kritik, potansiyel '
                                                'Yüksek olur. Önerilen set: dış hava < DIS_HAVA_1 → SET_1; < '
                                                'DIS_HAVA_2 → SET_2; < DIS_HAVA_3 → SET_3; üstü → SET_4 (günlük '
                                                'enerji kayıtlarından)',
                        'CHILLER_YUK_YUKSEK': "Ay içinde, çalışan chiller'ların ortalama yükü YUK_UST'ün üstünde "
                                              'olan en az bir gün (gün boyu okuma varsa o gün en az SURE_SAAT saat; '
                                              'yoksa sabah okuması)',
                        'CHILLER_YUK_DUSUK': 'Ay içinde, en az CHILLER_ADET chiller çalışırken ortalama yükü '
                                             "YUK_ALT'ın altında olan en az bir gün (gün boyu okuma varsa o gün en "
                                             'az SURE_SAAT saat; yoksa sabah okuması)'},
 'Alışkanlık Kuralları': {'HAFTA_SONU_ISITMA': 'Dış hava ISITMA_HAVA_UST °C altındaki cumartesi / pazar günlerinin '
                                               'kazan gazı, aynı dış sıcaklıktaki (± HAVA_PAYI °C, en çok '
                                               'GUN_UZAKLIGI gün arayla, en az EN_AZ_ESLESME gün) hafta içi '
                                               'günleriyle kıyaslanır. En az EN_AZ_GUN gün kıyaslanmış, ortalama '
                                               "fazla FARK_PCT'ye ya da lokasyonun hafta içi günler arası olağan "
                                               'farkına (hangisi büyükse) ulaşmış ve günlerin en az TUTARLI_GUN_PCT '
                                               'kadarında fazla çıkmışsa. Cumartesi ve pazar ayrı bulgudur.',
                          'SET_DIS_HAVA': 'Günler dış havaya göre bantlara ayrılır (<10, 10–18, 18–24, ≥24 °C). En '
                                          'az iki bantta BANT_EN_AZ_GUN gün veri varken bant ortalaması setler '
                                          "arasındaki fark SET_FARKI °C'den az ve 18 °C altındaki bantlarda set en "
                                          'çok SERIN_SET_UST °C ise.',
                          'ES_ZAMANLI_ISITMA_SOGUTMA': "Kazan gazı kış ortancasının GAZ_PCT'sinden, soğutma da kış "
                                                       'ortancasının SOGUTMA_KAT katından fazla olan gün sayısı en '
                                                       'az EN_AZ_GUN ise (kış: dış hava KIS_HAVA °C altı, en az '
                                                       "EN_AZ_KIS_GUN gün veri). Bulgu 'Doğrulama gerekli' olarak "
                                                       'çıkar. O günlerin santral okuması aynı santralde vana '
                                                       "çakışması gösterirse 'Öneri' olur; en az SANTRAL_VERI_GUN "
                                                       'günlük okumada hiç çakışma yoksa bulgu verilmez.',
                          'VANA_CAKISMASI': "Santral çalışırken iki vana da VANA_ACIK %'den fazla açıksa çakışma "
                                            'sayılır. Günde GUNLUK_SAAT saatten uzun ve en az EN_AZ_OKUMA okumada '
                                            'çakışma olan günler, santralin günlerinin en az GUN_PCT kadarı ise.',
                          'GECE_SUREKLI_CALISMA': 'GECE_BASLANGIC – GECE_BITIS saatleri arasındaki okumaların en az '
                                                  'OKUMA_PCT kadarında çalışan santral, bunu günlerin en az GUN_PCT '
                                                  'kadarında yapıyorsa.',
                          'SU_ARTISI': 'Rapor ayının ortalama su tüketimi (hafta içi, o yoksa pazar; en az '
                                       'AY_EN_AZ_GUN gün) önceki ayların aynı gün tipi ortalamasını (en az '
                                       "ONCE_EN_AZ_GUN gün) ARTIS_PCT'den ya da lokasyonun olağan aylık sapmasının "
                                       'OLAGAN_KAT katından (hangisi büyükse) fazla aşıyorsa.'},
 'Veri Uyarıları': {'GUNLUK_ARTIS_KRITIK': 'Girilen değer bir önceki kayda göre ARTIS_PCT ya da daha fazla artmışsa. '
                                           'Şebeke, chiller, MCC, VRF/Split, kazan gazı, kojen gazı, su ve toplam '
                                           'tüketime bakılır.',
                    'GUNLUK_ARTIS_UYARI': 'Artış ARTIS_PCT ya da daha fazla, ama kritik sınırın altında ise.',
                    'GUNLUK_DUSUS': 'Değer bir önceki kayda göre DUSUS_PCT ya da daha fazla düşmüşse.',
                    'GECEN_YIL_ARTIS': 'Değer geçen yılın aynı tarihindeki kayda göre ARTIS_PCT ya da daha fazla '
                                       'artmışsa.',
                    'SAYAC_BAGLANTI': 'Günlük okumada cihazdan yanıt alınamadıysa. Trafo ve chiller sayacı: Kritik. '
                                      'Kule, MCC, BMS ve diğer sayaçlar: Uyarı.',
                    'SAYAC_VERI_YOK': 'Cihaz okundu ama önceki günün değeri olmadığı ya da sayaç sıfırlandığı için '
                                      'günlük fark çıkmadıysa. Önem SAYAC_BAGLANTI ile aynı.',
                    'BACNET_BAYAT': 'Son BACnet okuması SAAT saatten eskiyse ya da hiç okuma yoksa.',
                    'DONMUS_DEGER': 'Dış hava, chiller yükü ya da ısıtma hattı sıcaklığı GUN gündür birebir aynıysa.',
                    'SENSOR_SICAKLIK': 'Son GUN günün en az TUTMAYAN_GUN gününde sensör, internetteki günün en düşük '
                                       '– en yüksek sıcaklığının PAY °C dışındaysa.',
                    'SENSOR_NEM': 'Son GUN günün en az TUTMAYAN_GUN gününde sensör, internetteki günlük ortalama '
                                  'nemden PAY puandan fazla uzaksa.'}}
