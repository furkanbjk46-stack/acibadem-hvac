# -*- coding: utf-8 -*-
"""SANTRAL ANALİZİ — 1. bölüm: bakım kartı, ön koşul kapısı, üfleme okunamadı, bekleme.

Santral analiz edilemeyecekse son sonucu döner; edilecekse None döner ve bağlamı (b) doldurur.

analyze_ahu_performance (main_portal.py) parçası — 22.12.2026'da tek işlevden ayrıldı, davranış aynı
(araclar/motor_karsilastir.py: Maslak okumaları + rastgele senaryolarda bölmeden önceki motorla birebir).
az: HVACAnalyzer, mp: main_portal modülü (adlar çağrı anında okunur; testlerin yaması geçerli kalır),
b: santralin analiz bağlamı (bölümler arası taşınan değerler).
"""
import logging


def on_kosullar(az, mp, profile, effective_mode, oat, maintenance_card, result, b):
    INSTRUCTION_GUIDE = mp.INSTRUCTION_GUIDE
    MAINTENANCE_LABELS = mp.MAINTENANCE_LABELS
    _nokta_var = mp._nokta_var
    # --- BAKIM KARTI KONTROLÜ (BİLEŞEN BAZLI) ---
    # 22.09.2026: BAKIMDA artık bileşen bazında uygulanır. Eskiden TEK bir bileşen
    # bakımda işaretlenince santralin TÜM analizi atlanıyordu — ör. yalnız basınç
    # sensörü kalibrasyondayken santral soğutmasa bile görünmüyordu. Artık ARIZALI
    # ve BAKIMDA aynı modelle işlenir: o bileşenin verisi güvenilmez sayılır, ona
    # bağlı teşhisler bastırılır, geri kalan analiz sürer. Yalnızca santralin
    # TÜM (N/A olmayan) bileşenleri bakımdaysa santral bütünüyle bakımdadır.
    maint = maintenance_card or {}
    maintenance_notes = []
    skip_sat = False
    skip_return = False
    _DISI = ("FAULTY", "MAINTENANCE")          # verisi güvenilmez durumlar
    _DURUM_ADI = {"FAULTY": "arızalı", "MAINTENANCE": "bakımda"}

    def _kd(alan):
        return maint.get(alan)

    if _kd("supply_sensor") in _DISI:
        skip_sat = True
        maintenance_notes.append(f"Üfleme sensörü {_DURUM_ADI[_kd('supply_sensor')]} - SAT verisi güvenilmez")
    if _kd("return_sensor") in _DISI:
        skip_return = True
        maintenance_notes.append(f"Emiş sensörü {_DURUM_ADI[_kd('return_sensor')]} - Emiş verisi güvenilmez")
    if _kd("heating_valve_body") in _DISI:
        maintenance_notes.append(f"Isıtma vanası gövdesi {_DURUM_ADI[_kd('heating_valve_body')]} - Bilinen durum")
    if _kd("cooling_valve_body") in _DISI:
        maintenance_notes.append(f"Soğutma vanası gövdesi {_DURUM_ADI[_kd('cooling_valve_body')]} - Bilinen durum")
    if _kd("heating_valve_signal") in _DISI:
        maintenance_notes.append(f"Isıtma vanası 0-10V {_DURUM_ADI[_kd('heating_valve_signal')]} - Vana pozisyonu güvenilmez")
    if _kd("cooling_valve_signal") in _DISI:
        maintenance_notes.append(f"Soğutma vanası 0-10V {_DURUM_ADI[_kd('cooling_valve_signal')]} - Vana pozisyonu güvenilmez")

    # Basınç sensörü: PERSONELİN işaretlediği arıza/bakım → basınç okuması yok
    # sayılır (kapı start + sıcaklık sensörleriyle karar verir). Eskiden kart
    # işareti okunmuyordu: bozuk sensör 10 Pa gösterince personel işaretlese bile
    # "FAN BASMIYOR — KRİTİK" üretiliyordu. SİSTEMİN otomatik koyduğu işarette
    # okuma kullanılmaya devam eder — sensör düzelince sistem bunu görüp işareti
    # kendisi kaldırabilsin (on_kosul).
    _bas_meta = maint.get("pressure_sensor_meta") or {}
    basinc_yok_say = (_kd("pressure_sensor") in _DISI
                      and not (_kd("pressure_sensor") == "FAULTY"
                               and _bas_meta.get("source") == "SISTEM"))
    if basinc_yok_say:
        maintenance_notes.append(f"Basınç sensörü {_DURUM_ADI[_kd('pressure_sensor')]} - "
                                 f"basınç doğrulaması yapılmadı")

    result.maintenance_notes = maintenance_notes

    # --- MZ-9: BAKIM KARTI ANALİZE ENTEGRE ---
    # a) 27.11.2026 (kullanıcı kararı): PERSONELİN herhangi bir bileşeni ARIZALI ya da
    #    BAKIMDA seçtiği santral analize HİÇ alınmaz (STANDBY ile aynı model).
    #    Eskiden (22.09.2026) yalnız TÜM bileşenler bakımdaysa atlanıyor, tek bileşen
    #    seçilince analiz sürüp yalnız o bileşene bağlı teşhis susturuluyordu; sahada
    #    bakımdaki santral yine de analiz listesinde ve uyarılarda görünüyordu.
    #    İSTİSNA: SİSTEMİN otomatik koyduğu ARIZALI işareti (source=SISTEM, on_kosul)
    #    santrali dışarı almaz — sensör düzelince sistem işareti kendisi kaldırır;
    #    dışarı alsaydı bozulan bir sensör santrali sessizce analizden düşürürdü.
    #    N/A (santralde olmayan bileşen) sayılmaz.
    _MAINT_KEYS = ("supply_sensor", "return_sensor", "heating_valve_body",
                   "cooling_valve_body", "heating_valve_signal", "cooling_valve_signal",
                   "pressure_sensor")

    def _sistem_isareti(k):
        return (maint.get(k) == "FAULTY"
                and (maint.get(k + "_meta") or {}).get("source") == "SISTEM")

    _secili = [k for k in _MAINT_KEYS if maint.get(k) in _DISI and not _sistem_isareti(k)]
    if _secili:
        _ariza = [k for k in _secili if maint.get(k) == "FAULTY"]
        _bakim = [k for k in _secili if maint.get(k) == "MAINTENANCE"]
        _ad = lambda ks: ", ".join(MAINTENANCE_LABELS.get(k, "Basınç Sensörü") for k in ks)
        _parca = ([f"arızalı: {_ad(_ariza)}"] if _ariza else []) + \
                 ([f"bakımda: {_ad(_bakim)}"] if _bakim else [])
        result.status = "MAINTENANCE"
        result.action = "Arızalı" if _ariza and not _bakim else "Bakımda"
        result.reason = ("Bakım kartında " + "; ".join(_parca) +
                         ". Kart düzeltilene kadar santral analiz edilmiyor.")
        result.rule = "MAINTENANCE"
        result.atlama_nedeni = "BAKIM KARTI (" + "; ".join(_parca) + ")"
        result.severity = "OPTIMAL"
        result.sat_status = "MAINTENANCE"
        result.score = 0.0
        return result

    # b) Vana SİNYALİ (0-10V) arızalı/bakımda → pozisyon verisi güvenilmez; o vananın
    #    değeri yok sayılır. Böylece SIMUL_HEAT_COOL / NOT_COOLING / NOT_HEATING gibi
    #    vana koşullu kurallar sahte tetiklenmez (not zaten satıra düşüyor).
    if _kd("heating_valve_signal") in _DISI:
        profile.valves.heating = None
    if _kd("cooling_valve_signal") in _DISI:
        profile.valves.cooling = None

    # --- SAĞLAMLAŞTIRMA F2: ÖN KOŞUL KAPISI (Start → Basınç → Sensör aralık) ---
    # Kapı; santral start/basınç TELEMETRİSİ gönderiyorsa VEYA nokta envanterinde
    # start/basınç noktası TANIMLIYSA çalışır. Böylece değer bu döngüde gelmese bile
    # (null okuma) sensör aralık kontrolü + Onay sütunu işler — 'sensör analizi
    # yapmıyor / Onay boş' regresyonu giderilir. Nokta hiç tanımlı olmayan santraller
    # eski davranışta kalır.
    _kapi_bulgu = None
    _n = _nokta_var(profile.location, profile.name)
    _kapi_aktif = (getattr(profile, "start_stop", None) is not None
                   or getattr(profile, "pressure_pa", None) is not None
                   or _n.get("start") or _n.get("basinc"))
    if _kapi_aktif:
        try:
            from on_kosul import kapi_degerlendir
            _kapi = kapi_degerlendir(
                profile.location, profile.name,
                start=profile.start_stop,
                # Kartta arızalı/bakımda işaretli basınç sensörü → okuma yok sayılır
                basinc=None if basinc_yok_say else profile.pressure_pa,
                basinc_nokta_var=(False if basinc_yok_say else
                                  (_n.get("basinc", False) or profile.pressure_pa is not None)),
                ufleme=profile.temperatures.sat if profile.temperatures.sat is not None else profile.temperatures.supply,
                donus=profile.temperatures.return_ if profile.temperatures.return_ is not None else profile.temperatures.room,
                ufleme_var=_n.get("sat", True),
                donus_var=_n.get("return", True),
                cfg=az.config,
            )
        except Exception as _ke:
            logging.warning(f"Ön koşul kapısı hatası ({profile.name}): {_ke}")
            _kapi = {"karar": "ANALIZ", "bulgu": None, "notlar": [], "onay": "", "skip_gun": 0, "eskalasyon": False}

        result.onay = _kapi.get("onay", "")
        _skip_gun_not = f" ({_kapi['skip_gun']} gündür)" if _kapi.get("skip_gun", 0) >= 1 else ""
        _esk = f" — {az.config['SKIP_ESKALASYON_GUN']:g}+ GÜN ESKALASYON!" if _kapi.get("eskalasyon") else ""

        if _kapi["karar"] == "SKIP_STOP":
            result.status = "ANALIZ_DISI"
            result.rule = "SKIP_STOP"
            result.action = "ANALİZ DIŞI — STOP"
            result.reason = "BMS start komutu KAPALI, basınç yok — normal kapalı santral."
            result.atlama_nedeni = "STOP" + _skip_gun_not + _esk
            result.severity = "OPTIMAL"
            result.sat_status = "STANDBY"
            result.score = 0.0
            return result
        if _kapi["karar"] == "SKIP_FAN":
            _ig = INSTRUCTION_GUIDE.get("FAN_BASMIYOR", {})
            result.status = "ANALIZ_DISI"
            result.rule = "FAN_BASMIYOR"
            result.action = "KRİTİK: Fan Basınç Üretmiyor (Start Açık)"
            result.reason = f"Start AÇIK ama kanal basıncı ≤ {az.config.get('PRESSURE_RUN_MIN_PA', 20):.0f} Pa ({az.config.get('DEBOUNCE_OKUMA', 2):g} ardışık okuma). Kayış/termik/fan arızası."
            result.atlama_nedeni = "FAN_BASMIYOR" + _skip_gun_not + _esk
            result.severity = _ig.get("severity", "CRITICAL")
            result.score = _ig.get("score", 9.0)
            result.sat_status = "NO DATA"
            return result
        if _kapi["karar"] in ("SKIP_BASINC_SENSOR_ARIZA", "SKIP_SENSOR_ARIZA"):
            result.status = "ANALIZ_DISI"
            result.rule = _kapi["karar"]
            result.action = "ANALİZ DIŞI — Sensör Arızası"
            result.reason = "Sensör aralık/basınç onayı geçilemedi; dijital bakım kartına otomatik işaret düşüldü."
            _pa, _t = profile.pressure_pa, profile.temperatures
            if (_kapi["karar"] == "SKIP_BASINC_SENSOR_ARIZA" and _pa is not None and _pa <= 0
                    and profile.start_stop == 1 and _t.sat is not None and _t.return_ is not None
                    and abs(_t.sat - _t.return_) < 1.0):
                result.reason += (f" Basınç {_pa:.0f} Pa ve üfleme ({_t.sat:.1f}°C) emişle ({_t.return_:.1f}°C) "
                                  "neredeyse aynı: fan durmuş da olabilir, sahada bakılmalı.")
            result.atlama_nedeni = _kapi["karar"] + _skip_gun_not + _esk
            result.severity = INSTRUCTION_GUIDE[result.rule]["severity"]
            result.sat_status = "SENSOR_FAULT"
            result.score = INSTRUCTION_GUIDE[result.rule]["score"]
            return result
        if _kapi["karar"] == "SKIP_VERI_YOK":
            result.status = "ANALIZ_DISI"
            result.rule = "SKIP_VERI_YOK"
            result.action = "ANALİZ DIŞI — Veri Alınamadı"
            result.reason = "BACnet okuması başarısız (iletişim) — arıza değil, veri sorunu."
            result.atlama_nedeni = "VERI_YOK" + _skip_gun_not + _esk
            result.severity = INSTRUCTION_GUIDE["SKIP_VERI_YOK"]["severity"]
            result.sat_status = "NO DATA"
            result.score = INSTRUCTION_GUIDE["SKIP_VERI_YOK"]["score"]
            return result
        # Bu okuma kapıdan geçemedi ama karar henüz kesinleşmedi (ardışık okuma bekleniyor):
        # doğrulanmamış değerle teşhis konmaz (basınç 0 Pa iken "Soğutmuyor" yazılıyordu).
        if _kapi.get("ham") in ("SKIP_STOP", "SKIP_FAN", "SKIP_BASINC_SENSOR_ARIZA", "SKIP_SENSOR_ARIZA"):
            _ne = {"SKIP_STOP": "durma komutu", "SKIP_FAN": "düşük fan basıncı",
                   "SKIP_BASINC_SENSOR_ARIZA": "basınç değeri",
                   "SKIP_SENSOR_ARIZA": "üfleme/emiş değeri"}[_kapi["ham"]]
            _pa = f" (basınç {profile.pressure_pa:.0f} Pa)" if profile.pressure_pa is not None else ""
            result.status = "STANDBY"
            result.rule = "STANDBY"
            result.action = "Teyit Bekleniyor"
            _neden = ("Üfleme/emiş sensörü son okumalarda geçersiz değer verdi"
                      if _kapi["ham"] == "SKIP_SENSOR_ARIZA" else f"Son okumada {_ne} çalışma koşuluna uymuyor{_pa}")
            result.reason = (f"{_neden}. "
                             f"{az.config.get('DEBOUNCE_OKUMA', 2):g} ardışık okumada kesinleşir; "
                             "o zamana kadar teşhis üretilmez.")
            result.atlama_nedeni = f"TEYİT BEKLENİYOR ({_ne})"
            result.sat_status = "STANDBY"
            return result
        # ANALIZ kararı: LOKAL_CALISMA bulgusu ve 2/3 notu sona taşınır
        _kapi_bulgu = _kapi.get("bulgu")
        if _kapi.get("notlar"):
            maintenance_notes.extend(_kapi["notlar"])
            result.maintenance_notes = maintenance_notes

    # Üfleme okunamadı ama santral izleniyor (emiş geliyor): teşhis konamaz, GİZLENMEZ —
    # analiz dışı listesinde nedeniyle görünür (eskiden listeden sessizce düşüyordu).
    if (not skip_sat and profile.temperatures.sat is None and profile.temperatures.supply is None
            and (profile.temperatures.return_ is not None or profile.temperatures.room is not None)):
        result.status = "ANALIZ_DISI"
        result.rule = "SKIP_VERI_YOK"
        result.action = "ANALİZ DIŞI — Üfleme Sıcaklığı Okunamadı"
        result.reason = ("Üfleme sıcaklığı " + ("okunamadı" if _n.get("sat", True) else "noktası tanımlı değil")
                         + "; santral analiz edilemiyor. BACnet noktası / sensör kontrol edilmeli.")
        result.atlama_nedeni = "ÜFLEME OKUNAMADI"
        result.severity = INSTRUCTION_GUIDE["SKIP_VERI_YOK"]["severity"]
        result.sat_status = "NO DATA"
        result.score = INSTRUCTION_GUIDE["SKIP_VERI_YOK"]["score"]
        return result

    # Emiş bir iç ortam için inandırıcı değilse emişe dayanan teşhis üretilmez
    emis_supheli = not skip_return and az._emis_supheli(profile)
    if emis_supheli:
        skip_return = True

    # --- 0. STANDBY CHECK ---
    standby = az._analyze_base(profile, result, oat, effective_mode=effective_mode)
    if standby is not None:
        return standby

    b.maint = maint
    b.skip_sat = skip_sat
    b.skip_return = skip_return
    b.emis_supheli = emis_supheli
    b.kapi_bulgu = _kapi_bulgu
    b.nokta = _n
    return None
