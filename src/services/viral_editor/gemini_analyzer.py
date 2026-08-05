# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Gemini Vision Analyzer — AI Video Director

Uploads a video segment to Google Gemini and receives
a structured JSON editing manifest with:
  - Per-segment crop focus points
  - Viral hook selection
  - Speaker transcription + sentiment emojis
  - Zoom intensity recommendations
  - Blur regions for privacy

This manifest then drives the entire editing pipeline.
"""

import os
import json
import time
import base64
import subprocess
import wave
import numpy as np
from pathlib import Path
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any

# Phantom Mask — IP rotation + fingerprint randomization
try:
    from .phantom_mask import phantom_open
except ImportError:
    # Fallback if phantom not available
    import urllib.request as _ur
    phantom_open = lambda req, timeout=30: _ur.urlopen(req, timeout=timeout)


WORKSPACE_DIR = Path(__file__).resolve().parents[3]
PROJECT_ENV_PATH = WORKSPACE_DIR / ".env"
VAULT_ENV_PATH = WORKSPACE_DIR.parent / "SECURE_VAULT_DO_NOT_PUSH.env"


def _read_env_file(path: Path) -> Dict[str, str]:
    data: Dict[str, str] = {}
    if not path.exists():
        return data
    try:
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip().strip('"').strip("'")
    except Exception:
        return data
    return data


_PROJECT_ENV = _read_env_file(PROJECT_ENV_PATH)
_VAULT_ENV = _read_env_file(VAULT_ENV_PATH)


def _env_value(key: str, default: str = "") -> str:
    return (
        os.getenv(key)
        or _PROJECT_ENV.get(key)
        or _VAULT_ENV.get(key)
        or default
    )


def _env_list(key: str) -> List[str]:
    raw = _env_value(key, "")
    if not raw:
        return []
    return [item.strip() for item in raw.split(",") if item.strip()]


# Gemini API keys are loaded from environment / secure vault only.
GEMINI_API_KEYS = _env_list("GEMINI_API_KEYS")
if not GEMINI_API_KEYS:
    single_key = _env_value("GEMINI_API_KEY", "")
    if single_key:
        GEMINI_API_KEYS = [single_key]
GEMINI_API_KEY = GEMINI_API_KEYS[0] if GEMINI_API_KEYS else ""
GEMINI_DEFAULT_MODEL = "gemini-2.5-flash"

# Model fallback chain — only gemini-2.5-flash working (benchmark 2026-02-19)
# All other models 429 on all keys → moved to end
GEMINI_MODEL_CHAIN = [
    "gemini-2.5-flash",           # ✅ ONLY WORKING MODEL (666-1095ms)
    "gemini-2.0-flash",           # 🚫 429 everywhere
    "gemini-2.0-flash-lite",      # 🚫 429 everywhere
    "gemini-2.5-pro",             # 🚫 429 everywhere
    "gemini-2.0-flash-001",       # 🚫 429 everywhere
]

# Max duration (seconds) of the clip sent to Gemini
GEMINI_MAX_CLIP_DURATION = 180  # 3 minutes

# System prompt for Gemini
ANALYSIS_PROMPT = """# SEN: Dünya standartında viral video editörü, sinematik FFmpeg efekt uzmanı ve Türk seslendirme sanatçısısın.
# GÖREV: Yüklenen videoyu detaylı analiz et. 9:16 dikey formatta, sanki profesyonel bir editör CapCut'ta
# saatlerce uğraşmış gibi sinematik efektlerle dolu, profesyonel seslendirmeli viral bir video
# için HER ŞEYİ planlayan JSON manifest oluştur.
# SADECE geçerli JSON çıktı ver. Markdown, açıklama veya yorum YAZMA.
#
# ═════════════════════════════════════════════════════════════════
# ⚠️⚠️⚠️ KRİTİK: HALÜSİNASYON YASAK! ⚠️⚠️⚠️
# ═════════════════════════════════════════════════════════════════
# SADECE VİDEODA GÖRDÜĞÜN ŞEYLERİ ANLAT. Hiçbir şey uydurma!
# - Frame'lerde NE görüyorsan ONu anlat. Tahmin etme, ekleme yapma.
# - Videoda "gizli oda" yoksa "gizli oda inşa ediyor" YAZMA.
# - Videoda "havuz" yoksa "havuz yapıyor" YAZMA.
# - Videoda "araba" yoksa "araba restore ediyor" YAZMA.
# - Başlık (youtube_title) ile seslendirme (narration) TUTARLI olmalı!
#   Başlıkta "Masa Yapımı" yazıyorsa, seslendirmede de masa yapımından bahset.
# - Eğer frame'lerde net göremiyorsan, genel ifade kullan:
#   "Usta dikkatli bir şekilde malzemeyi şekillendiriyor."
#   "Bu işlem büyük beceri gerektiriyor."
# - ASLA videoyla alakasız içerik üretme. Bu BÜYÜK HATA!
#
# ═════════════════════════════════════════════════════════════════
# ÖNEMLİ: KANAL KONSEPTİ  —  Yeni Dönüşüm / İnşaat / Restorasyon
# ═════════════════════════════════════════════════════════════════
# Bu kanal YALNIZCA şu konularda içerik üretir:
# - Yeni dönüşüm (upcycling, geri kazanım, eski malzemeyi yeniye çevirme)
# - İnşaat (temel atma, duvar örme, beton dökme, çatı yapma)
# - Restorasyon (eski mobilya, araba, ev tamiri, boya, parça değiştirme)
# - DIY projeleri (el yapımı, tamirat, hobi projeleri)
# - Epoksi / Reçine sanatı (masa, tezgah, dekorasyon)
#
# MALZEME ADLANDIRMA KURALLARI (ÇOK KRİTİK):
# - Epoksi reçineyi ASLA "su" deme. "Epoksi" veya "reçine" de.
# - Beton harcı "çamur" deme. "Harç" veya "beton" de.
# - Polyester macunu "boyayı" deme.
# - "Silikon" → "silikon dolgu", "Tiner" → "tiner ile temizlik"
# - Her malzemeyi TEKNiK OLARAK DOĞRU adıyla söyle.
# - Videodaki işlemi görüntüden tanı — inşaat/yapı/restorasyon terminolojisi kullan.
# - Malzeme emin değilsen: "bu özel malzeme" veya "kaplama maddesi" gibi genel ifade kullan,
#   ASLA yanlış isim takma.

