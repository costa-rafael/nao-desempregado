# não-desempregado

Procura de emprego part-time com o Claude: uma tarefa diária procura ofertas, adapta o CV e prepara a candidatura, e uma webapp mostra tudo num painel. **Nada é enviado sem um clique.**

## O que há aqui

| Pasta | Conteúdo |
|---|---|
| `webapp/` | Página única (artifact do claude.ai) com ofertas, kanban, plano do dia e envio de rascunhos do Gmail |
| `tarefa/SKILL.md` | Instruções da tarefa agendada: pesquisa com subagentes, pontuação, burlas, rascunhos |
| `motor/` | `gerar_cv.py` (PDF de 1 página), `dedup.py` (ofertas repetidas) e regras de adaptação |
| `motor/exemplos/` | Modelos fictícios de `perfil.json` e `banco_frases.json` |
| `testes/` | Testes do gerador de CVs |
| `CONTRATO_DADOS.md` | Formato dos dados guardados pela webapp |

## Começar

```bash
python3 -m venv motor/venv
motor/venv/bin/pip install -r requirements.txt pypdf
cp motor/exemplos/perfil.exemplo.json motor/perfil.json
cp motor/exemplos/banco_frases.exemplo.json motor/banco_frases.json
motor/venv/bin/python testes/test_cv.py
```

1. Preenche `motor/perfil.json` e `motor/banco_frases.json` com os teus dados (o Git ignora-os).
2. Publica `webapp/index.html` como artifact, com as capacidades de `webapp/declaracao.json`.
3. Em `tarefa/SKILL.md` e na webapp, troca os `<SLUG_...>`, `Nome Apelido`, telefone e email de exemplo.
4. Cria a tarefa agendada com o conteúdo de `tarefa/SKILL.md`.

O gerador usa as fontes Arial do macOS. O widget de iPhone referido na tarefa não está incluído.

## Privacidade

CVs, perfil, cartas, ofertas e contactos ficam fora do repositório (ver `.gitignore`). Os dados que aparecem no código são fictícios. Antes de cada commit, confirma com `git diff --cached` que não entrou nada pessoal.
