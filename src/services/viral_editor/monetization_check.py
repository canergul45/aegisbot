# =====================================================================
#  Project: AegisProtocol
#  Architecture: Enterprise Modular Standard
#  Created by: ERG LABS / Can Ergül
#  All Rights Reserved.
# =====================================================================

"""
YouTube Monetization Compliance Checker

Validates video content against YouTube monetization policies
and generates youtube_meta.json for upload automation.

Checks:
  - Violence / graphic content flags
  - Profanity detection
  - Sexual content flags
  - Copyright music risk
  - Misleading thumbnail potential
  - Advertiser-friendly score

All checks are based on AI manifest flags (from Gemini/provider analysis).
No local ML inference — purely metadata-driven.
"""

import json
import os
import time
from dataclasses import dataclass, field
from typing import Optional, List, Dict, Any


@dataclass
class MonetizationReport:
    """Result of monetization validation."""
    is_monetizable: bool = True
    score: int = 100                    # 0-100 (100 = fully safe)
    warnings: List[str] = field(default_factory=list)
    blockers: List[str] = field(default_factory=list)
    category: str = "Entertainment"     # YouTube category
    tags: List[str] = field(default_factory=list)


def validate_for_monetization(manifest,
                                narration_text: str = "",
                                video_title: str = "") -> MonetizationReport:
    """
    Validate video content for YouTube monetization compliance.

    Args:
        manifest: GeminiManifest with monetization_flags.
        narration_text: Full narration script text.
        video_title: Planned video title.

    Returns:
        MonetizationReport with score, warnings, and blockers.
    """
    report = MonetizationReport()
    report.score = 100

    # Check AI-provided monetization flags
    flags = getattr(manifest, 'monetization_flags', None)
    if flags:
        if flags.has_violence:
            report.score -= 30
            report.warnings.append("İçerikte şiddet unsurları tespit edildi")

        if flags.has_profanity:
            report.score -= 25
            report.warnings.append("Küfür / argo tespit edildi")

        if flags.has_sexual_content:
            report.score -= 40
            report.blockers.append("Cinsel içerik — monetizasyon riski yüksek")

        if flags.has_copyright_music:
            report.score -= 35
            report.blockers.append("Telif hakkı müzik riski — Content ID talebi olabilir")

        if flags.has_misleading_thumbnail_potential:
            report.score -= 15
            report.warnings.append("Yanıltıcı thumbnail potansiyeli")

        if not flags.safe_for_all_advertisers:
            report.score -= 20
            report.warnings.append("Tüm reklamverenler için güvenli değil")

    # Text-based checks on narration
    if narration_text:
        _check_narration_safety(narration_text, report)

    # Determine monetizability
    report.score = max(0, report.score)
    report.is_monetizable = report.score >= 60 and len(report.blockers) == 0

    # Auto-generate tags from manifest
    report.tags = _generate_tags(manifest, narration_text)

    return report


def _check_narration_safety(text: str, report: MonetizationReport):
    """Check narration text for policy violations."""
    text_lower = text.lower()

    # Turkish profanity check (basic)
    profanity_words = [
        'amk', 'aq', 'sikerim', 'orospu', 'piç', 'götveren',
        'siktir', 'yarrak', 'amına',
    ]
    for word in profanity_words:
        if word in text_lower:
            report.score -= 20
            report.warnings.append(f"Seslendirmede uygunsuz kelime: '{word}'")
            break

    # Violence keywords
    violence_words = ['öldür', 'katlet', 'infaz', 'kan gölü', 'katliam']
    for word in violence_words:
        if word in text_lower:
            report.score -= 15
            report.warnings.append(f"Şiddet ifadesi: '{word}'")
            break


def _generate_tags(manifest, narration_text: str) -> List[str]:
    """Auto-generate YouTube tags from content analysis."""
    tags = ['viral', 'trending', 'shorts']

    # Language tag
    lang = getattr(manifest, 'language', 'tr')
    if lang == 'tr':
        tags.extend(['türkçe', 'turkce'])

    # Mood tag
    mood = getattr(manifest, 'music_mood', '')
    if mood:
        tags.append(mood.lower())

    return tags[:30]  # YouTube max 30 tags


def generate_youtube_meta(manifest,
                           report: MonetizationReport,
                           video_title: str = "",
                           description: str = "",
                           output_dir: str = "output/final") -> str:
    """
    Generate youtube_meta.json for upload automation.

    Args:
        manifest: GeminiManifest.
        report: MonetizationReport.
        video_title: Video title.
        description: Video description.
        output_dir: Output directory.

    Returns:
        Path to generated youtube_meta.json.
    """
    now = time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime())

    meta = {
        "title": video_title or getattr(manifest, 'youtube_title', '') or "Viral Video",
        "description": description or getattr(manifest, 'youtube_description', '') or _auto_description(manifest),
        "tags": getattr(manifest, 'youtube_tags', None) or report.tags,
        "hashtags": getattr(manifest, 'youtube_hashtags', []),
        "category": report.category,
        "privacy_status": "public",
        "made_for_kids": False,
        "language": getattr(manifest, 'language', 'tr'),
        "monetization": {
            "is_monetizable": report.is_monetizable,
            "score": report.score,
            "warnings": report.warnings,
            "blockers": report.blockers,
        },
        "upload_metadata": {
            "generated_at": now,
            "virality_score": getattr(manifest, 'virality_score', 0),
        }
    }

    os.makedirs(output_dir, exist_ok=True)
    meta_path = os.path.join(output_dir, 'youtube_meta.json')
    with open(meta_path, 'w', encoding='utf-8') as f:
        json.dump(meta, f, indent=2, ensure_ascii=False)

    print(f"  📺 YouTube meta → {meta_path}")
    print(f"     Monetizable: {'✅' if report.is_monetizable else '❌'} (score: {report.score}/100)")
    if report.warnings:
        for w in report.warnings:
            print(f"     ⚠️  {w}")
    if report.blockers:
        for b in report.blockers:
            print(f"     🚫 {b}")

    return meta_path


def _auto_description(manifest) -> str:
    """Generate auto description from manifest."""
    narration = getattr(manifest, 'narration_full_text', '')
    if narration:
        # Use first 150 chars of narration as description
        desc = narration[:150].strip()
        if len(narration) > 150:
            desc += '...'
        return desc + '\n\n#shorts #viral #trending'
    return '#shorts #viral #trending'
