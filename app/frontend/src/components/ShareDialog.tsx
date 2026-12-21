import { useState } from "react";
import type { Api, NotificationStatus, ShareLink, VaultFile } from "../api";
import { formatDate } from "../format";
import Modal from "./Modal";

interface Props {
  api: Api;
  file: VaultFile;
  onClose: () => void;
  onError: (error: unknown) => void;
}

const EXPIRY_OPTIONS = [
  { hours: 1, label: "1 hour" },
  { hours: 24, label: "24 hours" },
  { hours: 72, label: "3 days" },
  { hours: 168, label: "7 days" },
];

const NOTIFICATION_TEXT: Record<NotificationStatus, string | null> = {
  active: "You get an email each time it is used.",
  pending_confirmation:
    "Check your email and click Confirm subscription in the message from AWS to get an email each time it is used.",
  unavailable: null,
};

export default function ShareDialog({ api, file, onClose, onError }: Props) {
  const [hours, setHours] = useState(24);
  const [link, setLink] = useState<ShareLink | null>(null);
  const [busy, setBusy] = useState(false);
  const [copied, setCopied] = useState(false);

  async function create() {
    setBusy(true);
    try {
      setLink(await api.share(file.id, hours));
    } catch (err) {
      onError(err);
      onClose();
    } finally {
      setBusy(false);
    }
  }

  async function copy() {
    if (!link) return;
    try {
      await navigator.clipboard.writeText(link.url);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      // Clipboard can be blocked; the text field is selectable as a fallback.
    }
  }

  return (
    <Modal title={`Share “${file.name}”`} onClose={onClose}>
      {link ? (
        <div className="stack">
          <label className="field">
            <span>Anyone with this link can download the file</span>
            <div className="copy-row">
              <input readOnly value={link.url} onFocus={(e) => e.target.select()} />
              <button className="btn btn-primary" onClick={() => void copy()}>
                {copied ? "Copied!" : "Copy link"}
              </button>
            </div>
          </label>
          <p className="muted">
            Expires <strong>{formatDate(link.expires_at)}</strong>.
            {NOTIFICATION_TEXT[link.notifications] && ` ${NOTIFICATION_TEXT[link.notifications]}`}
          </p>
          <div className="modal-actions">
            <button className="btn" onClick={onClose}>
              Done
            </button>
          </div>
        </div>
      ) : (
        <div className="stack">
          <label className="field">
            <span>Link expires after</span>
            <select value={hours} onChange={(e) => setHours(Number(e.target.value))}>
              {EXPIRY_OPTIONS.map((option) => (
                <option key={option.hours} value={option.hours}>
                  {option.label}
                </option>
              ))}
            </select>
          </label>
          <div className="modal-actions">
            <button className="btn btn-ghost" onClick={onClose}>
              Cancel
            </button>
            <button className="btn btn-primary" onClick={() => void create()} disabled={busy}>
              {busy ? "Creating…" : "Create link"}
            </button>
          </div>
        </div>
      )}
    </Modal>
  );
}
