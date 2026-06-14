"use client";

import { useState, useRef, useEffect } from "react";
import { Send, Bot, User, Sparkles, Loader2 } from "lucide-react";
import { useIDEStore } from "@/stores/ide-store";
import { api } from "@/lib/api-client";

export default function ChatPanel() {
  const [input, setInput] = useState("");
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const {
    currentWorkspace,
    chatSessionId,
    chatMessages,
    chatMode,
    isStreaming,
    selection,
    setChatSessionId,
    addChatMessage,
    setChatMessages,
    setStreaming,
    setChatMode,
  } = useIDEStore();

  useEffect(() => {
    if (!currentWorkspace) return;
    api.createChatSession(currentWorkspace.id, chatMode).then((session) => {
      setChatSessionId(session.id);
      api.getChatMessages(currentWorkspace.id, session.id).then(setChatMessages);
    });
  }, [currentWorkspace, chatMode, setChatSessionId, setChatMessages]);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [chatMessages]);

  const handleSend = async () => {
    if (!input.trim() || !currentWorkspace || !chatSessionId || isStreaming) return;

    const userContent = input.trim();
    setInput("");
    addChatMessage({
      id: crypto.randomUUID(),
      role: "user",
      content: userContent,
      created_at: new Date().toISOString(),
    });

    setStreaming(true);
    let assistantContent = "";

    try {
      if (chatMode === "agent") {
        const run = await api.startAgent(currentWorkspace.id, userContent);
        addChatMessage({
          id: crypto.randomUUID(),
          role: "assistant",
          content: `Agent started (ID: ${run.id}). Status: ${run.status}. Goal: ${run.goal}`,
          created_at: new Date().toISOString(),
        });
      } else {
        const selectionData = selection
          ? {
              file_path: selection.filePath,
              start_line: selection.startLine,
              end_line: selection.endLine,
              content: selection.content,
            }
          : undefined;

        for await (const token of api.streamChatMessage(
          currentWorkspace.id,
          chatSessionId,
          userContent,
          chatMode,
          selectionData
        )) {
          assistantContent += token;
          setChatMessages([
            ...useIDEStore.getState().chatMessages.filter((m) => m.role !== "assistant" || m.id !== "streaming"),
            {
              id: "streaming",
              role: "assistant",
              content: assistantContent,
              created_at: new Date().toISOString(),
            },
          ]);
        }

        setChatMessages(
          useIDEStore.getState().chatMessages
            .filter((m) => m.id !== "streaming")
            .concat({
              id: crypto.randomUUID(),
              role: "assistant",
              content: assistantContent,
              created_at: new Date().toISOString(),
            })
        );
      }
    } catch (err) {
      addChatMessage({
        id: crypto.randomUUID(),
        role: "assistant",
        content: `Error: ${err instanceof Error ? err.message : "Failed to get response"}`,
        created_at: new Date().toISOString(),
      });
    } finally {
      setStreaming(false);
    }
  };

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center gap-2 px-4 py-2 border-b border-ide-border bg-ide-panel">
        {(["chat", "inline", "agent"] as const).map((mode) => (
          <button
            key={mode}
            onClick={() => setChatMode(mode)}
            className={`px-3 py-1 text-xs rounded-full transition-colors ${
              chatMode === mode
                ? "bg-ide-accent text-white"
                : "text-ide-muted hover:text-ide-text"
            }`}
          >
            {mode === "chat" ? "Chat" : mode === "inline" ? "Inline" : "Agent"}
          </button>
        ))}
        {selection && chatMode === "inline" && (
          <span className="ml-auto text-xs text-ide-accent flex items-center gap-1">
            <Sparkles size={12} /> Selection active
          </span>
        )}
      </div>

      <div className="flex-1 overflow-y-auto p-4 space-y-4">
        {chatMessages.length === 0 && (
          <div className="text-center text-ide-muted py-8">
            <Bot size={32} className="mx-auto mb-3 opacity-50" />
            <p>Ask anything about your codebase</p>
          </div>
        )}
        {chatMessages.map((msg) => (
          <div key={msg.id} className={`flex gap-3 ${msg.role === "user" ? "flex-row-reverse" : ""}`}>
            <div
              className={`w-7 h-7 rounded-full flex items-center justify-center shrink-0 ${
                msg.role === "user" ? "bg-ide-accent" : "bg-ide-border"
              }`}
            >
              {msg.role === "user" ? <User size={14} /> : <Bot size={14} />}
            </div>
            <div
              className={`max-w-[85%] px-4 py-2 rounded-xl text-sm whitespace-pre-wrap ${
                msg.role === "user"
                  ? "bg-ide-accent/20 text-ide-text"
                  : "bg-ide-panel border border-ide-border text-ide-text"
              }`}
            >
              {msg.content}
            </div>
          </div>
        ))}
        {isStreaming && (
          <div className="flex items-center gap-2 text-ide-muted text-sm">
            <Loader2 size={14} className="animate-spin" /> Thinking...
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      <div className="p-4 border-t border-ide-border">
        <div className="flex gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && !e.shiftKey && handleSend()}
            placeholder={
              chatMode === "agent"
                ? "Describe what to build..."
                : chatMode === "inline"
                ? "Ask about selected code..."
                : "Ask about your codebase..."
            }
            className="flex-1 px-4 py-2 bg-ide-bg border border-ide-border rounded-lg text-ide-text text-sm focus:outline-none focus:border-ide-accent"
            disabled={isStreaming}
          />
          <button
            onClick={handleSend}
            disabled={isStreaming || !input.trim()}
            className="px-4 py-2 bg-ide-accent text-white rounded-lg hover:bg-blue-400 transition-colors disabled:opacity-50"
          >
            <Send size={16} />
          </button>
        </div>
      </div>
    </div>
  );
}
