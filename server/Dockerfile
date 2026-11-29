FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8010 \
    OMP_NUM_THREADS=2 \
    GLOSSA_DEVICE=cpu \
    GLOSSA_THREADS=2 \
    GLOSSA_SLOVO_THREADS=2 \
    GLOSSA_SLOVO=1 \
    GLOSSA_SLOVO_PROVIDER=cpu

RUN apt-get update && apt-get install -y --no-install-recommends \
    libglib2.0-0 libgomp1 libgl1 libegl1 libgles2 libsm6 libxext6 libxrender1 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY server/requirements-cpu.txt /tmp/requirements-cpu.txt
RUN pip install --no-cache-dir -r /tmp/requirements-cpu.txt

COPY slovo ./slovo
COPY server ./server
COPY models ./models
COPY runs ./runs
COPY data ./data
COPY data_bukva ./data_bukva

EXPOSE 8010
HEALTHCHECK --interval=30s --timeout=10s --retries=3 \
    CMD python -c "import os,urllib.request; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8010')+'/health', timeout=5)"

CMD ["sh", "-c", "exec uvicorn server.app:app --host 0.0.0.0 --port ${PORT:-8010} --workers 1"]
