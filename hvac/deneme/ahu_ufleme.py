# -*- coding: utf-8 -*-
"""SANTRAL ANALİZİ — 3. bölüm: üfleme sıcaklığı (SAT) kontrolü.

Vana eşiği, kısmi yük, soğutmuyor / ısıtmıyor, üfleme yüksek / düşük. Ters ΔT daha hafif bir üfleme
kuralıyla ezilmez. Sonucu yerinde günceller; erken dönüş yoktur.

analyze_ahu_performance (main_portal.py) parçası — 22.12.2026'da tek işlevden ayrıldı, davranış aynı
(araclar/motor_karsilastir.py: Maslak okumaları + rastgele senaryolarda bölmeden önceki motorla birebir).
az: HVACAnalyzer, mp: main_portal modülü (adlar çağrı anında okunur; testlerin yaması geçerli kalır),
b: santralin analiz bağlamı (bölümler arası taşınan değerler).
"""


def ufleme_kontrol(az, mp, profile, effective_mode, result, b):
    INSTRUCTION_GUIDE = mp.INSTRUCTION_GUIDE
    SABIT = mp.SABIT
    _ahu_sat_limit = mp._ahu_sat_limit
    skip_sat, skip_return, emis_supheli = b.skip_sat, b.skip_return, b.emis_supheli
    sat, ret, is_heating, _soguk_ufleme = b.sat, b.ret, b.is_heating, b.soguk_ufleme
    # --- 2. FUNCTIONAL CHECK (SAT vs Setpoint) ---
    # VANA EŞİK KONTROLÜ: Vana <%40 ise SAT kontrolü yapılmaz

    _ters_onceki = ({_a: getattr(result, _a) for _a in
                     ("status", "action", "reason", "rule", "severity", "score")}
                    if result.rule == "TERS_DT" else None)

    # UNKNOWN mod → mod tespit edilemedi, SAT analizi yanlış sonuç üretir — atla
    _skip_sat_check = (effective_mode == "UNKNOWN")
    if _skip_sat_check:
        result.sat_status = "NO DATA"
        if not result.action or result.action == "Normal":
            result.action = "Mod Tespit Edilemedi"
            result.reason = "Çalışma modu belirlenemedi. Vana ve sıcaklık verisi yetersiz."

    VALVE_THRESHOLD = float(az.config.get("VALVE_THRESHOLD", 30.0))  # 10.12.2026: sabit 40 yazılıydı, ayar yok sayılıyordu
    heating_valve = profile.valves.heating if profile.valves.heating is not None else 0
    cooling_valve = profile.valves.cooling if profile.valves.cooling is not None else 0

    # İlgili vana değerini al
    # UNKNOWN modda is_heating=False (varsayılan) → cooling_valve kullanılır
    # ama bu güvenli değil. _skip_sat_check=True ise relevant_valve=0 yaparak
    # VALVE_LOW path'ini tetikle → SAT analizi güvenli şekilde atlanır.
    relevant_valve = 0 if _skip_sat_check else (heating_valve if is_heating else cooling_valve)

    # Vana eşikleri AYAR EKRANINDAN gelir (Ayarlar → Vana Eşikleri):
    #   VALVE_THRESHOLD      "Min Analiz Eşiği"  (30) → SAT kontrolüne giriş kapısı
    #   HIGH_VALVE_THRESHOLD "Yüksek Vana Eşiği" (90) → KRİTİK tanı için gereken açıklık
    # DÜZELTME: burada 70.0 SABİT yazılıydı; ayar ekranındaki değer (90)
    # yok sayılıyordu. Kullanıcının girdiği eşik artık gerçekten uygulanır.
    HIGH_VALVE_FOR_CRITICAL = float(az.config.get("HIGH_VALVE_THRESHOLD", 90))

    # Santralin ÜFLEME SINIRLARI (configs/ahu_sat_limitleri.json):
    #   "cooling" = santralin MİNİMUM üflemesi (15/18)
    #   "heating" = santralin MAKSİMUM üflemesi (28/31)
    # Vana tam açılmadan (eşik altı) üflemenin bu iki sınır arasında olması
    # NORMALDİR: kışın mahal setin üstündeyken santral soğutma yapar, ısıtma
    # vanası yalnızca üflemeyi minimumun altına düşürmemek için açılır; ne
    # kadar açılacağını set-mahal farkı belirler. Bu durumda üflemenin 28'e
    # çıkmasını beklemek YANLIŞ alarm üretiyordu.
    _birim_min = _ahu_sat_limit(profile.location, profile.name, "cooling")
    if _birim_min is None:
        _birim_min = az.config.get("SAT_COOLING_MIN", 15.0)
    _birim_max = _ahu_sat_limit(profile.location, profile.name, "heating")
    if _birim_max is None:
        _birim_max = az.config.get("SAT_HEATING_MIN", 27.0)
    _birim_tol = az.config.get("SAT_TOLERANS", 3.0)

    if skip_sat:
        # MZ-9: Üfleme sensörü FAULTY — SAT verisi güvenilmez, SAT tabanlı
        # alarmlar (NOT_COOLING/NOT_HEATING/SAT_*) üretilmez, not satırda kalır.
        result.sat_status = "SENSOR_FAULT"
    elif relevant_valve < VALVE_THRESHOLD:
        result.sat_status = "VALVE_LOW"
        # SAT kontrolü yapılmadan devam et
    elif (sat is not None and relevant_valve < HIGH_VALVE_FOR_CRITICAL
          and (_birim_min - _birim_tol) <= sat <= (_birim_max + _birim_tol)):
        # KISMİ YÜK: vana tam açık değil ve üfleme santralin sınırları içinde.
        # Talep neyse o kadar ısıtıyor/soğutuyor — alarm üretilmez.
        result.sat_status = "KISMI_YUK"
    elif sat is not None:
        if is_heating:
            # Isıtma: SAT 28-35°C aralığında olmalı
            sat_min = az.config.get("SAT_HEATING_MIN", 27.0)
            sat_max = az.config.get("SAT_HEATING_MAX", 30.0)

            # AHU'ya özel max üfleme (heating) değeri varsa, o santralin
            # kapasite tavanı olarak sat_min'i bununla değiştir.
            ozel_sat_heat = _ahu_sat_limit(profile.location, profile.name, "heating")
            if ozel_sat_heat is not None:
                sat_min = ozel_sat_heat

            sat_tol = az.config.get("SAT_TOLERANS", 3.0)

            if sat < sat_min - sat_tol:
                # Return şartı: hava gerçekten ısınmıyor mu, yoksa ısıtıyor ama
                # hedefe çıkamıyor mu? Emiş verisi varsa ve üfleme emişten en az
                # 2°C sıcaksa santral fiilen ISITIYOR demektir → KRİTİK değil UYARI.
                _isitiyor = (not skip_return and ret is not None and sat > ret + SABIT["FIILEN_CALISMA_FARK"])
                # S2 (simetrik): Emiş verisi yoksa ısıtma doğrulanamaz — VERI_HATASI (Uyarı).
                if emis_supheli and relevant_valve >= HIGH_VALVE_FOR_CRITICAL:
                    # Satırın asıl bulgusu emiş sensörüdür; üfleme bilgisi nedene eklenir
                    result.sat_status = "NO DATA"
                    result.reason += f" Üfleme ({sat:.1f}°C) hedef altında, vana %{relevant_valve:.0f}: santralin ısıttığı doğrulanamadı."
                elif ret is None and relevant_valve >= HIGH_VALVE_FOR_CRITICAL:
                    result.sat_status = "NO DATA"
                    az._kismi_veri(result, "UYARI: Veri Eksik — Isıtma Doğrulanamıyor",
                                     f"Üfleme ({sat:.1f}°C) hedef altında ama EMİŞ verisi yok — 'ısıtmıyor' teşhisi doğrulanamaz. Emiş noktası tamamlanmalı.")
                elif relevant_valve >= HIGH_VALVE_FOR_CRITICAL and not _isitiyor:
                    # Vana yüksek açık ve hava ısınmıyor → gerçek sorun
                    result.sat_status = "NOT_HEATING"
                    result.action = "KRİTİK: Isıtmıyor"
                    result.reason = f"Üfleme ({sat:.1f}°C) < {sat_min}°C, vana %{relevant_valve:.0f} açık" + (f" ve üfleme emişten ({ret:.1f}°C) sıcak değil — hava ısınmıyor." if ret is not None else ".") + " Vana veya kazan kontrolü gerekli."
                    result.severity = "CRITICAL"
                    result.score = INSTRUCTION_GUIDE["NOT_HEATING"]["score"]
                    result.rule = "NOT_HEATING"
                elif relevant_valve >= HIGH_VALVE_FOR_CRITICAL and _isitiyor:
                    # Isıtıyor (SAT emişten >2°C sıcak) ama hedef SAT'a çıkamıyor → UYARI
                    result.sat_status = "WARNING"
                    result.action = "UYARI: SAT Hedefin Altında (Isıtıyor)"
                    result.reason = f"Üfleme ({sat:.1f}°C) < {sat_min}°C ama emişten ({ret:.1f}°C) sıcak — santral ısıtıyor, hedefe çıkamıyor. Kapasite/set/SAT limiti kontrol edin."
                    result.severity = "WARNING"
                    result.score = max(result.score, INSTRUCTION_GUIDE["SAT_WARNING"]["score"])
                    result.rule = "SAT_WARNING"
                else:
                    # Vana orta seviyede (%40-69) — SAT düşük ama henüz kritik değil
                    result.sat_status = "WARNING"
                    result.action = "UYARI: SAT Düşük (Isıtmada)"
                    result.reason = f"Üfleme ({sat:.1f}°C) < {sat_min}°C, vana orta seviyede (%{relevant_valve:.0f}). Vana artmaya devam ederse kritik."
                    result.severity = "WARNING"
                    result.score = max(result.score, INSTRUCTION_GUIDE["SAT_WARNING"]["score"])
                    result.rule = "SAT_WARNING"
            elif sat > sat_max + sat_tol:
                result.sat_status = "WARNING"
                result.action = "UYARI: SAT Yüksek"
                result.reason = f"Üfleme ({sat:.1f}°C) > {sat_max}°C. Aşırı ısıtma."
                result.severity = "WARNING"
                result.rule = "SAT_HIGH"
            else:
                result.sat_status = "OPTIMAL"
        else:
            # Soğutma: SAT 15-18°C aralığında olmalı
            sat_min = az.config.get("SAT_COOLING_MIN", 15.0)
            sat_max = az.config.get("SAT_COOLING_MAX", 18.0)

            # AHU'ya özel min üfleme (cooling) değeri varsa, o santralin
            # kapasite tavanı olarak sat_min/sat_max'ı bununla değiştir.
            ozel_sat = _ahu_sat_limit(profile.location, profile.name, "cooling")
            if ozel_sat is not None:
                sat_max = ozel_sat

            sat_tol = az.config.get("SAT_TOLERANS", 3.0)

            if sat > sat_max + sat_tol:
                # Return şartı: hava gerçekten soğumuyor mu, yoksa soğutuyor ama
                # hedefe inemiyor mu? Emiş verisi varsa ve üfleme emişten en az
                # 2°C soğuksa santral fiilen SOĞUTUYOR demektir → KRİTİK değil UYARI.
                _sogutuyor = (not skip_return and ret is not None and sat < ret - SABIT["FIILEN_CALISMA_FARK"])
                # S2: Emiş verisi hiç YOKSA soğutma doğrulanamaz — KRİTİK yerine VERI_HATASI (Uyarı).
                if emis_supheli and relevant_valve >= HIGH_VALVE_FOR_CRITICAL:
                    # Satırın asıl bulgusu emiş sensörüdür; üfleme bilgisi nedene eklenir
                    result.sat_status = "NO DATA"
                    result.reason += f" Üfleme ({sat:.1f}°C) hedef üstünde, vana %{relevant_valve:.0f}: santralin soğuttuğu doğrulanamadı."
                elif ret is None and relevant_valve >= HIGH_VALVE_FOR_CRITICAL:
                    result.sat_status = "NO DATA"
                    az._kismi_veri(result, "UYARI: Veri Eksik — Soğutma Doğrulanamıyor",
                                     f"Üfleme ({sat:.1f}°C) hedef üstünde ama EMİŞ verisi yok — 'soğutmuyor' teşhisi doğrulanamaz. Emiş noktası tamamlanmalı.")
                elif relevant_valve >= HIGH_VALVE_FOR_CRITICAL and not _sogutuyor:
                    # Vana yüksek açık ve hava soğumuyor → gerçek soğutma sorunu
                    result.sat_status = "NOT_COOLING"
                    result.action = "KRİTİK: Soğutmuyor"
                    result.reason = f"Üfleme ({sat:.1f}°C) > {sat_max}°C, vana %{relevant_valve:.0f} açık" + (f" ve üfleme emişten ({ret:.1f}°C) soğuk değil — hava soğumuyor." if ret is not None else ".") + " Vana veya chiller kontrolü gerekli."
                    result.severity = "CRITICAL"
                    result.score = INSTRUCTION_GUIDE["NOT_COOLING"]["score"]
                    result.rule = "NOT_COOLING"
                elif relevant_valve >= HIGH_VALVE_FOR_CRITICAL and _sogutuyor:
                    # Soğutuyor (SAT emişten >2°C soğuk) ama hedef SAT'a inemiyor → UYARI
                    result.sat_status = "WARNING"
                    result.action = "UYARI: SAT Hedefin Üstünde (Soğutuyor)"
                    result.reason = f"Üfleme ({sat:.1f}°C) > {sat_max}°C ama emişten ({ret:.1f}°C) soğuk — santral soğutuyor, hedefe inemiyor. Kapasite/set/SAT limiti kontrol edin."
                    result.severity = "WARNING"
                    result.score = max(result.score, INSTRUCTION_GUIDE["SAT_WARNING"]["score"])
                    result.rule = "SAT_WARNING"
                else:
                    # Vana orta seviyede (%40-69) — SAT hedef dışında ama henüz kritik değil
                    result.sat_status = "WARNING"
                    result.action = "UYARI: SAT Yüksek (Soğutmada)"
                    result.reason = f"Üfleme ({sat:.1f}°C) > {sat_max}°C, vana orta seviyede (%{relevant_valve:.0f}). Vana artmaya devam ederse kritik."
                    result.severity = "WARNING"
                    result.score = max(result.score, INSTRUCTION_GUIDE["SAT_WARNING"]["score"])
                    result.rule = "SAT_WARNING"
            elif sat < sat_min - sat_tol:
                result.sat_status = "WARNING"
                result.action = "UYARI: SAT Düşük"
                result.reason = f"Üfleme ({sat:.1f}°C) < {sat_min}°C. Aşırı soğutma/donma riski."
                result.severity = "WARNING"
                result.rule = "SAT_LOW"
            else:
                result.sat_status = "OPTIMAL"

    if _soguk_ufleme and result.sat_status in ("KISMI_YUK", "VALVE_LOW", "OPTIMAL"):
        result.sat_status = "WARNING"

    # TERS_DT (KRİTİK) daha hafif bir SAT kuralıyla (SAT_WARNING vb.) ezilmesin
    if _ters_onceki is not None and result.rule != "TERS_DT" and result.severity != "CRITICAL":
        for _a, _v in _ters_onceki.items():
            setattr(result, _a, _v)
