import type { VaultFile } from "../api";
import { formatBytes, formatDate, typeLabel } from "../format";
import StatusBadge from "./StatusBadge";

interface Props {
  files: VaultFile[];
  onShare: (file: VaultFile) => void;
  onDelete: (file: VaultFile) => void;
}

export default function FileTable({ files, onShare, onDelete }: Props) {
  if (files.length === 0) {
    return <p className="empty muted">No files yet. Upload one to get started.</p>;
  }
  return (
    <table className="files">
      <thead>
        <tr>
          <th scope="col">Name</th>
          <th scope="col">Size</th>
          <th scope="col">Type</th>
          <th scope="col">Status</th>
          <th scope="col">Uploaded</th>
          <th scope="col">Downloads</th>
          <th scope="col">
            <span className="visually-hidden">Actions</span>
          </th>
        </tr>
      </thead>
      <tbody>
        {files.map((file) => (
          <tr key={file.id}>
            <td data-label="Name" className="file-name">
              {file.name}
            </td>
            <td data-label="Size">{formatBytes(file.size)}</td>
            <td data-label="Type">{typeLabel(file.content_type)}</td>
            <td data-label="Status">
              <StatusBadge status={file.status} reason={file.reject_reason} />
              {file.status === "rejected" && file.reject_reason && (
                <span className="muted small block">{file.reject_reason}</span>
              )}
            </td>
            <td data-label="Uploaded">{formatDate(file.created_at)}</td>
            <td data-label="Downloads">{file.download_count}</td>
            <td className="actions">
              <button
                className="btn btn-small"
                onClick={() => onShare(file)}
                disabled={file.status !== "ready"}
                aria-label={`Share ${file.name}`}
              >
                Share
              </button>
              <button
                className="btn btn-small btn-danger"
                onClick={() => onDelete(file)}
                aria-label={`Delete ${file.name}`}
              >
                Delete
              </button>
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
