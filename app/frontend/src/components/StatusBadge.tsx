import type { FileStatus } from "../api";

const LABELS: Record<FileStatus, string> = {
  pending: "Checking",
  ready: "Ready",
  rejected: "Rejected",
};

export default function StatusBadge({ status, reason }: { status: FileStatus; reason?: string | null }) {
  return (
    <span className={`badge badge-${status}`} title={reason ?? undefined}>
      {LABELS[status]}
    </span>
  );
}
