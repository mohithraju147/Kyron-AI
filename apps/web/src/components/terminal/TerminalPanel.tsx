"use client";

import { useState } from "react";
import { Terminal as TerminalIcon, Play } from "lucide-react";
import { useIDEStore } from "@/stores/ide-store";
import { api } from "@/lib/api-client";

export default function TerminalPanel() {
  const [command, setCommand] = useState("");
  const [running, setRunning] = useState(false);
  const { currentWorkspace, terminalOutput, appendTerminalOutput, clearTerminal } = useIDEStore();

  const handleExecute = async () => {
    if (!command.trim() || !currentWorkspace || running) return;
    const cmd = command.trim();
    setCommand("");
    appendTerminalOutput(`$ ${cmd}`);
    setRunning(true);

    try {
      const result = await api.executeTerminal(currentWorkspace.id, cmd);
      if (result.stdout) appendTerminalOutput(result.stdout);
      if (result.stderr) appendTerminalOutput(`[stderr] ${result.stderr}`);
      appendTerminalOutput(`[exit: ${result.exit_code}]`);
    } catch (err) {
      appendTerminalOutput(`Error: ${err instanceof Error ? err.message : "Command failed"}`);
    } finally {
      setRunning(false);
    }
  };

  return (
    <div className="flex flex-col h-full">
      <div className="flex items-center justify-between px-4 py-2 border-b border-ide-border bg-ide-panel">
        <div className="flex items-center gap-2 text-sm text-ide-text">
          <TerminalIcon size={14} /> Terminal
        </div>
        <button
          onClick={clearTerminal}
          className="text-xs text-ide-muted hover:text-ide-text"
        >
          Clear
        </button>
      </div>

      <div className="flex-1 overflow-y-auto p-4 font-mono text-sm">
        {terminalOutput.length === 0 ? (
          <p className="text-ide-muted">Type a command below to execute in the workspace sandbox.</p>
        ) : (
          terminalOutput.map((line, i) => (
            <div
              key={i}
              className={`whitespace-pre-wrap ${
                line.startsWith("$") ? "text-ide-accent" : line.startsWith("[stderr]") ? "text-red-400" : "text-ide-text"
              }`}
            >
              {line}
            </div>
          ))
        )}
      </div>

      <div className="flex gap-2 p-3 border-t border-ide-border">
        <span className="text-ide-accent font-mono text-sm py-2">$</span>
        <input
          value={command}
          onChange={(e) => setCommand(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && handleExecute()}
          placeholder="Enter command..."
          className="flex-1 px-2 py-2 bg-transparent text-ide-text font-mono text-sm focus:outline-none"
          disabled={running}
        />
        <button
          onClick={handleExecute}
          disabled={running || !command.trim()}
          className="px-3 py-2 bg-ide-accent text-white rounded hover:bg-blue-400 disabled:opacity-50"
        >
          <Play size={14} />
        </button>
      </div>
    </div>
  );
}
