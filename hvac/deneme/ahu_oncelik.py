# -*- coding: utf-8 -*-
"""SANTRAL ANALİZİ — 4. bölüm: özel kuralların (kural Excel'i, Koşullar sayfası) sonuca katılması,
öncelik (hangi bulgu kazanır), son skor, önerilen üfleme, önem ve lokal çalışma; ardından tutarlılık kontrolü.

analyze_ahu_performance (main_portal.py) parçası — 22.12.2026'da tek işlevden ayrıldı, davranış aynı
(araclar/motor_karsilastir.py: Maslak okumaları + rastgele senaryolarda bölmeden önceki motorla birebir).
az: HVACAnalyzer, mp: main_portal modülü (adlar çağrı anında okunur; testlerin yaması geçerli kalır),
b: santralin analiz bağlamı (bölümler arası taşınan değerler).
"""


def oncelik_ve_skor(az, mp, profile, effective_mode, result, b):
    INSTRUCTION_GUIDE = mp.INSTRUCTION_GUIDE
    skip_sat, skip_return, _kapi_bulgu = b.skip_sat, b.skip_return, b.kapi_bulgu
    delta_t, target_dt = b.delta_t, b.target_dt
    # --- 3. SPECIAL CONDITIONS ---
    # Arızalı / inandırıcı olmayan sensöre dayanan özel kurallar içeride atlanır (MZ-9).
    special = az.check_special_conditions(profile, delta_t, effective_mode=effective_mode,
                                            skip_sat=skip_sat, skip_return=skip_return)
    # Aşırı soğuk üfleme (donma riski) uyarısı "gereksiz soğutma" ile örtülmez
    if special["rule"] == "TALEP_DISI" and result.rule == "SAT_LOW":
        special = {"action": "", "reason": "", "rule": ""}
    # NOT_COOLING / NOT_HEATING / TERS_DT / kısmi veri eksikliği — özel durum tarafından ezilmez
    # İstisna: SIMUL_HEAT_COOL, TERS_DT'nin kök nedenidir (ısıtma+soğutma birlikte) — o kazanır.
    # 22.12.2026: SOĞUTMUYOR / ISITMIYOR'un da kök nedeni olabilir (soğutma %95 + ısıtma %10: ısıtma
    # serpantini havayı ısıtır) — o da kazanır; eski teşhis nedene eklenir.
    # TALEP_DISI de öyle: ısıtma vanası açıksa üflemenin sıcak olması "ters" değil, gereksiz ısıtmadır.
    # Kısmi veri eksikliğini de emişe dayanmayan KRİTİK bulgu ezer (iki vana birden açık gibi); üfleme kötü
    # ama doğrulanamıyorsa ("NO DATA") yalnız iki vananın birden açık olması ezer.
    _kismi = getattr(result, "kismi_veri", False)
    _ve_ezer = (_kismi
                and (special["rule"] == "SIMUL_HEAT_COOL"
                     or (result.sat_status != "NO DATA"
                         and INSTRUCTION_GUIDE.get(special["rule"], {}).get("severity") == "CRITICAL")))
    if special["rule"] and ((result.rule not in ("NOT_COOLING", "NOT_HEATING", "TERS_DT") and not _kismi) or _ve_ezer
                            or (result.rule == "TERS_DT" and special["rule"] in ("SIMUL_HEAT_COOL", "TALEP_DISI"))
                            or (result.rule in ("NOT_COOLING", "NOT_HEATING") and special["rule"] == "SIMUL_HEAT_COOL")):
        _ezilen = result.reason if result.rule in ("NOT_COOLING", "NOT_HEATING") else ""
        result.action = special["action"]
        result.reason = special["reason"] + (" | Ayrıca: " + _ezilen if _ezilen else "")
        result.rule = special["rule"]
        result.kismi_veri = False
        # Severity ve skor TEK KAYNAKTAN (INSTRUCTION_GUIDE) gelir — eski kırılgan
        # "KRİTİK metinde var mı" kontrolü ve blanket 8.0 kaldırıldı.
        # Böylece HEAT_EFF_LOW=CRITICAL, AIR_DT_LOW_COOL=WARNING gibi tutarsızlıklar giderildi.
        _ig = INSTRUCTION_GUIDE.get(special["rule"], {})
        result.severity = _ig.get("severity", "WARNING")
        result.score = max(result.score, _ig.get("score", 8.0))

    # Calculate final score — mevcut skorla max al; özel kural veya SAT skoru korunur (P1-1)
    result.score = max(result.score, az.calculate_score(
        profile, delta_t, target_dt, result.departure,
        result.sat_status, result.rule
    ))

    # Calculate recommended SAT (effective_mode geçiriliyor)
    result.recommended_sat = az.calculate_recommended_sat(
        profile, result.sat_status, result.approach_supply, result.rule,
        effective_mode=effective_mode
    )

    # Severity haritalaması (MZ-1 fix): SAT/özel-kural dalları severity atamadıysa
    # skor+status'tan türet. AHU'da eksikti;
    # LOW_DT/HIGH_DT (skor 4-6) ve MISSING_DATA satırları OPTIMAL görünüyordu.
    if result.severity == "OPTIMAL" and result.rule not in ("NORMAL", "IN_BAND", "STANDBY"):
        result.severity = az.map_severity(result.status, result.score)

    # SAĞLAMLAŞTIRMA F2: LOKAL_CALISMA bulgusu (STOP komutu + basınç var) — analiz
    # yapıldı; daha ağır bir bulgu yoksa satır etiketi LOKAL_CALISMA olur, varsa not düşülür.
    if _kapi_bulgu == "LOKAL_CALISMA":
        _ig = INSTRUCTION_GUIDE.get("LOKAL_CALISMA", {})
        if result.severity == "OPTIMAL":
            result.rule = "LOKAL_CALISMA"
            result.action = "UYARI: Kumanda Dışı Çalışma (Lokal)"
            result.reason = "BMS start komutu KAPALI ama kanal basıncı var — santral lokalde çalıştırılıyor."
            result.severity = _ig.get("severity", "WARNING")
            result.score = max(result.score, _ig.get("score", 6.0))
        else:
            result.reason = (result.reason + " | LOKAL ÇALIŞMA: BMS komutu kapalıyken çalışıyor.").strip(" |")

    # S8/S9: tutarlılık son kontrolü
    return az.tutarlilik_kontrol(result, profile, effective_mode)
