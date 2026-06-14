"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api } from "@/lib/api-client";
import { useIDEStore } from "@/stores/ide-store";
import { Plus, FolderOpen, LogOut } from "lucide-react";

export default function DashboardPage() {
  const router = useRouter();
  const { workspaces, setWorkspaces } = useIDEStore();
  const [newName, setNewName] = useState("");
  const [sourcePath, setSourcePath] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!api.getToken()) {
      router.push("/");
      return;
    }
    api.listWorkspaces()
      .then(setWorkspaces)
      .catch(() => router.push("/"))
      .finally(() => setLoading(false));
  }, [router, setWorkspaces]);

  const handleCreate = async () => {
    if (!newName.trim()) return;
    const ws = await api.createWorkspace(newName, sourcePath || undefined);
    setWorkspaces([...workspaces, ws]);
    router.push(`/workspace/${ws.id}`);
  };

  const handleLogout = () => {
    api.clearToken();
    router.push("/");
  };

  if (loading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-ide-bg">
        <div className="text-ide-muted">Loading...</div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-ide-bg p-8">
      <div className="max-w-4xl mx-auto">
        <div className="flex items-center justify-between mb-8">
          <h1 className="text-2xl font-bold text-ide-text">Your Workspaces</h1>
          <div className="flex gap-3">
            <button
              onClick={() => setShowCreate(true)}
              className="flex items-center gap-2 px-4 py-2 bg-ide-accent text-white rounded-lg hover:bg-blue-400 transition-colors"
            >
              <Plus size={18} /> New Workspace
            </button>
            <button
              onClick={handleLogout}
              className="flex items-center gap-2 px-4 py-2 border border-ide-border text-ide-muted rounded-lg hover:text-ide-text transition-colors"
            >
              <LogOut size={18} /> Logout
            </button>
          </div>
        </div>

        {showCreate && (
          <div className="mb-6 p-6 bg-ide-panel border border-ide-border rounded-xl">
            <h2 className="text-lg font-medium mb-4">Create Workspace</h2>
            <div className="space-y-3">
              <input
                value={newName}
                onChange={(e) => setNewName(e.target.value)}
                placeholder="Project name"
                className="w-full px-4 py-2 bg-ide-bg border border-ide-border rounded-lg text-ide-text focus:outline-none focus:border-ide-accent"
              />
              <input
                value={sourcePath}
                onChange={(e) => setSourcePath(e.target.value)}
                placeholder="Source folder path (optional)"
                className="w-full px-4 py-2 bg-ide-bg border border-ide-border rounded-lg text-ide-text focus:outline-none focus:border-ide-accent"
              />
              <div className="flex gap-2">
                <button
                  onClick={handleCreate}
                  className="px-4 py-2 bg-ide-accent text-white rounded-lg hover:bg-blue-400"
                >
                  Create
                </button>
                <button
                  onClick={() => setShowCreate(false)}
                  className="px-4 py-2 border border-ide-border text-ide-muted rounded-lg"
                >
                  Cancel
                </button>
              </div>
            </div>
          </div>
        )}

        <div className="grid gap-4">
          {workspaces.length === 0 ? (
            <div className="text-center py-16 text-ide-muted">
              <FolderOpen size={48} className="mx-auto mb-4 opacity-50" />
              <p>No workspaces yet. Create one to get started.</p>
            </div>
          ) : (
            workspaces.map((ws) => (
              <button
                key={ws.id}
                onClick={() => router.push(`/workspace/${ws.id}`)}
                className="flex items-center justify-between p-5 bg-ide-panel border border-ide-border rounded-xl hover:border-ide-accent transition-colors text-left"
              >
                <div>
                  <h3 className="text-lg font-medium text-ide-text">{ws.name}</h3>
                  <p className="text-sm text-ide-muted mt-1">
                    Index: {ws.index_status} · Created {new Date(ws.created_at).toLocaleDateString()}
                  </p>
                </div>
                <span
                  className={`px-3 py-1 rounded-full text-xs font-medium ${
                    ws.index_status === "ready"
                      ? "bg-green-900/50 text-green-400"
                      : ws.index_status === "indexing"
                      ? "bg-yellow-900/50 text-yellow-400"
                      : "bg-gray-800 text-ide-muted"
                  }`}
                >
                  {ws.index_status}
                </span>
              </button>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
