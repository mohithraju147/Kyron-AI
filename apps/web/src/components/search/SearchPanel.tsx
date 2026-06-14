"use client";

import { useState } from "react";
import { Search } from "lucide-react";
import { useIDEStore } from "@/stores/ide-store";
import { api } from "@/lib/api-client";

interface SearchResult {
  file_path: string;
  start_line: number;
  end_line: number;
  content_preview: string;
  score: number;
}

export default function SearchPanel() {
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [searching, setSearching] = useState(false);
  const { currentWorkspace, setActiveFile } = useIDEStore();

  const handleSearch = async () => {
    if (!query.trim() || !currentWorkspace) return;
    setSearching(true);
    try {
      const res = await api.search(currentWorkspace.id, query);
      setResults(res);
    } catch (err) {
      console.error("Search failed:", err);
    } finally {
      setSearching(false);
    }
  };

  const openResult = async (result: SearchResult) => {
    if (!currentWorkspace) return;
    const file = await api.getFileContent(currentWorkspace.id, result.file_path);
    setActiveFile(file.path, file.content, file.language);
  };

  return (
    <div className="flex flex-col h-full">
      <div className="p-3 border-b border-ide-border">
        <div className="flex gap-2">
          <input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && handleSearch()}
            placeholder="Semantic code search..."
            className="flex-1 px-3 py-2 bg-ide-bg border border-ide-border rounded text-sm text-ide-text focus:outline-none focus:border-ide-accent"
          />
          <button
            onClick={handleSearch}
            disabled={searching}
            className="px-3 py-2 bg-ide-accent text-white rounded hover:bg-blue-400 disabled:opacity-50"
          >
            <Search size={14} />
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto">
        {results.map((r, i) => (
          <button
            key={i}
            onClick={() => openResult(r)}
            className="w-full text-left p-3 border-b border-ide-border/50 hover:bg-ide-border/20 transition-colors"
          >
            <div className="text-sm text-ide-accent font-medium">{r.file_path}</div>
            <div className="text-xs text-ide-muted mt-1">
              Lines {r.start_line}-{r.end_line} · Score: {r.score.toFixed(2)}
            </div>
            <div className="text-xs text-ide-text mt-1 font-mono truncate">{r.content_preview}</div>
          </button>
        ))}
        {results.length === 0 && !searching && (
          <p className="p-4 text-ide-muted text-sm text-center">Search your codebase semantically</p>
        )}
      </div>
    </div>
  );
}
