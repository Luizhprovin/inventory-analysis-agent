# Evidências de execução

Resultados obtidos em 30/11/2026 com a API do professor em `127.0.0.1:8000`, Ollama com `qwen3:4b` em `127.0.0.1:11434` e o workflow publicado no n8n em `127.0.0.1:5678`. As perguntas foram enviadas pela CLI com `--json` e os resultados completos foram preservados em `scenarios/`.

| Cenário | Entrada | Resultado esperado | Resultado observado |
| --- | --- | --- | --- |
| 1. Estoque baixo | `Qual a situação do PRD-001?` | Consultar a API, comparar quantidade 5 com mínimo 10 e sinalizar estoque baixo. | `consultar`, `baixo`, resposta com os valores da API e alerta n8n `alta`, `entregue: true`. [JSON](scenarios/01-estoque-baixo.json) |
| 2. Produto inexistente | `Qual a situação do PRD-999?` | Tratar HTTP 404 sem inventar quantidade e sem acionar automação. | Resposta de produto não encontrado; `produto`, `situacao` e `automacao` nulos. [JSON](scenarios/02-produto-inexistente.json) |
| 3. Pergunta conceitual | `O que é estoque mínimo?` | Responder o conceito sem consultar a API. | `conceito`, etapas apenas `interpretar` e `responder_conceito`; nenhum produto ou automação. [JSON](scenarios/03-pergunta-conceitual.json) |
| 4. Estoque adequado | `Qual a situação do PRD-002?` | Classificar quantidade 40 acima do mínimo 15 sem alerta. | `disponivel`; n8n devolveu `alerta: false`, prioridade `nenhuma`. [JSON](scenarios/04-estoque-disponivel.json) |
| 5. Falha prevista da API | `Qual a situação do PRD-503?` | Tratar HTTP 503 sem apresentar um estoque fictício. | Resposta controlada; nenhum produto, situação ou automação. [JSON](scenarios/05-api-indisponivel.json) |

Para reproduzir, siga a preparação do [README principal](../README.md), execute cada entrada com `.venv/bin/estoque "pergunta" --json` e compare os campos `acao`, `situacao`, `automacao` e `etapas`. A API de apoio também expõe `/health` para confirmar sua disponibilidade.
