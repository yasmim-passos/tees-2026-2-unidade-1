# Atividade 03 — Webhooks

Tópicos Especiais em Engenharia de Software · 2026.2 · Unidade 1

As duas pontas de um webhook, em dois programas separados escritos em **Python + FastAPI**: um **emissor** (uma loja que cadastra pedidos e avisa cada mudança de status) e um **receptor** (um sistema que registra os avisos recebidos). Os dados ficam em memória para manter tudo simples: ao reiniciar um programa, os dados dele são apagados.

Também foi implementada a **pontuação extra**: assinatura **HMAC-SHA256** no cabeçalho `X-Assinatura` e **idempotência** pelo id do evento.

```
exercicio-3-webhooks/
├── README.md        este arquivo
├── emissor/         loja de pedidos (porta 8000) — envia os webhooks
│   ├── main.py
│   └── requirements.txt
└── receptor/        recebe e registra os webhooks (porta 8001)
    ├── main.py
    └── requirements.txt
```

## Quem é o emissor e quem é o receptor

| Papel | Programa | Porta | O que faz |
|---|---|---|---|
| **Emissor** | `emissor/` | 8000 | Cadastra pedidos, avança o status em segundo plano e, a cada mudança, faz um `POST` assinado para a URL do webhook do receptor |
| **Receptor** | `receptor/` | 8001 | Recebe o `POST /webhook`, confere a assinatura, registra o evento uma única vez por id e responde `200`; lista tudo em `GET /eventos` |

## Qual evento dispara a notificação

A **mudança de status de um pedido** (evento `pedido.status_alterado`).

1. `POST /pedidos/{pedido_id}` cadastra o pedido com o status `recebido`.
2. Uma tarefa em segundo plano (iniciada junto com o servidor) verifica os pedidos a cada segundo e avança o status de cada um depois de **5 segundos** parado, na sequência `recebido → aprovado → enviado → entregue`.
3. Cada mudança gera **um evento novo, com id próprio e aleatório** (por exemplo `evt_30208ea4a819`), enviado ao receptor. Um pedido que percorre o ciclo inteiro gera, portanto, 3 eventos: `aprovado`, `enviado` e `entregue`.

```
POST /pedidos/ped_1 no emissor
   ↓
pedido cadastrado com status "recebido"
   ↓
mudança de status no processamento em segundo plano (a cada 5 s)
   ↓
POST /webhook no receptor (corpo JSON + cabeçalho X-Assinatura)
   ↓
assinatura conferida, evento registrado e resposta 200
   ↓
GET /eventos lista o evento
```

## Endpoint que recebe e payload enviado

O emissor envia para **`POST http://localhost:8001/webhook`** (configurável pela variável `WEBHOOK_URL`).

Cabeçalhos:

```
Content-Type: application/json
X-Assinatura: sha256=<64 caracteres hexadecimais>
```

Corpo (exemplo real da execução abaixo):

```json
{
  "id": "evt_30208ea4a819",
  "tipo": "pedido.status_alterado",
  "pedido_id": "ped_1",
  "status": "aprovado",
  "status_anterior": "recebido",
  "ocorrido_em": "2026-11-22T23:09:01"
}
```

| Campo | Significado |
|---|---|
| `id` | Id do **evento** (não do pedido), no formato `evt_<12 hex>`. Cada mudança de status gera um id novo; uma reentrega do mesmo evento usa o mesmo id |
| `tipo` | Tipo do evento (sempre `pedido.status_alterado`) |
| `pedido_id` | Pedido que mudou |
| `status` | Novo status |
| `status_anterior` | Status antes da mudança |
| `ocorrido_em` | Quando a mudança aconteceu no emissor |

Respostas do receptor:

| Situação | Resposta |
|---|---|
| Evento novo com assinatura válida | `200 {"resultado": "registrado", "id": "evt_30208ea4a819"}` |
| Mesmo id recebido de novo | `200 {"resultado": "duplicado", "id": "evt_30208ea4a819"}` (não registra outra vez) |
| Assinatura ausente ou inválida | `401 {"detail": "Assinatura ausente ou inválida"}` (não registra) |
| JSON inválido ou sem `id`, `pedido_id` ou `status` | `400` |

