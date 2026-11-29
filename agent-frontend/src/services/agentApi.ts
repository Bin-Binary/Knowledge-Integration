import { ChatTurnRequest, StreamEventPayload } from '../types/agent';

export function generateId(prefix = 'id'): string {
  return `${prefix}_${Math.random().toString(36).substring(2, 10)}${Date.now().toString(36)}`;
}

export async function checkBackendHealth(baseUrl: string): Promise<boolean> {
  try {
    const res = await fetch(`${baseUrl.replace(/\/$/, '')}/health`);
    if (!res.ok) return false;
    const data = await res.json();
    return data.status === 'healthy';
  } catch {
    return false;
  }
}

interface StreamCallbacks {
  onEvent: (event: StreamEventPayload) => void;
  onError: (err: string) => void;
  onComplete: () => void;
}

export async function streamChatTurn(
  baseUrl: string,
  payload: ChatTurnRequest,
  traceId: string,
  signal: AbortSignal,
  callbacks: StreamCallbacks
) {
  const url = `${baseUrl.replace(/\/$/, '')}/v1/agent/chat/stream`;

  try {
    const response = await fetch(url, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        'X-Trace-Id': traceId,
        'X-Session-Id': payload.session_id,
      },
      body: JSON.stringify(payload),
      signal,
    });

    if (!response.ok) {
      const errText = await response.text();
      throw new Error(`HTTP ${response.status}: ${errText}`);
    }

    if (!response.body) throw new Error('ReadableStream not supported');

    const reader = response.body.getReader();
    const decoder = new TextDecoder('utf-8');
    let buffer = '';

    while (true) {
      const { value, done } = await reader.read();
      if (done) break;

      buffer += decoder.decode(value, { stream: true });
      const blocks = buffer.split('\n\n');
      buffer = blocks.pop() || ''; // 保留未完整接收的半截数据块

      for (const block of blocks) {
        if (!block.trim()) continue;
        const lines = block.split('\n');
        let eventName = 'message';
        let dataStr = '';

        for (const line of lines) {
          if (line.startsWith('event:')) {
            eventName = line.slice(6).trim();
          } else if (line.startsWith('data:')) {
            dataStr += line.slice(5).trim();
          }
        }

        if (dataStr) {
          try {
            const parsed = JSON.parse(dataStr);
            // 兼容后端返回 { event: "...", data: ... } 的结构
            callbacks.onEvent({
              event: parsed.event || eventName,
              data: parsed.data !== undefined ? parsed.data : parsed,
            });
          } catch {
            callbacks.onEvent({ event: eventName, data: dataStr });
          }
        }
      }
    }
    callbacks.onComplete();
  } catch (err: any) {
    if (err.name === 'AbortError') {
      callbacks.onComplete();
    } else {
      callbacks.onError(err.message || '流式连接异常');
    }
  }
}
