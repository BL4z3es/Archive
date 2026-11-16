# GLOSSARY

| Term | Meaning in Archive |
|---|---|
| **STM (short-term memory)** | The current task: title, instruction, ordered steps (to-dos) with status, the focused step, the reasoning chain, notes. Always loaded in full. |
| **Limbo** | Task-scoped swap memory. Cleared on task change, preloaded with long-term nodes relevant to the task and focused step, packed into a token budget set by the model's context window. |
| **LTM (long-term memory)** | Everything, forever: graph, embeddings, episodes, node versions, access log. Reached by tools. |
| **Node** | A graph vertex: `entity`, `concept`, `skill` (how-to), `fact`, `memory`, `task`. Has a label, text, language, one embedding. |
| **Edge** | A directed relation labelled with a word or phrase (`uses`, `kullanır`), weight in (0, 1]. |
| **Episode** | One raw message or tool result. Append-only. |
| **Access log** | One row per time a node was read (preload, search, direct read, focus). Enables "when was this last used" references. |
| **Version** | Node updates add a new version and close the old one; nothing is overwritten. |
| **Preload** | Fill Limbo for a new task: kNN seeds, spreading activation over edges, embedding expansion, scoring, greedy packing. |
| **Refocus** | Repack Limbo when the focused step changes; pins kept. |
| **Pin** | A node the model asked to keep in Limbo (`limbo_pin`). Cleared on task change. |
| **Spreading activation** | Activation flows from seed nodes over edges, decaying per hop and divided by sqrt(degree) to damp hubs. |
| **Embedding expansion** | The top-activated nodes pull in their nearest embedding neighbours. |
| **ModelProfile** | The active model's context window and reserves; Limbo's budget derives from it. |
| **ContextPack** | STM + Limbo rendered for the model, with its token budget. |
| **Folded text** | `fold(text)`: Turkish-aware casefold (R10). All lexical matching uses it. |
| **Condition** | One way of filling the memory slot in evals (a baseline, Limbo, or an ablation). |
| **TaskWorld** | The synthetic, bilingual task-switching benchmark (`evals/bench`). |
| **Gold** | The nodes a task or step needs, known by construction (TaskWorld) or from benchmark annotations (LongMemEval, LoCoMo). |
| **Leak** | Share of Limbo occupied by nodes that only the previous task needed. |
| **Full support** | Every gold node of a load point is in the context. |