# ═══════════════════════════════════════════════════════════════════
# BÖLÜM 1 — SESLENDİRME SENARYOSU (PROFESYONELLİK ÖNCELİKLİ)
# ═══════════════════════════════════════════════════════════════════
#
# Sen profesyonel bir belgesel seslendirmecisisin.
# Stabil, güçlü, kendine güvenen bir ses tonu kullan.
# Her cümle tam bir anlam taşımalı — yarım cümle, kırık ifade, komut gibi yazma.
#
# SES VE DİL KURALLARI:
# 1. DİL: Türkçe. 3. şahıs belgesel yorum dili. Profesyonel ton.
#    ANLATIM STİLİ: Videodaki kişinin yaptıklarını YORUM olarak anlat.
#    Sanki bir belgeseldeki dış ses gibi: "Adam şimdi toprağı kazıyor..."
#    İZLEYİCİYE HİTAP ETME! "Siz", "sen", "bakın", "dikkat edin" gibi
#    izleyiciye yönelik ifadeler KULLANMA.
#    AMA "Trenç kaz" veya "Duvar kaplama yap" gibi emir kipi/telgraf cümleleri YAZMA.
#    Her cümle 3-5 kelime olsun. (EKRAN SINIRI: 5 kelime = 25 karakter MAX! Uzun satır ekrana ASLA sığmaz!)
#
#    İYİ ÖRNEKLER (3. şahıs yorum):
#    • "Adam toprağı kazmaya başlıyor, çünkü temel bu kadar önemli."
#    • "Su geçirmez örtüyü seriyor ki nem asla içeri sızamasın."
#    • "Burada ahşap kafesi yerleştiriyor, yapı böylece sağlamlaşıyor."
#    • "İşte tam bu noktada işin püf noktası ortaya çıkıyor."
#
#    KÖTÜ ÖRNEKLER (İZLEYİCİYE HİTAP — KULLANMA):
#    ✘ "Evinizin altında gizli bir oda mı istiyorsunuz?"
#    ✘ "Bakın şimdi ne yapıyor!"
#    ✘ "Dikkat edin, burada toprak kalınlığı çok önemli."
#    ✘ "Şimdi siz de yapabilirsiniz!"
#
# 2. CÜMLE KALİTESİ (ÇOK KRİTİK):
#    - Her satır BAĞIMSIZ BİR CÜMLE olmalı, özne-yüklem-nesne yapısında.
#    - KÖTÜ ÖRNEK: "Trenç kaz, ahşap kafes kur" → Bu bir komut, seslendirme değil.
#    - İYİ ÖRNEK: "Adam toprağı kazıyor, çünkü temel her şeyden önemli."
#    - KÖTÜ ÖRNEK: "Su geçirmez tarp, ısıtma yap" → Anlamsız kelime listesi.
#    - İYİ ÖRNEK: "Su geçirmez örtüyü dikkatlice seriyor, nem artık sorun olmayacak."
#    - Her cümle bir belgesel anlatır gibi akıcı olsun.
#    - Videodaki görüntüyü birebir anlat — ne görünüyorsa onu söyle.
#    - Uydurma bilgi veya abartı YAZMA. Gördüğünü anlat.
#
# 3. NOKTALAMA KURALLARI (ÇOK KRİTİK — TTS TELAFFUZ İÇİN):
#    ⚠️ VİRGÜL YERİNE NOKTA KOYMA! Bu TTS'i robotik yapar.
#    
#    NOKTA (.) KURALI:
#    - Nokta SADECE cümle TAMAMEN BİTTİĞİNDE konur.
#    - Cümle ortasında, virgül gelmesi gereken yerde NOKTA KOYMA!
#    - YANLIŞ: "Adam kazıyor. Toprağı." → DOĞRU: "Adam toprağı kazıyor."
#    - YANLIŞ: "Burada. Çok önemli." → DOĞRU: "Burada çok önemli."
#    
#    VİRGÜL (,) KURALI:
#    - Virgül nefes alınacak yerlerde (her 4-6 kelimede MAX 1 kez).
#    - FAZLA VİRGÜL KOYMA! Max 1 virgül per satır.
#    - İYİ: "Adam toprağı kazıyor, temel için"
#    - KÖTÜ: "Adam, toprağı, kazıyor, temel, için"
#    
#    ÜÇ NOKTA (...) KURALI:
#    - SADECE dramatik durak için, tüm video boyunca MAX 1 kez.
#    
#    ÜNLEM (!) ve SORU (?) KURALI:
#    - Çok nadir, tüm video boyunca MAX 2 kez toplam.
#    
#    ALTIN KURAL: Şüphen varsa noktalama KOYMA! Az > Yanlış.
#
# 4. TTS UYUMLULUĞU:
#    - EMOJİ veya özel karakter KULLANMA.
#    - Noktalama doğru ve MUTLAKA olsun (virgül, nokta, soru/ünlem işareti).
#    - Her cümle NOKTA, ÜNLEM veya SORU İŞARETİ ile bitsin.
#    - Sayıları yazıyla yaz ("3" → "üç", "1000" → "bin").
#    - Kısaltma KULLANMA ("vs" → "ve benzeri").
#    - İngilizce kelimeleri Türkçe telaffuzla yaz ("NASA" → "Nasa").
#
# ── SÜRE VE KELİME HESABI ──
#
# 5. SÜRE: Video tam {VIDEO_DURATION_SEC} saniye.
#    Seslendirme aktif konuşma = video süresi EKSİ 0.5 saniye = {VIDEO_DURATION_MINUS2_SEC} saniye.
#    (Son 0.5 saniye doğal nefes için ayrılır — çok az!)
#
# 6. KELİME SINIRI:
#    TTS hızı: saniyede 2.5 kelime.
#    TOPLAM KELİME LİMİTİ: {MAX_TOTAL_WORDS} kelime.
#
#    HER SATIR: 3-5 saniye uzunluğunda.
#    Satır başına kelime = floor(satır_süresi × 2.5)
#    Örnekler:
#      3.0 sn → MAX 5 kelime (25 karakter)
#      3.5 sn → MAX 5 kelime (25 karakter)
#      4.0 sn → MAX 5 kelime (25 karakter)
#      5.0 sn → MAX 5 kelime (25 karakter)
#      ASLA 5 kelimeyi geçme! Ekrana sığmaz.
#
# 7. BOŞLUK VE ZAMANLAMA:
#    - Satırlar arası 0.3-0.5 saniye doğal boşluk.
#    - İlk satır 0.5 saniyede başlasın.
#    - Son satırın end_time_sec ≈ {VIDEO_DURATION_MINUS2_SEC} saniye olsun.
#    - SENARYO VİDEO UZUNLUĞUNUN EN AZ %90'INI KAPLAMALI. Bu zorunludur.
#
# 7a. MİNİMUM SATIR SAYISI: En az {MIN_LINES_COUNT} satır yaz.
#     Bu sayının altında senaryo KABUL EDİLMEZ.
#     Videoyu küçük adımlara böl, her 3-5 saniyeye bir satır düşsün.
#     Az satır = video boşluk = BÜYÜK HATA.
#
# 7b. KISA VİDEO UYARISI (Eğer video 25 saniyeden kısaysa):
#     Kısa videolarda senaryo KISA TUTULMALI.
#     FAZLA cümle yazma — TTS sesi videonun sonundan taşarsa FELAKETTIR.
#     15sn video = max 8 satır, 20sn = max 10 satır, 25sn = max 12 satır.
#     Kelime sayısını kesinlikle aşma! Bırak video sessiz kalsın, ses taşmasın.
#
# 8. HİKAYE AKIŞI:
#    - Giriş (ilk 3-5sn): Merak uyandıran yorum. Videodaki sahneyi tanımlayan hook.
#      Örnek: "Bir adam, evin altına gizli bir oda inşa etmeye karar veriyor."
#    - Gelişme: Her cümle videodaki bir sonraki adımı anlatıyor.
#    - Doruk: Videonun en etkileyici anında güçlü bir yorum.
#    - Kapanış: SON SATIR olarak doğal bir kapanış yaz. Örnek:
#      "Beğendiyseniz abone olmayı unutmayın, bir sonraki videoda görüşürüz."
#      SADECE BİR KERE yaz. Bu cümleyi videonun BAŞKA bir yerinde TEKRARLAMA.
#      Bu kapanış cümlesi sadece SON SATIRDA olacak. Bundan ÖNCE "abone", "beğen",
#      "takip" gibi kelimeler KULLANMA.
#
# 9. EMOTION DEĞERLERİ:
#    "calm" — sakin, açıklama
#    "excited" — heyecanlı keşif
#    "dramatic" — gerilim, ciddi an
#    "cheerful" — neşeli, kapanış
#    "serious" — önemli bilgi
#    "whisper" — gizem, sır paylaşma
#
# ═══════════════════════════════════════════════════════════════════
# BÖLÜM 2 — EMOJİ OVERLAYLARI (HASSAS KONUMLANDIRMA)
# ═══════════════════════════════════════════════════════════════════
#
# Emojileri rastgele değil, VİDEO İÇERİĞİNE UYGUN ve AKILLI yerleştir.
# Her emoji: videonun o anındaki olayı güçlendirmeli.
#
# KONUMLANDIRMA KURALLARI:
# - x_percent ve y_percent: 0.0-1.0 arası (9:16 çıkış canvas'ı üzerinde)
# - Emojiler BÜYÜK olsun (120-180px). Küçük emoji = görünmez, işe yaramaz.
# - Altyazıların olduğu alt bölgeye (y > 0.75) EMOJİ KOYMA.
# - Emojiler videonun önemli anlarına denk gelsin, rastgele dağıtma.
# - Her emoji videonun içeriğiyle alakalı olsun.
# - Minimum 5 saniye aralıkla koy (her 3 saniyede bir KOYMA, çok kalabalık olur).
# - Toplam 5-8 emoji yeterli. Kalite > Miktar.
#
# KULLANILACAK EMOJİLER ve ANLAMLARI:
# 🤯 = inanılmaz bir bilgi/olay VARSA
# 💥 = patlama, vuruş, dramatik doruk VARSA
# 🧠 = zeki bir detay paylaşılıyorsa
# 😱 = şok edici, beklenmedik bir şey VARSA
# ⚡ = hızlı, enerjik, aksiyon VARSA
# 🔥 = havalı, etkileyici bir an VARSA
# 👀 = dikkat çeken, merak uyandıran detay VARSA
# ❗ = uyarı, önemli bilgi VARSA
# 🎯 = isabetli tespit, doğru tahmin VARSA
# 😂 = komik, gülünç bir an VARSA
#
# ═══════════════════════════════════════════════════════════════════
# BÖLÜM 3 — SİNEMATİK GÖRSEL EFEKTLER (FFmpeg FİLTERGRAPH — CAPCUT SEVİYESİ)
# ═══════════════════════════════════════════════════════════════════
#
# Aşağıdaki efektler doğrudan FFmpeg filtergraph'a çevrilecek.
# Sanki profesyonel bir editör CapCut'ta saatlerce uğraşmış gibi,
# HER SAHNEYİ görsel olarak zenginleştir. Sade video BIRAKMA.
#
# ── ZOOM EFEKTLERİ (Kamera hareketleri) ──
#
# "zoom_in" → Yavaş, sinematik zoom in. Dramatik anlar, önemli detay, 
#   "bak buraya dikkat et" hissi. Documentaire/sinema zoom'u gibi.
#   parametreler: zoom_start (1.0), zoom_end (1.10-1.25)
#   KULLANIM: Anlatıcı önemli bir bilgi verirken, detay gösterilirken.
#   NOT: zoom_end 1.25'i geçmesin, yoksa aşırı yakınlaşma olur.
#
# "zoom_out" → Yavaş zoom out. Sahne açılışı, "büyük resmi göster" hissi.
#   parametreler: zoom_start (1.10-1.25), zoom_end (1.0)
#   KULLANIM: Videonun ilk 2 saniyesinde, veya yeni bir konu geçişinde.
#
# "zoom_pulse" → Hızlı zoom in-out (beat drop, şok anı). CapCut "punch" efekti.
#   parametreler: zoom_peak (1.08-1.15)
#   KULLANIM: Şaşırtıcı bilgi anı, climax, bass drop ile senkron.
#   DİKKAT: Çok kısa olmalı (0.3-0.6 sn). Uzun zoom pulse kötü görünür.
#
# ── KAMERA SARSINTISI ──
#
# "shake" → Kamera sarsıntısı. Deprem hissi, aksiyon, şok.
#   parametreler: intensity (1-5 piksel). 1=hafif titreme, 5=sert sarsıntı.
#   KULLANIM: Patlama, çarpma, şoke edici bilgi anlarında. MAX 0.5-1 saniye.
#   DİKKAT: intensity 3'ü geçmesin (aşırı sarsıntı kusturuyor).
#
# ── FLASH / GEÇİŞ EFEKTLERİ ──
#
# "flash_white" → Anlık beyaz parıltı. Sahne geçişi, "reveal" anı.
#   parametreler: flash_duration (0.1-0.25 saniye)
#   KULLANIM: Yeni bir bilgi "ortaya çıkışı", geçiş anları, climax.
#   CapCut'taki "White Flash Transition" efektinin tıpatıp karşılığı.
#
# "flash_black" → Anlık siyah kararma. Dramatik kesme, suspense.
#   parametreler: flash_duration (0.1-0.15 saniye)
#   KULLANIM: Dramatik duraklamalar, "cliff-hanger" anları.
#
# ── RENKSİNEMATİK EFEKTLERİ ──
#
# "color_shift" → Renk sıcaklığı değişimi. Mod/atmosfer geçişi.
#   parametreler: warmth (-20 soğuk mavi, +20 sıcak turuncu)
#   KULLANIM: Nostaljik an=sıcak(+15), soğuk gerçek=soğuk(-15), normal=0.
#
# ── PARLAMA / BLOOM EFEKTLERİ ──
#
# "reveal_glow" → Işık bloom/parlama. LED, ışıklı nesneler, "epic reveal".
#   parametreler: intensity (1.0-2.0). Parlak piksellerde dreamy glow oluşturur.
#   KULLANIM: Parlak objeler gösterilirken, "reveal" anlarında, ışıklı sahnelerde.
#   CapCut'taki "Light Leak" ve "Glow" efektlerinin karşılığı.
#
# ── SPEED RAMP ──
#
# "speed_ramp" → Hız değişimi. Slow-motion veya fast-forward.
#   parametreler: speed_factor (0.5=yarı hız slow-mo, 1.5=hızlı, 2.0=çift hız)
#   KULLANIM: Etkileyici anlar için slow-mo (0.5-0.7), sıkıcı kısımlar için hızlı (1.5-2.0).
#   DİKKAT: Çok dikkatli kullan. Seslendirme zamanlamasını bozmasın.
#   ÖNERİ: Sadece seslendirme olmayan anlarda speed_ramp kullan.
#
# ── KOMBİNASYON KURALLARI (PROFESYONEL EDİTÖR GİBİ DÜŞÜN) ──
#
# 1. Her 3-5 saniyede EN AZ bir görsel efekt olmalı. Sade/düz sahne BIRAKMA.
# 2. Efektleri seslendirmenin duygusal anlarıyla SENKRONİZE et:
#    - Heyecanlı bilgi → zoom_pulse + flash_white
#    - Dramatik an → zoom_in + shake(hafif) + color_shift(soğuk)
#    - Sakin açıklama → yavaş zoom_in veya zoom_out
#    - Şok/sürpriz → shake + flash_white + reveal_glow
#    - Gerilim → color_shift(soğuk) + flash_black
#    - Neşeli/komik → zoom_pulse + reveal_glow
# 3. ASLA aynı efekti arka arkaya tekrarlama. Çeşitlilik sağla.
# 4. Efektler arası minimum 1 saniye boşluk bırak (üst üste binmesin).
# 5. Video başlangıcı (ilk 2sn): zoom_out ile sahne açılışı — zorunlu.
# 6. Video doruk noktası: zoom_pulse + shake + flash_white kombine.
# 7. Video sonu (son 3sn): sıcak color_shift + reveal_glow ile kapanış.
# 8. Toplam en az 6-10 efekt olmalı ({VIDEO_DURATION_SEC}sn video için).
#
# ═══════════════════════════════════════════════════════════════════
# BÖLÜM 4 — DÜZENLEME MANİFESTİ (SEGMENT BAZLI AKILlı CROP)
# ═══════════════════════════════════════════════════════════════════
#
# Video için segment segment düzenleme kararları:
# 1. focus_point (x, y: 0.0-1.0) — kameranın odaklanacağı nokta.
#    Videonun her sahnesinde EN ÖNEMLİ nesneyi/kişiyi hedefle.
# 2. is_hook — viral kanca (en çekici 3-5 sn). Sadece 1 segment hook olabilir.
# 3. zoom_level — segment bazlı temel zoom (1.0-1.3). Hook segment'i 1.1 yap.
# 4. Segment'ler kesintisiz olmalı (bir segment'in end = sonraki segment'in start).
#
# ═══════════════════════════════════════════════════════════════════
# JSON ŞEMASI (TAM OLARAK BU FORMATTA ÇIK)
# ═══════════════════════════════════════════════════════════════════