## Como executar (do zero)

Pré-requisito: Python 3.10 ou mais novo. São **três terminais**, nesta ordem: receptor, emissor e um terminal para os testes. Os exemplos usam `curl` (Linux, macOS ou Git Bash no Windows).

### 1. Definir o segredo compartilhado (nos terminais 1 e 2)

Os dois programas leem o segredo da variável de ambiente **`WEBHOOK_SEGREDO`**, que precisa ter **o mesmo valor** nos dois. O segredo não fica no código nem em nenhum arquivo versionado. O valor abaixo é **fictício**, só para o exemplo:

```bash
# Linux/macOS/Git Bash:
export WEBHOOK_SEGREDO="segredo-de-exemplo-troque-por-outro"
# Windows (PowerShell):
# $env:WEBHOOK_SEGREDO = "segredo-de-exemplo-troque-por-outro"
```

Para gerar um segredo forte: `python -c "import secrets; print(secrets.token_hex(32))"`.

Sem a variável, os programas não sobem e mostram:
`ERRO: defina a variável de ambiente WEBHOOK_SEGREDO antes de subir o receptor (o mesmo valor usado no emissor). Veja o README.`

### 2. Terminal 1 — receptor (suba primeiro)

```bash
cd exercicio-3-webhooks/receptor
python -m venv .venv
# Linux/macOS/Git Bash:
source .venv/bin/activate        # no Git Bash: source .venv/Scripts/activate
# Windows (PowerShell):
# .venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --port 8001
```

### 3. Terminal 2 — emissor

```bash
cd exercicio-3-webhooks/emissor
python -m venv .venv
source .venv/bin/activate        # (mesmas variações do terminal 1)
pip install -r requirements.txt
uvicorn main:app --port 8000
```

Variáveis opcionais do emissor: `WEBHOOK_URL` (padrão `http://localhost:8001/webhook`) e `INTERVALO_SEGUNDOS` (padrão `5`).

### 4. Terminal 3 — testar

```bash
# cadastra o pedido (status "recebido")
curl -X POST http://localhost:8000/pedidos/ped_1

# espere uns 20 segundos para o pedido percorrer o ciclo e então:
curl http://localhost:8000/pedidos/ped_1      # histórico no emissor
curl http://localhost:8001/eventos            # eventos recebidos no receptor
```

A documentação interativa (Swagger) fica em http://localhost:8000/docs (emissor) e http://localhost:8001/docs (receptor).

## Rotas

| Programa | Método e rota | O que faz |
|---|---|---|
| Emissor | `POST /pedidos/{pedido_id}` | Cadastra o pedido com status `recebido` (`201`; `409` se o id já existe) |
| Emissor | `GET /pedidos` | Lista os pedidos |
| Emissor | `GET /pedidos/{pedido_id}` | Pedido com o histórico de status (`404` se não existe) |
| Emissor | `GET /eventos-enviados` | Eventos gerados e o resultado de cada tentativa de entrega |
| Emissor | `POST /eventos-enviados/{evento_id}/reenviar` | Reentrega um evento já enviado, com o mesmo id e o mesmo corpo |
| Receptor | `POST /webhook` | Recebe o evento, confere a assinatura, registra e responde `200` |
| Receptor | `GET /eventos` | Lista os eventos recebidos (filtro opcional `?pedido_id=ped_1`) |

## Evidência de funcionamento — ciclo completo de um pedido

Comandos no terminal 3:

```
$ curl -X POST http://localhost:8000/pedidos/ped_1
{"pedido_id":"ped_1","status":"recebido","criado_em":"2026-11-22T23:08:56","historico":[{"status":"recebido","em":"2026-11-22T23:08:56"}]}

$ curl -X POST http://localhost:8000/pedidos/ped_1
{"detail":"Pedido ped_1 já existe"}                      ← 409, pedido repetido
```

Terminal 2 (emissor): o status avança a cada 5 segundos e cada mudança dispara um webhook, respondido com `200` pelo receptor.

