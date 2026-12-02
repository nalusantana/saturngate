"""mock da API do LLM, usado como apoio de desenvolvimento
o mock devolve o ultimo conteudo recebido, e assim que o teste de fumaca comprova, de ponta a ponta, que o prompt chegou ao LLM ja mascarado e higienizado
Depende apenas da biblioteca padrao do Python

uso:
    python server.py          # escuta em PORT (padrao 9000)

rotas:
    GET  /health              verificacao de prontidao
    POST /v1/chat/completions resposta no formato compativel com OpenAI
"""

from __future__ import annotations

import json
import os
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "9000"))
MODEL_NAME = os.environ.get("MODEL_NAME", "saturngate-mock")
# Atraso artificial por resposta, em milissegundos. Com 0 o mock responde de
# imediato, o que isola o custo do middleware (observacao pura); com 1000 ou
# 2000 ele aproxima a latencia de um provedor real e permite medir a sobrecarga
# como fracao do tempo fim a fim. Ver harness/relatorios/m5-decomposicao.md.
DELAY_MS = max(0, int(os.environ.get("MOCK_LLM_DELAY_MS", "0")))


class MockLLMHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SaturnGateMockLLM/0.1"

    def do_GET(self) -> None:  # noqa: N802 — assinatura exigida por BaseHTTPRequestHandler
        if self.path == "/health":
            self._send_json(
                200, {"status": "ok", "service": "saturngate-mock-llm", "delay_ms": DELAY_MS}
            )
        else:
            self._send_json(404, {"error": "rota não encontrada"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.rstrip("/") != "/v1/chat/completions":
            self._send_json(404, {"error": "rota não encontrada"})
            return

        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length > 0 else b""

        try:
            payload = json.loads(raw or b"{}")
        except json.JSONDecodeError:
            self._send_json(400, {"error": "JSON inválido"})
            return

        if not isinstance(payload, dict):
            self._send_json(400, {"error": "o corpo deve ser um objeto JSON"})
            return

        messages = payload.get("messages") or []
        last_content = ""
        if isinstance(messages, list) and messages:
            last = messages[-1]
            if isinstance(last, dict):
                last_content = str(last.get("content", ""))

        # tempo de "inferencia" simulado: o provedor leva o mesmo tanto em toda
        # requisicao, o que mantem a medicao deterministica
        if DELAY_MS:
            time.sleep(DELAY_MS / 1000.0)

        self._send_json(
            200,
            {
                "id": "chatcmpl-mock",
                "object": "chat.completion",
                "created": 0,
                "model": str(payload.get("model") or MODEL_NAME),
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            # eco do conteudo recebido: comprova o mascaramento
                            "content": f"[mock-llm] recebido: {last_content}",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            },
        )

    def _send_json(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args) -> None:
        """silencia o log padrao
        o log padrao do ``http.server`` inclui a linha de requisicao, e o projeto nao registra conteudo de prompt
        o ponto de auditoria e o gateway
        """


def main() -> None:
    server = ThreadingHTTPServer(("0.0.0.0", PORT), MockLLMHandler)
    print(f"mock-llm escutando em http://0.0.0.0:{PORT}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
