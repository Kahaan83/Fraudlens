/** Case statuses in workflow order; `new` means the alert has no case yet. */
export const STATUS_LABELS: Record<string, string> = {
  new: "New",
  investigating: "Investigating",
  investigation_failed: "Investigation failed",
  report_ready: "Report ready",
  str_draft: "STR draft",
  str_signed_off: "STR signed off",
  closed: "Closed",
};
