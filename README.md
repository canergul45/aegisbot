<div align="center">
  <h1>⚡ AEGIS PROTOCOL</h1>
  <p><strong>Autonomous Viral Video Editor & AI Content Pipeline</strong></p>

  [![Python](https://img.shields.io/badge/Python-3.10+-blue.svg)](https://www.python.org)
  [![Architecture](https://img.shields.io/badge/Architecture-Enterprise_MVC-green.svg)]()
  [![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
  [![AI](https://img.shields.io/badge/AI-Gemini%20%7C%20OpenRouter%20%7C%20Groq-magenta.svg)]()
</div>

<br>

## 📖 Executive Summary
AegisProtocol is a high-availability, fully autonomous, self-healing video generation engine. It processes raw video assets into highly engaging, monetizable short-form content. Utilizing multi-provider AI routing (Gemini, OpenRouter, Groq), it dynamically selects the fastest and most cost-effective vision APIs for semantic scene analysis, writes viral scripts, synthesizes voiceovers, and performs hardware-accelerated video rendering.

Designed for $100K+ enterprise-scale operations, Aegis Protocol ensures zero-downtime execution through resilient provider fallbacks, quota management, and a robust `WinError 32` file-lock bypassing mechanism.

---

## 🏗 Architectural Overview

```mermaid
graph TD
    A[Raw Videos Directory] -->|File Watcher| B(aegis_launcher.py)
    B --> C{API Pre-Flight Check}
    C -->|Fastest Models| D[Groq Vision API]
    C -->|Fallback| E[OpenRouter / Gemini]
    D --> F(AI Scene Analysis)
    E --> F
    F --> G(Viral Script Generation)
    G --> H(ElevenLabs/Azure TTS)
    H --> I(FFmpeg Render Pipeline)
    I -->|Dynamic Subs & SFX| J[Final Render Output]
    J --> K{File Lock Protection}
    K -->|Retry Policy| L[Export to Studio]
```

---

## ✨ Key Features & Innovations
- **Self-Healing API Router:** Dynamically tests up to 50 API keys (Groq, OpenRouter, Gemini, Sambanova) in parallel during pre-flight, routing traffic to the lowest-latency endpoint.
- **Resilient Fallback Loops:** Built-in Cloudflare bypass headers, 429 Rate-Limit intelligent backoff, and 60-second retry mechanisms.
- **Cinematic Rendering Engine:** Automatic zooming, smart cropping, dynamic karaoke subtitles, hook/overlay generation, and audio ducking.
- **Stealth & Monetization Guard:** Adds micro-level film grain, fingerprint evasion, and CapCut signatures to maintain high algorithmic trust.
- **Zero-Break execution:** Gracefully handles corrupted videos, locked files, and network drops without terminating the batch loop.

---

## 🔌 API & Integration Index

| Service | Purpose | Resilience Strategy |
| :--- | :--- | :--- |
| **Groq (Llama 4 Vision)** | Ultra-low latency scene analysis | Primary. Bypasses CF with custom headers. |
| **OpenRouter / Gemini** | Context fusion and scripting | Fallback queue. Rotates through 40+ free models. |
| **ElevenLabs / Azure** | Voiceover synthesis | Tracks character limits; falls back to Azure. |
| **FFmpeg** | Video encoding / overlay | Hardware accelerated, temp file buffering. |

---

## 🚀 Quickstart Guide

### 1. Environment Setup
Rename `.env.example` to `.env` and configure your keys. (Do NOT push this to GitHub).
```bash
cp .env.example .env
```

### 2. Install Dependencies
```bash
pip install -r requirements.txt
```

### 3. Run Aegis
```bash
# Via Python
python src/core/aegis_launcher.py

# Via Batch Script (Windows)
AegisProtocol.bat
```

### 4. Docker Deployment
```bash
docker build -t aegis-protocol .
docker run -d --env-file .env -v /local/path/to/videos:/app/ham_videolar aegis-protocol
```

---

<div align="center">
  <i>Created & Engineered by <b>ERG LABS / Can Ergül</b></i>
</div>
