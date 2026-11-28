---
name: extract-cards
description: Extract structured paper cards for gapgrid from exported batch files. Use when asked to extract, generate or fill cards for papers in data/batches/.
---

# Extract cards

1. If there are no batch files yet, run `gapgrid extract export --tier full` (or `--tier light`).
   Batches are written to `data/batches/<tier>/batch_XXXX.jsonl`, with instructions in `data/batches/<tier>/PROMPT.md`.
2. Read `PROMPT.md` once. It defines the fields and the output format exactly; follow it.
3. For each batch file that does **not** yet have an output at `data/cards/<tier>/<same name>.jsonl`:
   - read the batch, write one output line per input line, in the same order, ids copied verbatim;
   - write the output file.
   For many batches, dispatch several subagents in parallel, each handling a few batch files; give each
   subagent the path to PROMPT.md and its list of batch files, and tell it to write only its own output files.
4. Import and validate:
   `gapgrid extract import --tier <tier> data/cards/<tier>/*.jsonl`
   If errors are reported, fix only the failing lines in the output files and import again (import is idempotent).
5. Every ~10 batches, spot-check 5 random cards: `problem` must describe the research need, not the technique,
   and tags should be reused consistently across batches. If tag drift appears, list the current most common
   tags (`sqlite3 data/gapgrid.db "select data from cards"` and count tags) and give that list to later subagents.
6. Report: batches processed, cards imported, errors remaining.
