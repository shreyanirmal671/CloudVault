import { useRef, useState, type DragEvent } from "react";
import type { Api } from "../api";
import { formatBytes } from "../format";

interface Props {
  api: Api;
  onUploaded: (name: string) => Promise<void>;
  onError: (error: unknown) => void;
}

export default function UploadPanel({ api, onUploaded, onError }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [current, setCurrent] = useState<{ name: string; size: number; progress: number } | null>(null);
  const [dragging, setDragging] = useState(false);

  async function upload(file: File) {
    setCurrent({ name: file.name, size: file.size, progress: 0 });
    try {
      await api.upload(file, (progress) =>
        setCurrent((c) => (c ? { ...c, progress } : c)),
      );
      await onUploaded(file.name);
    } catch (err) {
      onError(err);
    } finally {
      setCurrent(null);
      if (input.current) input.current.value = "";
    }
  }

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    const file = event.dataTransfer.files[0];
    if (file && !current) void upload(file);
  }

  const percent = current ? Math.round(current.progress * 100) : 0;

  return (
    <section className="card" aria-labelledby="upload-heading">
      <h2 id="upload-heading">Upload a file</h2>
      <div
        className={`dropzone${dragging ? " dropzone-active" : ""}`}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={onDrop}
      >
        {current ? (
          <div className="upload-progress">
            <label htmlFor="upload-progress">
              Uploading <strong>{current.name}</strong> ({formatBytes(current.size)}) · {percent}%
            </label>
            <progress id="upload-progress" max={100} value={percent} />
          </div>
        ) : (
          <>
            <p>Drag a file here, or</p>
            <button className="btn btn-primary" onClick={() => input.current?.click()}>
              Choose a file
            </button>
            <p className="muted small">PDF, PNG, JPEG, text, ZIP or Word · up to 25 MB</p>
          </>
        )}
        <input
          ref={input}
          type="file"
          className="visually-hidden"
          aria-label="Choose a file to upload"
          accept=".pdf,.png,.jpg,.jpeg,.txt,.zip,.docx"
          onChange={(e) => {
            const file = e.target.files?.[0];
            if (file) void upload(file);
          }}
        />
      </div>
    </section>
  );
}
