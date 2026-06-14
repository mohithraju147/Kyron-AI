"use client";

import dynamic from "next/dynamic";
import type { editor as MonacoEditorType } from "monaco-editor";
import { useIDEStore } from "@/stores/ide-store";
import { api } from "@/lib/api-client";
import { useCallback } from "react";

const MonacoEditor = dynamic(() => import("@monaco-editor/react"), { ssr: false });

const LANGUAGE_MAP: Record<string, string> = {
  python: "python",
  javascript: "javascript",
  typescript: "typescript",
  java: "java",
  cpp: "cpp",
  go: "go",
  rust: "rust",
  ruby: "ruby",
  html: "html",
  css: "css",
  json: "json",
  markdown: "markdown",
  shell: "shell",
  sql: "sql",
};

export default function CodeEditor() {
  const {
    activeFile,
    fileContent,
    fileLanguage,
    currentWorkspace,
    setFileContent,
    setSelection,
  } = useIDEStore();

  const handleChange = useCallback(
    (value: string | undefined) => {
      if (value !== undefined) setFileContent(value);
    },
    [setFileContent]
  );

  const handleSave = useCallback(async () => {
    if (!currentWorkspace || !activeFile) return;
    await api.saveFile(currentWorkspace.id, activeFile, fileContent);
  }, [currentWorkspace, activeFile, fileContent]);

  const handleSelection = useCallback(
    (monacoEditor: MonacoEditorType.IStandaloneCodeEditor) => {
      const monacoSelection = monacoEditor.getSelection();
      if (!monacoSelection || !activeFile) return;
      const model = monacoEditor.getModel();
      if (!model) return;

      const selectedText = model.getValueInRange(monacoSelection);
      if (selectedText.trim()) {
        setSelection({
          filePath: activeFile,
          startLine: monacoSelection.startLineNumber,
          endLine: monacoSelection.endLineNumber,
          content: selectedText,
        });
      }
    },
    [activeFile, setSelection]
  );

  if (!activeFile) {
    return (
      <div className="flex items-center justify-center h-full text-ide-muted">
        <div className="text-center">
          <p className="text-lg">No file open</p>
          <p className="text-sm mt-2">Select a file from the explorer to start editing</p>
        </div>
      </div>
    );
  }

  return (
    <div className="h-full flex flex-col">
      <div className="flex items-center justify-between px-4 py-2 bg-ide-panel border-b border-ide-border">
        <span className="text-sm text-ide-text">{activeFile}</span>
        <button
          onClick={handleSave}
          className="px-3 py-1 text-xs bg-ide-accent text-white rounded hover:bg-blue-400 transition-colors"
        >
          Save (Ctrl+S)
        </button>
      </div>
      <div className="flex-1">
        <MonacoEditor
          height="100%"
          language={LANGUAGE_MAP[fileLanguage || ""] || "plaintext"}
          value={fileContent}
          onChange={handleChange}
          onMount={(editor) => {
            editor.onDidChangeCursorSelection(() => handleSelection(editor));
            editor.addCommand(
              // Monaco KeyMod.CtrlCmd | KeyCode.KeyS
              2048 | 49,
              () => handleSave()
            );
          }}
          theme="vs-dark"
          options={{
            fontSize: 14,
            fontFamily: "'JetBrains Mono', 'Fira Code', monospace",
            minimap: { enabled: true },
            scrollBeyondLastLine: false,
            wordWrap: "on",
            tabSize: 2,
            automaticLayout: true,
            padding: { top: 8 },
          }}
        />
      </div>
    </div>
  );
}
