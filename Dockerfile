# =====================================================================
#  Project: AegisProtocol
#  Created by: ERG LABS / Can Ergül
# =====================================================================

FROM python:3.10-slim

# Install system dependencies for video editing (ffmpeg)
RUN apt-get update && apt-get install -y \
    ffmpeg \
    git \
    wget \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy requirements and install
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application source
COPY . .

# Environment variables
ENV PYTHONUNBUFFERED=1

# Run the launcher
CMD ["python", "src/core/aegis_launcher.py"]
