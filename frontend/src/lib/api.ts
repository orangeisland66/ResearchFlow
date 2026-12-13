import { ElMessage } from "element-plus";
const base = "/api/v1";
export function token() {
  return (
    sessionStorage.getItem("rf-token") || sessionStorage.getItem("token") || ""
  );
}
export function authHeaders() {
  return { Authorization: `Bearer ${token()}` };
}
export async function checked(response: Response) {
  if (response.ok) return response;
  let message = "请求未完成，请稍后重试";
  try {
    message = (await response.json()).message || message;
  } catch {}
  if (response.status === 401) {
    sessionStorage.removeItem("rf-token");
    sessionStorage.removeItem("token");
    window.dispatchEvent(new Event("rf:unauthorized"));
  }
  throw new Error(message);
}
export async function api<T = any>(
  path: string,
  options: RequestInit = {},
): Promise<T> {
  const response = await checked(
    await fetch(base + path, {
      ...options,
      headers: {
        ...authHeaders(),
        ...(options.body ? { "Content-Type": "application/json" } : {}),
        ...options.headers,
      },
    }),
  );
  return (await response.json()).data as T;
}
export function post<T = any>(path: string, body: unknown = {}) {
  return api<T>(path, { method: "POST", body: JSON.stringify(body) });
}
export function notifyError(error: unknown) {
  if ((error as Error).name !== "AbortError")
    ElMessage.error((error as Error).message || "操作未完成");
}
export async function authenticatedBlob(path: string, signal?: AbortSignal) {
  const response = await checked(
    await fetch(base + path, { headers: authHeaders(), signal }),
  );
  return response.blob();
}
export async function download(path: string, filename: string) {
  const url = URL.createObjectURL(await authenticatedBlob(path));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export async function openDocument(id: string, page?: number | null) {
  const response = await checked(
    await fetch(base + `/documents/${id}/file`, { headers: authHeaders() }),
  );
  const url = URL.createObjectURL(await response.blob());
  window.open(url + (page ? `#page=${page}` : ""), "_blank", "noopener");
  setTimeout(() => URL.revokeObjectURL(url), 60000);
}
export function upload(file: File, onProgress: (percent: number) => void) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", base + "/documents/upload");
    xhr.setRequestHeader("Authorization", `Bearer ${token()}`);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable)
        onProgress(Math.round((e.loaded / e.total) * 100));
    };
    xhr.onerror = () => reject(Error("上传连接中断"));
    xhr.onload = () => {
      let body;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        return reject(Error("无法读取上传结果"));
      }
      if (xhr.status === 401) {
        sessionStorage.removeItem("rf-token");
        sessionStorage.removeItem("token");
        window.dispatchEvent(new Event("rf:unauthorized"));
      }
      if (xhr.status >= 400) reject(Error(body.message || "上传失败"));
      else resolve(body.data);
    };
    const data = new FormData();
    data.append("file", file);
    xhr.send(data);
  });
}
