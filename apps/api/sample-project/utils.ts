export interface ApiResponse<T> {
  data: T;
  error?: string;
}

export async function fetchUser(id: string): Promise<ApiResponse<{ id: string; name: string }>> {
  const response = await fetch(`/api/users/${id}`);
  if (!response.ok) {
    return { data: { id: "", name: "" }, error: "Failed to fetch user" };
  }
  const data = await response.json();
  return { data };
}

export function formatUserName(name: string): string {
  return name.trim().toLowerCase().replace(/\s+/g, "-");
}
