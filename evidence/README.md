# Evidências de execução

Resultados obtidos em 30/11/2026 com a API do professor em `127.0.0.1:8000`, Ollama com `qwen3:4b` em `127.0.0.1:11434` e o workflow publicado no n8n em `127.0.0.1:5678`. Os resultados completos do agente foram preservados em `scenarios/`.

| Cenário | Entrada | Resultado esperado | Resultado observado |
| --- | --- | --- | --- |
| 1. Estoque baixo | `Qual a situação do PRD-001?` | Consultar a API, comparar quantidade 5 com mínimo 10 e sinalizar estoque baixo. | `consultar`, `baixo`, resposta com os valores da API e alerta n8n `alta`, `entregue: true`. [JSON](scenarios/01-estoque-baixo.json) |
| 2. Produto inexistente | `Qual a situação do PRD-999?` | Tratar HTTP 404 sem inventar quantidade e sem acionar automação. | Resposta de produto não encontrado; `produto`, `situacao` e `automacao` nulos. [JSON](scenarios/02-produto-inexistente.json) |
| 3. Pergunta conceitual | `O que é estoque mínimo?` | Responder o conceito sem consultar a API. | `conceito`, etapas apenas `interpretar` e `responder_conceito`; nenhum produto ou automação. [JSON](scenarios/03-pergunta-conceitual.json) |
| 4. Estoque adequado | `Qual a situação do PRD-002?` | Classificar quantidade 40 acima do mínimo 15 sem alerta. | `disponivel`; n8n devolveu `alerta: false`, prioridade `nenhuma`. [JSON](scenarios/04-estoque-disponivel.json) |
| 5. Falha prevista da API | `Qual a situação do PRD-503?` | Tratar HTTP 503 sem apresentar um estoque fictício. | Resposta controlada; nenhum produto, situação ou automação. [JSON](scenarios/05-api-indisponivel.json) |
| 6. Variante ausente | `Quais tipos de monitores existem?` → `Tem de 50 polegas?` | Usar o contexto da listagem e procurar um monitor de 50 polegadas. | O agente informou que não encontrou a variante no catálogo atual e mostrou o monitor de 24 polegadas com 12 unidades disponíveis. [JSON](scenarios/06-variante-ausente.json) |
| 7. Categoria e situação | `Quais itens de papelaria estão com estoque baixo?` | Combinar os dois filtros e exibir a situação de cada item. | Um resultado, `PRD-005`, com 30 pacotes para um mínimo de 30. [JSON](scenarios/07-categoria-estoque-baixo.json) |
| 8. Erro de digitação | `E alcool isopropiplico?` após consultar um monitor | Identificar a nova busca e resolver a grafia pelo nome cadastrado. | O agente retornou `PRD-011`, Álcool isopropílico, com 4 litros em estoque. [JSON](scenarios/08-erro-de-digitacao.json) |

Para reproduzir, siga a preparação do [README principal](../README.md) e execute cada entrada com `.venv/bin/estoque "pergunta" --json`. Para testar a variante, execute `.venv/bin/estoque --json` e envie as duas perguntas na mesma sessão. Compare `acao`, `situacao`, `resultados`, `automacao` e `etapas`. A API de apoio também expõe `/health` para confirmar sua disponibilidade.
