from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class RegisterRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    name: str = Field(min_length=1)


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class UserResponse(BaseModel):
    id: UUID
    email: str
    role: str
    tenant_id: UUID

    model_config = {"from_attributes": True}


class WorkspaceCreate(BaseModel):
    name: str = Field(min_length=1)
    source_path: str | None = None


class WorkspaceResponse(BaseModel):
    id: UUID
    name: str
    root_path: str
    index_status: str
    index_version: int
    last_indexed_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class FileNode(BaseModel):
    name: str
    path: str
    type: str  # file | directory
    language: str | None = None
    size_bytes: int | None = None
    children: list["FileNode"] | None = None


class FileContentResponse(BaseModel):
    path: str
    content: str
    language: str | None
    line_count: int


class SymbolResponse(BaseModel):
    id: UUID
    name: str
    kind: str
    start_line: int
    end_line: int
    signature: str | None
    file_path: str


class SearchRequest(BaseModel):
    query: str = Field(min_length=1)
    limit: int = Field(default=10, ge=1, le=50)
    language: str | None = None


class SearchResult(BaseModel):
    file_path: str
    start_line: int
    end_line: int
    content_preview: str
    score: float
    symbol_names: list[str] = []


class ChatSessionCreate(BaseModel):
    mode: str = "chat"
    title: str | None = None


class ChatMessageCreate(BaseModel):
    content: str = Field(min_length=1)
    mode: str = "chat"
    selection: dict | None = None


class ChatMessageResponse(BaseModel):
    id: UUID
    role: str
    content: str
    created_at: datetime
    metadata: dict = {}

    model_config = {"from_attributes": True}


class EditPatchRequest(BaseModel):
    file_path: str
    patch_content: str
    patch_format: str = "search_replace"


class EditTransactionRequest(BaseModel):
    description: str | None = None
    patches: list[EditPatchRequest]


class EditTransactionResponse(BaseModel):
    id: UUID
    status: str
    description: str | None
    created_at: datetime


class TerminalCommandRequest(BaseModel):
    command: str = Field(min_length=1)
    session_id: UUID | None = None


class TerminalOutputResponse(BaseModel):
    stdout: str
    stderr: str
    exit_code: int


class AgentRunRequest(BaseModel):
    goal: str = Field(min_length=1)
    max_iterations: int = Field(default=20, ge=1, le=50)


class AgentRunResponse(BaseModel):
    id: UUID
    goal: str
    status: str
    current_step: int
    created_at: datetime

    model_config = {"from_attributes": True}


class MemoryEntryCreate(BaseModel):
    memory_type: str
    content: str
    importance: float = 0.5


class MemoryEntryResponse(BaseModel):
    id: UUID
    memory_type: str
    content: str
    importance: float
    created_at: datetime

    model_config = {"from_attributes": True}


class IndexStatusResponse(BaseModel):
    status: str
    progress: float
    files_indexed: int
    files_total: int
    last_indexed_at: datetime | None
