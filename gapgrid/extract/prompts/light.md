# Card extraction — LIGHT tier (older papers: building a catalog of mature techniques)

You will read paper records (one JSON object per line: id, title, venue, year, abstract) and write one
short card per paper. These older papers are used mainly as a **catalog of established techniques**:
what problem was solved, and with what technique.

> **`problem` describes the research problem / need, NOT the technique.**

Work only from the title and abstract.

## Output format

One line per paper, valid JSON, same order as the input:

```
{"id": "<same id as input>", "card": { ...fields below... }}
```

## Fields

- `paper_type`: one of {{PAPER_TYPES}}
- `problem` (string, ≤ 25 words)
- `problem_tags` (1–4 short lowercase tags, reusable categories)
- `technique` (string, ≤ 25 words)
- `technique_tags` (1–4 short lowercase tags, reusable categories)
{{DIMENSIONS}}

## Tag hygiene

Reuse tags across papers; singular nouns; avoid paper-specific tags.
- **Tags never encode a dimension value.** Dimensions (listed under Fields) are recorded only in their
  own field. Tag a quantum program repair paper `program repair`, not `quantum program repair` or
  `quantum software`; the grid compares the same problem across dimension values, which breaks if
  the value leaks into the tag. Keep a domain word only when the problem has no counterpart outside
  that domain (e.g. `qubit mapping`).
- **A tag belongs to one axis.** The same tag must not appear in both `problem_tags` and `technique_tags`
  (cards that do are rejected on import). If a paper verifies neural networks *by* a new verification
  method, the problem tag is `neural network verification` and the technique tags name the method
  (`smt solving`, `abstract interpretation`).
