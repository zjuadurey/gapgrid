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

Reuse tags across papers; singular nouns; avoid paper-specific tags.
