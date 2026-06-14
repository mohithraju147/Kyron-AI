# AI IDE — System Architecture

See the full architecture design in the project README and initial planning document.

## Runtime Planes

1. **Client** — Next.js 15 + Monaco Editor + Zustand
2. **Control** — FastAPI + WebSocket hub + Celery dispatch
3. **Data** — PostgreSQL, Redis, Qdrant, MinIO

## Core Engines

| Engine | Module | Key Files |
|--------|--------|-----------|
| File System | `core/filesystem/` | scanner, watcher, ignore_rules |
| Parsing | `core/parsing/` | tree_sitter/extractor, graph/builder |
| Indexing | `core/indexing/` | indexer, chunker |
| Search | `core/search/` | embedder, retriever |
| AI | `core/ai/` | llm_router, context_builder |
| Chat | `core/chat/` | session_manager |
| Edits | `core/edits/` | diff_engine |
| Terminal | `core/terminal/` | sandbox |
| Agent | `core/agent/` | executor |
| Memory | `core/memory/` | conversation_memory |

## Data Flow

```
User opens workspace
  → Scanner indexes files
  → Tree-sitter extracts symbols
  → Chunker splits by function boundaries
  → Embedder stores vectors in Qdrant
  → User asks question
  → Hybrid retriever finds relevant code
  → Context builder assembles within token budget
  → LLM streams response
```

## Scaling Path

- Phase 1: Modular monolith (current)
- Phase 2: Extract workers to separate deployments
- Phase 3: K8s with horizontal pod autoscaling
- Phase 4: Per-tenant Qdrant sharding at 10M+ chunks