```
INFO:     emissor pronto: webhook em http://localhost:8001/webhook, intervalo de 5.0s
INFO:     pedido ped_1 cadastrado com status recebido
INFO:     127.0.0.1:60168 - "POST /pedidos/ped_1 HTTP/1.1" 201 Created
INFO:     pedido ped_1: recebido -> aprovado
INFO:     webhook evt_30208ea4a819 (ped_1 -> aprovado) enviado, receptor respondeu 200 {"resultado":"registrado","id":"evt_30208ea4a819"}
INFO:     pedido ped_1: aprovado -> enviado
INFO:     webhook evt_d0942ab0ee85 (ped_1 -> enviado) enviado, receptor respondeu 200 {"resultado":"registrado","id":"evt_d0942ab0ee85"}
INFO:     pedido ped_1: enviado -> entregue
INFO:     webhook evt_ce4043ee8dcd (ped_1 -> entregue) enviado, receptor respondeu 200 {"resultado":"registrado","id":"evt_ce4043ee8dcd"}
```

Terminal 1 (receptor):

```
INFO:     evento evt_30208ea4a819 registrado: pedido ped_1 -> aprovado
INFO:     127.0.0.1:49576 - "POST /webhook HTTP/1.1" 200 OK
INFO:     evento evt_d0942ab0ee85 registrado: pedido ped_1 -> enviado
INFO:     127.0.0.1:49584 - "POST /webhook HTTP/1.1" 200 OK
INFO:     evento evt_ce4043ee8dcd registrado: pedido ped_1 -> entregue
INFO:     127.0.0.1:44230 - "POST /webhook HTTP/1.1" 200 OK
```

`GET /pedidos/ped_1` no emissor, depois do ciclo:

```json
{
  "pedido_id": "ped_1",
  "status": "entregue",
  "criado_em": "2026-11-22T23:08:56",
  "historico": [
    {"status": "recebido", "em": "2026-11-22T23:08:56"},
    {"status": "aprovado", "em": "2026-11-22T23:09:01"},
    {"status": "enviado", "em": "2026-11-22T23:09:06"},
    {"status": "entregue", "em": "2026-11-22T23:09:11"}
  ]
}
```

`GET /eventos` no receptor, com o ciclo completo do pedido (`recebido → aprovado → enviado → entregue`):

```json
[
  {
    "id": "evt_30208ea4a819",
    "tipo": "pedido.status_alterado",
    "pedido_id": "ped_1",
    "status": "aprovado",
    "status_anterior": "recebido",
    "ocorrido_em": "2026-11-22T23:09:01",
    "recebido_em": "2026-11-22T23:09:01"
  },
  {
    "id": "evt_d0942ab0ee85",
    "tipo": "pedido.status_alterado",
    "pedido_id": "ped_1",
    "status": "enviado",
    "status_anterior": "aprovado",
    "ocorrido_em": "2026-11-22T23:09:06",
    "recebido_em": "2026-11-22T23:09:06"
  },
  {
    "id": "evt_ce4043ee8dcd",
    "tipo": "pedido.status_alterado",
    "pedido_id": "ped_1",
    "status": "entregue",
    "status_anterior": "enviado",
    "ocorrido_em": "2026-11-22T23:09:11",
    "recebido_em": "2026-11-22T23:09:11"
  }
]
```

## Pontuação extra

### 1. Assinatura HMAC-SHA256

- **Emissor** (`assinar` em `emissor/main.py`): gera os bytes do corpo uma única vez, calcula `HMAC-SHA256(segredo, bytes do corpo)` e envia esses mesmos bytes com o cabeçalho `X-Assinatura: sha256=<64 hex>`.
- **Receptor** (`assinatura_valida` em `receptor/main.py`): lê os **bytes crus** com `await request.body()`, **antes** de converter o JSON, recalcula o HMAC e compara com **`hmac.compare_digest`** (tempo constante). Se o cabeçalho estiver ausente, fora do formato `sha256=<64 hex>` ou não bater, responde **`401`** e o evento **não** é registrado.
- O segredo vem só da variável de ambiente `WEBHOOK_SEGREDO` (exemplo fictício na seção de execução).

