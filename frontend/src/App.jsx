import React, { useEffect, useRef, useState } from 'react';
import {
  Bot,
  Plus,
  MessageSquare,
  Trash2,
  Send,
  PanelRightClose,
  PanelRightOpen,
  Sparkles,
  BookOpen,
  Package,
  Ticket,
  Mail,
  AlertCircle,
  Cpu,
  Database,
} from 'lucide-react';
import { api, streamChat } from './api';
import ChatMessage from './components/ChatMessage';
import InspectorPanel from './components/InspectorPanel';

const DEMO_PROMPTS = [
  {
    tag: '企业制度 RAG',
    icon: BookOpen,
    color: 'text-indigo-600 bg-indigo-50',
    title: '年假与差旅报销标准',
    prompt: '我在公司工作3年了，今年一共有几天年假？如果去上海出差，住宿上限和每日餐补分别是多少？报销多久打款？',
  },
  {
    tag: '产品技术支持 RAG',
    icon: Cpu,
    color: 'text-sky-600 bg-sky-50',
    title: 'SmartHub Pro 红灯快闪排查',
    prompt: '我的 SmartHub Pro 指示灯一直在红色快闪，是什么原因？应该怎么排查？',
  },
  {
    tag: '全链路工具调用',
    icon: Ticket,
    color: 'text-amber-700 bg-amber-50',
    title: '查订单 → 建换新工单 → 发指引邮件',
    prompt: '帮我查一下订单 ORD-20261125-001，客户的 SmartHub Pro 红灯快闪且更换原装电源后依然无法启动。请按售后 SOP 判断是否符合免费换新，帮我提交对应优先级的售后工单，并给客户邮箱发送一封包含退换货寄回地址的确认邮件。',
  },
  {
    tag: 'P0 紧急客诉闭环',
    icon: Mail,
    color: 'text-emerald-700 bg-emerald-50',
    title: '企业客户网关宕机紧急受理',
    prompt: '我是华东智造工厂的李娜（订单 ORD-20261118-002），车间里两台 CloudEdge X1 突然宕机影响产线运行，请立刻按最高优先级建工单并给我发正式受理回执邮件！',
  },
];

