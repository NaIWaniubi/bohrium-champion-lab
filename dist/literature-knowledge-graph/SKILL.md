---
name: literature-knowledge-graph
description: Build a source-grounded document–term knowledge graph from a research corpus, with weighted mention edges, JSON, Graphviz DOT, and a self-contained HTML inventory. Use for literature knowledge graph construction.
---

# Literature Knowledge Graph

## Purpose

Turn a document corpus into an inspectable graph without inventing entities or relations.

## Runtime contract

- Input documents: under `/input`; control files are excluded.
- Resolve this file's directory as `SKILL_DIR`.
- Run:

```bash
python3 "$SKILL_DIR/engine/runner.py" \
  --case-dir /input \
  --output-dir /app/output \
  --adapter graph \
  --options-json "$SKILL_DIR/options.json"
```

- `max_terms_per_document` defaults to 30.
- Budget: at most 64 model requests and 900 seconds.

## Method

1. Extract text from every supported document.
2. Tokenize with CJK/latin awareness and remove stop words.
3. Create document nodes and term nodes.
4. Add weighted `mentions` edges from documents to their strongest terms.
5. Write JSON, Graphviz DOT, and HTML inventory.

## Output contract

Write `/app/output/graph.json`, `/app/output/graph.dot`, `/app/output/graph.html`, and `/app/output/result.json` containing:

- `case_id`, `status`;
- `outputs.graph_path`, `outputs.dot_path`, `outputs.html_path`, `outputs.graph`;
- nodes with stable IDs and types;
- edges with source, target, weight, and relation;
- `evidence[]`, `uncertainty[]`, `metrics`.

## Failure handling

- Unreadable document: list it in uncertainty and continue.
- No usable terms: keep the document node and report zero term edges.
- Do not infer causal or citation relations from co-occurrence.

## Verification

- Every edge endpoint exists in the node list.
- Re-run and confirm deterministic node/edge ordering.
- Confirm term counts are derived from actual document text.
