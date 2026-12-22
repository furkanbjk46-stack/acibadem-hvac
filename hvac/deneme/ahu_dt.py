# -*- coding: utf-8 -*-
"""SANTRAL ANALİZİ — 2. bölüm: ölçülen değerler (üfleme, emiş, set, ΔT, yaklaşım) ve hava ΔT bant kontrolü.

Talep kapısı, okunamayan vana ve bekleme kararları burada verilir (son sonuç döner); yoksa None.

analyze_ahu_performance (main_portal.py) parçası — 22.12.2026'da tek işlevden ayrıldı, davranış aynı
(araclar/motor_karsilastir.py: Maslak okumaları + rastgele senaryolarda bölmeden önceki motorla birebir).
az: HVACAnalyzer, mp: main_portal modülü (adlar çağrı anında okunur; testlerin yaması geçerli kalır),
b: santralin analiz bağlamı (bölümler arası taşınan değerler).
"""


def dt_kontrol(az, mp, profile, effective_mode, plant_supply, plant_return, tol_norm, result, b):
    INSTRUCTION_GUIDE = mp.INSTRUCTION_GUIDE
    SABIT = mp.SABIT
    maint, skip_sat, skip_return = b.maint, b.skip_sat, b.skip_return
    emis_supheli, _n = b.emis_supheli, b.nokta
    # AHU Logic: Focus on SAT (Supply Air Temp) vs Setpoint vs Return
    sat = profile.temperatures.sat or profile.temperatures.supply
    ret = profile.temperatures.return_ or profile.temperatures.room
    _emis_okunan = ret
    if emis_supheli:
        ret = None
    set_temp = profile.temperatures.setpoint

    delta_t = result.delta_t
    target_dt = result.target_delta_t

    # MZ-9: SAT/Return sensörü arızalıysa sapma güvenilmez — skoru şişirmesin. ΔT yoksa sapma
    # da yoktur (eskiden üfleme−set farkı yazılıyordu: "ΔT boş, sapma +0,85").
    if skip_sat or skip_return:
        result.departure = None

    # Calculate approach
    app_sup, app_ret = az.calculate_approach(profile, plant_supply, plant_return, effective_mode)
    result.approach_supply = app_sup
    result.approach_return = app_ret
    _soguk_ufleme = False

    # --- 1. PERFORMANCE CHECK ---
    is_heating = "HEAT" in effective_mode

    # Default Logic (similar to base but customized)
    if skip_sat or skip_return:
        # MZ-9: hava ΔT, SAT/Return sensörlerinden türetilir — arızalı sensörle
        # bant kararı (LOW_DT/HIGH_DT) güvenilmez. Bastır, düşük öncelikli uyarı bırak.
        result.status = "SENSOR_FAULT"
        result.band = "N/A"
        _bakimdaki = (maint.get("supply_sensor") == "MAINTENANCE" and skip_sat) or \
                     (maint.get("return_sensor") == "MAINTENANCE" and skip_return)
        result.action = ("Sensör Bakımda - ΔT Bant Kontrolü Atlandı" if _bakimdaki
                         else "Sensör Arızalı - ΔT Bant Kontrolü Atlandı")
        result.reason = ("Bakım kartında arızalı/bakımda işaretli sensör var; "
                         "hava ΔT bant analizi güvenilmez.")
        result.rule = "SENSOR_FAULT"   # Kural sütunu boş kalmasın (özel kural sonra ezebilir)
        # Önem rehberden (UYARI). Atanmazsa aşağıdaki map_severity skor 3.0'dan
        # OPTIMAL türetiyordu: arızalı sensörlü santral "optimal" görünüyordu
        # (Mekanik Zeka agent'ı sensor_mantigi, RPR-2026-11xx; 24.11.2026).
        _ig_sf = INSTRUCTION_GUIDE.get("SENSOR_FAULT", {})
        result.severity = _ig_sf.get("severity", "WARNING")
        result.score = _ig_sf.get("score", 3.0)
        if emis_supheli:
            result.action = "UYARI: Emiş Sıcaklığı İnandırıcı Değil"
            result.reason = (f"Emiş {_emis_okunan:.1f}°C"
                             + (f", set {set_temp:.1f}°C" if set_temp is not None else "")
                             + ": iç ortam dönüş havası bu değerde olamaz. Emiş sensörünü ve bağlı "
                               "olduğu noktayı kontrol edin; emişe dayanan teşhis üretilmedi.")
            result.score = SABIT["SKOR_EMIS_SUPHELI"]
    elif delta_t is None and sat is not None and profile.temperatures.return_ is None and az._cihaz_calisiyor(profile):
        # Üfleme geliyor, yalnız emiş yok: santral kör değil, teşhis doğrulanamıyor → UYARI. Eskiden
        # üfleme iyiyken KRİTİK, kötüyken UYARI yazılıyordu (17.12.2026, öz test G1).
        az._kismi_veri(result, "UYARI: Veri Eksik — Emiş Sıcaklığı Okunamıyor",
                         f"Üfleme {sat:.1f}°C okunuyor ama emiş verisi gelmiyor; hava ΔT hesaplanamadı. "
                         "Emiş noktasını (BACnet adresi) kontrol edin.")
    elif delta_t is None:
        result.status = "MISSING_DATA"
        result.band = "N/A"
        result.rule = "MISSING_DATA"
        result.severity, result.score = az._veri_eksik_siddeti(profile)
        if result.severity == "CRITICAL":
            result.action = "KRİTİK: Veri Eksik — Cihaz Çalışıyor"
            result.reason = "Cihaz çalışıyor ama ΔT hesaplanamadı: sensör/nokta verisi gelmiyor (kör uçuş)."
        else:
            result.action = "Veri Eksik"
            result.reason = "ΔT hesaplanamadı; cihaz çalışmıyor/boşta — veri eksikliği beklenen durum."
    else:
        check_tolerance = tol_norm
        # TALEP KAPISI: her iki vana da fiilen KAPALIYSA (<%0.5) santral iklimlendirme
        # talebi görmüyordur. Fan dönse bile (start=1, basınç var) hava ΔT'si aktif
        # soğutma/ısıtma değil; sirkülasyon/fan ısısıdır — üflemenin emişten hafif
        # sıcak olması BEKLENEN durumdur. Bu durumda TERS_DT/LOW_DT/HIGH_DT üretmek
        # YANLIŞ pozitiftir (vana %0 iken sahte KRİTİK). Boşta çalışma → STANDBY.
        _c_valve = profile.valves.cooling if profile.valves.cooling is not None else 0
        _h_valve = profile.valves.heating if profile.valves.heating is not None else 0
        _vanalar_kapali = max(_c_valve, _h_valve) < SABIT["VANA_KAPALI"]
        # Okunamayan vana "kapalı" sayılmaz: öteki vana kapalıyken üfleme emişten belirgin
        # farklıysa santral çalışıyor olabilir, "talep yok" denemez.
        _bilinmeyen = [ad for ad, deger, nokta in (("Soğutma", profile.valves.cooling, "sogutma"),
                                                    ("Isıtma", profile.valves.heating, "isitma"))
                       if deger is None and _n.get(nokta, True)]
        if _vanalar_kapali and _bilinmeyen and abs(delta_t) >= SABIT["FIILEN_CALISMA_FARK"]:
            _ad = " ve ".join(_bilinmeyen)
            az._kismi_veri(result, f"UYARI: Veri Eksik — {_ad} Vanası Okunamıyor",
                             f"{_ad} vanasının değeri gelmiyor; üfleme ile emiş arasında {abs(delta_t):.1f}°C fark var. "
                             "Santralin soğutup ısıtmadığı doğrulanamıyor: vana noktasını (BACnet adresi) kontrol edin.")
            result.sat_status = "NO DATA"
            return az.tutarlilik_kontrol(result, profile, effective_mode)
        # İki vana kapalı olması talep olmadığı anlamına gelmez: mahal setten belirgin uzaksa ve
        # taze hava da bunu karşılamıyorsa vana kumandası çalışmıyordur (16.12.2026, MAS-2 Ahu-10).
        _fark = (ret - set_temp) if ret is not None and set_temp is not None and not skip_return else 0.0
        _pay = float(az.config["TOLERANCE_CRITICAL"])
        _kapali = (("Isıtma", profile.valves.heating) if _fark <= -_pay
                   else ("Soğutma", profile.valves.cooling) if _fark >= _pay and sat > ret - SABIT["FIILEN_CALISMA_FARK"] else None)
        if (_vanalar_kapali and _kapali and _kapali[1] is not None
                and az._cihaz_calisiyor(profile)):
            result.status = "LOW"
            result.band = "N/A"
            result.rule = "SAT_WARNING"
            result.sat_status = "WARNING"
            result.severity = "WARNING"
            result.score = INSTRUCTION_GUIDE["SAT_WARNING"]["score"]
            result.action = f"UYARI: {_kapali[0]} Gerekiyor Ama Vana Kapalı"
            result.reason = (f"Mahal {ret:.1f}°C, set {set_temp:.1f}°C ama {'ısıtma' if _fark < 0 else 'soğutma'} vanası "
                             f"%{_kapali[1]:.0f}; üfleme {sat:.1f}°C. ")
            if _fark < 0 and sat >= ret + 3.0:
                result.reason += ("Üfleme buna rağmen emişten sıcak: vana konum bilgisi yanlış olabilir "
                                  "ya da vana kapalıyken sıcak su kaçırıyor.")
            else:
                result.reason += "Vana kumandası ve set değeri kontrol edilmeli."
            return az.tutarlilik_kontrol(result, profile, effective_mode)
        if _vanalar_kapali:
            result.status = "STANDBY"
            result.action = "Bekleme (fan açık, talep yok)"
            _vy = lambda v: "okunamıyor" if v is None else f"%{v:.0f}"
            result.reason = (f"Her iki vana kapalı (soğutma {_vy(profile.valves.cooling)}, ısıtma {_vy(profile.valves.heating)}); "
                             f"fan dönüyor ama iklimlendirme talebi yok. Hava ΔT ({delta_t:+.1f}°C) "
                             f"tanısal değil (sirkülasyon/fan ısısı).")
            result.rule = "STANDBY"
            result.atlama_nedeni = result.atlama_nedeni or "BEKLEME (fan açık, vana kapalı)"
            result.severity = "OPTIMAL"
            result.sat_status = "STANDBY"
            result.score = 0.0
            return result
        # S5/TERS_DT: soğutmada negatif hava ΔT = üfleme emişten SICAK — santral
        # havayı ısıtıyor. Isıtma vanası kaçağı / sensör yer değişikliği / mod karışıklığı.
        if (not is_heating) and delta_t < -SABIT["TERS_DT_SINIR"]:
            _ig_ters = INSTRUCTION_GUIDE.get("TERS_DT", {})
            result.status = "TERS"
            result.action = "KRİTİK: Ters ΔT — Soğutmada Üfleme Emişten Sıcak"
            result.reason = f"Hava ΔT = {delta_t:+.1f}°C (negatif): üfleme emişten sıcak. Isıtma vanası kaçağı / sensör karışıklığı / mod hatası."
            result.rule = "TERS_DT"
            result.severity = _ig_ters.get("severity", "CRITICAL")
            result.score = _ig_ters.get("score", 8.5)
        elif (is_heating and delta_t < -SABIT["TERS_DT_SINIR"] and ret is not None and set_temp is not None
              and SABIT["VANA_KAPALI"] <= _h_valve < az.config["HIGH_VALVE_THRESHOLD"]):
            # Isıtma vanası kısmen açık (kısıksa daha da önemli) ama üfleme mahalden SOĞUK. Mahal üşüyorsa sorundur;
            # mahal setteyse vana yalnız taze havayı ılıtıyordur ve bu normaldir.
            if ret <= set_temp - SABIT["TALEP_MAHAL_FARK"]:
                _soguk_ufleme = True
                result.status = "LOW"
                result.action = "UYARI: Isıtma İsterken Mahale Soğuk Üfleniyor"
                result.reason = (f"Mahal {ret:.1f}°C, set {set_temp:.1f}°C (ısıtma gerekiyor) ama üfleme {sat:.1f}°C "
                                 f"ve ısıtma vanası %{_h_valve:.0f}. Vana yeterince açılmıyor: set değeri ve vana "
                                 "kumandası kontrol edilmeli.")
                result.rule = "SAT_WARNING"
                result.severity = "WARNING"
            else:
                result.status = "IN_BAND"
                result.band = "Taze hava ılıtma"
                result.action = "Normal (taze hava ılıtılıyor)"
                result.reason = (f"Mahal {ret:.1f}°C sette ({set_temp:.1f}°C); ısıtma vanası (%{_h_valve:.0f}) yalnız "
                                 "taze havayı ılıtıyor.")
                result.rule = "NORMAL"
        elif delta_t < (target_dt - check_tolerance) and \
                (_h_valve if is_heating else _c_valve) < az.config["VALVE_THRESHOLD"]:
            # Vana kısık → düşük ΔT beklenen kısmi yüktür, arıza değil
            result.status = "IN_BAND"
            result.band = "Kısmi yük"
            result.action = "Normal (kısmi yük)"
            result.reason = (f"ΔT ({delta_t:.1f}) < Hedef ({target_dt:.1f}) ama ilgili vana "
                             f"%{(_h_valve if is_heating else _c_valve):.0f} (<%{az.config['VALVE_THRESHOLD']:.0f}): kısmi yük.")
            result.rule = "NORMAL"
        elif delta_t < (target_dt - check_tolerance):
            result.status = "LOW"
            result.action = "Düşük ΔT"
            result.reason = f"ΔT ({delta_t:.1f}) < Hedef ({target_dt:.1f})"
            result.rule = "LOW_DT"
        elif delta_t > (target_dt + check_tolerance):
            result.status = "HIGH"
            result.action = "Yüksek ΔT"
            result.reason = f"ΔT ({delta_t:.1f}) > Hedef ({target_dt:.1f})"
            result.rule = "HIGH_DT"
        else:
            result.status = "IN_BAND"
            result.band = f"±{check_tolerance}"
            result.action = "Normal"
            result.rule = "NORMAL"

    b.sat, b.ret, b.set_temp = sat, ret, set_temp
    b.delta_t, b.target_dt = delta_t, target_dt
    b.is_heating = is_heating
    b.soguk_ufleme = _soguk_ufleme
    return None
