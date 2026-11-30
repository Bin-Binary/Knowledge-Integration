import React, { useState, useEffect, useRef } from 'react';
import { Send, Square, Plus, Trash2, Settings, Activity, Terminal } from 'lucide-react';
import ReactMarkdown from 'react-markdown';
import { Session, Message, StreamEventPayload } from './types/agent';
import { checkBackendHealth, generateId, streamChatTurn } from './services/agentApi';
import { EventBlock } from './components/EventBlock';

export default function App() {
  const [baseUrl, setBaseUrl] = useState('http://localhost:8000');
  const [isHealthy, setIsHealthy] = useState<boolean | null>(null);
  const [userProfileJson, setUserProfileJson] = useState('{\n  "role": "developer",\n  "lang": "zh-CN"\n}');
  const [showSettings, setShowSettings] = useState(false);

  const [sessions, setSessions] = useState<Session[]>(() => {
    const initialId = generateId('sess');
    return [{ id: initialId, title: '新对话', updatedAt: Date.now(), messages: [] }];
  });
  const [currentSessionId, setCurrentSessionId] = useState<string>(() => sessions[0].id);
  const [input, setInput] = useState('');
  const [isGenerating, setIsGenerating] = useState(false);

  const abortControllerRef = useRef<AbortController | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);

  const currentSession = sessions.find((s) => s.id === currentSessionId) || sessions[0];

  // 定期探活后端 /health
  useEffect(() => {
    const verify = async () => setIsHealthy(await checkBackendHealth(baseUrl));
    verify();
    const timer = setInterval(verify, 15000);
    return () => clearInterval(timer);
  }, [baseUrl]);

  // 自动滚动到底部
  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [currentSession.messages]);

  const createNewSession = () => {
    const newSess: Session = {
      id: generateId('sess'),
      title: '新对话',
      updatedAt: Date.now(),
      messages: [],
    };
    setSessions((prev) => [newSess, ...prev]);
    setCurrentSessionId(newSess.id);
  };

  const handleStop = () => {
    abortControllerRef.current?.abort();
    setIsGenerating(false);
  };

  const handleSend = async () => {
    if (!input.trim() || isGenerating) return;

    let parsedProfile = null;
    if (userProfileJson.trim()) {
      try {
        parsedProfile = JSON.parse(userProfileJson);
      } catch {
        alert('User Profile JSON 格式不正确，请检查侧边栏配置');
        return;
      }
    }

    const userText = input.trim();
    setInput('');
    const traceId = generateId('tr');
    const userMsg: Message = { id: generateId('msg'), role: 'user', content: userText, steps: [] };
    const assistantMsgId = generateId('msg');
    const assistantMsg: Message = {
      id: assistantMsgId,
      role: 'assistant',
      content: '',
      traceId,
      steps: [],
      isStreaming: true,
    };

    // 更新会话消息与标题
    setSessions((prev) =>
      prev.map((s) =>
        s.id === currentSession.id
          ? {
              ...s,
              title: s.messages.length === 0 ? userText.slice(0, 18) : s.title,
              updatedAt: Date.now(),
              messages: [...s.messages, userMsg, assistantMsg],
            }
          : s
      )
    );

    setIsGenerating(true);
    const controller = new AbortController();
    abortControllerRef.current = controller;
    const startTime = performance.now();

    const updateAssistantMsg = (updater: (msg: Message) => Message) => {
      setSessions((prev) =>
        prev.map((s) =>
          s.id === currentSession.id
            ? { ...s, messages: s.messages.map((m) => (m.id === assistantMsgId ? updater(m) : m)) }
            : s
        )
      );
    };

    await streamChatTurn(
      baseUrl,
      { session_id: currentSession.id, user_message: userText, user_profile: parsedProfile },
      traceId,
      controller.signal,
      {
        onEvent: (ev: StreamEventPayload) => {
          // 1. 文本流 Token 追加
          if (ev.event === 'token') {
            const chunk =
              typeof ev.data === 'string'
                ? ev.data
                : ev.data?.content ?? ev.data?.text ?? ev.data?.delta ?? '';
            updateAssistantMsg((m) => ({ ...m, content: m.content + chunk }));
            return;
          }

          // 2. 错误事件处理
          if (ev.event === 'error') {
            const errMsg = ev.data?.message || JSON.stringify(ev.data);
            updateAssistantMsg((m) => ({ ...m, error: errMsg, isStreaming: false }));
            return;
          }

          // 3. 其他结构化事件自动折叠进 steps
          updateAssistantMsg((m) => ({
            ...m,
            steps: [
              ...m.steps,
              {
                id: generateId('step'),
                type: ev.event,
                title: `节点事件: ${ev.event}`,
                content: ev.data,
                status: 'success',
                timestamp: Date.now(),
              },
            ],
          }));
        },
        onError: (err) => {
          updateAssistantMsg((m) => ({ ...m, error: err, isStreaming: false }));
          setIsGenerating(false);
        },
        onComplete: () => {
          const latencyMs = Math.round(performance.now() - startTime);
          updateAssistantMsg((m) => ({ ...m, isStreaming: false, latencyMs }));
          setIsGenerating(false);
        },
      }
    );
  };
  return (
    <div className="flex h-screen bg-slate-50 text-slate-800 font-sans">
      {/* 左侧边栏 */}
      <aside className="w-72 bg-slate-900 text-slate-200 flex flex-col border-r border-slate-800">
        <div className="p-4 border-b border-slate-800 flex items-center justify-between">
          <div className="flex items-center gap-2 font-semibold text-white">
            <Terminal className="w-5 h-5 text-blue-400" />
            <span>Agent Console</span>
          </div>
          <button
            onClick={createNewSession}
            className="p-1.5 bg-blue-600 hover:bg-blue-500 text-white rounded-md transition"
            title="新建会话"
          >
            <Plus className="w-4 h-4" />
          </button>
        </div>

        {/* 会话列表 */}
        <div className="flex-1 overflow-y-auto p-2 space-y-1">
          {sessions.map((s) => (
            <div
              key={s.id}
              onClick={() => setCurrentSessionId(s.id)}
              className={`group flex items-center justify-between px-3 py-2.5 rounded-lg cursor-pointer text-sm ${
                s.id === currentSession.id ? 'bg-slate-800 text-white' : 'text-slate-400 hover:bg-slate-800/50'
              }`}
            >
              <span className="truncate">{s.title}</span>
              {sessions.length > 1 && (
                <button
                  onClick={(e) => {
                    e.stopPropagation();
                    const remaining = sessions.filter((item) => item.id !== s.id);
                    setSessions(remaining);
                    if (s.id === currentSession.id) {
                      setCurrentSessionId(remaining[0].id);
                    }
                  }}
                  className="opacity-0 group-hover:opacity-100 hover:text-red-400"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          ))}
        </div>

        {/* 底部配置与健康状态 */}
        <div className="p-3 border-t border-slate-800 bg-slate-950/50 text-xs space-y-2">
          <div className="flex items-center justify-between">
            <span className="flex items-center gap-1.5 text-slate-400">
              <Activity className="w-3.5 h-3.5" />
              服务状态:
            </span>
            <span className={`font-medium ${isHealthy ? 'text-emerald-400' : 'text-rose-400'}`}>
              {isHealthy === null ? '检测中...' : isHealthy ? '● Healthy' : '● Offline'}
            </span>
          </div>

          <button
            onClick={() => setShowSettings(!showSettings)}
            className="w-full flex items-center justify-center gap-1.5 py-1.5 bg-slate-800 hover:bg-slate-700 rounded text-slate-300"
          >
            <Settings className="w-3.5 h-3.5" />
            <span>{showSettings ? '收起调试参数' : '接口与 Profile 配置'}</span>
          </button>

          {showSettings && (
            <div className="space-y-2 pt-2">
              <div>
                <label className="block text-slate-400 mb-1">Backend URL</label>
                <input
                  value={baseUrl}
                  onChange={(e) => setBaseUrl(e.target.value)}
                  className="w-full px-2 py-1 bg-slate-900 border border-slate-700 rounded text-slate-200"
                />
              </div>
              <div>
                <label className="block text-slate-400 mb-1">User Profile (JSON)</label>
                <textarea
                  rows={4}
                  value={userProfileJson}
                  onChange={(e) => setUserProfileJson(e.target.value)}
                  className="w-full p-2 bg-slate-900 border border-slate-700 rounded font-mono text-[11px] text-slate-200"
                />
              </div>
            </div>
          )}
        </div>
      </aside>

      {/* 右侧主对话区 */}
      <main className="flex-1 flex flex-col h-full">
        {/* 顶部栏 */}
        <header className="h-14 bg-white border-b border-slate-200 px-6 flex items-center justify-between text-xs text-slate-500">
          <div>
            Session ID: <code className="bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">{currentSession.id}</code>
          </div>
          <div>Protocol: SSE Stream (/v1/agent/chat/stream)</div>
        </header>

        {/* 消息滚动列表 */}
        <div className="flex-1 overflow-y-auto p-6 space-y-6">
          {currentSession.messages.length === 0 && (
            <div className="h-full flex flex-col items-center justify-center text-slate-400 text-sm">
              <p>发送消息以测试你的 FastAPI Agent 服务</p>
              <p className="text-xs mt-1">支持实时流式响应、Trace ID 追踪与中间状态折叠</p>
            </div>
          )}

          {currentSession.messages.map((msg) => (
            <div key={msg.id} className={`flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div
                className={`max-w-3xl rounded-2xl px-4 py-3 shadow-sm ${
                  msg.role === 'user'
                    ? 'bg-blue-600 text-white'
                    : 'bg-white border border-slate-200 text-slate-800 w-full'
                }`}
              >
                {/* Agent 中间事件步骤（思考/路由/工具） */}
                {msg.steps.length > 0 && (
                  <div className="mb-3">
                    {msg.steps.map((step) => (
                      <EventBlock key={step.id} step={step} />
                    ))}
                  </div>
                )}

                {/* 正文 Markdown 渲染（支持艺术画作画框预览与点击放大） */}
                {msg.content && (
                  <div className="prose prose-sm max-w-none prose-slate">
                    <ReactMarkdown
                      components={{
                        img: ({ src, alt }) => {
                          const resolvedSrc =
                            src && src.startsWith('/')
                              ? `${baseUrl.replace(/\/$/, '')}${src}`
                              : src;
                          return (
                            <div className="my-3 overflow-hidden rounded-xl border border-slate-200 bg-slate-50 shadow-sm">
                              <img
                                src={resolvedSrc}
                                alt={alt || 'Procedural Art'}
                                loading="lazy"
                                onClick={() => resolvedSrc && window.open(resolvedSrc, '_blank')}
                                className="max-h-[440px] w-auto max-w-full mx-auto cursor-zoom-in object-contain transition-transform duration-300 hover:scale-[1.01]"
                              />
                              <div className="px-3 py-1.5 bg-white border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-500">
                                <span>🖼️ {alt || '程序化物理渲染作品'}</span>
                                <span className="text-blue-600">点击新窗口查看原图</span>
                              </div>
                            </div>
                          );
                        },
                      }}
                    >
                      {msg.content}
                    </ReactMarkdown>
                  </div>
                )}

                {/* 错误提示 */}
                {msg.error && (
                  <div className="mt-2 p-2.5 bg-red-50 border border-red-200 rounded-lg text-red-600 text-xs">
                    错误: {msg.error}
                  </div>
                )}

                {/* 底部可观测性元数据 */}
                {msg.role === 'assistant' && (
                  <div className="mt-2 pt-2 border-t border-slate-100 flex items-center justify-between text-[11px] text-slate-400">
                    <span>Trace: {msg.traceId}</span>
                    <span>{msg.isStreaming ? '生成中...' : msg.latencyMs ? `耗时 ${msg.latencyMs}ms` : ''}</span>
                  </div>
                )}
              </div>
            </div>
          ))}
          <div ref={messagesEndRef} />
        </div>

        {/* 输入框 */}
        <div className="p-4 bg-white border-t border-slate-200">
          <div className="max-w-4xl mx-auto flex gap-3">
            <textarea
              rows={1}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSend();
                }
              }}
              placeholder="输入消息 (Enter 发送，Shift + Enter 换行)..."
              className="flex-1 resize-none border border-slate-300 rounded-xl px-4 py-3 text-sm focus:outline-none focus:border-blue-500"
            />
            {isGenerating ? (
              <button
                onClick={handleStop}
                className="px-4 py-2 bg-rose-600 hover:bg-rose-500 text-white rounded-xl flex items-center gap-1.5 text-sm font-medium"
              >
                <Square className="w-4 h-4" />
                停止
              </button>
            ) : (
              <button
                onClick={handleSend}
                disabled={!input.trim()}
                className="px-5 py-2 bg-blue-600 hover:bg-blue-500 disabled:bg-slate-300 text-white rounded-xl flex items-center gap-1.5 text-sm font-medium transition"
              >
                <Send className="w-4 h-4" />
                发送
              </button>
            )}
          </div>
        </div>
      </main>
    </div>
  );
}
