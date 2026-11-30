# Agente de análise de estoque

Projeto individual de consulta e análise de estoque com Python, LangGraph, um modelo de linguagem local, a API de estoque disponibilizada para a atividade e uma automação complementar no n8n.

## Objetivo

O agente recebe uma pergunta em português, decide se precisa consultar um produto, usa a API para obter os dados e informa a situação em relação ao estoque mínimo. Ele diferencia produto disponível, estoque baixo e produto esgotado. Perguntas conceituais seguem um caminho próprio, sem consulta desnecessária. Solicitações ambíguas, produtos inexistentes e falhas da API recebem respostas controladas.

Quando existe uma análise de produto válida, o resultado também é enviado a um workflow do n8n. O workflow valida os dados, define a prioridade de um eventual alerta e devolve um resultado verificável à aplicação Python.

## Arquitetura

```mermaid
flowchart TD
    A[Solicitação] --> B[Interpretar com Ollama]
    B -->|Produto identificado| C[Consultar API de estoque]
    B -->|Pergunta conceitual| D[Responder conceito]
    B -->|Ambígua ou fora do escopo| E[Responder sem consulta]
    C --> F[Classificar e responder com dados da API]
    F -->|Produto válido e webhook configurado| G[Publicar análise no n8n]
    F -->|Consulta sem produto| H[Fim]
    G --> H
    D --> H
    E --> H
```

O `StateGraph` mantém pergunta, decisão, produto, situação, resposta, erro, retorno da automação e etapas executadas no estado compartilhado. Há transições condicionais após a interpretação e após a resposta de produto. O fluxo termina explicitamente em `END`.

| Pasta | Responsabilidade |
| --- | --- |
| `src/inventory_agent/agent/` | Planejamento com o LLM, estado, nós e montagem do grafo LangGraph. |
| `src/inventory_agent/inventory/` | Cliente HTTP da API, validação dos produtos e regras de classificação. |
| `src/inventory_agent/automation/` | Envio e validação do retorno do webhook n8n. |
| `src/inventory_agent/cli.py` | Interface de linha de comando e configuração do ambiente. |
| `src/inventory_agent/web/` | Interface web local e rota HTTP para consultar o mesmo agente. |
| `workflows/` | Workflow n8n exportado em JSON. |
| `tests/` e `evidence/` | Testes automatizados e resultados observados com os serviços locais. |

O modelo `qwen3:4b` participa da interpretação da solicitação e da resposta conceitual. As quantidades e a classificação de um produto vêm exclusivamente dos dados validados da API. A aplicação usa somente rotas de leitura da API.

## Preparação do ambiente

Use Python 3.12, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com/download) e Node.js 24 para executar o n8n local. Execute cada serviço em um terminal próprio.

### 1. API de estoque

A API de apoio pertence ao [repositório disponibilizado para a atividade](https://github.com/wangsouza/api-estoque). Instale-a em uma pasta separada deste projeto:

```bash
git clone https://github.com/wangsouza/api-estoque ../api-estoque-professor
cd ../api-estoque-professor
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Confirme a execução em `http://127.0.0.1:8000/health`.

### 2. Modelo local

Inicie o serviço em um terminal:

```bash
ollama serve
```

Em outro terminal, instale o modelo:

```bash
ollama pull qwen3:4b
```

Se o aplicativo Ollama já estiver ativo, basta instalar o modelo. A URL padrão é `http://127.0.0.1:11434`.

### 3. n8n

```bash
npx --yes n8n@2.49.9
```

Abra `http://127.0.0.1:5678`, conclua a configuração inicial, importe `workflows/inventory-alert.json` e publique o workflow. O webhook de produção é `POST http://127.0.0.1:5678/webhook/inventory-alert`.

O fluxo recebe `codigo`, `nome`, `status`, `quantidade_atual`, `estoque_minimo` e `resposta`. Ele rejeita entradas inválidas ou inconsistentes, distingue estoque adequado, baixo e esgotado, e devolve `alerta`, `prioridade`, `mensagem` e a resposta original do agente. Não exige serviço pago nem envio externo de mensagens.

### 4. Aplicação Python

Na pasta deste projeto:

```bash
uv sync --extra dev
cp .env.example .env
.venv/bin/estoque "Qual a situação do PRD-001?" --json
```

O arquivo `.env` contém as URLs locais e o nome do modelo. Ajuste seus valores se executar algum serviço em outro endereço. Para conversar de forma interativa, execute `.venv/bin/estoque` e encerre com `/sair`.

### Interface web

Com os serviços dos passos anteriores em execução, inicie a interface na pasta do projeto:

```bash
.venv/bin/estoque-web
```

Abra `http://127.0.0.1:8080`. A tela aceita perguntas por nome ou código e mostra a quantidade, o estoque mínimo, o resultado do n8n e as etapas executadas pelo agente. Use `--port 8088` para trocar a porta se `8080` já estiver ocupada.

A conversa fica na aba atual e é apagada quando a página é recarregada. Depois de consultar um produto, você pode perguntar, por exemplo, “E qual é o mínimo dele?”. O agente usa o código do último produto encontrado e consulta a API novamente. O modo interativo do Terminal também aceita perguntas de continuidade. A interface usa as mesmas configurações do `.env` e é servida apenas no computador local.

## Verificação

```bash
.venv/bin/python -m pytest -q
.venv/bin/ruff check .
.venv/bin/ruff format --check .
```

Os testes usam respostas HTTP simuladas para verificar validação, falhas, rotas do grafo e integração com o webhook. As [evidências de execução real](evidence/README.md) registram cinco cenários observados com Ollama, API do professor e n8n locais, incluindo os três cenários mínimos da atividade. Cada arquivo JSON conserva a pergunta, a decisão, os dados recebidos quando aplicáveis, a resposta e as etapas percorridas.

## Limites e supervisão

- A API utilizada é simulada e precisa estar em execução para consultas de produtos. O modelo Ollama também precisa estar disponível para interpretar perguntas.
- A busca por nome depende da lista fornecida pela API. Se houver mais de um produto correspondente, o agente pede um código em vez de escolher um item por conta própria.
- O workflow n8n produz um alerta verificável no retorno do webhook; ele não envia e-mails nem altera o estoque.
- O agente opera em modo de leitura. Cadastro e alterações ficam fora do fluxo e exigiriam autorização humana e um processo próprio.
- URLs e configurações ficam no `.env`, que não é versionado. Os clientes HTTP têm tempo limite, e o grafo tem caminhos finitos até `END`.

## Vídeo demonstrativo

Link a adicionar após a gravação da demonstração de até cinco minutos.