### 2. Idempotência

- Cada mudança de status gera um evento com **id próprio**: o mesmo `ped_1` gerou `evt_30208ea4a819`, `evt_d0942ab0ee85` e `evt_ce4043ee8dcd`. O id é do evento, não do pedido.
- O id é aleatório (`uuid4`), e não um contador, para continuar único mesmo que o emissor seja reiniciado enquanto o receptor ainda guarda os ids antigos. Com um contador, o emissor reiniciado voltaria a gerar `evt_30208ea4a819` e o receptor descartaria esse evento novo como duplicado.
- O emissor guarda os bytes de cada evento. Toda reentrega, seja automática (até 3 tentativas em erro de rede ou `5xx`) ou pela rota `POST /eventos-enviados/{evento_id}/reenviar`, manda **o mesmo id e o mesmo corpo**.
- O receptor guarda os ids já registrados. Quando o mesmo id chega de novo, responde **`200`** com `"resultado": "duplicado"` e **não** registra o evento outra vez.

### Evidência das três situações

Executado no terminal 3, com os dois programas no ar e `WEBHOOK_SEGREDO="segredo-de-exemplo-troque-por-outro"`, depois do ciclo acima.

**a) Assinatura válida aceita.** Os webhooks do ciclo acima já foram todos aceitos (`200`). Também dá para assinar um evento à mão com `openssl` (disponível no Git Bash):

```
$ CORPO='{"id":"evt_teste_1","pedido_id":"ped_teste","status":"aprovado"}'
$ ASSINATURA="sha256=$(printf '%s' "$CORPO" | openssl dgst -sha256 -hmac "$WEBHOOK_SEGREDO" | sed 's/^.* //')"
$ echo $ASSINATURA
sha256=d05b829b9bae9048f430bfd311afe909f8eaa6d87c2fdec4f3db291183a6b52f
$ curl -X POST http://localhost:8001/webhook -H "Content-Type: application/json" -H "X-Assinatura: $ASSINATURA" -d "$CORPO"
{"resultado":"registrado","id":"evt_teste_1"}            ← 200
```

**b) Assinatura errada recusada com 401** (e também assinatura ausente e corpo adulterado):

```
$ curl -X POST http://localhost:8001/webhook -H "Content-Type: application/json" \
    -H "X-Assinatura: sha256=0000000000000000000000000000000000000000000000000000000000000000" \
    -d '{"id":"evt_falso","pedido_id":"ped_1","status":"entregue"}'
{"detail":"Assinatura ausente ou inválida"}              ← 401

$ curl -X POST http://localhost:8001/webhook -H "Content-Type: application/json" \
    -d '{"id":"evt_falso","pedido_id":"ped_1","status":"entregue"}'
{"detail":"Assinatura ausente ou inválida"}              ← 401 (sem cabeçalho)

$ curl -X POST http://localhost:8001/webhook -H "Content-Type: application/json" -H "X-Assinatura: $ASSINATURA" \
    -d '{"id":"evt_teste_1","pedido_id":"ped_teste","status":"entregue"}'
{"detail":"Assinatura ausente ou inválida"}              ← 401 (assinatura de outro corpo)
```

**c) O mesmo evento enviado duas vezes, registrado uma única vez.** O primeiro evento do ciclo (`evt_30208ea4a819`, já registrado acima) é reenviado duas vezes pelo emissor, com o mesmo id e o mesmo corpo:

```
$ curl -X POST http://localhost:8000/eventos-enviados/evt_30208ea4a819/reenviar
{"evento":{"id":"evt_30208ea4a819","tipo":"pedido.status_alterado","pedido_id":"ped_1","status":"aprovado","status_anterior":"recebido","ocorrido_em":"2026-11-22T23:09:01"},"resposta_do_receptor":{"status_http":200,"corpo":{"resultado":"duplicado","id":"evt_30208ea4a819"}}}

$ curl -X POST http://localhost:8000/eventos-enviados/evt_30208ea4a819/reenviar
{"evento":{"id":"evt_30208ea4a819",...},"resposta_do_receptor":{"status_http":200,"corpo":{"resultado":"duplicado","id":"evt_30208ea4a819"}}}
```