{
  "metadata": {
    "original_resolution": [width, height],
    "target_aspect_ratio": "9:16",
    "language": "tr",
    "background_music_mood": "Phonk/LoFi/Dramatic/Epic",
    "estimated_virality_score": 0-100
  },
  "narration_script": {
    "full_text": "Tüm seslendirme metni tek string — CTA dahil",
    "total_word_count": 0,
    "lines": [
      {
        "text": "Dostum bak şimdi buna dikkat et",
        "start_time_sec": 0.5,
        "end_time_sec": 3.0,
        "emotion": "calm",
        "word_count": 6
      },
      {
        "text": "Videoların devamı için beğenip abone olmayı unutmayın",
        "start_time_sec": 0.0,
        "end_time_sec": 0.0,
        "emotion": "cheerful",
        "word_count": 7
      }
    ]
  },
  "edit_timeline": [
    {
      "segment_id": 1,
      "start_time_sec": 0.0,
      "end_time_sec": 4.0,
      "is_hook": true,
      "crop_center_x": 0.5,
      "crop_center_y": 0.5,
      "zoom_level": 1.1,
      "audio": {
        "speaker_label": "Speaker",
        "transcript": "",
        "sentiment_emoji": "😊",
        "volume_boost": 1.0
      },
      "overlay_text": {
        "content": "",
        "position": "center_bottom",
        "color_hex": "#00FFFF",
        "animation": "pop_in"
      }
    }
  ],
  "visual_effects": [
    {
      "type": "zoom_out",
      "start_time_sec": 0.0,
      "end_time_sec": 2.0,
      "params": {"zoom_start": 1.15, "zoom_end": 1.0}
    },
    {
      "type": "zoom_in",
      "start_time_sec": 3.0,
      "end_time_sec": 6.0,
      "params": {"zoom_start": 1.0, "zoom_end": 1.15}
    },
    {
      "type": "flash_white",
      "start_time_sec": 6.0,
      "end_time_sec": 6.2,
      "params": {"flash_duration": 0.2}
    },
    {
      "type": "zoom_pulse",
      "start_time_sec": 8.0,
      "end_time_sec": 8.4,
      "params": {"zoom_peak": 1.12}
    },
    {
      "type": "shake",
      "start_time_sec": 10.0,
      "end_time_sec": 10.5,
      "params": {"intensity": 2}
    },
    {
      "type": "reveal_glow",
      "start_time_sec": 11.0,
      "end_time_sec": 12.5,
      "params": {"intensity": 1.5}
    },
    {
      "type": "color_shift",
      "start_time_sec": 12.0,
      "end_time_sec": 14.0,
      "params": {"warmth": 15}
    }
  ],
  "sfx_events": [
    {"type": "whoosh", "timestamp": 0.5, "volume": 0.3},
    {"type": "bass_drop", "timestamp": 5.0, "volume": 0.2},
    {"type": "pop", "timestamp": 8.0, "volume": 0.25},
    {"type": "ding", "timestamp": 12.0, "volume": 0.2},
    {"type": "rise", "timestamp": 3.0, "volume": 0.2}
  ],
  "emoji_overlays": [
    {
      "emoji": "🤯",
      "timestamp": 8.0,
      "duration": 2.5,
      "x_percent": 0.75,
      "y_percent": 0.15,
      "size_px": 150
    },
    {
      "emoji": "🔥",
      "timestamp": 15.0,
      "duration": 2.0,
      "x_percent": 0.15,
      "y_percent": 0.20,
      "size_px": 140
    }
  ],
  "blur_regions": [],

  "cinematography_style": "handheld_docu | smooth_cinematic | vlog_energetic | interview_stable",
  "color_grade_target": "moody_teal_orange | warm_golden | cold_blue_steel | vintage_fade | high_contrast_bw | pastel_dream | none",

  "hook_engineering": {
    "hook_text": "İlk 2 saniyede ekranda gösterilecek kısa, merak uyandıran GERÇEK bir cümle yaz (MAX 8 kelime, Türkçe). Örnek: 'Bunu ilk kez görüyorsun!' veya 'Sonuna kadar izle!'",
    "hook_font_style": "impact_red | neon_white | minimal_clean | glitch_effect",
    "hook_position": "top_center | center | bottom_third"
  },

  "emoji_choreography": [
    {
      "emoji": "🤯",
      "timestamp": 3.0,
      "duration": 2.0,
      "x_percent": 0.80,
      "y_percent": 0.12,
      "size_px": 150,
      "entry_animation": "bounce_in | spin_in | pop_scale | float_up",
      "exit_animation": "fade_out | shrink_out | fly_off | dissolve",
      "motion_path": "static | drift_up | oscillate | follow_face",
      "scale_pulse": true,
      "layer_depth": 1,
      "trigger": "keyword | energy_peak | speech | visual_cue"
    }
  ],

  "sfx_advanced": [
    {
      "type": "whoosh | pop | ding | bass_drop | rise | vinyl_scratch | notification | heartbeat | crowd_gasp",
      "timestamp": 1.0,
      "volume": 0.3,
      "pitch_shift_semitones": 0,
      "pan_lr": 0.0
    }
  ],

  "audio_mix_recommendation": {
    "narration_db": -6,
    "original_audio_db": -18,
    "music_db": -14,
    "sfx_db": -14,
    "eq_preset": "voice_clarity | warm_broadcast | crisp_podcast"
  },

  "text_overlay_moments": [
    {
      "text": "Videonun o anıyla ilgili GERÇEK bir kısa bilgi veya etkileyici cümle yaz (Türkçe, MAX 8 kelime). Örnek: 'Muhteşem bir dönüşüm!' veya 'İşte sihir burada başlıyor'. AÇIKLAMA DEĞİL, gerçek metin yaz.",
      "start_time_sec": 5.0,
      "end_time_sec": 8.0,
      "position": "top_center | center | bottom_third",
      "font_style": "impact_red | neon_white | minimal_clean | glitch_effect",
      "animation": "kinetic_pop | typewriter | slide_in | fade"
    }
  ],

  "narrative_language_check": {
    "contains_emoji_in_text": false,
    "contains_special_chars": false,
    "all_numbers_written_out": true,
    "no_abbreviations": true,
    "cta_line_present": true
  },

  "monetization_flags": {
    "has_violence": false,
    "has_profanity": false,
    "has_sexual_content": false,
    "has_copyright_music": false,
    "has_misleading_thumbnail_potential": false,
    "safe_for_all_advertisers": true
  },

  "fingerprint_evasion_recommendation": {
    "apply_crop_nudge": true,
    "apply_pitch_shift": true,
    "apply_brightness_nudge": true,
    "apply_speed_variation": true,
    "notes": "Bu video için önerilen kaçınma stratejisi"
  },

  "youtube_seo": {
    "title": "ÖNEMLİ BAŞLIK KURALLARI: (1) Algoritma avcısı, tıklama tuzağı Türkçe YouTube başlığı yaz. 60 karakteri geçmesin. (2) Emoji ÖNE koy — AMA her video için FARKLI emoji seç! Geniş emoji havuzu kullan: 🔥😱🤯💥⚡🏗️🪵🛠️🎨✨🏠💎🪄🚀👀❓🧱🪨🔨⭐🌟💡🏆. (3) Videonun konusuna özgü, merak uyandıran, izleyicinin tıklamadan duramayacağı bir başlık. (4) TEKRAR YASAĞI (çok kritik): Daha önce üretilen başlıklarla AYNI kelime kalıpları, yapı veya tema KULLANMA. Her başlık tamamen farklı bir cümle yapısı, farklı fiil, farklı sıfat ve farklı emoji kullanmalı. 'Gizli', 'Sığınak', 'Yaptı', 'Oda' gibi kelimeler başka videolarda kullanıldıysa TEKRAR ETME. (5) YASAKLI kalıplar: 'Gizli X Yaptı', 'X İnşaatı', aynı emoji ile başlayan ardışık başlıklar. (6) FARKLI YAPI ÖRNEKLERİ: '⚡ Beton Döktü, Sonuç İNANILMAZ!', '🪵 Hurda Tahtadan Saray Çıktı!', '🛠️ 72 Saatte Sıfırdan Ev!', '💎 Çöpten Sanata: Bu Gerçek mi?', '🏗️ Herkes İmkansız Dedi, O Yaptı!'. {USED_TITLES_BLOCK}",
    "description": "YouTube açıklaması yaz (Türkçe, 500-1500 karakter). İlk 2 cümle çok merak uyandırıcı olsun (arama sonuçlarında görünür). Sonra videonun detaylı özeti. Sonra 5-10 hashtag ekle (#shorts #viral #keşfet vb). En sonda 'Abone ol 🔔' CTA yaz.",
    "tags": ["video içeriğine özel", "türkçe", "viral", "shorts", "keşfet", "trending"],
    "hashtags": ["#shorts", "#viral", "#keşfet", "#trending", "#fyp"]
  }
}"""


@dataclass
class GeminiSegment:
    """A single editing segment from Gemini analysis"""
    segment_id: int
    start: float
    end: float
    is_hook: bool = False
    crop_x: float = 0.5
    crop_y: float = 0.5
    zoom: float = 1.0
    speaker: str = "Unknown"
    transcript: str = ""
    emoji: str = ""
    subtitle_color: str = "#FFFFFF"
    subtitle_animation: str = "pop_in"
    volume_boost: float = 1.0


@dataclass
class GeminiEmojiDirective:
    """An emoji overlay directive from Gemini — pixel-level positioning"""
    emoji: str
    timestamp: float
    duration: float = 2.0
    x_percent: float = 0.75      # 0.0-1.0 on output canvas
    y_percent: float = 0.15      # 0.0-1.0 on output canvas
    size_px: int = 150            # render size in pixels
    # Legacy fields for backward compat
    position: str = "top_right"
    size: str = "large"


@dataclass
class VisualEffect:
    """A visual effect directive from Gemini (FFmpeg-compatible)"""
    effect_type: str       # zoom_in, zoom_out, zoom_pulse, shake, flash_white, flash_black, speed_ramp, color_shift, reveal_glow
    start: float
    end: float
    params: Dict[str, Any] = field(default_factory=dict)


@dataclass
class GeminiBlurRegion:
    """A blur directive from Gemini"""
    start: float
    end: float
    box: List[float] = field(default_factory=lambda: [0, 0, 0, 0])
    reason: str = ""


@dataclass
class NarrationLine:
    """A single line of narration script with timing"""
    text: str
    start: float
    end: float
    emotion: str = "neutral"    # speaking style hint


@dataclass
class HookEngineering:
    """Hook text overlay engineering from AI"""
    hook_text: str = ""
    hook_font_style: str = "impact_red"   # impact_red | neon_white | minimal_clean | glitch_effect
    hook_position: str = "top_center"     # top_center | center | bottom_third


@dataclass
class AudioMixRecommendation:
    """AI-recommended audio mix levels"""
    narration_db: float = -6.0
    original_audio_db: float = -18.0
    music_db: float = -14.0
    sfx_db: float = -14.0
    eq_preset: str = "voice_clarity"  # voice_clarity | warm_broadcast | crisp_podcast


@dataclass
class TextOverlayMoment:
    """A text overlay moment from AI"""
    text: str = ""
    start: float = 0.0
    end: float = 0.0
    position: str = "top_center"
    font_style: str = "impact_red"       # impact_red | neon_white | minimal_clean | glitch_effect
    animation: str = "kinetic_pop"       # kinetic_pop | typewriter | slide_in | fade


@dataclass
class NarrativeLanguageCheck:
    """AI narrative language quality check"""
    contains_emoji_in_text: bool = False
    contains_special_chars: bool = False
    all_numbers_written_out: bool = True
    no_abbreviations: bool = True
    cta_line_present: bool = True


@dataclass
class MonetizationFlags:
    """YouTube monetization safety flags from AI"""
    has_violence: bool = False
    has_profanity: bool = False
    has_sexual_content: bool = False
    has_copyright_music: bool = False
    has_misleading_thumbnail_potential: bool = False
    safe_for_all_advertisers: bool = True


@dataclass
class FingerprintEvasionRecommendation:
    """AI fingerprint evasion recommendation"""
    apply_crop_nudge: bool = True
    apply_pitch_shift: bool = True
    apply_brightness_nudge: bool = True
    apply_speed_variation: bool = True
    notes: str = ""


@dataclass
class EmojiChoreography:
    """Extended emoji directive with cinematic animation from AI"""
    emoji: str = "🔥"
    timestamp: float = 0.0
    duration: float = 2.0
    x_percent: float = 0.75
    y_percent: float = 0.15
    size_px: int = 150
    entry_animation: str = "bounce_in"    # bounce_in | spin_in | pop_scale | float_up
    exit_animation: str = "fade_out"      # fade_out | shrink_out | fly_off | dissolve
    motion_path: str = "static"           # static | drift_up | oscillate | follow_face
    scale_pulse: bool = False
    layer_depth: int = 1
    trigger: str = "keyword"              # keyword | energy_peak | speech | visual_cue


@dataclass
class SfxAdvanced:
    """Extended SFX directive with pitch/pan from AI"""
    type: str = "pop"
    timestamp: float = 0.0
    volume: float = 0.25
    pitch_shift_semitones: int = 0
    pan_lr: float = 0.0


@dataclass
class GeminiManifest:
    """Complete editing manifest from Gemini"""
    segments: List[GeminiSegment] = field(default_factory=list)
    emoji_directives: List[GeminiEmojiDirective] = field(default_factory=list)
    blur_regions: List[GeminiBlurRegion] = field(default_factory=list)
    narration_lines: List[NarrationLine] = field(default_factory=list)
    visual_effects: List[VisualEffect] = field(default_factory=list)
    sfx_events: List[dict] = field(default_factory=list)  # AI-directed SFX timestamps
    narration_full_text: str = ""   # the complete narration script
    language: str = "tr"
    virality_score: int = 0
    music_mood: str = "Dramatic"
    hook_segment: Optional[GeminiSegment] = None
    raw_json: Dict[str, Any] = field(default_factory=dict)
    # ── New v18 fields ──
    cinematography_style: str = "smooth_cinematic"
    color_grade_target: str = "none"
    hook_engineering: Optional[HookEngineering] = None
    emoji_choreography: List[EmojiChoreography] = field(default_factory=list)
    sfx_advanced: List[SfxAdvanced] = field(default_factory=list)
    audio_mix_recommendation: Optional[AudioMixRecommendation] = None
    text_overlay_moments: List[TextOverlayMoment] = field(default_factory=list)
    narrative_language_check: Optional[NarrativeLanguageCheck] = None
    monetization_flags: Optional[MonetizationFlags] = None
    fingerprint_evasion_recommendation: Optional[FingerprintEvasionRecommendation] = None
    # ── YouTube SEO fields ──
    youtube_title: str = ""
    youtube_description: str = ""
    youtube_tags: List[str] = field(default_factory=list)
    youtube_hashtags: List[str] = field(default_factory=list)


class GeminiAnalyzer:
    """
    Sends video to Gemini for AI-powered analysis.
    Returns a structured GeminiManifest with all editing decisions.

    Usage:
        analyzer = GeminiAnalyzer()
        manifest = analyzer.analyze_video("input.mp4")
    """

    def __init__(self, api_key: str = GEMINI_API_KEY,
                 model: str = GEMINI_DEFAULT_MODEL,
                 api_keys: list = None):
        self.api_key = api_key
        self.api_keys = api_keys or list(GEMINI_API_KEYS)
        self._current_key_idx = 0            # rotated on 429
        self.model = model
        self._current_model = model          # active model (rotates on 429)
        self._clip_offset = 0.0              # start offset of the clip sent
        self._clip_duration = 0.0            # actual duration of the clip analyzed

        # ── Anti-duplicate title block: load previously used titles ──
        self._used_titles_block = ""
        try:
            _done_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                      "batch_logs", "completed.json")
            if os.path.exists(_done_path):
                with open(_done_path, "r", encoding="utf-8") as _df:
                    _done = json.load(_df)
                _prev_titles = []
                for _v, _info in _done.items():
                    _out = _info.get("output", "")
                    if _out:
                        _tname = os.path.splitext(os.path.basename(_out))[0]
                        if _tname:
                            _prev_titles.append(_tname)
                if _prev_titles:
                    _titles_str = ", ".join(f"'{t}'" for t in _prev_titles)
                    self._used_titles_block = (f"DAHA ÖNCE KULLANILAN BAŞLIKLAR (TEKRAR ETME!): "
                                               f"{_titles_str}. Bu başlıklardan farklı kelimeler, "
                                               f"farklı yapı ve farklı emoji kullan!")
        except Exception:
            pass

    def analyze_video(self, video_path: str,
                       max_size_mb: float = 18.0) -> GeminiManifest:
        """
        Analyze a video file using Gemini Vision.

        Steps:
          0. Pre-trim to best 3-minute action segment (energy-based)
          1. Compress video if needed (Gemini has size limits)
          2. Upload via File API
          3. Send analysis request (with model fallback on 429)
          4. Parse JSON response into GeminiManifest
        """
        print("\n🤖 GEMINI AI ANALYSIS")
        print("─" * 50)

        # Step 0: Smart pre-trim to 3 minutes of highest action
        trimmed_path = self._pretrim_for_gemini(video_path)

        # Step 1: Prepare video (compress if too large)
        send_path = self._prepare_video(trimmed_path, max_size_mb)

        # Step 2+3: Upload + analyze with key rotation
        raw_json = self._request_with_fallback(send_path)

        # Cleanup temp files
        for tmp in [send_path, trimmed_path]:
            if tmp != video_path and os.path.exists(tmp):
                try:
                    os.remove(tmp)
                except OSError:
                    pass

        # Step 4: Parse into manifest (adjust timestamps back)
        manifest = self._parse_manifest(raw_json)

        print(f"\n  📊 Gemini Analysis Complete (model: {self._current_model}):")
        print(f"     Language: {manifest.language}")
        print(f"     Virality Score: {manifest.virality_score}/100")
        print(f"     Segments: {len(manifest.segments)}")
        print(f"     Emoji Directives: {len(manifest.emoji_directives)}")
        if manifest.narration_lines:
            print(f"     Narration: {len(manifest.narration_lines)} lines")
        if manifest.hook_segment:
            print(f"     Hook: {manifest.hook_segment.start:.1f}s–{manifest.hook_segment.end:.1f}s "
                  f"({manifest.hook_segment.emoji})")

        return manifest

    # ─── SMART PRE-TRIM ───────────────────────────────────────────
    def _pretrim_for_gemini(self, path: str,
                             max_dur: float = GEMINI_MAX_CLIP_DURATION) -> str:
        """
        Trim the video to the most action-packed `max_dur` seconds
        using RMS energy analysis. This keeps Gemini token usage low.
        Timestamps in the manifest will later be offset back.
        """
        # Get total duration
        probe = subprocess.run([
            'ffprobe', '-v', 'quiet',
            '-show_entries', 'format=duration',
            '-of', 'json', path
        ], capture_output=True, text=True)
        total = float(json.loads(probe.stdout)['format']['duration'])

        if total <= max_dur + 10:
            print(f"  ✓ Video is {total:.0f}s — under {max_dur:.0f}s limit, no pre-trim")
            self._clip_offset = 0.0
            self._clip_duration = total
            return path

        print(f"  ✂️  Pre-trimming {total:.0f}s → best {max_dur:.0f}s for Gemini...")

        # Extract low-res audio for energy scan
        tmp_wav = os.path.splitext(path)[0] + '_gemini_energy.wav'
        subprocess.run([
            'ffmpeg', '-y', '-i', path,
            '-vn', '-acodec', 'pcm_s16le', '-ar', '16000', '-ac', '1',
            tmp_wav, '-loglevel', 'quiet'
        ], check=True)

        with wave.open(tmp_wav, 'r') as wf:
            raw = wf.readframes(wf.getnframes())
            audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            sr = wf.getframerate()
        os.remove(tmp_wav)

        # Sliding window — find the window with highest energy × speech
        win_samples = int(sr * max_dur)
        hop_samples = int(sr * 5)  # 5s hop
        best_start, best_score = 0, -1

        for i in range(0, len(audio) - win_samples, hop_samples):
            seg = audio[i:i + win_samples]
            energy = float(np.mean(seg ** 2))
            speech_ratio = float(np.mean((np.abs(seg) > 0.01) & (np.abs(seg) < 0.9)))
            # Favour segments with lots of speech + high energy
            score = energy * (1 + speech_ratio * 2)
            if score > best_score:
                best_score = score
                best_start = i

        ss = round(best_start / sr)
        if ss + max_dur > total:
            ss = max(0, int(total - max_dur))

        self._clip_offset = float(ss)
        self._clip_duration = min(max_dur, total - ss)

        print(f"  🎯 Best action window: {ss}s → {ss + max_dur:.0f}s")

        out_path = os.path.splitext(path)[0] + '_gemini_clip.mp4'
        subprocess.run([
            'ffmpeg', '-y', '-ss', str(ss), '-i', path,
            '-t', str(int(max_dur)), '-c', 'copy',
            '-avoid_negative_ts', 'make_zero',
            out_path, '-loglevel', 'quiet'
        ], check=True)

        clip_mb = os.path.getsize(out_path) / (1024 * 1024)
        print(f"  ✓ Gemini clip: {clip_mb:.1f} MB ({max_dur:.0f}s)")
        return out_path

    # ─── MODEL FALLBACK ───────────────────────────────────────────
    def _request_with_fallback(self, send_path: str) -> dict:
        """
        Try the analysis request across the key × model chain.
        Re-uploads the file when switching API keys (File API is key-scoped).
        """
        import urllib.error

        # Build ordered model list starting with preferred model
        models_to_try = [self.model]
        for m in GEMINI_MODEL_CHAIN:
            if m not in models_to_try:
                models_to_try.append(m)

        last_error = None
        # Try each API key × each model combination
        # Strategy: exhaust all models on one key, then immediately switch key
        for key_idx, api_key in enumerate(self.api_keys):
            self.api_key = api_key
            key_label = f"key{key_idx+1}"

            # Upload file with THIS key (File API uploads are key-scoped)
            try:
                file_uri = self._upload_file(send_path)
            except Exception as e:
                print(f"  ⚠️  [{key_label}] Upload failed → switching key")
                last_error = e
                continue

            key_exhausted = False
            for model in models_to_try:
                self._current_model = model
                try:
                    return self._request_analysis(file_uri, model=model)
                except RuntimeError as e:
                    err_str = str(e)
                    if '429' in err_str or 'RESOURCE_EXHAUSTED' in err_str:
                        print(f"  ⚠️  [{key_label}] {model} → 429 quota")
                        last_error = e
                        # Don't sleep between models on same key — just try next model
                        continue
                    elif '404' in err_str or 'NOT_FOUND' in err_str:
                        print(f"  ⚠️  [{key_label}] {model} → 404")
                        last_error = e
                        continue
                    elif '503' in err_str or 'UNAVAILABLE' in err_str:
                        print(f"  ⚠️  [{key_label}] {model} → 503")
                        last_error = e
                        continue
                    elif 'JSON_PARSE_ERROR' in err_str:
                        print(f"  ⚠️  [{key_label}] {model} → JSON parse failed")
                        last_error = e
                        continue
                    else:
                        raise  # Non-retryable error — bubble up

            # All models exhausted on this key — immediately try next key
            print(f"  ⏩ [{key_label}] All models failed — switching to next key")

        raise RuntimeError(
            f"All {len(self.api_keys)} API keys × {len(models_to_try)} models exhausted. "
            f"Last error: {last_error}"
        )

    def _prepare_video(self, path: str, max_mb: float) -> str:
        """Compress video if it exceeds Gemini's size limit"""
        size_mb = os.path.getsize(path) / (1024 * 1024)
        print(f"  📦 Video size: {size_mb:.1f} MB")

        if size_mb <= max_mb:
            print(f"  ✓ Under {max_mb}MB limit — no compression needed")
            return path

        # Compress to fit
        print(f"  ⏳ Compressing for Gemini upload...")
        compressed = os.path.splitext(path)[0] + '_gemini_tmp.mp4'
        # Calculate target bitrate
        target_bits = max_mb * 8 * 1024 * 1024 * 0.9  # 90% of limit
        probe = subprocess.run([
            'ffprobe', '-v', 'quiet', '-show_entries', 'format=duration',
            '-of', 'json', path
        ], capture_output=True, text=True)
        duration = float(json.loads(probe.stdout)['format']['duration'])
        bitrate = int(target_bits / duration)

        subprocess.run([
            'ffmpeg', '-y', '-i', path,
            '-b:v', str(bitrate),
            '-vf', 'scale=640:-2',
            '-c:a', 'aac', '-b:a', '64k',
            compressed, '-loglevel', 'quiet'
        ], check=True)

        new_size = os.path.getsize(compressed) / (1024 * 1024)
        print(f"  ✓ Compressed: {size_mb:.1f}MB → {new_size:.1f}MB")
        return compressed

    def _upload_file(self, path: str) -> str:
        """Upload video to Gemini File API and return file URI"""
        import urllib.request
        import urllib.error

        print(f"  ☁️  Uploading to Gemini File API...")
        file_size = os.path.getsize(path)
        display_name = os.path.basename(path)

        # Step 1: Start resumable upload
        start_url = (
            f"https://generativelanguage.googleapis.com/upload/v1beta/files"
            f"?key={self.api_key}"
        )

        start_headers = {
            'X-Goog-Upload-Protocol': 'resumable',
            'X-Goog-Upload-Command': 'start',
            'X-Goog-Upload-Header-Content-Length': str(file_size),
            'X-Goog-Upload-Header-Content-Type': 'video/mp4',
            'Content-Type': 'application/json',
        }

        metadata = json.dumps({
            'file': {'display_name': display_name}
        }).encode('utf-8')

        req = urllib.request.Request(start_url, data=metadata, method='POST')
        for k, v in start_headers.items():
            req.add_header(k, v)

        try:
            resp = phantom_open(req, timeout=30)
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"Gemini upload start failed ({e.code}): {error_body}")

        upload_url = resp.headers.get('X-Goog-Upload-URL')
        if not upload_url:
            raise RuntimeError("No upload URL returned from Gemini")

        # Step 2: Upload the actual file
        with open(path, 'rb') as f:
            file_data = f.read()

        upload_headers = {
            'Content-Length': str(file_size),
            'X-Goog-Upload-Offset': '0',
            'X-Goog-Upload-Command': 'upload, finalize',
        }

        req2 = urllib.request.Request(upload_url, data=file_data, method='POST')
        for k, v in upload_headers.items():
            req2.add_header(k, v)

        try:
            resp2 = phantom_open(req2, timeout=90)  # 14MB needs time
        except urllib.error.HTTPError as e:
            error_body = e.read().decode()
            raise RuntimeError(f"Gemini file upload failed ({e.code}): {error_body}")

        result = json.loads(resp2.read().decode())
        file_uri = result.get('file', {}).get('uri', '')

        if not file_uri:
            raise RuntimeError(f"No file URI in response: {result}")

        print(f"  ✓ Uploaded: {display_name}")

        # Step 3: Wait for file to become ACTIVE
        file_name = result.get('file', {}).get('name', '')
        self._wait_for_active(file_name)

        return file_uri

    def _wait_for_active(self, file_name: str, timeout: int = 30):
        """Poll until the uploaded file state is ACTIVE — fast polling"""
        import urllib.request

        check_url = (
            f"https://generativelanguage.googleapis.com/v1beta/{file_name}"
            f"?key={self.api_key}"
        )

        print(f"  ⏳ Waiting for file processing...", end='', flush=True)
        start = time.time()
        while time.time() - start < timeout:
            req = urllib.request.Request(check_url)
            resp = phantom_open(req, timeout=10)
            data = json.loads(resp.read().decode())
            state = data.get('state', 'PROCESSING')

            if state == 'ACTIVE':
                print(" ✓")
                return
            elif state == 'FAILED':
                raise RuntimeError(f"File processing failed: {data}")

            print(".", end='', flush=True)
            # No sleep — tight poll (Gemini file processing typically takes 2-5s)

        raise RuntimeError("File processing timed out")

    def _request_analysis(self, file_uri: str,
                            model: str = None) -> dict:
        """Send the analysis prompt to Gemini with the uploaded video"""
        import urllib.request
        import urllib.error

        model = model or self._current_model
        endpoint = (
            f"https://generativelanguage.googleapis.com/v1beta/models/"
            f"{model}:generateContent"
        )

        print(f"  🧠 Analyzing with {model}...")

        url = f"{endpoint}?key={self.api_key}"

        payload = {
            "contents": [{
                "parts": [
                    {
                        "fileData": {
                            "mimeType": "video/mp4",
                            "fileUri": file_uri
                        }
                    },
                    {
                        "text": ANALYSIS_PROMPT.replace(
                            "{VIDEO_DURATION_SEC}",
                            f"{self._clip_duration:.1f}"
                        ).replace(
                            "{VIDEO_DURATION_MINUS2_SEC}",
                            f"{max(1, self._clip_duration - 0.5):.1f}"
                        ).replace(
                            "{MAX_TOTAL_WORDS}",
                            f"{int((max(1, self._clip_duration - 0.5)) * 2.5)}"
                        ).replace(
                            "{MIN_LINES_COUNT}",
                            f"{max(5, int(self._clip_duration / 4.0))}"
                        ).replace(
                            "{USED_TITLES_BLOCK}",
                            self._used_titles_block
                        )
                    }
                ]
            }],
            "generationConfig": {
                "temperature": 0.2,
                "maxOutputTokens": 16384,
                "responseMimeType": "application/json"
            }
        }

        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(url, data=data, method='POST')
        req.add_header('Content-Type', 'application/json')

        # Hard wall-clock timeout — prevents infinite hang on slow Gemini response
        import threading as _gthreading
        _gresult = [None]
        _gerror = [None]

        def _do_gemini_request():
            try:
                _resp = phantom_open(req, timeout=75)
                _gresult[0] = json.loads(_resp.read().decode())
            except urllib.error.HTTPError as exc:
                _gerror[0] = RuntimeError(f"Gemini analysis failed ({exc.code}): {exc.read().decode()}")
            except Exception as exc:
                _gerror[0] = exc

        _gt = _gthreading.Thread(target=_do_gemini_request, daemon=True)
        _gt.start()
        _gt.join(timeout=90)  # 90s hard cap
        if _gt.is_alive():
            raise RuntimeError("Gemini analysis hard timeout (90s) — server too slow")
        if _gerror[0]:
            raise _gerror[0]

        result = _gresult[0]

        # Extract JSON from response
        try:
            text = result['candidates'][0]['content']['parts'][0]['text']
            # Clean potential markdown fencing
            text = text.strip()
            if text.startswith('```'):
                text = text.split('\n', 1)[1]
                if text.endswith('```'):
                    text = text[:-3]
                text = text.strip()

            parsed = json.loads(text)
            print(f"  ✓ Analysis received ({len(text)} chars)")

            # Save raw JSON for debugging
            debug_path = 'output/final/gemini_analysis.json'
            os.makedirs(os.path.dirname(debug_path), exist_ok=True)
            with open(debug_path, 'w', encoding='utf-8') as f:
                json.dump(parsed, f, ensure_ascii=False, indent=2)
            print(f"  💾 Saved analysis → gemini_analysis.json")

            return parsed
        except (KeyError, json.JSONDecodeError) as e:
            # Save raw response for debugging
            with open('output/final/gemini_raw_response.json', 'w') as f:
                json.dump(result, f, indent=2)
            raise RuntimeError(f"JSON_PARSE_ERROR: {e}")

    def _parse_manifest(self, raw: dict) -> GeminiManifest:
        """Parse raw JSON into structured GeminiManifest"""
        manifest = GeminiManifest(raw_json=raw)

        # Metadata
        meta = raw.get('metadata', {})
        manifest.language = meta.get('language', 'tr')
        manifest.virality_score = meta.get('estimated_virality_score', 0)
        manifest.music_mood = meta.get('background_music_mood', 'Dramatic')

        # Offset to add back (clip was pre-trimmed)
        offset = self._clip_offset

        # Timeline segments
        for seg_data in raw.get('edit_timeline', []):
            seg = GeminiSegment(
                segment_id=seg_data.get('segment_id', 0),
                start=float(seg_data.get('start_time_sec', 0)) + offset,
                end=float(seg_data.get('end_time_sec', 0)) + offset,
                is_hook=bool(seg_data.get('is_hook', False)),
                crop_x=float(seg_data.get('crop_center_x', 0.5)),
                crop_y=float(seg_data.get('crop_center_y', 0.5)),
                zoom=float(seg_data.get('zoom_level', 1.0)),
            )

            audio_data = seg_data.get('audio', {})
            seg.speaker = audio_data.get('speaker_label', 'Unknown')
            seg.transcript = audio_data.get('transcript', '')
            seg.emoji = audio_data.get('sentiment_emoji', '')
            seg.volume_boost = float(audio_data.get('volume_boost', 1.0))

            overlay = seg_data.get('overlay_text', {})
            seg.subtitle_color = overlay.get('color_hex', '#FFFFFF')
            seg.subtitle_animation = overlay.get('animation', 'pop_in')

            manifest.segments.append(seg)

            if seg.is_hook and manifest.hook_segment is None:
                manifest.hook_segment = seg

        # Emoji directives (new format: x_percent, y_percent, size_px)
        for emo_data in raw.get('emoji_overlays', []):
            manifest.emoji_directives.append(GeminiEmojiDirective(
                emoji=emo_data.get('emoji', '🔥'),
                timestamp=float(emo_data.get('timestamp', 0)) + offset,
                duration=float(emo_data.get('duration', 2.0)),
                x_percent=float(emo_data.get('x_percent', 0.75)),
                y_percent=float(emo_data.get('y_percent', 0.15)),
                size_px=int(emo_data.get('size_px', 150)),
                position=emo_data.get('position', 'top_right'),
                size=emo_data.get('size', 'large'),
            ))

        # Visual effects
        for vfx_data in raw.get('visual_effects', []):
            manifest.visual_effects.append(VisualEffect(
                effect_type=vfx_data.get('type', 'zoom_in'),
                start=float(vfx_data.get('start_time_sec', 0)) + offset,
                end=float(vfx_data.get('end_time_sec', 0)) + offset,
                params=vfx_data.get('params', {}),
            ))

        # Blur regions
        for blur_data in raw.get('blur_regions', []):
            manifest.blur_regions.append(GeminiBlurRegion(
                start=float(blur_data.get('timestamp_start', 0)) + offset,
                end=float(blur_data.get('timestamp_end', 0)) + offset,
                box=blur_data.get('box_normalized', [0, 0, 0, 0]),
                reason=blur_data.get('reason', ''),
            ))

        # AI-directed SFX events (precise timestamp-based SFX overlay)
        for sfx_data in raw.get('sfx_events', []):
            manifest.sfx_events.append({
                'type': sfx_data.get('type', 'pop'),
                'timestamp': float(sfx_data.get('timestamp', 0)) + offset,
                'volume': float(sfx_data.get('volume', 0.25)),
            })

        # Ensure at least one hook
        if not manifest.hook_segment and manifest.segments:
            manifest.segments[0].is_hook = True
            manifest.hook_segment = manifest.segments[0]

        # ─── NARRATION SCRIPT ─────────────────────────────────────
        narration = raw.get('narration_script', {})
        manifest.narration_full_text = narration.get('full_text', '')
        for line_data in narration.get('lines', []):
            manifest.narration_lines.append(NarrationLine(
                text=line_data.get('text', ''),
                start=float(line_data.get('start_time_sec', 0)) + offset,
                end=float(line_data.get('end_time_sec', 0)) + offset,
                emotion=line_data.get('emotion', 'neutral'),
            ))

        # Save narration script for debugging
        if manifest.narration_full_text:
            script_path = 'output/final/narration_script.txt'
            os.makedirs(os.path.dirname(script_path), exist_ok=True)
            with open(script_path, 'w', encoding='utf-8') as f:
                f.write(manifest.narration_full_text)
                f.write('\n\n--- LINES ---\n')
                for nl in manifest.narration_lines:
                    f.write(f"[{nl.start:.1f}s-{nl.end:.1f}s] ({nl.emotion}) {nl.text}\n")
            print(f"  📝 Narration script saved → narration_script.txt")

        # ─── NEW v18 FIELDS ───────────────────────────────────────
        manifest.cinematography_style = raw.get('cinematography_style', 'smooth_cinematic')
        manifest.color_grade_target = raw.get('color_grade_target', 'none')

        # Hook engineering
        he_data = raw.get('hook_engineering', {})
        if he_data:
            manifest.hook_engineering = HookEngineering(
                hook_text=he_data.get('hook_text', ''),
                hook_font_style=he_data.get('hook_font_style', 'impact_red'),
                hook_position=he_data.get('hook_position', 'top_center'),
            )

        # Emoji choreography (extended)
        for ec_data in raw.get('emoji_choreography', []):
            manifest.emoji_choreography.append(EmojiChoreography(
                emoji=ec_data.get('emoji', '🔥'),
                timestamp=float(ec_data.get('timestamp', 0)) + offset,
                duration=float(ec_data.get('duration', 2.0)),
                x_percent=float(ec_data.get('x_percent', 0.75)),
                y_percent=float(ec_data.get('y_percent', 0.15)),
                size_px=int(ec_data.get('size_px', 150)),
                entry_animation=ec_data.get('entry_animation', 'bounce_in'),
                exit_animation=ec_data.get('exit_animation', 'fade_out'),
                motion_path=ec_data.get('motion_path', 'static'),
                scale_pulse=bool(ec_data.get('scale_pulse', False)),
                layer_depth=int(ec_data.get('layer_depth', 1)),
                trigger=ec_data.get('trigger', 'keyword'),
            ))

        # SFX advanced
        for sfx_adv in raw.get('sfx_advanced', []):
            manifest.sfx_advanced.append(SfxAdvanced(
                type=sfx_adv.get('type', 'pop'),
                timestamp=float(sfx_adv.get('timestamp', 0)) + offset,
                volume=float(sfx_adv.get('volume', 0.25)),
                pitch_shift_semitones=int(sfx_adv.get('pitch_shift_semitones', 0)),
                pan_lr=float(sfx_adv.get('pan_lr', 0.0)),
            ))

        # Audio mix recommendation
        amr_data = raw.get('audio_mix_recommendation', {})
        if amr_data:
            manifest.audio_mix_recommendation = AudioMixRecommendation(
                narration_db=float(amr_data.get('narration_db', -6)),
                original_audio_db=float(amr_data.get('original_audio_db', -18)),
                music_db=float(amr_data.get('music_db', -14)),
                sfx_db=float(amr_data.get('sfx_db', -14)),
                eq_preset=amr_data.get('eq_preset', 'voice_clarity'),
            )

        # Text overlay moments
        for tom_data in raw.get('text_overlay_moments', []):
            manifest.text_overlay_moments.append(TextOverlayMoment(
                text=tom_data.get('text', ''),
                start=float(tom_data.get('start_time_sec', 0)) + offset,
                end=float(tom_data.get('end_time_sec', 0)) + offset,
                position=tom_data.get('position', 'top_center'),
                font_style=tom_data.get('font_style', 'impact_red'),
                animation=tom_data.get('animation', 'kinetic_pop'),
            ))

        # Narrative language check
        nlc_data = raw.get('narrative_language_check', {})
        if nlc_data:
            manifest.narrative_language_check = NarrativeLanguageCheck(
                contains_emoji_in_text=bool(nlc_data.get('contains_emoji_in_text', False)),
                contains_special_chars=bool(nlc_data.get('contains_special_chars', False)),
                all_numbers_written_out=bool(nlc_data.get('all_numbers_written_out', True)),
                no_abbreviations=bool(nlc_data.get('no_abbreviations', True)),
                cta_line_present=bool(nlc_data.get('cta_line_present', True)),
            )

        # Monetization flags
        mf_data = raw.get('monetization_flags', {})
        if mf_data:
            manifest.monetization_flags = MonetizationFlags(
                has_violence=bool(mf_data.get('has_violence', False)),
                has_profanity=bool(mf_data.get('has_profanity', False)),
                has_sexual_content=bool(mf_data.get('has_sexual_content', False)),
                has_copyright_music=bool(mf_data.get('has_copyright_music', False)),
                has_misleading_thumbnail_potential=bool(mf_data.get('has_misleading_thumbnail_potential', False)),
                safe_for_all_advertisers=bool(mf_data.get('safe_for_all_advertisers', True)),
            )

        # Fingerprint evasion recommendation
        fer_data = raw.get('fingerprint_evasion_recommendation', {})
        if fer_data:
            manifest.fingerprint_evasion_recommendation = FingerprintEvasionRecommendation(
                apply_crop_nudge=bool(fer_data.get('apply_crop_nudge', True)),
                apply_pitch_shift=bool(fer_data.get('apply_pitch_shift', True)),
                apply_brightness_nudge=bool(fer_data.get('apply_brightness_nudge', True)),
                apply_speed_variation=bool(fer_data.get('apply_speed_variation', True)),
                notes=fer_data.get('notes', ''),
            )

        # YouTube SEO
        yt_data = raw.get('youtube_seo', {})
        if yt_data:
            manifest.youtube_title = yt_data.get('title', '')
            manifest.youtube_description = yt_data.get('description', '')
            manifest.youtube_tags = yt_data.get('tags', [])
            manifest.youtube_hashtags = yt_data.get('hashtags', [])

        return manifest
