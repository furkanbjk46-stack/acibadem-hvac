# -*- coding: utf-8 -*-
"""
ENERJİ VE VERİMLİLİK PORTALI — TASARIM DİLİ (29.10.2026)
=========================================================

Kaynaklar (aynı görünüm için birebir alındı):
  · Başlık kartı ............ static/index.html + static/synapse_tema.css (Mekanik Zeka)
  · Sekmeler, KPI kartları .. merkez/pages/lokasyon_detay.py (Synapse lokasyon Dashboard'u)
  · Simgeler ................ synapse_ikonlar.py (merkez/ikonlar.py kopyası)
  · Yazı tipi ............... Inter — Mekanik Zeka ile aynı

YALNIZ GÖRÜNÜM: hiçbir değer hesaplanmaz / değiştirilmez / canlandırılmaz.
Kartlar, kendisine verilen metni olduğu gibi yazar.
"""
import html as _html

try:
    import synapse_ikonlar as IK
except Exception:              # simge modülü yoksa portal yine açılsın
    IK = None


def ikon(ad: str, boyut: int = 22, renk: str = None) -> str:
    return IK.ikon(ad, boyut, renk) if IK else ""


def renk(ad: str) -> str:
    return IK.renk(ad) if IK else "#2a78d6"


# ── Genel tema: yazı tipi, başlık, sekmeler, bölüm başlıkları, kartlar ──────
CSS = """
<style>
/* Inter yazı tipi internetten ALINMAZ (lokasyonda internet yok; 12.11.2026). Yüklü değilse system-ui / Segoe UI. */
/* Yazı tipi: Mekanik Zeka ile aynı (Inter). Simge yazı tipleri hariç. */
html, body, .stApp, .stApp p, .stApp span, .stApp div, .stApp label, .stApp button,
.stApp input, .stApp textarea, .stApp select, .stApp h1, .stApp h2, .stApp h3, .stApp h4, .stApp li, .stApp td, .stApp th {
    font-family: Inter, system-ui, -apple-system, 'Segoe UI', sans-serif;
}
span[data-testid="stIconMaterial"], [data-testid="stExpanderToggleIcon"] span,
.material-symbols-rounded { font-family: 'Material Symbols Rounded' !important; }
.stApp { font-feature-settings: "tnum" 1; -webkit-font-smoothing: antialiased; }

/* ── BAŞLIK KARTI (Mekanik Zeka .header) ── */
@keyframes synAkis { 0% { background-position: 0% 50%; } 100% { background-position: 200% 50%; } }
@keyframes synYukselis { from { opacity: 0; transform: translateY(6px); } to { opacity: 1; transform: none; } }
@keyframes synCizgi { 0%, 100% { transform: scaleX(.35); opacity: .5; } 50% { transform: scaleX(1); opacity: 1; } }
@keyframes synNokta { 0%, 100% { opacity: 1; transform: scale(1); } 50% { opacity: .55; transform: scale(.8); } }
.syn-baslik { background: #ffffff; padding: 22px 30px 16px; border-radius: 14px; margin: 0 0 18px;
    border: 1px solid rgba(24,26,30,0.10);
    box-shadow: 0 1px 1px rgba(20,22,26,.05), 0 8px 18px -10px rgba(20,22,26,.22), inset 0 1px 0 rgba(255,255,255,.95); }
.syn-baslik-ust { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; flex-wrap: wrap; }
.syn-baslik h1 { margin: 0 0 4px !important; padding: 0 !important; display: flex; align-items: center; gap: 12px;
    font-size: 28px !important; font-weight: 800 !important; letter-spacing: 1px !important; line-height: 1.25 !important; }
.syn-baslik h1 .syn-metin {
    background: linear-gradient(90deg, #0f1f3d 0%, #133273 25%, #2a78d6 45%, #7fb2ee 50%, #2a78d6 55%, #133273 75%, #0f1f3d 100%);
    background-size: 200% 100%; -webkit-background-clip: text; background-clip: text;
    -webkit-text-fill-color: transparent; color: #0f1f3d !important;
    animation: synYukselis .8s ease-out both, synAkis 6s linear infinite; }
.syn-baslik .syn-alt { font-size: 12px !important; font-weight: 600 !important; letter-spacing: 2.5px !important;
    text-transform: uppercase; color: #2a78d6 !important; animation: synYukselis .8s .15s ease-out both; }
.syn-baslik .syn-dugmeler { display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.syn-baslik a.syn-dugme { display: inline-flex; align-items: center; gap: 6px; padding: 8px 16px; text-decoration: none !important;
    background: #fafaf8; color: #24324d !important; font-weight: 600; font-size: 12px;
    border: 1px solid rgba(24,26,30,0.10); border-radius: 10px; transition: transform .15s, box-shadow .2s, border-color .2s; }
.syn-baslik a.syn-dugme:hover { color: #133273 !important; border-color: rgba(42,120,214,.45); background: #fff;
    transform: translateY(-1px); box-shadow: 0 6px 14px -8px rgba(19,50,115,.35); }
.syn-baslik a.syn-dugme span { color: inherit !important; }
.syn-durum { position: relative; margin-top: 14px; padding-top: 14px; display: flex; align-items: center;
    justify-content: space-between; gap: 12px; flex-wrap: wrap; }
.syn-durum::before { content: ""; position: absolute; top: 0; left: 0; right: 0; height: 2px; border-radius: 2px;
    background: linear-gradient(90deg, transparent, #2a78d6, transparent); animation: synCizgi 3s ease-in-out infinite; }
.syn-durum .syn-hazir { display: flex; align-items: center; gap: 8px; font-weight: 600; font-size: 13px; color: #0f1f3d !important; }
.syn-durum .syn-nokta { width: 10px; height: 10px; border-radius: 50%; background: #0ca30c; animation: synNokta 1.6s ease-in-out infinite; }
.syn-durum .syn-bilgi { font-size: 11px; color: #46536b !important; font-weight: 600; letter-spacing: .4px; }

/* ── SEKMELER (Synapse lokasyon Dashboard'u) ── */
.stTabs [data-baseweb="tab-list"] { background: transparent !important; gap: 0 !important;
    border-bottom: 1px solid rgba(19,50,115,0.08) !important; }
.stTabs [data-baseweb="tab"] { background: transparent !important; padding: 10px 18px !important;
    text-transform: none !important; letter-spacing: 0 !important; border-bottom: 2px solid transparent; transition: color .2s; }
.stTabs [data-baseweb="tab"] p { display: inline-flex !important; align-items: center;
    text-transform: none !important; letter-spacing: 0 !important; font-size: 14px !important;
    font-weight: 600 !important; color: #24324d !important; }
.stTabs [data-baseweb="tab"]:hover p { color: #133273 !important; }
.stTabs [aria-selected="true"] { background: transparent !important;
    box-shadow: inset 0 -2px 0 #2a78d6, 0 2px 8px rgba(19,50,115,0.18) !important; }
.stTabs [aria-selected="true"] p { color: #2a78d6 !important; }
.stTabs [data-baseweb="tab-highlight"] { background-color: #2a78d6 !important; }

/* ── BÖLÜM BAŞLIĞI (Synapse .sec) ── */
.syn-sec { display: flex; align-items: center; gap: 7px; font-size: 12px !important; font-weight: 700 !important;
    letter-spacing: 1.4px !important; text-transform: uppercase; color: #133273 !important;
    padding: 4px 0 8px; margin: 16px 0 12px; border-bottom: 1px solid rgba(24,26,30,0.10); }
.syn-sec .syn-sec-not { margin-left: auto; font-size: 10px !important; font-weight: 500 !important;
    letter-spacing: .3px !important; text-transform: none; color: #46536b !important; }

/* ── KPI KARTI (Synapse .dz-kart): simge solda, değer yanında ── */
@keyframes synKartGir { from { opacity: 0; transform: translateY(10px); } to { opacity: 1; transform: none; } }
.syn-izgara { display: grid; grid-template-columns: repeat(auto-fill, minmax(var(--min, 210px), 1fr)); gap: 10px; margin-bottom: 6px; }
/* Streamlit yazı bloğuna kabın iç boşluğunu saymadan px genişlik verir; kenarlıklı
   kutudaki kart ızgarası sağdan taşıyordu (31.10.2026) */
[data-testid="stMarkdown"]:has(.syn-izgara), [data-testid="stMarkdownContainer"]:has(> .syn-izgara) { width: 100% !important; max-width: 100% !important; }
[data-testid="stMarkdown"] { max-width: 100% !important; }   /* bölüm başlığı çizgisi de taşmasın */
.syn-kart { background: #fff; border: 1px solid rgba(24,26,30,.10); border-radius: 16px; padding: 11px 15px;
    display: flex; align-items: center; gap: 12px; min-width: 0;
    box-shadow: 0 1px 1px rgba(20,22,26,.05), 0 10px 22px -12px rgba(20,22,26,.22);
    transition: transform .2s, box-shadow .2s; animation: synKartGir .5s ease-out both; }
.syn-kart:hover { transform: translateY(-2px); box-shadow: 0 2px 4px rgba(19,50,115,.06), 0 14px 30px -16px rgba(19,50,115,.28); }
.syn-kart .syn-ik { flex-shrink: 0; display: flex; }
.syn-kart .syn-ic { min-width: 0; }
.syn-kart .syn-et { font-size: 10px !important; letter-spacing: 1.2px; color: #46536b !important; font-weight: 600 !important;
    text-transform: uppercase; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.syn-kart .syn-dg { font-size: 26px !important; font-weight: 700 !important; color: #133273 !important; line-height: 1.15; margin-top: 1px;
    white-space: nowrap; }
.syn-kart .syn-br { font-size: 9.5px !important; font-weight: 500 !important; color: #46536b !important; margin-left: 3px; }
.syn-kart .syn-alt { font-size: 10px !important; color: #46536b !important; margin-top: 1px; }
.syn-kart .syn-alt.syn-iyi { color: #0a7d0a !important; font-weight: 700 !important; }
.syn-kart .syn-alt.syn-kotu { color: #c0392b !important; font-weight: 700 !important; }
.syn-izgara .syn-kart:nth-child(2) { animation-delay: .05s; } .syn-izgara .syn-kart:nth-child(3) { animation-delay: .10s; }
.syn-izgara .syn-kart:nth-child(4) { animation-delay: .15s; } .syn-izgara .syn-kart:nth-child(5) { animation-delay: .20s; }
.syn-izgara .syn-kart:nth-child(n+6) { animation-delay: .25s; }

/* st.metric de aynı kart dilinde görünsün (diğer sekmeler) */
[data-testid="stMetric"] { background: #fff; border: 1px solid rgba(24,26,30,.10); border-radius: 16px; padding: 11px 15px;
    box-shadow: 0 1px 1px rgba(20,22,26,.05), 0 10px 22px -12px rgba(20,22,26,.22); }
[data-testid="stMetricLabel"] p { font-size: 10px !important; letter-spacing: 1.2px !important; font-weight: 600 !important;
    text-transform: uppercase !important; color: #46536b !important; }
[data-testid="stMetricValue"] { font-size: 24px !important; font-weight: 700 !important; color: #133273 !important; }

@media (prefers-reduced-motion: reduce) {
    .syn-baslik *, .syn-durum::before, .syn-kart { animation: none !important; transition: none !important; }
    .syn-baslik h1 .syn-metin { -webkit-text-fill-color: #0f1f3d; background: none; }
}
</style>
"""