function createUuid() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `sess-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
}

export default function App() {
  const [health, setHealth] = useState(null);
  const [sessions, setSessions] = useState([]);
  const [activeSessionId, setActiveSessionId] = useState(() => createUuid());
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [isStreaming, setIsStreaming] = useState(false);
  const [errorMsg, setErrorMsg] = useState('');

  const [showInspector, setShowInspector] = useState(true);
  const [inspectorTab, setInspectorTab] = useState('kb');
  const [kbDocs, setKbDocs] = useState([]);
  const [kbIndex, setKbIndex] = useState(null);
  const [orders, setOrders] = useState([]);
  const [tickets, setTickets] = useState([]);
  const [emails, setEmails] = useState([]);

  const bottomRef = useRef(null);
  const abortRef = useRef(null);

  const refreshAll = async () => {
    try {
      const [h, s, kb, o, t, e] = await Promise.all([
        api.health(),
        api.listSessions(),
        api.listKbDocs(),
        api.listOrders(),
        api.listTickets(),
        api.listEmails(),
      ]);
      setHealth(h);
      setSessions(s.sessions || []);
      setKbDocs(kb.docs || []);
      setKbIndex(kb.index || null);
      setOrders(o.orders || []);
      setTickets(t.tickets || []);
      setEmails(e.emails || []);
      setErrorMsg('');
    } catch (err) {
      setErrorMsg(`无法连接 Flask 后端 API（http://127.0.0.1:5000）：${err.message}`);
    }
  };

  useEffect(() => {
    refreshAll();
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleSelectSession = async (sessionId) => {
    if (isStreaming) return;
    setActiveSessionId(sessionId);
    try {
      const res = await api.getSessionMessages(sessionId);
      setMessages(res.messages || []);
    } catch (err) {
      setErrorMsg(err.message);
    }
  };

  const handleNewSession = () => {
    if (isStreaming) return;
    setActiveSessionId(createUuid());
    setMessages([]);
    setInput('');
  };

  const handleDeleteSession = async (e, sessionId) => {
    e.stopPropagation();
    if (isStreaming) return;
    await api.deleteSession(sessionId);
    if (sessionId === activeSessionId) {
      setActiveSessionId(createUuid());
      setMessages([]);
    }
    await refreshAll();
  };

  const handleSend = async (overrideText) => {
    const text = (overrideText ?? input).trim();
    if (!text || isStreaming) return;

    setErrorMsg('');
    setInput('');
    setIsStreaming(true);

    const userMsg = {
      id: `local-u-${Date.now()}`,
      role: 'user',
      content: text,
      tool_calls: [],
      sources: [],
    };
    const assistantTempId = `local-a-${Date.now()}`;
    const assistantPlaceholder = {
      id: assistantTempId,
      role: 'assistant',
      content: '',
      tool_calls: [],
      sources: [],
      isStreaming: true,
    };

    setMessages((prev) => [...prev, userMsg, assistantPlaceholder]);

    const controller = new AbortController();
    abortRef.current = controller;

    let createdTicket = false;
    let sentEmail = false;

    try {
      await streamChat({
        sessionId: activeSessionId,
        message: text,
        signal: controller.signal,
        onEvent: (ev) => {
          if (ev.type === 'token') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantTempId
                  ? { ...m, content: m.content + ev.content }
                  : m
              )
            );
          } else if (ev.type === 'tool_start') {
            if (ev.tool?.name === 'create_ticket') createdTicket = true;
            if (ev.tool?.name === 'send_email') sentEmail = true;
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantTempId
                  ? { ...m, tool_calls: [...m.tool_calls, ev.tool] }
                  : m
              )
            );
          } else if (ev.type === 'tool_end') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantTempId
                  ? {
                      ...m,
                      tool_calls: m.tool_calls.map((tc) =>
                        tc.id === ev.tool.id ? ev.tool : tc
                      ),
                    }
                  : m
              )
            );
          } else if (ev.type === 'rag_sources') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantTempId ? { ...m, sources: ev.sources } : m
              )
            );
          } else if (ev.type === 'done') {
            setMessages((prev) =>
              prev.map((m) =>
                m.id === assistantTempId
                  ? {
                      ...ev.message,
                      isStreaming: false,
                    }
                  : m
              )
            );
          } else if (ev.type === 'error') {
            setErrorMsg(`Agent 执行出错：${ev.error}`);
          }
        },
      });
    } catch (err) {
      if (err.name !== 'AbortError') {
        setErrorMsg(`请求异常：${err.message}`);
        setMessages((prev) =>
          prev.map((m) =>
            m.id === assistantTempId
              ? {
                  ...m,
                  content: m.content || `⚠️ 请求失败：${err.message}`,
                  isStreaming: false,
                }
              : m
          )
        );
      }
    } finally {
      setIsStreaming(false);
      abortRef.current = null;
      await refreshAll();
      if (sentEmail) setInspectorTab('emails');
      else if (createdTicket) setInspectorTab('tickets');
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  return (
    <div className="h-screen w-screen flex bg-slate-50 overflow-hidden">
      {/* Left Sidebar: Brand + Sessions */}
      <aside className="w-[260px] shrink-0 bg-slate-900 text-slate-200 flex flex-col h-full">
        <div className="p-4 border-b border-slate-800">
          <div className="flex items-center gap-2.5">
            <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 to-violet-600 flex items-center justify-center shadow-md">
              <Bot className="w-5 h-5 text-white" />
            </div>
            <div>
              <div className="text-sm font-bold text-white leading-tight">
                星云智能 Agent
              </div>
              <div className="text-[11px] text-slate-400">
                企业制度 · 智能客服助手
              </div>
            </div>
          </div>

          <button
            type="button"
            onClick={handleNewSession}
            className="mt-4 w-full flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-sm"
          >
            <Plus className="w-4 h-4" />
            新建对话
          </button>
        </div>

        {/* Sessions List */}
        <div className="flex-1 overflow-y-auto px-2.5 py-3 space-y-1">
          <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            历史会话
          </div>
          {sessions.length === 0 ? (
            <div className="px-2 py-4 text-xs text-slate-500">
              暂无历史对话，发送消息开始体验
            </div>
          ) : (
            sessions.map((s) => {
              const active = s.session_id === activeSessionId;
              return (
                <div
                  key={s.session_id}
                  onClick={() => handleSelectSession(s.session_id)}
                  className={`group flex items-center justify-between gap-2 px-2.5 py-2 rounded-lg cursor-pointer text-xs transition-colors ${
                    active
                      ? 'bg-slate-800 text-white font-medium'
                      : 'text-slate-400 hover:bg-slate-800/60 hover:text-slate-200'
                  }`}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    <MessageSquare className="w-3.5 h-3.5 shrink-0 text-slate-500" />
                    <span className="truncate">{s.title}</span>
                  </div>
                  <button
                    type="button"
                    onClick={(e) => handleDeleteSession(e, s.session_id)}
                    className="opacity-0 group-hover:opacity-100 p-1 rounded hover:bg-slate-700 text-slate-400 hover:text-red-400 transition-opacity"
                    title="删除会话"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              );
            })
          )}
        </div>

        {/* Tech Stack Status Footer */}
        <div className="p-3 border-t border-slate-800 bg-slate-950/60 space-y-1.5 text-[11px]">
          <div className="flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1">
              <Cpu className="w-3 h-3 text-indigo-400" />
              LLM 模型
            </span>
            <span className="font-mono text-indigo-300">
              {health?.model || 'deepseek-v4.1-flash'}
            </span>
          </div>
          <div className="flex items-center justify-between">
            <span className="text-slate-400 flex items-center gap-1">
              <Database className="w-3 h-3 text-emerald-400" />
              Chroma RAG
            </span>
            <span className="text-emerald-400">
              {health ? `${health.kb.doc_count} 文档 / ${health.kb.chunk_count} 块` : '连接中…'}
            </span>
          </div>
          <div className="text-[10px] text-slate-500 pt-1">
            LangGraph · Chroma Local · Flask · React
          </div>
        </div>
      </aside>

      {/* Center: Main Chat Workspace */}
      <main className="flex-1 flex flex-col min-w-0 h-full">
        {/* Top Bar */}
        <header className="h-14 shrink-0 px-5 border-b border-slate-200 bg-white flex items-center justify-between">
          <div className="flex items-center gap-2.5 min-w-0">
            <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-indigo-50 text-indigo-700 text-xs font-semibold">
              <Sparkles className="w-3.5 h-3.5" />
              企业制度 / 客服助手 Agent
            </span>
            <span className="text-xs text-slate-400 hidden sm:inline truncate">
              支持私有知识库 RAG 检索 + 查订单 API + 提交工单 + 发邮件全流程闭环
            </span>
          </div>
          <button
            type="button"
            onClick={() => setShowInspector((v) => !v)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 hover:bg-slate-50 text-xs font-medium text-slate-600 transition-colors"
          >
            {showInspector ? (
              <>
                <PanelRightClose className="w-4 h-4" />
                隐藏右侧面板
              </>
            ) : (
              <>
                <PanelRightOpen className="w-4 h-4" />
                打开业务控制台
              </>
            )}
          </button>
        </header>

        {errorMsg && (
          <div className="mx-5 mt-3 px-3.5 py-2.5 rounded-xl bg-red-50 border border-red-200 text-red-700 text-xs flex items-center gap-2">
            <AlertCircle className="w-4 h-4 shrink-0" />
            <span>{errorMsg}</span>
          </div>
        )}

        {/* Messages Area */}
        <div className="flex-1 overflow-y-auto px-5 py-6">
          {messages.length === 0 ? (
            <div className="max-w-3xl mx-auto pt-6 space-y-6">
              <div className="text-center space-y-2">
                <div className="w-14 h-14 mx-auto rounded-2xl bg-gradient-to-br from-indigo-600 to-violet-600 text-white flex items-center justify-center shadow-lg">
                  <Bot className="w-7 h-7" />
                </div>
                <h1 className="text-xl font-bold text-slate-900">
                  星云智能 · 企业制度与智能客服 Agent
                </h1>
                <p className="text-sm text-slate-500 max-w-xl mx-auto">
                  基于 <strong>LangChain + LangGraph + 本地 Chroma 向量库</strong> 构建，融合《员工手册》《产品说明书》《售后 SOP》知识库与订单、工单、邮件扩展工具。
                </p>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {DEMO_PROMPTS.map((item, idx) => {
                  const Icon = item.icon;
                  return (
                    <button
                      key={idx}
                      type="button"
                      onClick={() => handleSend(item.prompt)}
                      className="text-left p-4 rounded-2xl bg-white border border-slate-200 hover:border-indigo-400 hover:shadow-md transition-all group"
                    >
                      <div className="flex items-center gap-2 mb-2">
                        <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[11px] font-semibold ${item.color}`}>
                          <Icon className="w-3.5 h-3.5" />
                          {item.tag}
                        </span>
                      </div>
                      <div className="text-sm font-bold text-slate-800 group-hover:text-indigo-700 mb-1">
                        {item.title}
                      </div>
                      <p className="text-xs text-slate-500 line-clamp-2 leading-relaxed">
                        {item.prompt}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>
          ) : (
            <div className="max-w-4xl mx-auto space-y-5">
              {messages.map((msg) => (
                <ChatMessage key={msg.id} message={msg} />
              ))}
              <div ref={bottomRef} />
            </div>
          )}
        </div>

        {/* Composer */}
        <div className="shrink-0 p-4 border-t border-slate-200 bg-white">
          <div className="max-w-4xl mx-auto">
            <div className="flex items-end gap-2.5 bg-slate-50 border border-slate-300 focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-100 rounded-2xl p-2.5 transition-all">
              <textarea
                rows={2}
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={handleKeyDown}
                disabled={isStreaming}
                placeholder="输入问题，例如：查订单 ORD-20261125-001 / 咨询请假报销制度 / 排查设备红灯故障并提工单发邮件…（Enter 发送，Shift+Enter 换行）"
                className="flex-1 bg-transparent resize-none text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none px-1.5 py-1 max-h-36"
              />
              <button
                type="button"
                disabled={!input.trim() || isStreaming}
                onClick={() => handleSend()}
                className="h-10 px-4 rounded-xl bg-indigo-600 hover:bg-indigo-700 disabled:bg-slate-300 text-white text-xs font-semibold inline-flex items-center gap-1.5 transition-colors shrink-0"
              >
                <Send className="w-3.5 h-3.5" />
                {isStreaming ? '处理中' : '发送'}
              </button>
            </div>
          </div>
        </div>
      </main>

      {/* Right Inspector Panel */}
      {showInspector && (
        <InspectorPanel
          activeTab={inspectorTab}
          setActiveTab={setInspectorTab}
          kbDocs={kbDocs}
          kbIndex={kbIndex}
          orders={orders}
          tickets={tickets}
          emails={emails}
          onRefreshAll={refreshAll}
          onQuickPrompt={(q) => setInput(q)}
        />
      )}
    </div>
  );
}
