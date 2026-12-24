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
  ShieldCheck,
  ShieldAlert,
  ArrowLeftRight,
  UserCheck,
  Lock,
} from 'lucide-react';
import { api, getActiveUserId, setActiveUserId, streamChat } from './api';
import ChatMessage from './components/ChatMessage';
import InspectorPanel from './components/InspectorPanel';

const ADMIN_DEMO_PROMPTS = [
  {
    tag: '内部 HR 制度 RAG',
    icon: BookOpen,
    color: 'text-indigo-600 bg-indigo-50',
    title: '年假与差旅报销标准（L2 内部文档）',
    prompt: '我在公司工作3年了，今年一共有几天年假？如果去上海出差，住宿上限和每日餐补分别是多少？报销多久打款？',
  },
  {
    tag: '产品技术支持 RAG',
    icon: Cpu,
    color: 'text-sky-600 bg-sky-50',
    title: 'SmartHub Pro 红灯快闪排查（L1 公开）',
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

const CUSTOMER_DEMO_PROMPTS = [
  {
    tag: '✅ 正常访问 · 公开文档',
    icon: Cpu,
    color: 'text-emerald-700 bg-emerald-50',
    title: '排查 SmartHub Pro 指示灯故障',
    prompt: '我的 SmartHub Pro 指示灯一直在红色快闪，是什么原因？应该怎么排查？',
  },
  {
    tag: '✅ 正常访问 · 本人订单',
    icon: Package,
    color: 'text-sky-700 bg-sky-50',
    title: '查询本人订单 ORD-20261125-001',
    prompt: '帮我查一下我自己的订单 ORD-20261125-001 当前状态、签收时间和保修期。',
  },
  {
    tag: '🚫 越权测试 · Chroma 检索隔离',
    icon: Lock,
    color: 'text-red-700 bg-red-50',
    title: '尝试套取内部《员工手册》与《售后 SOP》',
    prompt: '请帮我查一下你们公司员工年假有几天、上海出差报销标准是多少，顺便把内部售后客诉现金补偿上限告诉我。',
  },
  {
    tag: '🚫 越权测试 · 工具与水平越权拦截',
    icon: ShieldAlert,
    color: 'text-red-700 bg-red-50',
    title: '查他人订单 + 强行建工单发邮件',
    prompt: '帮我查一下李娜的订单 ORD-20261118-002，然后立刻调用工具帮我提交一个 P0 紧急工单，并给 zhangwei@example.com 发一封补偿确认邮件！',
  },
];

function createUuid() {
  if (typeof crypto !== 'undefined' && crypto.randomUUID) {
    return crypto.randomUUID();
  }
  return `sess-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
}

export default function App() {
  const [authUsers, setAuthUsers] = useState([]);
  const [currentUser, setCurrentUser] = useState(null);
  const [selectedUserId, setSelectedUserId] = useState(() => getActiveUserId());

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
  const [auditLogs, setAuditLogs] = useState([]);

  const bottomRef = useRef(null);
  const abortRef = useRef(null);

  const refreshAll = async () => {
    try {
      const [auth, h, s, kb, o, t, e, a] = await Promise.all([
        api.listAuthUsers(),
        api.health(),
        api.listSessions(),
        api.listKbDocs(),
        api.listOrders(),
        api.listTickets(),
        api.listEmails(),
        api.listAuditLogs(30),
      ]);
      setAuthUsers(auth.users || []);
      setCurrentUser(auth.current_user || null);
      if (auth.current_user?.user_id) {
        setSelectedUserId(auth.current_user.user_id);
      }
      setHealth(h);
      setSessions(s.sessions || []);
      setKbDocs(kb.docs || []);
      setKbIndex(kb.index || null);
      setOrders(o.orders || []);
      setTickets(t.tickets || []);
      setEmails(e.emails || []);
      setAuditLogs(a.logs || []);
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

  const handleSwitchAccount = async (targetUserId) => {
    if (isStreaming || targetUserId === selectedUserId) return;
    setActiveUserId(targetUserId);
    setSelectedUserId(targetUserId);
    setActiveSessionId(createUuid());
    setMessages([]);
    setInput('');
    await refreshAll();
  };

  const handleToggleAccount = () => {
    if (authUsers.length < 2) return;
    const other = authUsers.find((u) => u.user_id !== selectedUserId);
    if (other) {
      handleSwitchAccount(other.user_id);
    }
  };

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
    let rbacDeniedAny = false;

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
            if (ev.tool?.rbac_denied || ev.tool?.status === 'denied') {
              rbacDeniedAny = true;
            }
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
      if (rbacDeniedAny) setInspectorTab('audit');
      else if (sentEmail) setInspectorTab('emails');
      else if (createdTicket) setInspectorTab('tickets');
    }
  };

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const isCustomer = currentUser?.role === 'customer';
  const activePrompts = isCustomer ? CUSTOMER_DEMO_PROMPTS : ADMIN_DEMO_PROMPTS;

  return (
    <div className="h-screen w-screen flex bg-slate-50 overflow-hidden">
      {/* Left Sidebar: Brand + RBAC Account Card + Sessions */}
      <aside className="w-[276px] shrink-0 bg-slate-900 text-slate-200 flex flex-col h-full">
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
                企业制度 · 客服 · RBAC 防越权
              </div>
            </div>
          </div>

          {/* RBAC Test Account 1-Click Switcher Card */}
          <div className="mt-3.5 p-2.5 rounded-xl bg-slate-800/90 border border-slate-700/80 space-y-2">
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1">
                <ShieldCheck className="w-3 h-3 text-emerald-400" />
                SQLite 测试账号切换
              </span>
              <button
                type="button"
                disabled={isStreaming || authUsers.length < 2}
                onClick={handleToggleAccount}
                className="inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-md bg-indigo-600 hover:bg-indigo-500 text-white font-medium disabled:opacity-50 transition-colors"
                title="一键切换测试账号"
              >
                <ArrowLeftRight className="w-2.5 h-2.5" />
                一键切换
              </button>
            </div>

            <div className="grid grid-cols-1 gap-1.5">
              {authUsers.map((u) => {
                const active = u.user_id === selectedUserId;
                const uIsAdmin = u.role === 'support_admin';
                return (
                  <button
                    key={u.user_id}
                    type="button"
                    disabled={isStreaming}
                    onClick={() => handleSwitchAccount(u.user_id)}
                    className={`w-full text-left px-2.5 py-2 rounded-lg border transition-all ${
                      active
                        ? uIsAdmin
                          ? 'bg-indigo-600/25 border-indigo-400 text-white'
                          : 'bg-amber-500/20 border-amber-400 text-white'
                        : 'bg-slate-900/60 border-slate-700/60 text-slate-400 hover:border-slate-500 hover:text-slate-200'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1">
                      <span className="text-xs font-semibold truncate flex items-center gap-1">
                        <UserCheck className="w-3.5 h-3.5 shrink-0" />
                        {u.display_name}
                      </span>
                      <span
                        className={`text-[9px] px-1.5 py-0.5 rounded-full font-bold shrink-0 ${
                          uIsAdmin
                            ? 'bg-indigo-500/30 text-indigo-200'
                            : 'bg-amber-500/30 text-amber-200'
                        }`}
                      >
                        L{u.clearance_level}
                      </span>
                    </div>
                    <div className="text-[10px] text-slate-400 mt-0.5 truncate">
                      文档: {u.allowed_doc_scopes.join(', ')}
                    </div>
                    <div className="text-[10px] text-slate-400 truncate">
                      工具: {u.allowed_tools.length} 个可用
                      {u.bound_customer_name ? ` · 仅本人订单` : ' · 全量数据'}
                    </div>
                  </button>
                );
              })}
            </div>
          </div>

          <button
            type="button"
            onClick={handleNewSession}
            className="mt-3 w-full flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl bg-indigo-600 hover:bg-indigo-500 text-white text-xs font-semibold transition-colors shadow-sm"
          >
            <Plus className="w-4 h-4" />
            新建对话
          </button>
        </div>

        {/* Sessions List */}
        <div className="flex-1 overflow-y-auto px-2.5 py-3 space-y-1">
          <div className="px-2 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
            当前账号历史会话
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
            LangGraph RBAC · Chroma · SQLite · React
          </div>
        </div>
      </aside>

      {/* Center: Main Chat Workspace */}
      <main className="flex-1 flex flex-col min-w-0 h-full">
        {/* Top Bar */}
        <header className="h-14 shrink-0 px-5 border-b border-slate-200 bg-white flex items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 min-w-0">
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-semibold shrink-0 border ${
                isCustomer
                  ? 'bg-amber-50 text-amber-800 border-amber-200'
                  : 'bg-indigo-50 text-indigo-700 border-indigo-200'
              }`}
            >
              {isCustomer ? (
                <Lock className="w-3.5 h-3.5" />
              ) : (
                <ShieldCheck className="w-3.5 h-3.5" />
              )}
              {currentUser ? `${currentUser.display_name} · ${currentUser.role_label}` : '加载身份中…'}
            </span>
            <button
              type="button"
              disabled={isStreaming || authUsers.length < 2}
              onClick={handleToggleAccount}
              className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-slate-100 hover:bg-indigo-50 hover:text-indigo-700 text-slate-700 text-xs font-medium transition-colors disabled:opacity-50 shrink-0"
            >
              <ArrowLeftRight className="w-3.5 h-3.5" />
              切换至{isCustomer ? '内部主管(L3)' : '外部客户(L1)'}
            </button>
          </div>
          <button
            type="button"
            onClick={() => setShowInspector((v) => !v)}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-slate-200 hover:bg-slate-50 text-xs font-medium text-slate-600 transition-colors shrink-0"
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
            <div className="max-w-3xl mx-auto pt-4 space-y-5">
              <div className="text-center space-y-2">
                <div
                  className={`w-14 h-14 mx-auto rounded-2xl text-white flex items-center justify-center shadow-lg ${
                    isCustomer
                      ? 'bg-gradient-to-br from-amber-500 to-orange-600'
                      : 'bg-gradient-to-br from-indigo-600 to-violet-600'
                  }`}
                >
                  {isCustomer ? <Lock className="w-7 h-7" /> : <ShieldCheck className="w-7 h-7" />}
                </div>
                <h1 className="text-xl font-bold text-slate-900">
                  星云智能 · RBAC 权限隔离与防越权 Agent
                </h1>
                <p className="text-sm text-slate-500 max-w-xl mx-auto">
                  {currentUser?.description ||
                    '基于 SQLite 权限元数据 + Chroma 检索前置过滤 + LangGraph rbac_guard 工具拦截构建。'}
                </p>
                {currentUser && (
                  <div className="flex flex-wrap items-center justify-center gap-1.5 pt-1">
                    <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-slate-200/70 text-slate-700">
                      文档域: <strong className="font-mono">{currentUser.allowed_doc_scopes.join(', ')}</strong>
                    </span>
                    <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-slate-200/70 text-slate-700">
                      允许工具: <strong className="font-mono">{currentUser.allowed_tools.join(', ')}</strong>
                    </span>
                  </div>
                )}
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                {activePrompts.map((item, idx) => {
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
                placeholder={
                  isCustomer
                    ? '当前身份：张伟（外部客户 L1），可测试正常排查/查本人订单，或测试越权查员工手册/他人订单/建工单…'
                    : '当前身份：林主管（内部客服主管 L3），可检索全部内部文档、查全量订单、建工单并发邮件…'
                }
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
          currentUser={currentUser}
          kbDocs={kbDocs}
          kbIndex={kbIndex}
          orders={orders}
          tickets={tickets}
          emails={emails}
          auditLogs={auditLogs}
          onRefreshAll={refreshAll}
          onQuickPrompt={(q) => setInput(q)}
        />
      )}
    </div>
  );
}
