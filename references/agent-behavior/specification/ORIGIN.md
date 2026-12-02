# Origin of this copy

- **Project:** Agent Behavior, `github.com/braintrustdata/agentbehavior`.
- **License:** Apache 2.0, in `LICENSE` (copied unchanged). The source project has no `NOTICE` file at that commit; that is why there is none here.
- **Source commit:** `1866cffb530c93412719b7d3e243612a11bedf97` (2026-07-28).
- **What came over, byte for byte, with no translation or edit:**

| Here | There |
|---|---|
| `docs/specification.mdx` | `docs/specification.mdx` |
| `docs/home.mdx` | `docs/home.mdx` |
| `docs/quickstart.mdx` | `docs/behavior-creation/quickstart.mdx` |
| `docs/adding-behaviors-support.mdx` | `docs/client-implementation/adding-behaviors-support.mdx` |
| `writing-agent-behavior/` | `.agents/skills/writing-agent-behavior/` |
| `examples/<name>/BEHAVIOR.md` | `examples/.agents/behaviors/<name>/BEHAVIOR.md` |

- **What did not come over:** the TypeScript command-line package and the eval examples. This repository's validator (`../validator/`) is its own, in standard-library Python, and checks the format of this specification.
- **To update:** copy the same files from a new commit, change the commit above and run the suite (`test_validator` runs the validator over the catalog). A format change at the source goes into the validator first, with a test.
