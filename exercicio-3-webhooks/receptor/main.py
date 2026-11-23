"""
Receptor do webhook com FastAPI.

- POST /webhook recebe o evento, confere a assinatura HMAC-SHA256 do cabeçalho
  X-Assinatura, registra o evento (uma única vez por id) e responde 200.
- GET /eventos lista os eventos recebidos, na ordem de chegada.

Os dados ficam em memória: ao reiniciar o servidor, tudo é apagado.
"""
import hashlib
import hmac
import json
import logging
import os
import re
from datetime import datetime

from fastapi import FastAPI, HTTPException, Request

SEGREDO = os.environ.get("WEBHOOK_SEGREDO")
if not SEGREDO:
    raise SystemExit(
        "ERRO: defina a variável de ambiente WEBHOOK_SEGREDO antes de subir o receptor "
        "(o mesmo valor usado no emissor). Veja o README."
    )

FORMATO_ASSINATURA = re.compile(r"sha256=[0-9a-f]{64}")
CAMPOS_OBRIGATORIOS = ("id", "pedido_id", "status")

log = logging.getLogger("uvicorn.error")

eventos = []
ids_recebidos = set()

app = FastAPI(title="Webhooks - Receptor")


def agora():
    return datetime.now().isoformat(timespec="seconds")


def assinatura_valida(corpo: bytes, recebida: str | None) -> bool:
    if not recebida or not FORMATO_ASSINATURA.fullmatch(recebida):
        return False
    esperada = "sha256=" + hmac.new(SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()
    return hmac.compare_digest(esperada.encode(), recebida.encode())


@app.post("/webhook")
async def receber_webhook(request: Request):
    # A assinatura é conferida nos bytes crus, antes de converter o JSON.
    corpo = await request.body()

    if not assinatura_valida(corpo, request.headers.get("X-Assinatura")):
        log.warning("webhook recusado (401): assinatura ausente ou inválida")
        raise HTTPException(401, "Assinatura ausente ou inválida")

    try:
        evento = json.loads(corpo)
    except ValueError:
        raise HTTPException(400, "Corpo não é um JSON válido")
    if not isinstance(evento, dict) or any(c not in evento for c in CAMPOS_OBRIGATORIOS):
        raise HTTPException(400, f"O evento precisa dos campos {', '.join(CAMPOS_OBRIGATORIOS)}")

    if evento["id"] in ids_recebidos:
        log.info("evento %s duplicado: ignorado (200)", evento["id"])
        return {"resultado": "duplicado", "id": evento["id"]}

    ids_recebidos.add(evento["id"])
    eventos.append({**evento, "recebido_em": agora()})
    log.info("evento %s registrado: pedido %s -> %s", evento["id"], evento["pedido_id"], evento["status"])
    return {"resultado": "registrado", "id": evento["id"]}


@app.get("/eventos")
def listar_eventos(pedido_id: str | None = None):
    if pedido_id is None:
        return eventos
    return [e for e in eventos if e["pedido_id"] == pedido_id]