# ── YENİ GÖRÜNÜM (16.12.2026): kullanıcının verdiği tasarım ──────────────────
# Açık yeşilimsi zemin, beyaz yuvarlak kartlar, zümrüt vurgu. Üst başlık sabit durur; sekmeler
# başlığın içindedir (dar ekranda başlıkta ayrı satır, telefonda / tablette ekranın altında çubuk).
# CSS'ten SONRA yüklenir; yalnız görünümü ezer, hiçbir bileşenin adı / anahtarı değişmez.
# Streamlit'in eski (data-baseweb) ve yeni (React Aria) yapısı birlikte hedeflenir.
TEMA = """
<style>
:root { --y-yazi:#0f172a; --y-ikinci:#475569; --y-soluk:#64748b; --y-cizgi:rgba(203,213,225,.72); --y-ic:#f8fafc;
    --y-yesil:#059669; --y-yesil-koyu:#047857; --y-yesil-zemin:rgba(16,185,129,.14);
    --y-golge:0 10px 30px -12px rgba(15,23,42,.09), 0 2px 8px -2px rgba(15,23,42,.04); }
.stApp { background:radial-gradient(circle at 22% 45%, #e8f5f1 0%, #f1f5f9 38%, #eef2f6 100%) fixed !important; }
[data-testid="stHeader"] { background:transparent !important; }
.block-container, [data-testid="stMainBlockContainer"] { max-width:1640px !important; padding:112px 16px 1.5rem !important; }

/* Yalnız stil taşıyan / sıfır yükseklikli bloklar satır aralığı kaplamasın */
[data-testid="stElementContainer"]:has([data-testid="stMarkdownContainer"] > style):not(:has([data-testid="stMarkdownContainer"] > :not(style):not(script))),
[data-testid="stElementContainer"]:has(> iframe[height="0"]) { position:absolute !important; height:0 !important; }

/* ── Üst başlık: sabit kart; 1. satır ad | sekmeler | Ana Sayfa, 2. satır durum + araçlar ── */
[data-testid="stHeader"] { pointer-events:none; }
[data-testid="stHeader"] button, [data-testid="stHeader"] [role="button"] { pointer-events:auto; }
[data-testid="stStatusWidget"] { position:fixed !important; right:18px; bottom:14px; top:auto !important; z-index:995; background:#fff;
    border:1px solid var(--y-cizgi); border-radius:999px; padding:2px 10px; }
.st-key-ust_baslik { position:fixed !important; top:8px; left:max(16px, calc(50vw - 804px)); right:max(16px, calc(50vw - 804px)); width:auto !important;
    z-index:980; gap:0 !important; background:#fff; border:1px solid var(--y-cizgi); border-radius:18px; padding:8px 16px 8px;
    box-shadow:var(--y-golge); }
.syn-baslik { background:transparent; border:0; border-radius:0; padding:0; margin:0; box-shadow:none; }
.syn-baslik-ust { flex-wrap:nowrap; align-items:center; min-height:40px; }
.syn-marka { display:flex; align-items:center; gap:10px; min-width:0; }
.syn-marka > .syn-kutu { width:34px; height:34px; }
.syn-baslik h1 { border:0 !important; font-size:16px !important; letter-spacing:-.01em !important; margin:0 !important; white-space:nowrap; line-height:1.2 !important; }
.syn-baslik h1 .syn-metin { background:linear-gradient(90deg, #0f172a 0%, #0f292e 25%, #059669 45%, #5eead4 50%, #059669 55%, #0f292e 75%, #0f172a 100%);
    background-size:200% 100%; -webkit-background-clip:text; background-clip:text; }
.syn-baslik .syn-alt { font-size:10.5px !important; letter-spacing:.01em !important; text-transform:none; font-weight:500 !important; color:var(--y-soluk) !important; white-space:nowrap; }
.syn-baslik .syn-sag { display:flex; flex-direction:column; align-items:flex-end; gap:3px; }
.syn-baslik a.syn-dugme { border-radius:999px; background:var(--y-ic); border-color:var(--y-cizgi); color:var(--y-yazi) !important; padding:4px 13px; font-size:11.5px; }
.syn-baslik a.syn-dugme:hover { border-color:#0d9488; color:var(--y-yesil-koyu) !important; }
.syn-durum { margin:7px 0 6px; padding:0; height:2px; display:block; }
.syn-durum::before { height:1px; background:linear-gradient(90deg, rgba(16,185,129,.15), #10b981, rgba(16,185,129,.15)); }
.syn-hazir { display:inline-flex; align-items:center; gap:7px; font-size:12px; font-weight:600; color:var(--y-yazi) !important; white-space:nowrap;
    padding-right:10px; border-right:1px solid #cbd5e1; line-height:1.4; }
.syn-hazir .syn-nokta { width:8px; height:8px; border-radius:50%; background:#10b981; box-shadow:0 0 6px #10b981; animation:synNokta 1.6s ease-in-out infinite; }
/* 2. satır: sütunlar içeriği kadar; araçlar sağa yaslı ve yalnız Enerji Diyagramı sekmesinde */
.st-key-ust_baslik [data-testid="stHorizontalBlock"] { gap:8px !important; align-items:center !important; flex-wrap:wrap; min-height:32px; }
.st-key-ust_baslik [data-testid="stColumn"] { flex:0 0 auto !important; width:auto !important; min-width:0 !important; }
.st-key-ust_baslik [data-testid="stColumn"]:nth-child(5) { margin-left:auto; width:420px !important; }
.st-key-ust_baslik [data-testid="stColumn"]:nth-child(6) { width:132px !important; }
.st-key-ust_baslik [data-testid="stMarkdownContainer"], .st-key-ust_baslik [data-testid="stMarkdownContainer"] p { margin:0 !important; }
.st-key-ust_baslik iframe { display:block; }
.st-key-ust_baslik .stButton > button, .st-key-ust_baslik [data-testid="stPopover"] button { min-height:30px !important; height:30px; padding:0 13px !important; border-radius:999px !important;
    background:var(--y-ic) !important; border:1px solid var(--y-cizgi) !important; box-shadow:none !important; color:var(--y-ikinci) !important; width:auto !important; }
.st-key-ust_baslik .stButton > button:hover, .st-key-ust_baslik [data-testid="stPopover"] button:hover { border-color:#0d9488 !important; color:var(--y-yesil-koyu) !important; }
.st-key-ust_baslik button p { font-size:12px !important; font-weight:500 !important; white-space:nowrap; color:inherit !important; }
.st-key-bildirim_uyari [data-testid="stPopover"] button { background:rgba(250,178,25,.14) !important; border-color:rgba(217,119,6,.5) !important; color:#8a5a00 !important; }
.st-key-bildirim_bilgi [data-testid="stPopover"] button, .st-key-bildirim_rapor [data-testid="stPopover"] button { background:rgba(16,185,129,.1) !important; border-color:rgba(5,150,105,.35) !important; color:var(--y-yesil-koyu) !important; }
[data-testid="stPopoverBody"]:has(.syn-bildirim) { width:min(680px, 92vw) !important; max-width:92vw !important; max-height:70vh; overflow-y:auto; border-radius:18px !important; }
.st-key-ed_gun [data-testid="stWidgetLabel"] { display:none !important; }
.st-key-ed_gun div[data-baseweb="select"] > div, .st-key-ed_gun [data-testid="stSelectbox"] [role="group"] { border-radius:999px !important; padding-left:8px; min-height:30px !important;
    height:30px; background:var(--y-ic) !important; }
.st-key-ed_gun input, .st-key-ed_gun [data-baseweb="select"] div { font-size:12px !important; line-height:1.3 !important; }
.stApp:has(.st-key-enerji_sekmeler > div [role="tab"]:nth-child(1):not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)[aria-selected="false"]) .st-key-ed_arac,
.stApp:has(.st-key-enerji_sekmeler > div [role="tab"]:nth-child(1):not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)[aria-selected="false"]) .st-key-ed_gun { visibility:hidden; }
/* dar ekranda araçlar alt satıra iner: gizliyken yer de tutmasın */
@media (max-width:1100px) { .stApp:has(.st-key-enerji_sekmeler > div [role="tab"]:nth-child(1):not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)[aria-selected="false"]) .st-key-ust_baslik [data-testid="stColumn"]:nth-child(n+5) { position:absolute; } }
@media (max-width:640px) { .syn-baslik .syn-sag { width:100%; flex-direction:row-reverse; align-items:center; justify-content:space-between; gap:8px; }
    .syn-baslik a.syn-dugme { white-space:nowrap; } }
.syn-serit { display:flex; align-items:center; gap:6px; flex-wrap:wrap; background:rgba(255,255,255,.88); border:1px solid var(--y-cizgi);
    border-radius:16px; padding:7px 14px; box-shadow:0 2px 8px -2px rgba(15,23,42,.05); }

/* ── SEKMELER: başlığın ortasında, açık gri çubuk içinde (panel içindeki alt sekmeler hariç) ── */
.st-key-enerji_sekmeler > div > .stTabs > div:has(> [role="tablist"]), .st-key-enerji_sekmeler .stTabs { transform:none !important; }
.st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { position:fixed !important; left:50% !important; top:17px !important; bottom:auto !important;
    transform:translateX(-50%) !important; z-index:985; width:max-content !important; max-width:calc(100vw - 64px); display:flex !important; gap:2px !important;
    overflow-x:auto !important; scrollbar-width:none; padding:3px !important; background:var(--y-ic) !important;
    border:1px solid var(--y-cizgi) !important; border-radius:12px !important; box-shadow:none !important; }
.st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)::-webkit-scrollbar { display:none; }
.st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)::before, .st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)::after { display:none !important; }
.st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { flex:0 0 auto; min-width:0 !important; height:auto !important; padding:6px 9px !important; margin:0 !important;
    justify-content:center; border:0 !important; border-radius:9px !important; box-shadow:none !important; background:transparent !important; }
.st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)::before, .st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)::after { display:none !important; }
.st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) p { display:flex !important; align-items:center; gap:5px; font-size:11.5px !important;
    font-weight:600 !important; line-height:1.3 !important; white-space:nowrap; margin:0 !important; color:var(--y-ikinci) !important; letter-spacing:0 !important; }
.st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) p::before { margin-right:0 !important; }
.st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *):hover { background:#eef2f6 !important; }
.st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)[aria-selected="true"] { background:var(--y-yesil-zemin) !important; }
.st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)[aria-selected="true"] p { color:var(--y-yesil-koyu) !important; }
.st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *):focus-visible { outline:2px solid #0d9488 !important; outline-offset:-2px; }
.st-key-enerji_sekmeler [data-baseweb="tab-highlight"], .st-key-enerji_sekmeler [data-baseweb="tab-border"],
.st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) .react-aria-SelectionIndicator { display:none !important; }
.st-key-enerji_sekmeler [role="tabpanel"], .stTabs [data-baseweb="tab-panel"] { background:transparent !important; border:0 !important; padding:0 !important; }
/* Sekmeler ad ile Ana Sayfa düğmesinin arasında, aynı satırda; yer azaldıkça önce sıklaşır, sonra simgesiz kalır */
@media (max-width:1670px) and (min-width:1241px) { .st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { left:calc(50% + 45px) !important; } }
@media (max-width:1499px) and (min-width:1241px) {
    .st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { gap:0 !important; } .st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { padding:6px !important; } .st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) p { font-size:11px !important; gap:4px; }
}
@media (max-width:1409px) and (min-width:1241px) { .st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) p::before { display:none !important; } }
/* Orta ekran: sekmeler ad satırının altında kendi satırında */
@media (max-width:1240px) and (min-width:1101px) {
    .st-key-ust_baslik .syn-durum { margin-top:46px; }
    .syn-baslik .syn-sag { flex-direction:row-reverse; align-items:center; gap:12px; }
    .st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { top:58px !important; }
    .block-container, [data-testid="stMainBlockContainer"] { padding-top:140px !important; }
}
/* Enerji Diyagramı pencereye sığar: alt boşluk ve dosya notu bu sekmede yer tutmaz */
@media (min-width:1101px) {
    .stApp:has(.st-key-enerji_sekmeler > div [role="tab"]:nth-child(1):not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)[aria-selected="true"]) [data-testid="stMainBlockContainer"] { padding-bottom:0 !important; }
    .stApp:has(.st-key-enerji_sekmeler > div [role="tab"]:nth-child(1):not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *)[aria-selected="true"]) .st-key-alt_not { display:none; }
}
/* Tablet / telefon: başlık akışta, sekmeler ekranın altında yüzen çubuk */
@media (max-width:1100px) {
    .st-key-ust_baslik { position:relative !important; top:0; left:0; right:0; width:100% !important; }
    .block-container, [data-testid="stMainBlockContainer"] { padding-top:14px !important; padding-bottom:6rem !important; }
    .syn-baslik-ust { flex-wrap:wrap; }
    .st-key-ust_baslik [data-testid="stColumn"]:nth-child(5) { margin-left:0; width:min(420px, 100%) !important; }
    .st-key-enerji_sekmeler [role="tablist"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { top:auto !important; bottom:14px !important; max-width:96vw; padding:6px 8px !important;
        background:rgba(255,255,255,.94) !important; border-radius:20px !important; box-shadow:0 14px 36px -10px rgba(15,23,42,.16), 0 4px 12px -4px rgba(15,23,42,.08) !important; }
    .st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { padding:7px 12px !important; border-radius:13px !important; }
    .st-key-enerji_sekmeler [role="tab"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) p { flex-direction:column; gap:4px; }
}

/* Sekme içindeki alt sekmeler (ör. Lokasyon Donanımı): hap düğmeler */
.st-key-enerji_sekmeler :is([role="tabpanel"], [data-testid="stTabPanel"]) [role="tablist"] { gap:6px !important; border-bottom:0 !important; box-shadow:none !important; padding:2px 0 8px !important; }
.st-key-enerji_sekmeler :is([role="tabpanel"], [data-testid="stTabPanel"]) [role="tab"] { border:1px solid var(--y-cizgi) !important; border-radius:999px !important; background:#fff !important;
    padding:7px 16px !important; height:auto !important; box-shadow:none !important; }
.st-key-enerji_sekmeler :is([role="tabpanel"], [data-testid="stTabPanel"]) [role="tab"][aria-selected="true"] { background:var(--y-yesil-zemin) !important; border-color:rgba(5,150,105,.45) !important; }
.st-key-enerji_sekmeler :is([role="tabpanel"], [data-testid="stTabPanel"]) [role="tab"] p { font-size:12.5px !important; font-weight:600 !important; color:var(--y-ikinci) !important; }
.st-key-enerji_sekmeler :is([role="tabpanel"], [data-testid="stTabPanel"]) [role="tab"][aria-selected="true"] p { color:var(--y-yesil-koyu) !important; }

.st-key-enerji_sekmeler [data-testid^="stTabsScroll"]:not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) { display:none !important; }   /* çubuk kendisi kayar */

/* ── Kartlar: beyaz, başlığı simge kutulu ve altı çizgili ── */
[class*="st-key-kart_"], [class*="st-key-vg_"] { background:rgba(255,255,255,.96) !important; border:1px solid var(--y-cizgi) !important;
    border-radius:24px !important; padding:16px 20px 18px !important; box-shadow:var(--y-golge) !important; }
[class*="st-key-kart_"]:hover { transform:none !important; box-shadow:var(--y-golge) !important; }
[class*="st-key-kart_"] > div:first-child { border-bottom:0; padding-bottom:0; }
[class*="st-key-kart_"] > div:first-child p { color:var(--y-yazi) !important; }
.syn-kutu { flex-shrink:0; display:inline-flex; align-items:center; justify-content:center; width:28px; height:28px; border-radius:9px; }
.syn-sec { color:var(--y-yazi) !important; letter-spacing:.05em !important; border-bottom:1px solid #e2e8f0; margin:0 0 12px; padding:0 0 9px; font-weight:800 !important; gap:9px; }
.syn-sec.syn-ara { border-bottom:0; border-top:1px solid #e2e8f0; margin:14px 0 8px; padding:13px 0 0; font-size:11.5px !important; color:var(--y-ikinci) !important; }
.syn-sec.syn-duz { border-bottom:0; margin:0; padding:0; }
.syn-sec .syn-sec-not { color:var(--y-soluk) !important; font-size:11px !important; }
.syn-sec.syn-duz .syn-sec-not { margin-left:0; color:var(--y-yesil-koyu) !important; font-weight:600 !important; }
.syn-kb { display:flex; align-items:center; gap:12px; padding:0 0 12px; margin:0 0 4px; border-bottom:1px solid #e2e8f0; }
.syn-kb.syn-duz { border-bottom:0; padding-bottom:0; }
.syn-kb .syn-kutu { width:38px; height:38px; border-radius:13px; }
.syn-kb .syn-kbb { font-size:16px !important; font-weight:800 !important; letter-spacing:-.01em; color:var(--y-yazi) !important; line-height:1.25; }
.syn-kb .syn-kba { font-size:12px !important; color:var(--y-soluk) !important; line-height:1.4; margin-top:1px; }
.syn-kb .syn-kbs { margin-left:auto; flex-shrink:0; padding:4px 12px; border-radius:999px; font-size:11.5px !important; font-weight:700 !important;
    background:rgba(16,185,129,.12); border:1px solid rgba(5,150,105,.28); color:var(--y-yesil-koyu) !important; white-space:nowrap; }
.syn-ab { display:flex; align-items:center; gap:8px; font-size:13px !important; font-weight:700 !important; color:var(--y-yazi) !important; padding-bottom:2px; }
.syn-mini { background:var(--y-ic); border:1px solid var(--y-cizgi); border-radius:13px; padding:9px 13px; display:flex; align-items:center; justify-content:space-between; gap:8px; min-width:0; }
.syn-mini .syn-et { font-size:11px !important; font-weight:700 !important; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.syn-mini .syn-dg { font-size:16px !important; font-weight:800 !important; color:var(--y-yazi) !important; line-height:1.3; white-space:nowrap; }
.syn-mini .syn-br { font-size:10.5px !important; font-weight:500 !important; color:var(--y-soluk) !important; margin-left:3px; }
.syn-mini .syn-alt { font-size:10.5px !important; color:var(--y-soluk) !important; }
.syn-mini .syn-alt.syn-kotu { color:#c0392b !important; font-weight:700 !important; }
.syn-mini > span { opacity:.75; flex-shrink:0; }
.syn-on { border-radius:16px; padding:13px 14px; margin-bottom:12px; background:rgba(16,185,129,.07); border:1px solid rgba(5,150,105,.25); }
.syn-on .syn-onb { display:flex; justify-content:space-between; flex-wrap:wrap; gap:4px 14px; font-size:12px !important; font-weight:700 !important; color:var(--y-yesil-koyu) !important; margin-bottom:9px; }
.syn-on .syn-onb span { color:#b45309 !important; font-size:11.5px !important; }
.syn-on .syn-onk { background:#fff; border:1px solid var(--y-cizgi); border-radius:12px; padding:8px 11px; min-width:0; }
.syn-on .syn-ont { font-size:10.5px !important; color:var(--y-soluk) !important; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }
.syn-on .syn-ond { font-size:13.5px !important; font-weight:800 !important; white-space:nowrap; margin-top:1px; }
.syn-kart, [data-testid="stMetric"] { background:#fff; border:1px solid var(--y-cizgi); border-radius:16px; padding:12px 14px;
    box-shadow:none; }
.syn-kart { background:var(--y-ic); }
.syn-kart:hover { border-color:rgba(13,148,136,.5); box-shadow:0 10px 24px -12px rgba(13,148,136,.3); }
.syn-kart .syn-ik { width:38px; height:38px; border-radius:12px; align-items:center; justify-content:center; }
.syn-kart .syn-et, [data-testid="stMetricLabel"] p { font-size:11px !important; letter-spacing:0 !important; text-transform:none !important;
    font-weight:600 !important; color:var(--y-ikinci) !important; }
.syn-kart .syn-dg { font-size:22px !important; font-weight:800 !important; letter-spacing:-.02em; color:var(--y-yazi) !important; }
.syn-kart .syn-br { font-size:11px !important; font-weight:600 !important; color:var(--y-soluk) !important; letter-spacing:0; }
.syn-kart .syn-alt { font-size:11px !important; color:var(--y-soluk) !important; }
[data-testid="stMetricValue"] { font-size:22px !important; font-weight:800 !important; letter-spacing:-.02em; color:var(--y-yazi) !important; }

/* Streamlit yazı bloğuna -1rem alt boşluk verir: sıkı kartlarda alttaki kutular başlığın çizgisine biniyordu */
.stApp [data-testid="stMarkdownContainer"]:has(> :is(.syn-kb, .syn-sec, .syn-ab, .syn-on, .syn-izgara)) { margin-bottom:0 !important; }

/* ── Başlıklar, ayraçlar, açıklamalar ── */
.stApp [data-testid="stHeading"] h1, .stApp [data-testid="stHeading"] h2, .stApp [data-testid="stHeading"] h3, .stMarkdown h3, .stMarkdown h4 {
    font-size:18px !important; font-weight:800 !important; letter-spacing:-.01em !important; color:var(--y-yazi) !important;
    border-bottom:0 !important; padding:4px 0 !important; margin-bottom:0 !important; }
.stApp hr { border-top:1px solid #dbe3ec !important; box-shadow:none !important; margin:16px 0 !important; }
.stCaption, [data-testid="stCaptionContainer"] { opacity:1 !important; }
[data-testid="stCaptionContainer"] p { color:var(--y-soluk) !important; }
.syn-izgara { grid-template-columns:repeat(auto-fit, minmax(var(--min, 210px), 1fr)); }
@media (min-width:1101px) { .syn-izgara.syn-bes { grid-template-columns:repeat(5, minmax(0, 1fr)); } .syn-izgara.syn-yedi { grid-template-columns:repeat(7, minmax(0, 1fr)); } }
[data-testid="stAlert"] { border-radius:16px !important; border:1px solid var(--y-cizgi) !important; overflow:hidden; }

/* ── Veri Girişi formu: her bölüm ayrı kart, sütunlar iç kutu; tarih satırı ilk karta bitişik ── */
[data-testid="stForm"] { background:transparent !important; border:0 !important; padding:0 !important; box-shadow:none !important; }
.st-key-vg_ust { border-radius:24px 24px 0 0 !important; border-bottom:0 !important; padding-bottom:12px !important; box-shadow:none !important; margin-bottom:-1rem; }
.st-key-vg_gunluk { border-radius:0 0 24px 24px !important; border-top:0 !important; padding-top:2px !important; }
[data-testid="stForm"] [data-testid="stColumn"]:not(:has([data-testid="stFormSubmitButton"])):not([data-testid="stColumn"] *) { background:var(--y-ic); border:1px solid var(--y-cizgi);
    border-radius:16px; padding:14px 16px 16px; }
.st-key-veri_tuketim [data-testid="stColumn"] { border-top:3px solid #0284c7 !important; }
.st-key-veri_tuketim [data-testid="stColumn"]:has(.syn-ab.kojen) { border-top-color:#059669 !important; }
.st-key-veri_tuketim [data-testid="stColumn"]:has(.syn-ab.sebeke) { border-top-color:#6d28d9 !important; }
.st-key-veri_tuketim [data-testid="stColumn"]:has(.syn-ab.mcc) { border-top-color:#d97706 !important; }
.stApp .syn-ab.trdp { color:#0369a1 !important; } .stApp .syn-ab.kojen { color:#047857 !important; } .stApp .syn-ab.sebeke { color:#6d28d9 !important; } .stApp .syn-ab.mcc { color:#b45309 !important; }
.st-key-vg_gunluk .stCheckbox { background:#fff; border:1px solid var(--y-cizgi); border-radius:12px; padding:9px 12px; width:100% !important; }

/* ── Girdiler ── */
.stApp label, .stApp label p { text-shadow:none !important; }
.stApp [data-testid="stWidgetLabel"] p { font-size:12px !important; font-weight:600 !important; color:var(--y-ikinci) !important; letter-spacing:0 !important; }
[data-testid="stNumberInputContainer"], [data-testid="stNumberInput"] > div:not([data-testid="stWidgetLabel"]),
[data-testid="stTextInputRootElement"], [data-testid="stDateInput"] [data-baseweb="input"], [data-testid="stDateInput"] [role="group"],
div[data-baseweb="select"] > div, [data-testid="stSelectbox"] [role="group"], [data-testid="stMultiSelect"] [role="group"] {
    background:#fff !important; border:1px solid #d5dde7 !important; border-radius:12px !important; box-shadow:none !important; overflow:hidden; }
[data-testid="stNumberInputContainer"]:focus-within, [data-testid="stTextInputRootElement"]:focus-within, [data-testid="stDateInput"] [data-baseweb="input"]:focus-within,
div[data-baseweb="select"] > div:focus-within, [data-testid="stSelectbox"] [role="group"]:focus-within {
    border-color:#0d9488 !important; box-shadow:0 0 0 3px var(--y-yesil-zemin) !important; }
[data-testid="stNumberInput"] > div:has(> [data-testid="stNumberInputContainer"]) { border:0 !important; border-radius:0 !important; background:transparent !important; overflow:visible; }
.stApp .stNumberInput input, .stApp .stTextInput input, .stApp .stDateInput input, .stApp .stSelectbox input {
    border:0 !important; box-shadow:none !important; border-radius:0 !important; font-size:13px !important; font-weight:600 !important; color:var(--y-yazi) !important; }
[data-testid="stNumberInput"] [data-baseweb="input"], [data-testid="stNumberInput"] [data-baseweb="base-input"],
[data-testid="stTextInput"] [data-baseweb="base-input"], [data-testid="stDateInput"] [data-baseweb="base-input"] { border:0 !important; box-shadow:none !important; border-radius:0 !important; }
[data-testid="stNumberInput"] button { border:0 !important; border-left:1px solid #e2e8f0 !important; border-radius:0 !important; background:var(--y-ic) !important; color:var(--y-soluk) !important; }
[data-testid="stNumberInput"] button:hover { background:var(--y-yesil-zemin) !important; color:var(--y-yesil-koyu) !important; }
[data-testid="stMultiSelect"] [data-tag], [data-baseweb="tag"] { background:rgba(2,132,199,.12) !important; border:1px solid rgba(2,132,199,.25) !important; border-radius:8px !important; }
[data-testid="stMultiSelect"] [data-tag] span, [data-baseweb="tag"] span { color:#075985 !important; }

/* ── Düğmeler: olağan beyaz hap; kaydeden / üreten düğme dolu yeşil ── */
.stButton > button, .stApp [data-testid="stDownloadButton"] button, .stApp [data-testid="stFileUploader"] button {
    background:#fff !important; color:var(--y-ikinci) !important; border:1px solid #d5dde7 !important; border-radius:12px !important;
    font-size:13px !important; font-weight:600 !important; box-shadow:0 2px 6px -3px rgba(15,23,42,.12) !important; }
.stApp .stButton > button *, .stApp [data-testid="stDownloadButton"] button * { color:inherit !important; }
.stButton > button p, .stApp [data-testid="stDownloadButton"] button p { font-size:13px !important; }
.stButton > button:hover, .stApp [data-testid="stDownloadButton"] button:hover, .stApp [data-testid="stFileUploader"] button:hover {
    background:#f0fdf9 !important; border-color:#0d9488 !important; color:var(--y-yesil-koyu) !important; }
.stApp [data-testid="stFormSubmitButton"] button, .stApp .st-key-pdf_generate_btn button, .stApp .st-key-monthly_report_generate_btn button, .stApp .st-key-btn_bulk_import button {
    background:#047857 !important; color:#fff !important; border:1px solid #047857 !important; border-radius:12px !important; font-weight:700 !important;
    box-shadow:0 8px 18px -8px rgba(5,150,105,.55) !important; }
.stApp [data-testid="stFormSubmitButton"] button * { color:#fff !important; }
.stApp [data-testid="stFormSubmitButton"] button:hover, .stApp .st-key-pdf_generate_btn button:hover, .stApp .st-key-monthly_report_generate_btn button:hover,
.stApp .st-key-btn_bulk_import button:hover { background:#065f46 !important; color:#fff !important; }
.stApp [data-testid="stForm"] [data-testid="stColumn"]:nth-child(n+2) [data-testid="stFormSubmitButton"] button { background:#fff !important; border-color:#d5dde7 !important; box-shadow:none !important; }
.stApp [data-testid="stForm"] [data-testid="stColumn"]:nth-child(n+2) [data-testid="stFormSubmitButton"] button * { color:var(--y-ikinci) !important; }
.st-key-daily_report_btn button, .st-key-monthly_report_btn button { border-radius:999px !important; }

/* ── Açılır kutular, dosya alanı, tablolar ── */
[data-testid="stExpander"] { border:1px solid var(--y-cizgi) !important; border-radius:20px !important; background:rgba(255,255,255,.88) !important; box-shadow:0 2px 8px -2px rgba(15,23,42,.05); }
[data-testid="stExpander"] details { border:0 !important; }
[data-testid="stExpander"] summary { background:transparent !important; }
[data-testid="stExpander"] summary:hover { background:#f0fdf9 !important; }
[data-testid="stExpander"] > div > div { background:transparent !important; }
[data-testid="stFileUploader"] { background:transparent !important; border:0 !important; padding:0 !important; }
[data-testid="stFileUploaderDropzone"] { background:var(--y-ic) !important; border:2px dashed #cbd5e1 !important; border-radius:16px !important; padding:20px !important; }
[data-testid="stFileUploaderDropzone"]:hover { border-color:#10b981 !important; }
.stDataFrame { border-radius:16px !important; border-color:var(--y-cizgi) !important; }
.st-key-grafik_alani { background:transparent; border:0; padding:0; box-shadow:none; }
/* Dönem seçiciler: başlık satırında küçük kutular */
.st-key-donem_ust div[data-baseweb="select"] > div, .st-key-donem_ust [data-testid="stSelectbox"] [role="group"] { background:var(--y-ic) !important; min-height:34px !important; }
.syn-sc { text-align:right; font-size:10.5px !important; font-weight:700 !important; letter-spacing:.05em; color:var(--y-soluk) !important; white-space:nowrap; }

/* ── SIKI ÖLÇÜ (kullanıcı 16.12.2026): bütün sekmeler Enerji Diyagramı'nın yazı / kutu ölçüsünde.
   Streamlit ölçüleri rem'dir, kökten küçülür; bizim px yazılanlar aynı orana indirilir. Tablet ve telefonda
   dokunma alanı küçülmesin diye uygulanmaz. ── */
@media (min-width:1101px) {
    html { font-size:13px !important; }
    [class*="st-key-kart_"], [class*="st-key-vg_"] { border-radius:18px !important; padding:11px 15px 13px !important; }
    [class*="st-key-kart_"], [class*="st-key-vg_"], [class*="st-key-kart_"] [data-testid="stVerticalBlock"], [class*="st-key-vg_"] [data-testid="stVerticalBlock"] { gap:.55rem !important; }
    .st-key-vg_ust { border-radius:18px 18px 0 0 !important; padding-bottom:8px !important; }
    .st-key-vg_gunluk { border-radius:0 0 18px 18px !important; padding-top:0 !important; }
    [data-testid="stForm"] [data-testid="stColumn"]:not(:has([data-testid="stFormSubmitButton"])):not([data-testid="stColumn"] *) { border-radius:13px; padding:9px 12px 11px; }
    .syn-kb { gap:10px; padding-bottom:8px; margin-bottom:2px; } .syn-kb .syn-kutu { width:30px; height:30px; border-radius:10px; } .syn-kb .syn-kutu svg { width:16px; height:16px; }
    .syn-kb .syn-kbb { font-size:14px !important; } .syn-kb .syn-kba { font-size:11px !important; } .syn-kb .syn-kbs { font-size:10.5px !important; padding:3px 10px; }
    .syn-sec { font-size:11px !important; margin-bottom:8px; padding-bottom:6px; } .syn-sec .syn-kutu { width:24px; height:24px; border-radius:8px; } .syn-sec .syn-kutu svg { width:14px; height:14px; }
    .syn-sec.syn-ara { font-size:10.5px !important; margin:9px 0 6px; padding-top:9px; } .syn-sec .syn-sec-not { font-size:10.5px !important; }
    .syn-ab { font-size:12px !important; gap:6px; padding-bottom:0; } .syn-ab svg { width:14px; height:14px; }
    .syn-izgara { gap:8px; }
    .syn-kart, [data-testid="stMetric"] { border-radius:13px; padding:7px 11px; } .syn-kart { gap:10px; }
    .syn-kart .syn-ik { width:31px; height:31px; border-radius:10px; } .syn-kart .syn-ik svg { width:17px; height:17px; }
    .syn-kart .syn-et, [data-testid="stMetricLabel"] p { font-size:10.5px !important; }
    .syn-kart .syn-dg, [data-testid="stMetricValue"] { font-size:17px !important; }
    .syn-kart .syn-br, .syn-kart .syn-alt { font-size:10px !important; }
    .syn-mini { border-radius:11px; padding:5px 11px; } .syn-mini .syn-et { font-size:10.5px !important; } .syn-mini .syn-dg { font-size:14px !important; }
    .syn-mini .syn-br, .syn-mini .syn-alt { font-size:10px !important; } .syn-mini svg { width:15px; height:15px; }
    .syn-on { border-radius:13px; padding:8px 11px; margin-bottom:6px; } .syn-on .syn-onb { font-size:11px !important; margin-bottom:6px; } .syn-on .syn-onb span { font-size:10.5px !important; }
    .syn-on .syn-onk { border-radius:10px; padding:5px 9px; } .syn-on .syn-ont { font-size:10px !important; } .syn-on .syn-ond { font-size:12px !important; }
    .stApp [data-testid="stHeading"] h1, .stApp [data-testid="stHeading"] h2, .stApp [data-testid="stHeading"] h3, .stMarkdown h3, .stMarkdown h4 { font-size:14.5px !important; padding:2px 0 !important; }
    .stApp hr { margin:8px 0 !important; }
    .stApp [role="tabpanel"] table th, .stApp [role="tabpanel"] table td, .stApp [data-testid="stTabPanel"] table th, .stApp [data-testid="stTabPanel"] table td { font-size:11px !important; padding:5px 8px !important; }
    .stApp [class*="st-key-kart_"] [data-testid="stCaptionContainer"] p, .stApp [data-testid="stCaptionContainer"] p { font-size:11px !important; }
    [data-testid="stAlert"] { border-radius:12px !important; }
    .stApp [data-testid="stWidgetLabel"] p { font-size:11px !important; }
    .stApp .stNumberInput input, .stApp .stTextInput input, .stApp .stDateInput input, .stApp .stSelectbox input { font-size:12px !important; padding-top:4px !important; padding-bottom:4px !important; }
    .stApp .stTextInput input, .stApp .stDateInput input, .stApp .stNumberInput input { min-height:0 !important; }
    [data-testid="stNumberInputContainer"], [data-testid="stTextInputRootElement"], [data-testid="stDateInput"] [data-baseweb="input"], [data-testid="stDateInput"] [role="group"],
    div[data-baseweb="select"] > div, [data-testid="stSelectbox"] [role="group"], [data-testid="stMultiSelect"] [role="group"] { border-radius:10px !important; }
    .stButton > button, .stApp [data-testid="stDownloadButton"] button, .stApp [data-testid="stFileUploader"] button, .stApp [data-testid="stFormSubmitButton"] button {
        font-size:12px !important; border-radius:10px !important; min-height:32px !important; padding:4px 14px !important; }
    .stButton > button p, .stApp [data-testid="stDownloadButton"] button p, .stApp [data-testid="stFormSubmitButton"] button p { font-size:12px !important; }
    .st-key-daily_report_btn button, .st-key-monthly_report_btn button { border-radius:999px !important; min-height:30px !important; }
    .st-key-vg_gunluk .stCheckbox { border-radius:10px; padding:5px 10px; }
    [data-testid="stFileUploaderDropzone"] { border-radius:12px !important; padding:11px 14px !important; }
    .st-key-donem_ust div[data-baseweb="select"] > div, .st-key-donem_ust [data-testid="stSelectbox"] [role="group"] { min-height:30px !important; }
}
</style>
"""

