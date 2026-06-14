import { create } from "zustand";
import type { FileNode, ChatMessage, Workspace } from "@/lib/api-client";

interface EditorSelection {
  filePath: string;
  startLine: number;
  endLine: number;
  content: string;
}

interface IDEState {
  workspaces: Workspace[];
  currentWorkspace: Workspace | null;
  fileTree: FileNode | null;
  activeFile: string | null;
  fileContent: string;
  fileLanguage: string | null;
  isLoading: boolean;
  indexProgress: number;
  indexStatus: string;

  chatSessionId: string | null;
  chatMessages: ChatMessage[];
  chatMode: "chat" | "inline" | "agent";
  isStreaming: boolean;

  selection: EditorSelection | null;
  terminalOutput: string[];
  sidebarTab: "files" | "search" | "symbols";
  bottomPanel: "terminal" | "chat" | "agent" | null;

  setWorkspaces: (ws: Workspace[]) => void;
  setCurrentWorkspace: (ws: Workspace | null) => void;
  setFileTree: (tree: FileNode | null) => void;
  setActiveFile: (path: string | null, content?: string, language?: string | null) => void;
  setFileContent: (content: string) => void;
  setLoading: (loading: boolean) => void;
  setIndexStatus: (status: string, progress: number) => void;
  setChatSessionId: (id: string | null) => void;
  addChatMessage: (msg: ChatMessage) => void;
  setChatMessages: (msgs: ChatMessage[]) => void;
  setChatMode: (mode: "chat" | "inline" | "agent") => void;
  setStreaming: (streaming: boolean) => void;
  setSelection: (sel: EditorSelection | null) => void;
  appendTerminalOutput: (line: string) => void;
  clearTerminal: () => void;
  setSidebarTab: (tab: "files" | "search" | "symbols") => void;
  setBottomPanel: (panel: "terminal" | "chat" | "agent" | null) => void;
}

export const useIDEStore = create<IDEState>((set) => ({
  workspaces: [],
  currentWorkspace: null,
  fileTree: null,
  activeFile: null,
  fileContent: "",
  fileLanguage: null,
  isLoading: false,
  indexProgress: 0,
  indexStatus: "pending",
  chatSessionId: null,
  chatMessages: [],
  chatMode: "chat",
  isStreaming: false,
  selection: null,
  terminalOutput: [],
  sidebarTab: "files",
  bottomPanel: "chat",

  setWorkspaces: (ws) => set({ workspaces: ws }),
  setCurrentWorkspace: (ws) => set({ currentWorkspace: ws }),
  setFileTree: (tree) => set({ fileTree: tree }),
  setActiveFile: (path, content, language) =>
    set({
      activeFile: path,
      ...(content !== undefined ? { fileContent: content } : {}),
      ...(language !== undefined ? { fileLanguage: language } : {}),
    }),
  setFileContent: (content) => set({ fileContent: content }),
  setLoading: (loading) => set({ isLoading: loading }),
  setIndexStatus: (status, progress) => set({ indexStatus: status, indexProgress: progress }),
  setChatSessionId: (id) => set({ chatSessionId: id }),
  addChatMessage: (msg) => set((s) => ({ chatMessages: [...s.chatMessages, msg] })),
  setChatMessages: (msgs) => set({ chatMessages: msgs }),
  setChatMode: (mode) => set({ chatMode: mode }),
  setStreaming: (streaming) => set({ isStreaming: streaming }),
  setSelection: (sel) => set({ selection: sel }),
  appendTerminalOutput: (line) =>
    set((s) => ({ terminalOutput: [...s.terminalOutput, line] })),
  clearTerminal: () => set({ terminalOutput: [] }),
  setSidebarTab: (tab) => set({ sidebarTab: tab }),
  setBottomPanel: (panel) => set({ bottomPanel: panel }),
}));