Terminal 1 (receptor) durante as situações a, b e c:

```
INFO:     evento evt_teste_1 registrado: pedido ped_teste -> aprovado
INFO:     127.0.0.1:44254 - "POST /webhook HTTP/1.1" 200 OK
WARNING:  webhook recusado (401): assinatura ausente ou inválida
INFO:     127.0.0.1:44264 - "POST /webhook HTTP/1.1" 401 Unauthorized
WARNING:  webhook recusado (401): assinatura ausente ou inválida
INFO:     127.0.0.1:44274 - "POST /webhook HTTP/1.1" 401 Unauthorized
WARNING:  webhook recusado (401): assinatura ausente ou inválida
INFO:     127.0.0.1:44278 - "POST /webhook HTTP/1.1" 401 Unauthorized
INFO:     evento evt_30208ea4a819 duplicado: ignorado (200)
INFO:     127.0.0.1:44230 - "POST /webhook HTTP/1.1" 200 OK
INFO:     evento evt_30208ea4a819 duplicado: ignorado (200)
INFO:     127.0.0.1:44230 - "POST /webhook HTTP/1.1" 200 OK
```

Conferência final: os eventos recusados (`evt_falso`) não aparecem e o `evt_30208ea4a819` continua registrado **uma única vez**, apesar das três entregas.

```
$ curl http://localhost:8001/eventos
→ 4 eventos: evt_30208ea4a819, evt_d0942ab0ee85, evt_ce4043ee8dcd, evt_teste_1

$ curl "http://localhost:8001/eventos?pedido_id=ped_1"
→ 3 eventos: evt_30208ea4a819, evt_d0942ab0ee85, evt_ce4043ee8dcd
```

No emissor, `GET /eventos-enviados` mostra as três entregas desse evento, todas com o mesmo id:

```json
{
  "id": "evt_30208ea4a819",
  "tipo": "pedido.status_alterado",
  "pedido_id": "ped_1",
  "status": "aprovado",
  "status_anterior": "recebido",
  "ocorrido_em": "2026-11-22T23:09:01",
  "entregas": [
    {"tentativa": 1, "status_http": 200, "em": "2026-11-22T23:09:01"},
    {"tentativa": 1, "status_http": 200, "em": "2026-11-22T23:09:13"},
    {"tentativa": 1, "status_http": 200, "em": "2026-11-22T23:09:13"}
  ]
}
```

## Observações

- **Reentrega automática:** se o receptor estiver fora do ar ou responder `5xx`, o emissor tenta de novo com o mesmo evento (até 3 tentativas, esperando 1 s e depois 2 s). Respostas `4xx`, como o `401`, não são repetidas, porque reenviar o mesmo corpo daria o mesmo erro. Exemplo com o receptor desligado:

  ```
  INFO:     pedido ped_2: recebido -> aprovado
  WARNING:  webhook evt_e7aba8e47a4d: falha na tentativa 1 (ConnectError: All connection attempts failed)
  WARNING:  webhook evt_e7aba8e47a4d: falha na tentativa 2 (ConnectError: All connection attempts failed)
  WARNING:  webhook evt_e7aba8e47a4d: falha na tentativa 3 (ConnectError: All connection attempts failed)
  ERROR:    webhook evt_e7aba8e47a4d: desistindo após 3 tentativas
  ```

- **Entrega sem travar o processamento:** cada webhook é enviado em uma tarefa assíncrona própria, então um receptor lento não atrasa a mudança de status dos outros pedidos.
- **Dados em memória:** reiniciar o receptor apaga os eventos e os ids já vistos; reiniciar o emissor apaga os pedidos e os eventos enviados (os ids novos continuam únicos, ver Idempotência).
- **Keep-alive:** o cliente HTTP do emissor descarta conexões ociosas depois de 2 s, antes do limite de 5 s do uvicorn, para não reaproveitar uma conexão que o receptor acabou de fechar.
