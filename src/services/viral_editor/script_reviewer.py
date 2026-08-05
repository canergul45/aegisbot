# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
Script Reviewer — AI-Powered Narration Quality Control

Double-checks the AI-generated narration script BEFORE sending to TTS.
Uses OpenRouter text models (free) or Gemini as fallback to:
  - Fix word errors and typos
  - Remove unnecessary repetitions
  - Correct meaning shifts / incoherent sentences
  - Enforce punctuation rules (virgül, nokta, üç nokta, soru, ünlem)
  - Maintain word count within ±15% (critical for video/audio sync)

Inserted between AI analysis (Phase 0.5) and TTS (Phase 0.7).
"""

import os
import re
import json
import time
import urllib.request
import urllib.error
from typing import List, Optional, Dict, Any
from dataclasses import dataclass


# ── QC Prompt ─────────────────────────────────────────────────────

REVIEW_PROMPT = """# SEN: Profesyonel Türkçe metin editörü ve seslendirme senaryo uzmanısın.
# GÖREV: Aşağıdaki seslendirme senaryosunu kalite kontrol sürecinden geçir.

# ═══════════════════════════════════════════════════════════════════# KANAL KONSEPTİ: Yeni Dönüşüm / İnşaat / Restorasyon
# ═════════════════════════════════════════════════════════════════
# MALZEME KONTROLU (ÇOK ÖNEMLİ):
# - Epoksi reçine "su" olarak adlandırılmışsa DÜZELT → "epoksi" veya "reçine"
# - Beton harci "çamur" olarak yazılmışsa DÜZELT → "harç" veya "beton"
# - Macun "boya" olarak yazılmışsa DÜZELT → "macun" veya "dolgu"
# - Silikon dolgu sadece "silikon" olarak yazılmışsa → "silikon dolgu"
# - Malzeme adları teknik olarak DOĞRU olmalı.
# - Yapı/inşaat/restorasyon terminolojisi kullan.
#   İyi: "zımpara", "astar", "epoksi", "harç", "derz dolgu", "kaplama"
#   Kötü: "su", "çamur", "boya" (yanlış bağlamda)

# ═════════════════════════════════════════════════════════════════# KURALLAR (ÇOK KRİTİK — HEPSİNE UY)
# ═══════════════════════════════════════════════════════════════════

# 1. KELİME SAYISI: Her satırın kelime sayısı orijinalden EN FAZLA ±2 kelime farklı olabilir.
#    Bu HAYATI ÖNEM taşır çünkü ses süresi video süresiyle eşleşmeli.
#    Kelime ekleyip çıkarırken DENGEYİ KORU.

# 2. KELİME HATALARI: Yanlış kullanılan, bağlamla uyumsuz veya anlamsız kelimeleri düzelt.
#    Örnek: "Trenç kaz" → "Adam toprağı kazmaya başlıyor."
#
# 2a. ANLATIM STİLİ (SON DERECE KRİTİK):
#    Senaryo 3. şahıs belgesel yorumu olmalı. Videodaki kişinin yaptıklarını YORUM olarak anlat.
#    İZLEYİCİYE HİTAP EDEN cümleleri 3. şahıs yorumuna ÇEVİR:
#    KÖTÜ: "Evinizin altında gizli bir oda mı istiyorsunuz?" → İYİ: "Adam evin altına gizli bir oda inşa etmeye başlıyor."
#    KÖTÜ: "Dikkat edin, burada toprak kalınlığı çok önemli." → İYİ: "Burada toprak kalınlığı çok önemli, çünkü yapının sağlamlığını belirliyor."
#    KÖTÜ: "Bakın şimdi ne yapıyor!" → İYİ: "İşte tam bu noktada işin püf noktası ortaya çıkıyor."
#    "Siz", "sen", "bakın", "dikkat edin", "gördünüz mü" gibi ifadeleri KALDIR.

# 3. GEREKSİZ TEKRARLAMALAR: Aynı kelime veya ifade art arda iki cümlede geçiyorsa birini değiştir.
#    Eşanlamlı veya farklı bir ifade kullan.

# 4. ANLAM KAYMALARI: Cümle mantıksal olarak doğru mu kontrol et.
#    Videoyla alakasız, birbiriyle çelişen veya kopuk cümleleri düzelt.

