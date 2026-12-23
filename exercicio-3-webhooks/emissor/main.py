"""
Emissor do webhook (loja de pedidos) com FastAPI.

- POST /pedidos/{pedido_id} cadastra um pedido com o status "recebido".
- Uma tarefa em segundo plano avança o status de cada pedido em intervalos
  regulares: recebido -> aprovado -> enviado -> entregue.
- A cada mudança de status, um evento é enviado por POST para a URL do webhook
  do receptor, assinado com HMAC-SHA256 no cabeçalho X-Assinatura.

Os dados ficam em memória: ao reiniciar o servidor, tudo é apagado.
"""
import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime

import httpx
from fastapi import FastAPI, HTTPException

SEGREDO = os.environ.get("WEBHOOK_SEGREDO")
if not SEGREDO:
    raise SystemExit(
        "ERRO: defina a variável de ambiente WEBHOOK_SEGREDO antes de subir o emissor "
        "(o mesmo valor usado no receptor). Veja o README."
    )

WEBHOOK_URL = os.environ.get("WEBHOOK_URL", "http://localhost:8001/webhook")
INTERVALO_SEGUNDOS = float(os.environ.get("INTERVALO_SEGUNDOS", "5"))
TENTATIVAS = 3  # tentativas de entrega por evento (reentregas usam o mesmo id)

SEQUENCIA = ["recebido", "aprovado", "enviado", "entregue"]

log = logging.getLogger("uvicorn.error")

pedidos = {}         # pedido_id -> {pedido_id, status, criado_em, historico}
ultima_mudanca = {}  # pedido_id -> instante (time.monotonic) da última mudança
eventos = {}         # evento_id -> {evento, corpo (bytes), entregas}
tarefas = set()      # entregas em andamento (referência para não serem coletadas)
cliente_http = None  # httpx.AsyncClient criado na inicialização


def agora():
    return datetime.now().isoformat(timespec="seconds")


def assinar(corpo: bytes) -> str:
    """HMAC-SHA256 dos bytes do corpo, no formato sha256=<64 hex>."""
    return "sha256=" + hmac.new(SEGREDO.encode(), corpo, hashlib.sha256).hexdigest()


def criar_evento(pedido, status_anterior):
    """Cada mudança de status gera um evento novo, com id próprio e único.
    O id é aleatório (e não um contador) para continuar único mesmo se o emissor
    for reiniciado enquanto o receptor ainda guarda os ids antigos."""
    evento = {
        "id": f"evt_{uuid.uuid4().hex[:12]}",
        "tipo": "pedido.status_alterado",
        "pedido_id": pedido["pedido_id"],
        "status": pedido["status"],
        "status_anterior": status_anterior,
        "ocorrido_em": agora(),
    }
    # Os bytes são gerados uma vez e guardados: uma reentrega envia exatamente o mesmo corpo.
    corpo = json.dumps(evento, ensure_ascii=False).encode("utf-8")
    eventos[evento["id"]] = {"evento": evento, "corpo": corpo, "entregas": []}
    return evento


async def entregar(evento_id):
    """Envia o evento ao receptor. Tenta de novo em erro de rede ou 5xx."""
    registro = eventos[evento_id]
    corpo = registro["corpo"]
    cabecalhos = {"Content-Type": "application/json", "X-Assinatura": assinar(corpo)}

    for tentativa in range(1, TENTATIVAS + 1):
        try:
            resposta = await cliente_http.post(WEBHOOK_URL, content=corpo, headers=cabecalhos)
            registro["entregas"].append(
                {"tentativa": tentativa, "status_http": resposta.status_code, "em": agora()}
            )
            log.info(
                "webhook %s (%s -> %s) enviado, receptor respondeu %s %s",
                evento_id, registro["evento"]["pedido_id"], registro["evento"]["status"],
                resposta.status_code, resposta.text,
            )
            if resposta.is_success:
                return resposta
            if resposta.status_code < 500:
                return resposta  # 4xx: erro do pedido (ex.: 401), não adianta repetir
        except httpx.HTTPError as erro:
            registro["entregas"].append(
                {"tentativa": tentativa, "erro": type(erro).__name__, "em": agora()}
            )
            log.warning("webhook %s: falha na tentativa %s (%s: %s)", evento_id, tentativa, type(erro).__name__, erro)
        if tentativa < TENTATIVAS:
            await asyncio.sleep(2 ** (tentativa - 1))  # espera 1s, depois 2s
    log.error("webhook %s: desistindo após %s tentativas", evento_id, TENTATIVAS)
    return None