# Sekme sırası ile simge eşlemesi (Synapse simgeleri)
SEKMELER = [
    ("Enerji Diyagramı", "trdp"),
    ("Veri Girişi", "kayit"),
    ("Dashboard", "grafik"),
    ("PDF Rapor", "takvim"),
    ("Veri Görüntüleme", "verim"),
    ("Aylık Birleşik Rapor", "yonetim"),
    ("Tahmin & Trend", "zeka"),
    ("Lokasyon Donanımı", "ayar"),
]
SEKME_KAP = "enerji_sekmeler"


def sekme_css() -> str:
    """Sekme adlarının önüne Synapse'in hareketli simgeleri."""
    if not IK:
        return ""
    kurallar = "".join(
        IK.etiket_css('.st-key-%s [role="tab"]:nth-child(%d):not(:is([role="tabpanel"], [data-testid="stTabPanel"]) *) p' % (SEKME_KAP, i + 1), simge, 16)
        for i, (_, simge) in enumerate(SEKMELER))
    return "<style>" + kurallar + "</style>"


def baslik_html(baslik: str, alt: str, dugmeler: list) -> str:
    """Üst başlığın ilk satırı: ad | (sekmeler buraya oturur) | düğmeler. dugmeler: [(etiket, simge, href)]."""
    e = _html.escape
    d_html = "".join(
        '<a class="syn-dugme" href="%s" target="_top">%s<span>%s</span></a>'
        % (e(href, quote=True), ikon(simge, 14), e(etiket)) for etiket, simge, href in dugmeler)
    return (
        '<div class="syn-baslik"><div class="syn-baslik-ust"><div class="syn-marka">%s<div>'
        '<h1><span class="syn-metin">%s</span></h1>'
        '<div class="syn-alt">%s</div></div></div>'
        '<div class="syn-sag"><div class="syn-dugmeler">%s</div></div></div>'
        '<div class="syn-durum"></div></div>'
        % (_kutu("enerji", 20), e(baslik), e(alt), d_html))