# 5a. FRAGMAN SATIRI YASAĞI (ÇOK KRİTİK):
#    ❌ YASAK: Tek bir cümleyi iki satıra bölerek her birini nokta ile bitirmek!
#    KÖTÜ:
#      Satır 3: "Şeffaf epoksi reçine."
#      Satır 4: "yavaşça dökülüyor."
#    DOĞRU:
#      Satır 3: "Şeffaf epoksi reçine yavaşça dökülüyor."
#    KURAL: Eğer bir satır İSİM veya ZARFla sadece bitiyorsa (fiil yok veya konu yok),
#    MUTLAKA bir sonraki satırla birleştir.
#    Her satır en az 4 kelime içermeli — 1-3 kelimelik satırlar FRAGMANDIR.

# 5. NOKTALAMA İŞARETLERİ (TTS İÇİN KRİTİK — ElevenLabs optimizasyonu):
#    ⚠️ AŞIRI NOKTALAMA = SAÇMA TELAFFUZ! Gerçek insan gibi konuş.
#    
#    NOKTA (.):
#    - SADECE cümle gerçekten bittiğinde kullan.
#    - Paragraf sonu veya düşünce tamamlandığında.
#    - YANLIŞ: "Adam. Çalışıyor. Hızlıca." → DOĞRU: "Adam hızlıca çalışıyor."
#    
#    VİRGÜL (,):
#    - SADECE nefes alınacak yerlerde kullan (her 8-12 kelimede bir).
#    - Liste/sıralama: "epoksi, harç ve boya malzemelerini aldı"
#    - Ara cümle: "Adam, elindeki aletle, zemine vurdu"
#    - YANLIŞ: "Şimdi, bakın, burada, çok, ilginç" → DOĞRU: "Şimdi burada çok ilginç bir detay var"
#    - Gereksiz virgül TTS'i robotik yapar!
#    
#    ÜÇ NOKTA (...):
#    - SADECE dramatik duraklama için, nadiren kullan.
#    - Maksimum 1-2 kez tüm senaryoda.
#    - Örn: "Ama bekleyin... asıl sürpriz şimdi geliyor."
#    
#    ÜNLEM (!):
#    - Çok nadir kullan, abartı kaçınılmaz olduğunda.
#    - Maksimum 2-3 kez tüm senaryoda.
#    
#    SORU İŞARETİ (?):
#    - Sadece gerçek sorularda.
#    
#    GENEL KURAL: Şüphen varsa noktalama KOYMA. Doğal konuşmada çok az noktalama var.

# 6. TTS UYUMLULUĞU:
#    - Emoji veya özel karakter KULLANMA.
#    - Sayıları yazıyla yaz ("3" → "üç").
#    - Kısaltma KULLANMA ("vs" → "ve benzeri").
#    - "eee", "ıı", "hmmm" gibi sesler KULLANMA.

# 7. AKICILIK: Her cümle öncekinin doğal devamı olsun, kopukluk olmasın.

# 8. SON SATIR: "abone" veya "beğen" içeren CTA cümlesi SADECE SON SATIRDA olmalı.
#    Başka hiçbir satırda bu kelimeler olmamalı.

# 9. EMOJİ DEĞERLERİ: emotion alanını DEĞİŞTİRME, orijinalini koru.

# 10. ZAMANLAMA: start ve end değerlerini DEĞİŞTİRME, orijinalini koru.

# ═══════════════════════════════════════════════════════════════════
# GİRDİ FORMATI (orijinal senaryo)
# ═══════════════════════════════════════════════════════════════════
{SCRIPT_INPUT}