def avancar_status(pedido):
    anterior = pedido["status"]
    novo = SEQUENCIA[SEQUENCIA.index(anterior) + 1]
    pedido["status"] = novo
    pedido["historico"].append({"status": novo, "em": agora()})
    ultima_mudanca[pedido["pedido_id"]] = time.monotonic()
    log.info("pedido %s: %s -> %s", pedido["pedido_id"], anterior, novo)

    evento = criar_evento(pedido, anterior)
    # A entrega roda em uma tarefa própria para não travar o processamento dos outros pedidos.
    tarefa = asyncio.create_task(entregar(evento["id"]))
    tarefas.add(tarefa)
    tarefa.add_done_callback(tarefas.discard)


async def processar_pedidos():
    """Processamento em segundo plano: a cada segundo, avança os pedidos cujo
    status está parado há pelo menos INTERVALO_SEGUNDOS."""
    while True:
        await asyncio.sleep(1)
        try:
            for pedido in list(pedidos.values()):
                parado_ha = time.monotonic() - ultima_mudanca[pedido["pedido_id"]]
                if pedido["status"] != "entregue" and parado_ha >= INTERVALO_SEGUNDOS:
                    avancar_status(pedido)
        except Exception:  # um erro inesperado não pode derrubar o processamento
            log.exception("erro no processamento em segundo plano")


@asynccontextmanager
async def ciclo_de_vida(app):
    global cliente_http
    # keepalive_expiry menor que o keep-alive do uvicorn (5 s): evita reaproveitar
    # uma conexão que o receptor acabou de fechar.
    cliente_http = httpx.AsyncClient(timeout=5, limits=httpx.Limits(keepalive_expiry=2))
    processamento = asyncio.create_task(processar_pedidos())
    log.info("emissor pronto: webhook em %s, intervalo de %ss", WEBHOOK_URL, INTERVALO_SEGUNDOS)
    yield
    processamento.cancel()
    await cliente_http.aclose()


app = FastAPI(title="Webhooks - Emissor", lifespan=ciclo_de_vida)


@app.post("/pedidos/{pedido_id}", status_code=201)
def criar_pedido(pedido_id: str):
    if pedido_id in pedidos:
        raise HTTPException(409, f"Pedido {pedido_id} já existe")
    pedido = {
        "pedido_id": pedido_id,
        "status": "recebido",
        "criado_em": agora(),
        "historico": [{"status": "recebido", "em": agora()}],
    }
    pedidos[pedido_id] = pedido
    ultima_mudanca[pedido_id] = time.monotonic()
    log.info("pedido %s cadastrado com status recebido", pedido_id)
    return pedido


@app.get("/pedidos")
def listar_pedidos():
    return list(pedidos.values())


@app.get("/pedidos/{pedido_id}")
def buscar_pedido(pedido_id: str):
    if pedido_id not in pedidos:
        raise HTTPException(404, f"Pedido {pedido_id} não encontrado")
    return pedidos[pedido_id]


@app.get("/eventos-enviados")
def listar_eventos_enviados():
    """Eventos gerados pelo emissor e o resultado de cada tentativa de entrega."""
    return [{**r["evento"], "entregas": r["entregas"]} for r in eventos.values()]


@app.post("/eventos-enviados/{evento_id}/reenviar")
async def reenviar_evento(evento_id: str):
    """Reentrega um evento já enviado, com o mesmo id e o mesmo corpo
    (simula uma reentrega para testar a idempotência do receptor)."""
    if evento_id not in eventos:
        raise HTTPException(404, f"Evento {evento_id} não encontrado")
    log.info("reenviando %s", evento_id)
    resposta = await entregar(evento_id)
    if resposta is None:
        raise HTTPException(502, "Receptor indisponível")
    return {
        "evento": eventos[evento_id]["evento"],
        "resposta_do_receptor": {"status_http": resposta.status_code, "corpo": resposta.json()},
    }