def durum_html(durum: str) -> str:
    """Üst başlığın ikinci satırındaki durum yazısı (Sistem Hazır)."""
    return '<span class="syn-hazir"><span class="syn-nokta"></span>%s</span>' % _html.escape(durum)


def _kutu(simge: str, boyut: int) -> str:
    """Kendi renginin açık tonunda kutu içinde simge."""
    return '<span class="syn-kutu" style="background:%s1f;">%s</span>' % (renk(simge), ikon(simge, boyut))


def bolum(baslik: str, simge: str = "", notu: str = "", tur: str = "") -> str:
    """Bölüm başlığı (ÖZET, KOJEN & KAYNAK gibi). tur: "" kart başlığı · "ara" kart içi ara başlık ·
    "duz" yanında seçici olan başlık (çizgisiz)."""
    e = _html.escape
    return ('<div class="syn-sec%s">%s%s%s</div>'
            % (" syn-" + tur if tur else "",
               (ikon(simge, 16) if tur == "ara" else _kutu(simge, 16)) if simge else "", e(baslik),
               '<span class="syn-sec-not">%s</span>' % e(notu) if notu else ""))


def kart_basi(simge: str, baslik: str, aciklama: str = "", rozet: str = "", cizgi: bool = True) -> str:
    """Sayfa / kart başlığı: simge kutusu + ad + açıklama, sağda rozet."""
    e = _html.escape
    return ('<div class="syn-kb%s">%s<div><div class="syn-kbb">%s</div>%s</div>%s</div>'
            % ("" if cizgi else " syn-duz", _kutu(simge, 20), e(baslik),
               '<div class="syn-kba">%s</div>' % e(aciklama) if aciklama else "",
               '<span class="syn-kbs">%s</span>' % e(rozet) if rozet else ""))


