// Typed client for the CloudVault API.

import type { Session } from "./auth";

export type FileStatus = "pending" | "ready" | "rejected";

export interface VaultFile {
  id: string;
  name: string;
  size: number;
  content_type: string;
  status: FileStatus;
  created_at: string;
  download_count: number;
  reject_reason: string | null;
}

export interface UploadInstructions {
  url: string;
  method: "POST";
  fields: Record<string, string>;
  /** "api": send to this API with auth headers. "s3": send to S3 with no auth header. */
  target: "api" | "s3";
}

export type NotificationStatus = "active" | "pending_confirmation" | "unavailable";

export interface ShareLink {
  token: string;
  url: string;
  expires_at: string;
  /** Whether the owner gets an email when the link is used. */
  notifications: NotificationStatus;
}

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
  ) {
    super(message);
  }
}

// Browsers sometimes leave File.type empty; fall back to the extension.
const TYPES_BY_EXTENSION: Record<string, string> = {
  pdf: "application/pdf",
  png: "image/png",
  jpg: "image/jpeg",
  jpeg: "image/jpeg",
  txt: "text/plain",
  zip: "application/zip",
  docx: "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
};

export function guessContentType(file: File): string {
  if (file.type) return file.type;
  const extension = file.name.split(".").pop()?.toLowerCase() ?? "";
  return TYPES_BY_EXTENSION[extension] ?? "application/octet-stream";
}

async function errorFrom(response: Response): Promise<ApiError> {
  let message = `Request failed (HTTP ${response.status})`;
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body.detail === "string") message = body.detail;
    else if (Array.isArray(body.detail)) message = "Invalid request";
  } catch {
    // not JSON; keep the generic message
  }
  return new ApiError(message, response.status);
}

export class Api {
  constructor(
    private readonly baseUrl: string,
    private readonly session: Session,
  ) {}

  private async request<T>(path: string, init: RequestInit = {}): Promise<T> {
    const headers = new Headers(init.headers);
    for (const [name, value] of Object.entries(await this.session.authHeaders())) {
      headers.set(name, value);
    }
    if (init.body) headers.set("Content-Type", "application/json");
    const response = await fetch(`${this.baseUrl}${path}`, { ...init, headers });
    if (!response.ok) throw await errorFrom(response);
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  async listFiles(): Promise<VaultFile[]> {
    return (await this.request<{ files: VaultFile[] }>("/api/files")).files;
  }

  deleteFile(id: string): Promise<void> {
    return this.request(`/api/files/${id}`, { method: "DELETE" });
  }

  share(id: string, ttlHours: number): Promise<ShareLink> {
    return this.request(`/api/files/${id}/share`, {
      method: "POST",
      body: JSON.stringify({ ttl_hours: ttlHours }),
    });
  }

  /** Register the file, then send its bytes to wherever the API says (this API or S3). */
  async upload(file: File, onProgress: (fraction: number) => void): Promise<string> {
    const created = await this.request<{ file_id: string; upload: UploadInstructions }>(
      "/api/files",
      {
        method: "POST",
        body: JSON.stringify({
          filename: file.name,
          content_type: guessContentType(file),
          size: file.size,
        }),
      },
    );
    const headers = created.upload.target === "api" ? await this.session.authHeaders() : {};
    await sendForm(created.upload, file, headers, onProgress);
    return created.file_id;
  }
}

/** multipart/form-data POST with upload progress (fetch has no upload progress events). */
function sendForm(
  upload: UploadInstructions,
  file: File,
  headers: Record<string, string>,
  onProgress: (fraction: number) => void,
): Promise<void> {
  return new Promise((resolve, reject) => {
    const form = new FormData();
    for (const [name, value] of Object.entries(upload.fields)) form.append(name, value);
    form.append("file", file, file.name); // S3 requires the file to be the last field

    const xhr = new XMLHttpRequest();
    xhr.open(upload.method, upload.url);
    for (const [name, value] of Object.entries(headers)) xhr.setRequestHeader(name, value);
    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable) onProgress(event.loaded / event.total);
    };
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        onProgress(1);
        resolve();
        return;
      }
      let message = `Upload failed (HTTP ${xhr.status})`;
      try {
        const body = JSON.parse(xhr.responseText) as { detail?: unknown };
        if (typeof body.detail === "string") message = body.detail;
      } catch {
        // S3 answers with XML; keep the generic message
      }
      reject(new ApiError(message, xhr.status));
    };
    xhr.onerror = () => reject(new ApiError("Network error during upload", 0));
    xhr.send(form);
  });
}
