# Agente de análise de estoque

Aplicação de consulta ao estoque por nome, código ou categoria. A interface apresenta a quantidade disponível, o mínimo cadastrado e a situação de cada produto. Os dados vêm da API de estoque da atividade. O LangGraph controla a consulta em Python e o n8n calcula a prioridade do alerta de reposição.

## Instalação

### 1. Preparar a máquina

Instale as ferramentas abaixo. O primeiro uso requer conexão à internet para baixar o código, as dependências e o modelo. A configuração padrão usa serviços locais e dispensa chaves de API.

| Ferramenta | Uso neste projeto |
| --- | --- |
| [Git](https://git-scm.com/downloads) | Baixar os dois repositórios. |
| [uv](https://docs.astral.sh/uv/getting-started/installation/) | Instalar o Python 3.12 e as dependências do projeto. |
| [Node.js 24.x](https://nodejs.org/en/download) | Executar o n8n com o `npx` incluído na instalação. |
| [Ollama](https://ollama.com/download) | Executar o modelo local de interpretação das perguntas. |

Abra um terminal no macOS ou Linux, ou o PowerShell no Windows. Confira as instalações com `git --version`, `uv --version`, `node --version` e `ollama --version`. A versão do Node deve começar com `v24.`.

### 2. Baixar o agente e a API

Escolha uma pasta para o trabalho e execute os comandos abaixo dentro dela. Os dois repositórios ficarão lado a lado. Nas próximas etapas, **pasta de trabalho** significa essa pasta que contém ambos.

```sh
git clone https://github.com/Luizhprovin/inventory-analysis-agent.git
git clone https://github.com/wangsouza/api-estoque.git
cd inventory-analysis-agent
uv python install 3.12
uv sync --locked
cp .env.example .env
```

O arquivo `uv.lock` fixa as versões das dependências do agente. O arquivo `.env` já vem configurado para as portas indicadas abaixo. No PowerShell, o comando de cópia equivalente é `Copy-Item .env.example .env`.

## Execução local

Mantenha os serviços em execução enquanto usa a interface. Cada terminal indicado a seguir começa na **pasta de trabalho**.

### 3. Iniciar a API de estoque · Terminal 1

```sh
cd api-estoque
uv run --no-project --python 3.12 --with-requirements requirements.txt python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

O uv prepara as dependências da API na primeira execução. Abra a página de saúde no navegador e confira o campo `"status": "ok"`. A documentação interativa permite examinar os mesmos produtos que o agente consulta. [Saúde da API](http://127.0.0.1:8000/health) · [Documentação dos endpoints](http://127.0.0.1:8000/docs)

### 4. Carregar o modelo no Ollama

Abra o aplicativo Ollama ou inicie o serviço com `ollama serve` em um terminal dedicado. Se o serviço já estiver ativo, siga diretamente para o download. Use outro terminal para baixar o modelo e conferir a instalação.

```sh
ollama pull qwen3:4b
ollama list
```

Confirme que `qwen3:4b` aparece na lista. O download do modelo é feito uma vez por máquina. [Modelo utilizado](https://ollama.com/library/qwen3:4b)

### 5. Iniciar o n8n e publicar o workflow · Terminal 2

```sh
npx --yes n8n@2.49.9
```

1. Abra o [editor local do n8n](http://localhost:5678) e conclua a configuração da conta local no primeiro acesso.
2. Crie um workflow. No menu de três pontos do editor, escolha **Import from File** e selecione `inventory-analysis-agent/workflows/inventory-alert.json`.
3. Confira se o fluxo começa em **Receber análise**. Salve e clique em **Publish**. A publicação registra o webhook de produção que o agente chama em `POST /webhook/inventory-alert`.
4. Mantenha o n8n aberto. Nas próximas execuções, basta iniciar o serviço. O workflow publicado fica salvo na instância local. [Arquivo do workflow](workflows/inventory-alert.json)

### 6. Abrir o agente · Terminal 3

```sh
cd inventory-analysis-agent
uv run --locked estoque-web
```

Abra a interface local e pergunte **“Qual a situação do PRD-001?”**. Com a base original, a resposta identifica o mouse sem fio com **5 unidades** e mínimo de **10**. No painel de detalhes, o retorno do n8n indica **prioridade alta**. Essa consulta confirma a comunicação entre o agente, o modelo, a API e o workflow. [Abrir a interface de estoque](http://127.0.0.1:8080)

Para usar a linha de comando, abra outro terminal na pasta `inventory-analysis-agent`. Execute `uv run --locked estoque` para conversar ou use o comando abaixo para inspecionar uma consulta. A saída JSON inclui a decisão, os dados do produto, o retorno da automação e as etapas do grafo.

```sh
uv run --locked estoque "Qual a situação do PRD-001?" --json
```

## Verificação para avaliação

Os resultados abaixo consideram a base original da API.

| Pergunta | O que verificar |
| --- | --- |
| Qual a situação do PRD-001? | Estoque baixo, faltam 5 unidades para atingir o mínimo. O n8n devolve alerta de prioridade alta. |
| Qual a situação do PRD-999? | A API responde com HTTP 404. O agente informa que o produto não foi encontrado e deixa a quantidade em aberto. |
| O que é estoque mínimo? | O agente explica o conceito. O histórico de execução mostra apenas `interpretar` e `responder_conceito`. |
| Quais itens de papelaria temos? → E quais estão esgotados? | Envie as perguntas em sequência. A primeira lista o papel sulfite e a caneta. A segunda mantém a categoria e informa que nenhum dos dois está esgotado. |

As evidências incluem entradas, resultados esperados, saídas observadas e os arquivos JSON das consultas. Há também um cenário de indisponibilidade simulada com o código `PRD-503`. [Consultar as evidências](evidence/README.md)

Para executar os testes automatizados, entre na pasta `inventory-analysis-agent` e rode os comandos abaixo. A suíte usa respostas HTTP simuladas e pode ser executada com os serviços desligados.

```sh
uv run --locked --extra dev pytest -q
uv run --locked --extra dev ruff check .
uv run --locked --extra dev ruff format --check .
```

## Arquitetura e limites

O Ollama interpreta a solicitação. O LangGraph compartilha a pergunta, a decisão e os resultados entre os nós. Uma transição condicional encaminha cada pergunta para consulta individual, listagem, explicação de conceito ou pedido de esclarecimento. A ferramenta Python valida os dados da API antes de calcular a situação do produto. Cada caminho tem um encerramento explícito.

| Situação | Regra aplicada | Prioridade no n8n |
| --- | --- | --- |
| Esgotado | Quantidade igual a zero | Crítica |
| Baixo | Quantidade positiva, menor ou igual ao mínimo | Alta |
| Disponível | Quantidade acima do mínimo | Nenhuma |

A automação recebe cada análise individual concluída, confere a consistência dos valores e devolve o resultado ao painel. Listagens e explicações conceituais encerram o fluxo diretamente. A aplicação opera em modo de leitura sobre o estoque.

A listagem exibe até 20 itens e informa o total encontrado. A busca aceita pequenas variações de grafia em nomes e exige correspondência exata das medidas e dos códigos. Uma variante ausente do catálogo e um produto cadastrado com saldo zero recebem respostas distintas.

Na interface, selecione um produto da lista para abrir a consulta individual ou uma pergunta em **Nesta conversa** para rever os dados daquela resposta. O contexto dura até recarregar a página ou selecionar **Nova conversa**.

O código está organizado por responsabilidade. [Grafo e decisões](src/inventory_agent/agent/) · [Catálogo e API](src/inventory_agent/inventory/) · [Integração n8n](src/inventory_agent/automation/) · [Interface web](src/inventory_agent/web/)

## Diagnóstico rápido

| Sintoma | Como verificar |
| --- | --- |
| A interface abre, mas a consulta ao produto falha | Confira a saúde da API em `http://127.0.0.1:8000/health` e o valor de `STOCK_API_URL` no `.env`. |
| O modelo está indisponível | Confirme que o Ollama está ativo, que `ollama list` inclui `qwen3:4b` e que `OLLAMA_MODEL` e `OLLAMA_URL` correspondem ao serviço local. |
| O produto aparece, mas o alerta falha | Verifique se o workflow está publicado. O valor padrão de `N8N_WEBHOOK_URL` é `http://127.0.0.1:5678/webhook/inventory-alert`. A aplicação usa a URL de produção. |
| A porta da interface está ocupada | Execute `uv run --locked estoque-web --port 8088` e abra `http://127.0.0.1:8088`. |

Após editar o `.env`, reinicie o agente para carregar a configuração. Para encerrar um serviço iniciado no terminal, pressione `Ctrl+C`.
