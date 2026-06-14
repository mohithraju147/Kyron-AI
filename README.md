# AI IDE

Production-grade AI-powered coding assistant — a Cursor-like IDE with semantic codebase understanding, RAG chat, autonomous agents, and safe code editing.

## Architecture

```
Next.js IDE (Monaco)  ←→  FastAPI API + WebSockets  ←→  Celery Workers
                                    ↓
              PostgreSQL · Redis · Qdrant · MinIO
```

## Features

| Feature | Status |
|---------|--------|
| File System Engine (scan, watch, tree) | ✅ |
| Codebase Indexing (Tree-sitter AST) | ✅ |
| Dependency Graph | ✅ |
| Vector Search (Qdrant + hybrid) | ✅ |
| AI Chat (RAG + streaming) | ✅ |
| Code Edit Engine (diff, rollback) | ✅ |
| Inline Assistant (Monaco selection) | ✅ |
| Terminal Engine (sandbox + policy) | ✅ |
| Memory Engine | ✅ |
| Autonomous Agent Mode | ✅ |

## Quick Start

### Prerequisites

- Docker & Docker Compose
- Node.js 20+
- Python 3.11+
- OpenAI API key (required for chat/embeddings)

### 1. Configure environment

```bash
cd ai-ide
cp .env.example .env
# Edit .env — set OPENAI_API_KEY at minimum
```

### 2. Start infrastructure

```bash
npm run docker:up
```

This starts: PostgreSQL, Redis, Qdrant, MinIO, API, Worker, Web.

### 3. Or run locally (development)

```bash
# Terminal 1 — Infrastructure only
docker compose -f infra/docker/docker-compose.yml up postgres redis qdrant minio -d

# Terminal 2 — API
cd apps/api
pip install -e .
uvicorn src.main:app --reload --port 8000

# Terminal 3 — Worker
cd apps/api
celery -A src.workers.celery_app worker --loglevel=info

# Terminal 4 — Frontend
cd apps/web
npm install
npm run dev
```

### 4. Open the app

- **Frontend:** http://localhost:3000
- **API docs:** http://localhost:8000/docs
- **MinIO console:** http://localhost:9001

### 5. Create a workspace

1. Register / sign in
2. Click **New Workspace**
3. Optionally provide a **source folder path** to copy an existing project
4. Open the workspace — indexing starts automatically

## Project Structure

```
ai-ide/
├── apps/
│   ├── api/          # FastAPI backend
│   │   └── src/
│   │       ├── core/           # Domain engines
│   │       │   ├── filesystem/ # Scanner, watcher, ignore rules
│   │       │   ├── parsing/    # Tree-sitter + dependency graph
│   │       │   ├── indexing/   # Merkle diff, chunker
│   │       │   ├── search/     # Embeddings, hybrid retrieval
│   │       │   ├── ai/         # LLM router, context builder
│   │       │   ├── chat/       # RAG pipeline
│   │       │   ├── edits/      # Diff engine, rollback
│   │       │   ├── terminal/   # Sandbox, command policy
│   │       │   ├── agent/      # Autonomous agent loop
│   │       │   └── memory/     # Persistent memory
│   │       ├── api/v1/routes/  # REST endpoints
│   │       └── workers/        # Celery background tasks
│   └── web/          # Next.js IDE frontend
│       └── src/
│           ├── components/     # Editor, chat, terminal, file tree
│           └── stores/         # Zustand state
├── infra/docker/     # Docker Compose
└── docs/             # Architecture docs
```

## API Overview

| Endpoint | Description |
|----------|-------------|
| `POST /api/v1/auth/register` | Create account |
| `POST /api/v1/auth/login` | Sign in |
| `POST /api/v1/workspaces` | Create workspace |
| `GET /api/v1/workspaces/{id}/tree` | File tree |
| `POST /api/v1/workspaces/{id}/search` | Semantic search |
| `POST /api/v1/workspaces/{id}/chat/sessions/{id}/messages/stream` | Streaming chat |
| `POST /api/v1/workspaces/{id}/edits` | Apply code edits |
| `POST /api/v1/workspaces/{id}/terminal/execute` | Run command |
| `POST /api/v1/workspaces/{id}/agent/run` | Start agent |
| `WS /ws/workspaces/{id}` | Real-time file events |

## Supported Languages

Tree-sitter parsing for: **Python, JavaScript, TypeScript, Java, C++**

## Environment Variables

See `.env.example` for all configuration options.

| Variable | Required | Description |
|----------|----------|-------------|
| `OPENAI_API_KEY` | Yes | Chat + embeddings |
| `ANTHROPIC_API_KEY` | No | Fallback LLM |
| `DATABASE_URL` | Yes | PostgreSQL connection |
| `REDIS_URL` | Yes | Job queue + pub/sub |
| `QDRANT_URL` | Yes | Vector search |
| `JWT_SECRET` | Yes | Auth tokens |

## Production Deployment

For 100k+ users, deploy with:

- Kubernetes (see `infra/k8s/` — add Helm charts in Phase 10)
- Horizontal scaling of API + workers
- Qdrant cluster with workspace_id filtering
- Redis cluster for pub/sub fan-out
- S3 for file storage (replace local volumes)

## License

MIT
