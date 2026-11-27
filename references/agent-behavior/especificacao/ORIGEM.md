# Origem desta cópia

- **Projeto:** Agent Behavior, `github.com/braintrustdata/agentbehavior`.
- **Licença:** Apache 2.0, em `LICENSE` (cópia sem mudança). O projeto de origem não tem arquivo `NOTICE` nesse commit; por isso não há um aqui.
- **Commit de origem:** `1866cffb530c93412719b7d3e243612a11bedf97` (2026-07-28).
- **O que veio, byte a byte, sem tradução nem edição:**

| Aqui | Lá |
|---|---|
| `docs/specification.mdx` | `docs/specification.mdx` |
| `docs/home.mdx` | `docs/home.mdx` |
| `docs/quickstart.mdx` | `docs/behavior-creation/quickstart.mdx` |
| `docs/adding-behaviors-support.mdx` | `docs/client-implementation/adding-behaviors-support.mdx` |
| `writing-agent-behavior/` | `.agents/skills/writing-agent-behavior/` |
| `exemplos/<nome>/BEHAVIOR.md` | `examples/.agents/behaviors/<nome>/BEHAVIOR.md` |

- **O que não veio:** o pacote de linha de comando em TypeScript e os exemplos de eval. O validador deste repositório (`../validator/`) é próprio, em Python da biblioteca padrão, e confere o formato desta especificação.
- **Para atualizar:** copiar os mesmos arquivos de um commit novo, trocar o commit acima e rodar a suíte (o `test_validator` passa o validador sobre o catálogo). Mudança de formato na origem entra primeiro no validador, com teste.
