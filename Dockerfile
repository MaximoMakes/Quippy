FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8080 \
    QUIPPY_BIND=0.0.0.0 \
    QUIPPY_DB_PATH=/data/quippy.db \
    QUIPPY_TTS_THREADS=1 \
    OMP_NUM_THREADS=1 \
    MKL_NUM_THREADS=1 \
    OPENBLAS_NUM_THREADS=1 \
    TOKENIZERS_PARALLELISM=false \
    RAYON_NUM_THREADS=1 \
    HF_HOME=/data/huggingface

WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libsndfile1 ffmpeg \
    && rm -rf /var/lib/apt/lists/*
COPY requirements.txt requirements-voice.txt ./
RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch \
    && python -m pip install --no-cache-dir --extra-index-url https://download.pytorch.org/whl/cpu -r requirements.txt -r requirements-voice.txt \
    && python -m pip check \
    && python -c 'from pocket_tts import TTSModel; from tokenizers import Tokenizer; assert hasattr(Tokenizer, "get_vocab_size"), "Incompatible tokenizers API"; import torch; print("Pocket TTS installed; CUDA build:", torch.version.cuda); assert torch.version.cuda is None'

COPY pyproject.toml README.md ./
COPY quippy ./quippy

RUN mkdir -p /data

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD python3 -c "import os, urllib.request; urllib.request.urlopen(f'http://127.0.0.1:{os.environ.get(\"PORT\", \"8080\")}/health')" || exit 1

CMD ["python3", "-m", "quippy.cli", "--headless"]
