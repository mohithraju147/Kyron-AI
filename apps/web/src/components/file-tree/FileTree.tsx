"use client";

import { useState } from "react";
import { ChevronRight, ChevronDown, File, Folder } from "lucide-react";
import type { FileNode } from "@/lib/api-client";
import { useIDEStore } from "@/stores/ide-store";
import { api } from "@/lib/api-client";

interface FileTreeProps {
  node: FileNode;
  depth?: number;
}

function FileTreeNode({ node, depth = 0 }: FileTreeProps) {
  const [expanded, setExpanded] = useState(depth < 2);
  const { activeFile, setActiveFile, currentWorkspace: workspace } = useIDEStore();
  const isDir = node.type === "directory";
  const isActive = activeFile === node.path;

  const handleClick = async () => {
    if (isDir) {
      setExpanded(!expanded);
      return;
    }
    if (!workspace) return;
    try {
      const file = await api.getFileContent(workspace.id, node.path);
      setActiveFile(file.path, file.content, file.language);
    } catch (err) {
      console.error("Failed to load file:", err);
    }
  };

  return (
    <div>
      <button
        onClick={handleClick}
        className={`flex items-center gap-1 w-full px-2 py-1 text-sm hover:bg-ide-border/30 rounded transition-colors ${
          isActive ? "bg-ide-accent/20 text-ide-accent" : "text-ide-text"
        }`}
        style={{ paddingLeft: `${depth * 16 + 8}px` }}
      >
        {isDir ? (
          expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />
        ) : (
          <span className="w-3.5" />
        )}
        {isDir ? (
          <Folder size={14} className="text-ide-accent shrink-0" />
        ) : (
          <File size={14} className="text-ide-muted shrink-0" />
        )}
        <span className="truncate">{node.name}</span>
      </button>
      {isDir && expanded && node.children?.map((child) => (
        <FileTreeNode key={child.path} node={child} depth={depth + 1} />
      ))}
    </div>
  );
}

export default function FileTree() {
  const { fileTree } = useIDEStore();
  if (!fileTree) return <div className="p-4 text-ide-muted text-sm">Loading files...</div>;
  return (
    <div className="overflow-y-auto h-full py-2">
      {fileTree.children?.map((child) => (
        <FileTreeNode key={child.path} node={child} />
      ))}
    </div>
  );
}
