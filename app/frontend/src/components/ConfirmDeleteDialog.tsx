import { useState } from "react";
import type { VaultFile } from "../api";
import Modal from "./Modal";

interface Props {
  file: VaultFile;
  onCancel: () => void;
  onConfirm: () => Promise<void>;
}

export default function ConfirmDeleteDialog({ file, onCancel, onConfirm }: Props) {
  const [busy, setBusy] = useState(false);
  return (
    <Modal title="Delete file?" onClose={onCancel}>
      <p>
        <strong>{file.name}</strong> and all of its share links will be deleted. This cannot be
        undone.
      </p>
      <div className="modal-actions">
        <button className="btn btn-ghost" onClick={onCancel} autoFocus>
          Cancel
        </button>
        <button
          className="btn btn-danger"
          disabled={busy}
          onClick={async () => {
            setBusy(true);
            await onConfirm();
          }}
        >
          {busy ? "Deleting…" : "Delete"}
        </button>
      </div>
    </Modal>
  );
}
