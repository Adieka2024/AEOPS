export interface ApprovalPayload {
  type: "approval_required";
  action_id: string;
  kind: "execute" | "revert";
  plugin: string;
  description: string;
  diff_or_command: string;
  reason: string;
  risk_level: "low" | "medium" | "high";
  revertible: boolean;
  resources: string[];
  expires_at?: string | null;
}
export interface FollowupPayload {
  type: "followup_required";
  plugin: string;
  question: string;
}
export type Pending = ApprovalPayload | FollowupPayload | null;

export interface SessionSummary {
  thread_id: string;
  mode: string;
  status: string;
  created_at: string;
}
export interface SessionDetail {
  session: SessionSummary & { expires_at: string };
  actions: { action_id: string; plugin: string; description: string; status: string }[];
  pending_interrupt: (Omit<ApprovalPayload, "type"> & { type: string }) | FollowupPayload | null;
  pending_interrupts?: (ApprovalPayload | FollowupPayload)[];
}
export interface PluginInfo {
  name: string;
  version: string;
  keywords: string[];
  required_credentials: string[];
  permissions_requested: string[];
  enabled: boolean;
  credentials_set: string[];
}
export interface AuditRow {
  log_id: number;
  event: string;
  action_id: string | null;
  detail: Record<string, unknown>;
  ts: string;
}
export interface WsEvent {
  seq: number;
  type: string;
  thread_id: string;
  ts: string;
  data: Record<string, unknown>;
}
