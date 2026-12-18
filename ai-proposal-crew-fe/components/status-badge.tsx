import { CheckCircle2, CircleAlert, CircleDashed, Clock3, LoaderCircle } from "lucide-react";
import { ProposalStatus } from "@/lib/types";

export const statusLabels: Record<ProposalStatus, string> = {
  draft: "Bản nháp",
  queued: "Đang chờ",
  running: "Đang xử lý",
  completed: "Hoàn tất",
  failed: "Có lỗi",
};

const icons = {
  draft: CircleDashed,
  queued: Clock3,
  running: LoaderCircle,
  completed: CheckCircle2,
  failed: CircleAlert,
} satisfies Record<ProposalStatus, unknown>;

export function StatusBadge({ status }: { status: ProposalStatus }) {
  const Icon = icons[status] ?? Clock3;
  return <span className={`status-badge ${status}`}><Icon size={13} aria-hidden className={status === "running" ? "spin" : ""}/>{statusLabels[status] ?? status}</span>;
}
