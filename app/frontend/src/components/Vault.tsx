import { useCallback, useEffect, useMemo, useState } from "react";
import { Api, ApiError, type VaultFile } from "../api";
import { SessionExpiredError, type Session } from "../auth";
import { errorMessage } from "../format";
import ConfirmDeleteDialog from "./ConfirmDeleteDialog";
import FileTable from "./FileTable";
import Logo from "./Logo";
import ShareDialog from "./ShareDialog";
import UploadPanel from "./UploadPanel";

interface Props {
  apiBaseUrl: string;
  session: Session;
  onSignOut: () => Promise<void>;
  onSessionExpired: (message: string) => void;
}

const POLL_MS = 3000;
const POLL_WINDOW_MS = 5 * 60 * 1000; // stop polling for uploads that never finished

export default function Vault({ apiBaseUrl, session, onSignOut, onSessionExpired }: Props) {
  const api = useMemo(() => new Api(apiBaseUrl, session), [apiBaseUrl, session]);
  const [files, setFiles] = useState<VaultFile[] | null>(null);
  const [error, setError] = useState<string>();
  const [notice, setNotice] = useState<string>();
  const [sharing, setSharing] = useState<VaultFile | null>(null);
  const [deleting, setDeleting] = useState<VaultFile | null>(null);

  const handleError = useCallback(
    (err: unknown) => {
      if (err instanceof SessionExpiredError || (err instanceof ApiError && err.status === 401)) {
        onSessionExpired("Your session has expired. Please sign in again.");
        return;
      }
      setError(errorMessage(err));
    },
    [onSessionExpired],
  );

  const refresh = useCallback(async () => {
    try {
      setFiles(await api.listFiles());
      setError(undefined);
    } catch (err) {
      handleError(err);
    }
  }, [api, handleError]);

  useEffect(() => {
    // Load once on mount; refresh() only sets state after the request finishes.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    void refresh();
  }, [refresh]);

  // On AWS the worker checks uploads in the background: poll while any file is still pending.
  useEffect(() => {
    const now = Date.now();
    const hasRecentPending = (files ?? []).some(
      (f) => f.status === "pending" && now - new Date(f.created_at).getTime() < POLL_WINDOW_MS,
    );
    if (!hasRecentPending) return;
    const timer = window.setTimeout(() => void refresh(), POLL_MS);
    return () => window.clearTimeout(timer);
  }, [files, refresh]);

  async function confirmDelete(file: VaultFile) {
    try {
      await api.deleteFile(file.id);
      setNotice(`Deleted ${file.name}`);
      await refresh();
    } catch (err) {
      handleError(err);
    } finally {
      setDeleting(null);
    }
  }

  return (
    <>
      <header className="topbar">
        <Logo />
        <div className="topbar-user">
          <span className="muted" title="Signed in as">
            {session.label}
          </span>
          <button className="btn btn-ghost" onClick={() => void onSignOut()}>
            Sign out
          </button>
        </div>
      </header>

      <main id="main" className="container stack-lg">
        <UploadPanel
          api={api}
          onUploaded={async (name) => {
            setNotice(`Uploaded ${name}`);
            await refresh();
          }}
          onError={handleError}
        />

        <div aria-live="polite">
          {error && (
            <p className="alert alert-error" role="alert">
              {error}
            </p>
          )}
          {notice && !error && (
            <p className="alert alert-success">
              {notice}
              <button className="link" onClick={() => setNotice(undefined)} aria-label="Dismiss">
                ×
              </button>
            </p>
          )}
        </div>

        <section className="card" aria-labelledby="files-heading">
          <div className="section-head">
            <h2 id="files-heading">Your files</h2>
            <button className="btn btn-ghost" onClick={() => void refresh()}>
              Refresh
            </button>
          </div>
          {files === null ? (
            <p className="muted" role="status">
              Loading files…
            </p>
          ) : (
            <FileTable files={files} onShare={setSharing} onDelete={setDeleting} />
          )}
        </section>
      </main>

      {sharing && (
        <ShareDialog api={api} file={sharing} onClose={() => setSharing(null)} onError={handleError} />
      )}
      {deleting && (
        <ConfirmDeleteDialog
          file={deleting}
          onCancel={() => setDeleting(null)}
          onConfirm={() => confirmDelete(deleting)}
        />
      )}
    </>
  );
}
