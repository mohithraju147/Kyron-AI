"use client";

import { useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import {
  Files,
  Search,
  MessageSquare,
  Terminal,
  Bot,
  ArrowLeft,
  RefreshCw,
} from "lucide-react";
import { api } from "@/lib/api-client";
import { useIDEStore } from "@/stores/ide-store";
import FileTree from "@/components/file-tree/FileTree";
import CodeEditor from "@/components/editor/CodeEditor";
import ChatPanel from "@/components/chat/ChatPanel";
import TerminalPanel from "@/components/terminal/TerminalPanel";
import SearchPanel from "@/components/search/SearchPanel";

export default function WorkspacePage() {
  const params = useParams();
  const router = useRouter();
  const workspaceId = params.workspaceId as string;

  const {
    currentWorkspace,
    setCurrentWorkspace,
    setFileTree,
    sidebarTab,
    bottomPanel,
    indexStatus,
    indexProgress,
    setSidebarTab,
    setBottomPanel,
    setIndexStatus,
  } = useIDEStore();

  useEffect(() => {
    if (!api.getToken()) {
      router.push("/");
      return;
    }

    const load = async () => {
      const workspaces = await api.listWorkspaces();
      const ws = workspaces.find((w) => w.id === workspaceId);
      if (!ws) {
        router.push("/dashboard");
        return;
      }
      setCurrentWorkspace(ws);

      const tree = await api.getFileTree(workspaceId);
      setFileTree(tree);

      const status = await api.getIndexStatus(workspaceId);
      setIndexStatus(status.status, status.progress);
    };

    load();

    const wsUrl = `${process.env.NEXT_PUBLIC_WS_URL || "ws://localhost:8000"}/ws/workspaces/${workspaceId}`;
    let socket: WebSocket | null = null;
    try {
      socket = new WebSocket(wsUrl);
      socket.onmessage = (event) => {
        const data = JSON.parse(event.data);
        if (data.event === "file_change") {
          api.getFileTree(workspaceId).then(setFileTree);
        }
        if (data.event === "index_complete" || data.event === "index_progress") {
          api.getIndexStatus(workspaceId).then((s) => setIndexStatus(s.status, s.progress));
        }
      };
    } catch { /* ws optional */ }

    const poll = setInterval(async () => {
      if (indexStatus !== "ready") {
        const s = await api.getIndexStatus(workspaceId);
        setIndexStatus(s.status, s.progress);
      }
    }, 5000);

    return () => {
      socket?.close();
      clearInterval(poll);
    };
  }, [workspaceId, router, setCurrentWorkspace, setFileTree, setIndexStatus, indexStatus]);

  const handleRebuildIndex = async () => {
    await api.rebuildIndex(workspaceId);
    setIndexStatus("indexing", 0);
  };

  return (
    <div className="h-screen flex flex-col bg-ide-bg">
      {/* Top bar */}
      <header className="flex items-center justify-between px-4 py-2 bg-ide-panel border-b border-ide-border">
        <div className="flex items-center gap-4">
          <button
            onClick={() => router.push("/dashboard")}
            className="text-ide-muted hover:text-ide-text transition-colors"
          >
            <ArrowLeft size={18} />
          </button>
          <h1 className="text-sm font-medium text-ide-text">
            {currentWorkspace?.name || "Workspace"}
          </h1>
          <span
            className={`text-xs px-2 py-0.5 rounded-full ${
              indexStatus === "ready"
                ? "bg-green-900/40 text-green-400"
                : "bg-yellow-900/40 text-yellow-400"
            }`}
          >
            {indexStatus} {indexStatus === "indexing" && `(${indexProgress.toFixed(0)}%)`}
          </span>
          <button
            onClick={handleRebuildIndex}
            className="text-ide-muted hover:text-ide-text"
            title="Rebuild index"
          >
            <RefreshCw size={14} />
          </button>
        </div>

        <div className="flex items-center gap-1">
          {[
            { id: "chat" as const, icon: MessageSquare, label: "Chat" },
            { id: "terminal" as const, icon: Terminal, label: "Terminal" },
            { id: "agent" as const, icon: Bot, label: "Agent" },
          ].map(({ id, icon: Icon, label }) => (
            <button
              key={id}
              onClick={() => setBottomPanel(bottomPanel === id ? null : id)}
              className={`flex items-center gap-1.5 px-3 py-1.5 text-xs rounded transition-colors ${
                bottomPanel === id
                  ? "bg-ide-accent text-white"
                  : "text-ide-muted hover:text-ide-text hover:bg-ide-border/30"
              }`}
            >
              <Icon size={14} /> {label}
            </button>
          ))}
        </div>
      </header>

      <div className="flex flex-1 overflow-hidden">
        {/* Sidebar */}
        <aside className="w-64 flex flex-col border-r border-ide-border bg-ide-panel shrink-0">
          <div className="flex border-b border-ide-border">
            {[
              { id: "files" as const, icon: Files },
              { id: "search" as const, icon: Search },
            ].map(({ id, icon: Icon }) => (
              <button
                key={id}
                onClick={() => setSidebarTab(id)}
                className={`flex-1 flex items-center justify-center py-2.5 transition-colors ${
                  sidebarTab === id
                    ? "text-ide-accent border-b-2 border-ide-accent"
                    : "text-ide-muted hover:text-ide-text"
                }`}
              >
                <Icon size={16} />
              </button>
            ))}
          </div>
          <div className="flex-1 overflow-hidden">
            {sidebarTab === "files" && <FileTree />}
            {sidebarTab === "search" && <SearchPanel />}
          </div>
        </aside>

        {/* Editor + bottom panel */}
        <main className="flex-1 flex flex-col overflow-hidden">
          <div className={bottomPanel ? "flex-1 min-h-0" : "flex-1"}>
            <CodeEditor />
          </div>

          {bottomPanel && (
            <div className="h-72 border-t border-ide-border shrink-0">
              {bottomPanel === "chat" && <ChatPanel />}
              {bottomPanel === "terminal" && <TerminalPanel />}
              {bottomPanel === "agent" && <ChatPanel />}
            </div>
          )}
        </main>

        {/* Right chat panel when bottom is closed */}
        {!bottomPanel && (
          <aside className="w-96 border-l border-ide-border bg-ide-panel shrink-0">
            <ChatPanel />
          </aside>
        )}
      </div>
    </div>
  );
}