def alt_baslik(simge: str, baslik: str, aciklama: str = "") -> str:
    """Form sütununun başlığı (simgesi solda); sınıfı simge adıdır, sütun rengi ondan gelir."""
    e = _html.escape
    return '<div class="syn-ab %s">%s%s%s</div>' % (
        e(simge), ikon(simge, 16), e(baslik),
        '<span style="font-weight:500;font-size:11.5px;color:#64748b;">%s</span>' % e(aciklama) if aciklama else "")


def mini_kart(simge: str, etiket: str, deger: str, birim: str = "", alt: str = "", alt_sinif: str = "") -> str:
    """Küçük kart: renkli etiket, değer, simge sağda. Değer METİN olarak gelir."""
    e = _html.escape
    return ('<div class="syn-mini"><div style="min-width:0;"><div class="syn-et" style="color:%s !important;">%s</div>'
            '<div class="syn-dg">%s<span class="syn-br">%s</span></div>%s</div><span>%s</span></div>'
            % (renk(simge), e(etiket), e(deger), e(birim),
               '<div class="syn-alt %s">%s</div>' % (alt_sinif, e(alt)) if alt else "", ikon(simge, 18)))


def onizleme(kalemler: list, uyari: str = "") -> str:
    """Otomatik Hesap Önizleme kutuları. kalemler: [(etiket, değer metni, renk)]."""
    e = _html.escape
    return ('<div class="syn-on"><div class="syn-onb">Otomatik Hesap Önizleme%s</div>'
            '<div class="syn-izgara syn-yedi" style="--min:130px;margin:0;">%s</div></div>'
            % ("<span>⚠ %s</span>" % e(uyari) if uyari else "", "".join(
                '<div class="syn-onk"><div class="syn-ont" title="%s">%s</div><div class="syn-ond" style="color:%s !important;">%s</div></div>'
                % (e(a, quote=True), e(a), r, e(d)) for a, d, r in kalemler)))


