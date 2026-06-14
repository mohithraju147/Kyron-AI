const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export interface TokenResponse {
  access_token: string;
  token_type: string;
}

export interface User {
  id: string;
  email: string;
  role: string;
  tenant_id: string;
}

export interface Workspace {
  id: string;
  name: string;
  root_path: string;
  index_status: string;
  index_version: number;
  last_indexed_at: string | null;
  created_at: string;
}

export interface FileNode {
  name: string;
  path: string;
  type: "file" | "directory";
  language?: string | null;
  size_bytes?: number | null;
  children?: FileNode[] | null;
}

export interface ChatMessage {
  id: string;
  role: string;
  content: string;
  created_at: string;
  metadata?: Record<string, unknown>;
}

class ApiClient {
  private token: string | null = null;

  setToken(token: string) {
    this.token = token;
    if (typeof window !== "undefined") {
      localStorage.setItem("aide_token", token);
    }
  }

  getToken(): string | null {
    if (this.token) return this.token;
    if (typeof window !== "undefined") {
      this.token = localStorage.getItem("aide_token");
    }
    return this.token;
  }

  clearToken() {
    this.token = null;
    if (typeof window !== "undefined") {
      localStorage.removeItem("aide_token");
    }
  }

  private async request<T>(path: string, options: RequestInit = {}): Promise<T> {
    const headers: Record<string, string> = {
      "Content-Type": "application/json",
      ...(options.headers as Record<string, string>),
    };
    const token = this.getToken();
    if (token) headers["Authorization"] = `Bearer ${token}`;

    const res = await fetch(`${API_URL}/api/v1${path}`, { ...options, headers });
    if (!res.ok) {
      const error = await res.json().catch(() => ({ detail: res.statusText }));
      throw new Error(error.detail || "Request failed");
    }
    return res.json();
  }

  async register(email: string, password: string, name: string) {
    const data = await this.request<TokenResponse>("/auth/register", {
      method: "POST",
      body: JSON.stringify({ email, password, name }),
    });
    this.setToken(data.access_token);
    return data;
  }

  async login(email: string, password: string) {
    const data = await this.request<TokenResponse>("/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    this.setToken(data.access_token);
    return data;
  }

  async me() {
    return this.request<User>("/auth/me");
  }

  async listWorkspaces() {
    return this.request<Workspace[]>("/workspaces");
  }

  async createWorkspace(name: string, sourcePath?: string) {
    return this.request<Workspace>("/workspaces", {
      method: "POST",
      body: JSON.stringify({ name, source_path: sourcePath }),
    });
  }

  async getFileTree(workspaceId: string) {
    return this.request<FileNode>(`/workspaces/${workspaceId}/tree`);
  }

  async getFileContent(workspaceId: string, path: string) {
    return this.request<{ path: string; content: string; language: string | null; line_count: number }>(
      `/workspaces/${workspaceId}/files/${path}`
    );
  }

  async saveFile(workspaceId: string, path: string, content: string) {
    return this.request(`/workspaces/${workspaceId}/files/${path}`, {
      method: "PUT",
      body: JSON.stringify({ content }),
    });
  }

  async getIndexStatus(workspaceId: string) {
    return this.request<{
      status: string;
      progress: number;
      files_indexed: number;
      files_total: number;
    }>(`/workspaces/${workspaceId}/index/status`);
  }

  async search(workspaceId: string, query: string) {
    return this.request<Array<{
      file_path: string;
      start_line: number;
      end_line: number;
      content_preview: string;
      score: number;
    }>>(`/workspaces/${workspaceId}/search`, {
      method: "POST",
      body: JSON.stringify({ query }),
    });
  }

  async createChatSession(workspaceId: string, mode = "chat") {
    return this.request<{ id: string; mode: string; title: string }>(
      `/workspaces/${workspaceId}/chat/sessions`,
      { method: "POST", body: JSON.stringify({ mode }) }
    );
  }

  async getChatMessages(workspaceId: string, sessionId: string) {
    return this.request<ChatMessage[]>(
      `/workspaces/${workspaceId}/chat/sessions/${sessionId}/messages`
    );
  }

  async sendChatMessage(
    workspaceId: string,
    sessionId: string,
    content: string,
    mode = "chat",
    selection?: Record<string, unknown>
  ) {
    return this.request<ChatMessage>(
      `/workspaces/${workspaceId}/chat/sessions/${sessionId}/messages`,
      {
        method: "POST",
        body: JSON.stringify({ content, mode, selection }),
      }
    );
  }

  async *streamChatMessage(
    workspaceId: string,
    sessionId: string,
    content: string,
    mode = "chat",
    selection?: Record<string, unknown>
  ): AsyncGenerator<string> {
    const token = this.getToken();
    const res = await fetch(
      `${API_URL}/api/v1/workspaces/${workspaceId}/chat/sessions/${sessionId}/messages/stream`,
      {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({ content, mode, selection }),
      }
    );

    const reader = res.body?.getReader();
    if (!reader) return;

    const decoder = new TextDecoder();
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      const text = decoder.decode(value);
      for (const line of text.split("\n")) {
        if (line.startsWith("data: ")) {
          try {
            const data = JSON.parse(line.slice(6));
            if (data.type === "token") yield data.content;
          } catch { /* skip */ }
        }
      }
    }
  }

  async executeTerminal(workspaceId: string, command: string) {
    return this.request<{ stdout: string; stderr: string; exit_code: number }>(
      `/workspaces/${workspaceId}/terminal/execute`,
      { method: "POST", body: JSON.stringify({ command }) }
    );
  }

  async startAgent(workspaceId: string, goal: string) {
    return this.request<{ id: string; goal: string; status: string }>(
      `/workspaces/${workspaceId}/agent/run`,
      { method: "POST", body: JSON.stringify({ goal }) }
    );
  }

  async rebuildIndex(workspaceId: string) {
    const token = this.getToken();
    const res = await fetch(`${API_URL}/api/v1/workspaces/${workspaceId}/index/rebuild`, {
      method: "POST",
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!res.ok) throw new Error("Failed to rebuild index");
    return res.json();
  }
}

export const api = new ApiClient();
