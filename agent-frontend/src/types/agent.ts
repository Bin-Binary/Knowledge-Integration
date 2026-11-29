export interface ChatTurnRequest {
  session_id: string;
  user_message: string;
  user_profile?: Record<string, any> | null;
}

// 对齐后端 StreamEvent: event: {ev.event}\ndata: {ev.model_dump_json()}
export interface StreamEventPayload {
  event: 'token' | 'thought' | 'tool_start' | 'tool_end' | 'intent' | 'route' | 'done' | 'error' | string;
  data: any;
}

export interface AgentStep {
  id: string;
  type: string;
  title: string;
  content: any;
  status: 'running' | 'success' | 'error';
  timestamp: number;
}

export interface Message {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  traceId?: string;
  latencyMs?: number;
  steps: AgentStep[]; // 存储思考链、工具调用、意图识别等中间事件
  isStreaming?: boolean;
  error?: string;
}

export interface Session {
  id: string;
  title: string;
  updatedAt: number;
  messages: Message[];
}
