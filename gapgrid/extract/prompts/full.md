# Card extraction — FULL tier

You will read paper records (one JSON object per line: id, title, venue, year, abstract) and write one
structured "card" per paper. The cards are used to place papers on a **problem × technique grid** and to
find research gaps, so the most important rule is:

> **`problem` describes the research problem / need, NOT the technique.**
> Good: "Generating unit tests that reach deep program states in Java projects."
> Bad:  "Using reinforcement learning with LLMs to generate tests."  ← that is the technique.

Work only from the title and abstract. Do not invent evaluation details or limitations the abstract
does not support; it is fine for `limitations` to be an empty list.

## Output format

Write one line per paper, valid JSON, in the same order as the input:

```
{"id": "<same id as input>", "card": { ...fields below... }}
```

## Fields

- `paper_type`: one of {{PAPER_TYPES}}
- `problem` (string, ≤ 30 words): the research problem, phrased independently of the technique.
- `problem_tags` (1–4 short lowercase tags): reusable problem categories, e.g. `test generation`,
  `program repair`, `code translation`, `program verification`, `bug localization`.
  Prefer general, reusable tags over paper-specific ones.
- `setting` (string, ≤ 25 words): assumptions and scenario — inputs available, language/platform,
  scale, black-box vs white-box, etc.
- `technique` (string, ≤ 30 words): how the paper solves the problem.
- `technique_tags` (1–4 short lowercase tags), e.g. `symbolic execution`, `llm agent`, `mutation analysis`,
  `abstract interpretation`, `fuzzing`, `type systems`, `smt solving`.
- `evaluation` (string or null, ≤ 25 words): subjects / benchmarks / metrics; null if none.
- `contributions` (list, ≤ 3 items, each ≤ 20 words).
- `limitations` (list, may be empty): only limitations stated or clearly implied in the abstract.
{{DIMENSIONS}}

## Tag hygiene

Reuse tags across papers. Before inventing a new tag, check whether a tag you already used in this batch
means the same thing. Use singular nouns, no acronyms unless universal (`llm`, `smt`, `api` are fine).
- **Tags never encode a dimension value.** Dimensions (listed under Fields) are recorded only in their
  own field. Tag a quantum program repair paper `program repair`, not `quantum program repair` or
  `quantum software`; the grid compares the same problem across dimension values, which breaks if
  the value leaks into the tag. Keep a domain word only when the problem has no counterpart outside
  that domain (e.g. `qubit mapping`).
- **A tag belongs to one axis.** The same tag must not appear in both `problem_tags` and `technique_tags`
  (cards that do are rejected on import). If a paper verifies neural networks *by* a new verification
  method, the problem tag is `neural network verification` and the technique tags name the method
  (`smt solving`, `abstract interpretation`).
