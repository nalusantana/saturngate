# Motor de Análise do SaturnGate
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=8000

WORKDIR /app

# camada de dependências separada para aproveitar o cache do Docker.
# o requirements inclui o modelo spaCy pt-BR exigido pelo NER
# o download vem do release oficial do spaCy, então o build precisa de acesso
# ao GitHub.
COPY requirements.txt ./
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

# artefato do backend supervisionado (M4). O .joblib não é versionado: treine com
# `python analyzer/training/treinar.py` antes do build. Sem o artefato, o backend
# `rules` continua funcionando e o `sklearn` falha no startup, de forma explícita
COPY models/ ./models/

EXPOSE 8000

# HEALTHCHECK sem curl, ausente na imagem slim: usa urllib do próprio Python
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD python -c "import os, sys, urllib.request; port = os.environ.get('PORT', '8000'); sys.exit(0 if urllib.request.urlopen(f'http://127.0.0.1:{port}/health', timeout=3).status == 200 else 1)"

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
