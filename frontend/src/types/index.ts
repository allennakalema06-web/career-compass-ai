export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  created_at?: string;
  tool_calls?: ToolCall[];
  feedback?: "like" | "dislike";
  editing?: boolean;
  streaming?: boolean;
  demo_mode?: boolean;
}

export interface Conversation {
  id: string;
  title: string;
  updated_at: string;
  conversation_type?: "conversation" | "roadmap";
}

export interface ToolCall {
  tool_name?: string;
  arguments?: Record<string, unknown>;
  result?: Record<string, unknown>;
  status?: string;
  error?: string;
}

export interface ChatResponse {
  response: string;
  conversation_id: string;
  workflow_id: string;
  status: "completed" | "approval_pending" | "approved" | "rejected";
  tool_calls: ToolCall[];
  approval_required: boolean;
  approval_payload: Record<string, unknown> | null;
}

export interface ApproveRequest {
  conversation_id: string;
  workflow_id: string;
  decision: "approve" | "reject" | "revise";
  revision_notes?: string;
}

export interface TokenUsage {
  total_calls: number;
  total_input_tokens: number;
  total_output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
}

export interface DashboardStats {
  conversations: number;
  job_analyses: number;
  roadmaps: number;
}

export interface StreamEvent {
  type: string;
  status?: "completed" | "approval_pending" | "error";
  content?: string;
  conversation_id?: string;
  workflow_id?: string;
  error?: string;
  approval_required?: boolean;
  approval_payload?: Record<string, unknown> | null;
  tool_calls?: ToolCall[];
  done?: boolean;
}

export interface Theme {
  mode: "light" | "dark";
}

export interface UserSettings {
  default_model: string;
  temperature: number;
  max_tokens: number;
}
