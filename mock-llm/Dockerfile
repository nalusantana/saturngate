FROM python:3.11-slim

# sem dependências externas: o mock usa apenas a biblioteca padrão do Python
RUN useradd --create-home --uid 10001 mockllm

WORKDIR /app
COPY --chown=mockllm:mockllm server.py ./

USER mockllm
EXPOSE 9000

HEALTHCHECK --interval=10s --timeout=3s --start-period=3s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:9000/health').read()" || exit 1

CMD ["python", "server.py"]