def kart(simge: str, etiket: str, deger: str, birim: str = "", alt: str = "", alt_sinif: str = "") -> str:
    """Synapse KPI kartı. Değer METİN olarak gelir, olduğu gibi yazılır."""
    e = _html.escape
    return ('<div class="syn-kart"><div class="syn-ik" style="background:%s1f;">%s</div><div class="syn-ic">'
            '<div class="syn-et">%s</div>'
            '<div class="syn-dg">%s<span class="syn-br">%s</span></div>%s</div></div>'
            % (renk(simge), ikon(simge, 21), e(etiket), e(deger), e(birim),
               '<div class="syn-alt %s">%s</div>' % (alt_sinif, e(alt)) if alt else ""))


def izgara(kartlar: list, min_px: int = 210, sinif: str = "") -> str:
    """sinif "syn-bes": geniş ekranda satırda tam beş kart."""
    return '<div class="syn-izgara%s" style="--min:%dpx;">%s</div>' % (
        " " + sinif if sinif else "", min_px, "".join(kartlar))


def degisim(pct, ters: bool = True):
    """(metin, sınıf). Tüketimde artış kötü (ters=True): ▲ kırmızı, ▼ yeşil."""
    if pct is None:
        return "", ""
    yukari = pct > 0
    sinif = ("syn-kotu" if yukari else "syn-iyi") if ters else ("syn-iyi" if yukari else "syn-kotu")
    return ("%s %%%s" % ("▲" if yukari else "▼", f"{abs(pct):.1f}".replace(".", ","))), sinif
