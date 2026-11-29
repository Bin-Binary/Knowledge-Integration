import { describe, it, expect, vi } from 'vitest';
import { streamChatTurn } from './agentApi';
import { StreamEventPayload } from '../types/agent';

describe('agentApi SSE Stream Parser', () => {
  it('应该正确解析分块到达的 SSE 事件流并组装完整内容', async () => {
    const receivedEvents: StreamEventPayload[] = [];
    const encoder = new TextEncoder();

    // 模拟网络分包（故意将一条完整的 SSE 消息拆成两半发送）
    const mockStream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode('event: intent\ndata: {"event":"intent","data":{"name":"chat"}}\n\n'));
        controller.enqueue(encoder.encode('event: token\ndata: {"event":"to'));
        controller.enqueue(encoder.encode('ken","data":"你好世界"}\n\n'));
        controller.close();
      },
    });

    // 使用 vi.stubGlobal 替代 global.fetch，兼容浏览器与 Node TS 类型
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue({
        ok: true,
        body: mockStream,
      })
    );

    let completed = false;
    await streamChatTurn(
      'http://localhost:8000',
      { session_id: 'sess_1', user_message: 'hi' },
      'tr_123',
      new AbortController().signal,
      {
        onEvent: (ev) => receivedEvents.push(ev),
        onError: (err) => {
          throw new Error(err);
        },
        onComplete: () => {
          completed = true;
        },
      }
    );

    expect(completed).toBe(true);
    expect(receivedEvents).toHaveLength(2);
    expect(receivedEvents).toEqual({ event: 'intent', data: { name: 'chat' } });
    expect(receivedEvents).toEqual({ event: 'token', data: '你好世界' });
  });
});