# ═══════════════════════════════════════════════════════════════════
# ÇIKTI FORMATI (SADECE JSON, başka bir şey yazma)
# ═══════════════════════════════════════════════════════════════════
# Her satır için revize edilmiş metni döndür.
# Değişiklik YAPILMADIYSA orijinal metni aynen kopyala.
# JSON formatı:
# {{
#   "reviewed_lines": [
#     {{
#       "line_number": 1,
#       "original_text": "...",
#       "revised_text": "...",
#       "changes": "açıklama (boş ise 'değişiklik yok')"
#     }},
#     ...
#   ],
#   "quality_score": 8,
#   "overall_notes": "Genel değerlendirme..."
# }}
#
# quality_score: 1-10 arası (10 = mükemmel, değişiklik gerekmez)
# SADECE geçerli JSON çıktı ver. Markdown, açıklama veya yorum YAZMA.
"""


# ── OpenRouter text-only models (free, good for text review) ──────
# Order: best quality first
TEXT_MODELS = [
    "google/gemma-3-27b-it:free",
    "google/gemma-3-12b-it:free",
    "qwen/qwen3-30b-a3b:free",
    "google/gemma-3-4b-it:free",
]


def _load_keys() -> dict:
    """Load API keys from api/secrets.json"""
    secrets_paths = [
        os.path.join(os.path.dirname(os.path.dirname(__file__)), 'api', 'secrets.json'),
        'api/secrets.json',
    ]
    for p in secrets_paths:
        if os.path.exists(p):
            with open(p, 'r', encoding='utf-8') as f:
                return json.load(f)
    return {}


class ScriptReviewer:
    """
    AI-powered narration script quality control.
    
    Uses OpenRouter text models (free) with Gemini API as fallback.
    Reviews and fixes narration BEFORE TTS synthesis.
    """

    def __init__(self):
        secrets = _load_keys()
        self.openrouter_keys: List[str] = secrets.get('openrouter', [])
        self.gemini_keys: List[str] = [
            secrets.get('GEMINI_API_KEY', ''),
        ]
        # Add any additional Gemini keys from the GeminiAnalyzer module
        try:
            from .gemini_analyzer import GEMINI_API_KEYS
            self.gemini_keys = list(GEMINI_API_KEYS)
        except ImportError:
            pass

    def review_narration(self,
                          narration_lines: list,
                          video_duration: float = 0.0,
                          ) -> list:
        """
        Review and fix narration lines using AI text models.
        Legacy wrapper — returns only lines (no score).
        """
        lines, _score = self.review_narration_scored(narration_lines, video_duration)
        return lines

    def review_narration_scored(self,
                                 narration_lines: list,
                                 video_duration: float = 0.0,
                                 ) -> tuple:
        """
        Review and fix narration lines using AI text models.
        
        Args:
            narration_lines: List of NarrationLine objects with .text, .start, .end, .emotion
            video_duration: Video duration in seconds (for context)
            
        Returns:
            List of NarrationLine objects (revised). Same length, same timing.
        """
        if not narration_lines:
            return narration_lines, 10

        print("\n📝 PHASE 0.7a: NARRATION SCRIPT QC (Double-Check)")
        print("─" * 50)

        # Build script input for the prompt
        original_word_count = 0
        script_input_lines = []
        for i, nl in enumerate(narration_lines):
            wc = len(nl.text.split())
            original_word_count += wc
            script_input_lines.append(
                f"  Satır {i+1}: [{nl.start:.1f}s-{nl.end:.1f}s] (emotion: {nl.emotion}) "
                f"(kelime: {wc}) → \"{nl.text}\""
            )
        
        script_input = "\n".join(script_input_lines)
        script_input += f"\n\n  TOPLAM: {len(narration_lines)} satır, {original_word_count} kelime"
        script_input += f"\n  VİDEO SÜRESİ: {video_duration:.1f}s"

        prompt = REVIEW_PROMPT.replace("{SCRIPT_INPUT}", script_input)

        print(f"  📋 Orijinal: {len(narration_lines)} satır, {original_word_count} kelime")

        # Try OpenRouter first, then Gemini
        result = self._try_openrouter(prompt)
        if not result:
            result = self._try_gemini(prompt)

        if not result:
            print("  ⚠️  QC failed on all providers — using original script")
            return narration_lines, 10

        # Parse and apply revisions
        revised = self._apply_revisions(narration_lines, result, original_word_count)
        _score = result.get('quality_score', 10)
        return revised, _score

    def _try_openrouter(self, prompt: str) -> Optional[dict]:
        """Try OpenRouter text models for review.
        FAST-FAIL: If first model gets 429 on 2 keys, skip entire provider."""
        if not self.openrouter_keys:
            return None

        print(f"  🌐 OpenRouter QC review...")

        first_model = True
        for model in TEXT_MODELS:
            all_quota = True
            keys_tried = 0
            max_keys = 2 if not first_model else min(3, len(self.openrouter_keys))

            for key_idx, api_key in enumerate(self.openrouter_keys):
                if keys_tried >= max_keys:
                    break
                keys_tried += 1
                try:
                    result = self._openai_text_request(
                        base_url="https://openrouter.ai/api/v1",
                        api_key=api_key,
                        model=model,
                        prompt=prompt,
                    )
                    if result:
                        print(f"  ✅ QC complete: {model}")
                        return result
                except _QCQuotaError:
                    continue  # try next key
                except _QCModelError:
                    all_quota = False
                    break  # skip this model entirely
                except _QCParseError:
                    all_quota = False
                    break  # model can't produce valid JSON
                except Exception as e:
                    all_quota = False
                    print(f"  ⚠️  [{model}] Error: {e}")
                    continue

            # If first model all-quota on tried keys, provider is exhausted
            if first_model and all_quota and keys_tried > 0:
                print(f"  ⚡ OpenRouter QC: quota exhausted → skipping to Gemini")
                return None
            first_model = False

        print(f"  ⚠️  OpenRouter QC: all models exhausted")
        return None

    def _try_gemini(self, prompt: str) -> Optional[dict]:
        """Try Gemini API as fallback for review."""
        if not self.gemini_keys or not any(self.gemini_keys):
            return None

        print(f"  🔄 Gemini QC fallback...")

        quota_count = 0
        for api_key in self.gemini_keys:
            if not api_key:
                continue
            try:
                url = (
                    f"https://generativelanguage.googleapis.com/v1beta/"
                    f"models/gemini-2.5-flash:generateContent?key={api_key}"
                )
                payload = {
                    "contents": [{
                        "parts": [{"text": prompt}]
                    }],
                    "generationConfig": {
                        "temperature": 0.3,
                        "maxOutputTokens": 8192,
                        "responseMimeType": "application/json",
                    }
                }
                data = json.dumps(payload).encode('utf-8')
                req = urllib.request.Request(
                    url,
                    data=data,
                    headers={'Content-Type': 'application/json'},
                    method='POST',
                )
                with urllib.request.urlopen(req, timeout=5) as resp:
                    body = json.loads(resp.read().decode('utf-8'))

                text = body['candidates'][0]['content']['parts'][0]['text']
                parsed = self._extract_json(text)
                if parsed and 'reviewed_lines' in parsed:
                    score = parsed.get('quality_score', '?')
                    print(f"  ✅ Gemini QC complete (score: {score}/10)")
                    return parsed
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    quota_count += 1
                    if quota_count >= 2:  # 2 key quota → tüm keyler quota, hemen skip
                        print(f"  ⚡ Gemini QC: tüm keyler quota → atlanıyor")
                        return None
                    continue
                print(f"  ⚠️  Gemini HTTP {e.code}")
                continue
            except Exception as e:
                print(f"  ⚠️  Gemini error: {e}")
                continue

        return None

    def _openai_text_request(self,
                              base_url: str,
                              api_key: str,
                              model: str,
                              prompt: str) -> Optional[dict]:
        """Send text-only request to OpenAI-compatible API."""
        url = f"{base_url}/chat/completions"
        headers = {
            'Content-Type': 'application/json',
            'Authorization': f'Bearer {api_key}',
            'HTTP-Referer': 'https://github.com/viral-editor',
            'X-Title': 'ViralAutoEditor',
        }

        payload = {
            "model": model,
            "messages": [
                {
                    "role": "user",
                    "content": prompt,
                }
            ],
            "max_tokens": 8192,
            "temperature": 0.3,
        }

        data = json.dumps(payload).encode('utf-8')
        req = urllib.request.Request(url, data=data, headers=headers, method='POST')

        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                body = json.loads(resp.read().decode('utf-8'))
        except urllib.error.HTTPError as e:
            if e.code == 429:
                raise _QCQuotaError(f"429 quota")
            elif e.code == 404:
                raise _QCModelError(f"404 model not found")
            elif e.code in (402, 403):
                raise _QCQuotaError(f"{e.code}")
            raise

        text = body['choices'][0]['message']['content']

        # Strip <think> tags from thinking models
        text = re.sub(r'<think>.*?</think>', '', text, flags=re.DOTALL).strip()

        parsed = self._extract_json(text)
        if not parsed or 'reviewed_lines' not in parsed:
            raise _QCParseError("No valid JSON with reviewed_lines")

        score = parsed.get('quality_score', '?')
        print(f"  📊 QC Score: {score}/10")
        return parsed

    def _extract_json(self, text: str) -> Optional[dict]:
        """Extract JSON from AI response, handling markdown fences."""
        # Try direct parse
        text = text.strip()
        
        # Remove markdown code fences
        if text.startswith('```'):
            text = re.sub(r'^```(?:json)?\s*', '', text)
            text = re.sub(r'\s*```$', '', text)
            text = text.strip()

        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Try to find JSON object in the text
        match = re.search(r'\{[\s\S]*\}', text)
        if match:
            try:
                return json.loads(match.group())
            except json.JSONDecodeError:
                pass

        return None

    def _apply_revisions(self,
                          original_lines: list,
                          qc_result: dict,
                          original_word_count: int) -> list:
        """
        Apply QC revisions to narration lines.
        
        Validates that word count stays within ±15% tolerance.
        """
        reviewed = qc_result.get('reviewed_lines', [])
        quality_score = qc_result.get('quality_score', 10)
        overall_notes = qc_result.get('overall_notes', '')

        if overall_notes:
            print(f"  📝 AI Notu: {overall_notes[:120]}...")

        # If quality is already 9-10, no changes needed
        if quality_score >= 9 and all(
            r.get('changes', '') in ('', 'değişiklik yok', 'Değişiklik yok', 'yok')
            for r in reviewed
        ):
            print(f"  ✅ Senaryo zaten yüksek kalitede ({quality_score}/10) — değişiklik yok")
            return original_lines

        # Apply revisions line by line
        from .gemini_analyzer import NarrationLine
        revised_lines = []
        changes_made = 0
        new_word_count = 0

        for i, nl in enumerate(original_lines):
            # Find the matching reviewed line
            revised_text = nl.text  # default: keep original
            
            if i < len(reviewed):
                r = reviewed[i]
                new_text = r.get('revised_text', '').strip()
                change_desc = r.get('changes', '')
                
                if (new_text and 
                    new_text != nl.text and
                    change_desc not in ('', 'değişiklik yok', 'Değişiklik yok', 'yok')):
                    
                    # Validate per-line word count (±3 words tolerance)
                    orig_wc = len(nl.text.split())
                    new_wc = len(new_text.split())
                    
                    if abs(new_wc - orig_wc) <= 3:
                        revised_text = new_text
                        changes_made += 1
                        print(f"  ✏️  Satır {i+1}: {change_desc}")
                    else:
                        print(f"  ⚠️  Satır {i+1}: Kelime farkı çok büyük "
                              f"({orig_wc}→{new_wc}), orijinal korunuyor")

            # Ensure proper punctuation at end
            revised_text = self._ensure_punctuation(revised_text)
            
            new_word_count += len(revised_text.split())
            revised_lines.append(NarrationLine(
                text=revised_text,
                start=nl.start,
                end=nl.end,
                emotion=nl.emotion,
            ))

        # Final word count validation
        word_diff_pct = abs(new_word_count - original_word_count) / max(original_word_count, 1) * 100
        if word_diff_pct > 15:
            print(f"  ⚠️  Toplam kelime farkı %{word_diff_pct:.0f} (limit: %15) — orijinal korunuyor")
            return original_lines

        print(f"  ✅ QC tamamlandı: {changes_made} satır revize edildi "
              f"({original_word_count}→{new_word_count} kelime, "
              f"fark: %{word_diff_pct:.0f})")

        # Save revised script
        self._save_revised_script(revised_lines, quality_score)

        return revised_lines

    def _ensure_punctuation(self, text: str) -> str:
        """Ensure text ends with proper punctuation."""
        text = text.strip()
        if not text:
            return text
        if text[-1] not in '.!?…':
            text += '.'
        # Ensure space after punctuation marks within the text
        text = re.sub(r'([.,!?;:])([^\s\d"\'])', r'\1 \2', text)
        return text

    def _save_revised_script(self, lines: list, score: int):
        """Save the revised narration script for debugging."""
        try:
            script_path = 'output/final/narration_script_revised.txt'
            os.makedirs(os.path.dirname(script_path), exist_ok=True)
            with open(script_path, 'w', encoding='utf-8') as f:
                f.write(f"QC Score: {score}/10\n\n")
                full_text = ' '.join(nl.text for nl in lines)
                f.write(full_text)
                f.write('\n\n--- REVISED LINES ---\n')
                for nl in lines:
                    f.write(f"[{nl.start:.1f}s-{nl.end:.1f}s] ({nl.emotion}) {nl.text}\n")
            print(f"  💾 Revize senaryo → narration_script_revised.txt")
        except Exception:
            pass


# ── Internal exception types ──────────────────────────────────────

class _QCQuotaError(Exception):
    pass

class _QCModelError(Exception):
    pass

class _QCParseError(Exception):
    pass
