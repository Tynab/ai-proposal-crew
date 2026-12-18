/** File name for a downloaded proposal, keeping Vietnamese titles readable (Đề xuất CRM -> de-xuat-crm.md). */
export function markdownFileName(title: string): string {
  const slug = title
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/đ/g, "d")
    .replace(/Đ/g, "D")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 80)
    .replace(/-+$/g, "");
  return `${slug || "proposal"}.md`;
}

export function isActive(status: string): boolean {
  return status === "queued" || status === "running";
}
