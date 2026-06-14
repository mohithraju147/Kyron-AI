import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from src.api.v1.routes import agent, auth, chat, edits, files, memory, search, terminal, workspaces
from src.api.v1.websocket.hub import ws_hub
from src.config.settings import settings
from src.db.session import engine
from src.models.entities import Base

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    logger.info("Database tables ensured")
    yield
    await engine.dispose()


app = FastAPI(
    title="AI IDE API",
    description="Production-grade AI coding assistant backend",
    version="0.1.0",
    lifespan=lifespan,
)

origins = [o.strip() for o in settings.cors_origins.split(",")]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(workspaces.router, prefix="/api/v1")
app.include_router(files.router, prefix="/api/v1")
app.include_router(search.router, prefix="/api/v1")
app.include_router(chat.router, prefix="/api/v1")
app.include_router(edits.router, prefix="/api/v1")
app.include_router(terminal.router, prefix="/api/v1")
app.include_router(agent.router, prefix="/api/v1")
app.include_router(memory.router, prefix="/api/v1")


@app.get("/health")
async def health():
    return {"status": "healthy", "version": "0.1.0"}


@app.websocket("/ws/workspaces/{workspace_id}")
async def workspace_websocket(websocket: WebSocket, workspace_id: str):
    await websocket.accept()
    channel = f"workspace:{workspace_id}"
    ws_hub.connect(channel, websocket)
    try:
        while True:
            await websocket.receive_text()
    except WebSocketDisconnect:
        ws_hub.disconnect(channel, websocket)
