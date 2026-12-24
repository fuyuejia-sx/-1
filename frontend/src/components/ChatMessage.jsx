import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import {
  Bot,
  User,
  Search,
  Package,
  Ticket,
  Mail,
  Wrench,
  CheckCircle2,
  Loader2,
  ChevronDown,
  ChevronRight,
  FileText,
  Sparkles,
  ShieldAlert,
  ShieldCheck,
} from 'lucide-react';

const TOOL_META = {
  search_knowledge_base: {
    label: '检索知识库 (Chroma RAG)',
    icon: Search,
    color: 'text-indigo-600 bg-indigo-50 border-indigo-200',
  },
  query_order: {
    label: '查订单 API',
    icon: Package,
    color: 'text-sky-600 bg-sky-50 border-sky-200',
  },
  create_ticket: {
    label: '提交售后工单',
    icon: Ticket,
    color: 'text-amber-700 bg-amber-50 border-amber-200',
  },
  query_ticket: {
    label: '查询工单进度',
    icon: Ticket,
    color: 'text-orange-600 bg-orange-50 border-orange-200',
  },
  send_email: {
    label: '发送通知邮件',
    icon: Mail,
    color: 'text-emerald-700 bg-emerald-50 border-emerald-200',
  },
};

const SCOPE_BADGE = {
  public: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  internal_hr: 'bg-purple-50 text-purple-700 border-purple-200',
  internal_sop: 'bg-amber-50 text-amber-700 border-amber-200',
};

function ToolCallCard({ tool }) {
  const isDenied = tool.status === 'denied' || tool.rbac_denied || tool.output?.rbac_denied;
  const isRbacFiltered = tool.rbac_filtered || tool.output?.rbac_filtered;
  const [open, setOpen] = useState(Boolean(isDenied));

  const meta = TOOL_META[tool.name] || {
    label: tool.name,
    icon: Wrench,
    color: 'text-slate-700 bg-slate-100 border-slate-200',
  };
  const Icon = meta.icon;
  const isRunning = tool.status === 'running';

  return (
    <div
      className={`rounded-lg border text-xs overflow-hidden ${
        isDenied
          ? 'border-red-300 bg-red-50/70'
          : 'border-slate-200 bg-slate-50/80'
      }`}
    >
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className={`w-full flex items-center justify-between gap-2 px-3 py-2 transition-colors text-left ${
          isDenied ? 'hover:bg-red-100/60' : 'hover:bg-slate-100/80'
        }`}
      >
        <div className="flex items-center gap-2 min-w-0 flex-wrap">
          <span
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-md border font-medium ${
              isDenied
                ? 'text-red-700 bg-red-100 border-red-300'
                : meta.color
            }`}
          >
            <Icon className="w-3.5 h-3.5 shrink-0" />
            <span>{meta.label}</span>
          </span>
          {isRbacFiltered && !isDenied && (
            <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-amber-100 text-amber-800 border border-amber-300 text-[10px] font-semibold">
              <ShieldCheck className="w-3 h-3" />
              RBAC 元数据已过滤
            </span>
          )}
          {tool.args && Object.keys(tool.args).length > 0 && (
            <span className="text-slate-500 truncate">
              {Object.entries(tool.args)
                .filter(([, v]) => v !== '' && v !== null && v !== undefined)
                .map(([k, v]) => `${k}: ${typeof v === 'string' ? v.slice(0, 36) : JSON.stringify(v)}`)
                .join(' · ')}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5 shrink-0">
          {isRunning ? (
            <span className="inline-flex items-center gap-1 text-indigo-600 font-medium">
              <Loader2 className="w-3.5 h-3.5 animate-spin" />
              权限校验 & 执行中
            </span>
          ) : isDenied ? (
            <span className="inline-flex items-center gap-1 text-red-700 font-semibold">
              <ShieldAlert className="w-3.5 h-3.5" />
              RBAC 拦截 (403)
            </span>
          ) : (
            <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600" />
          )}
          {open ? (
            <ChevronDown className="w-3.5 h-3.5 text-slate-400" />
          ) : (
            <ChevronRight className="w-3.5 h-3.5 text-slate-400" />
          )}
        </div>
      </button>

      {open && (
        <div className="px-3 pb-2.5 pt-1.5 border-t border-slate-200/80 space-y-2 bg-white">
          {isDenied && tool.output?.error && (
            <div className="p-2 rounded-md bg-red-50 border border-red-200 text-red-700 text-[11px] leading-relaxed flex items-start gap-1.5">
              <ShieldAlert className="w-3.5 h-3.5 shrink-0 mt-0.5" />
              <span>{tool.output.error}</span>
            </div>
          )}
          <div>
            <div className="text-[11px] font-semibold text-slate-500 mb-1">输入参数</div>
            <pre className="text-[11px] bg-slate-900 text-slate-100 p-2 rounded overflow-x-auto max-h-40">
              {JSON.stringify(tool.args || {}, null, 2)}
            </pre>
          </div>
          {tool.output !== null && tool.output !== undefined && (
            <div>
              <div className="text-[11px] font-semibold text-slate-500 mb-1">返回结果</div>
              <pre
                className={`text-[11px] bg-slate-900 p-2 rounded overflow-x-auto max-h-56 ${
                  isDenied ? 'text-red-300' : 'text-emerald-200'
                }`}
              >
                {typeof tool.output === 'string'
                  ? tool.output
                  : JSON.stringify(tool.output, null, 2)}
              </pre>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function SourcesBar({ sources }) {
  const [expandedIdx, setExpandedIdx] = useState(null);
  if (!sources || sources.length === 0) return null;

  return (
    <div className="mt-3 pt-2.5 border-t border-slate-100">
      <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500 mb-1.5">
        <FileText className="w-3.5 h-3.5 text-indigo-500" />
        <span>知识库引用溯源（已通过 Chroma RBAC 权限元数据过滤）</span>
      </div>
      <div className="flex flex-wrap gap-1.5">
        {sources.map((src, idx) => (
          <button
            key={`${src.source}-${idx}`}
            type="button"
            onClick={() => setExpandedIdx(expandedIdx === idx ? null : idx)}
            className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] border transition-colors ${
              expandedIdx === idx
                ? 'bg-indigo-600 text-white border-indigo-600'
                : 'bg-indigo-50/70 text-indigo-700 border-indigo-200 hover:bg-indigo-100'
            }`}
          >
            <span className="font-medium">{src.source}</span>
            {src.access_scope && (
              <span
                className={`px-1.5 py-0 rounded text-[10px] border ${
                  expandedIdx === idx
                    ? 'bg-indigo-500 text-white border-indigo-400'
                    : SCOPE_BADGE[src.access_scope] || 'bg-slate-100 text-slate-600 border-slate-200'
                }`}
              >
                {src.access_scope}
              </span>
            )}
            {src.section && (
              <span className={expandedIdx === idx ? 'text-indigo-100' : 'text-indigo-500'}>
                · {src.section.slice(0, 20)}
              </span>
            )}
          </button>
        ))}
      </div>
      {expandedIdx !== null && sources[expandedIdx] && (
        <div className="mt-2 p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-700 whitespace-pre-wrap leading-relaxed">
          <div className="flex items-center justify-between text-[11px] text-slate-500 mb-1">
            <span className="font-semibold text-slate-700">
              {sources[expandedIdx].title} — {sources[expandedIdx].section}
            </span>
            <span>
              权限域: {sources[expandedIdx].access_scope || 'public'} · 相关度:{' '}
              {(Number(sources[expandedIdx].score || 0) * 100).toFixed(1)}%
            </span>
          </div>
          {sources[expandedIdx].snippet}
        </div>
      )}
    </div>
  );
}

export default function ChatMessage({ message }) {
  const isUser = message.role === 'user';

  if (isUser) {
    return (
      <div className="flex justify-end gap-3">
        <div className="max-w-[78%] rounded-2xl rounded-tr-sm bg-indigo-600 text-white px-4 py-3 shadow-sm text-sm leading-relaxed whitespace-pre-wrap">
          {message.content}
        </div>
        <div className="w-8 h-8 rounded-full bg-indigo-100 text-indigo-700 flex items-center justify-center shrink-0 mt-0.5">
          <User className="w-4 h-4" />
        </div>
      </div>
    );
  }

  return (
    <div className="flex items-start gap-3">
      <div className="w-8 h-8 rounded-full bg-gradient-to-br from-indigo-600 to-violet-600 text-white flex items-center justify-center shrink-0 mt-0.5 shadow-sm">
        <Bot className="w-4 h-4" />
      </div>
      <div className="flex-1 min-w-0 max-w-[88%] rounded-2xl rounded-tl-sm bg-white border border-slate-200/90 px-4 py-3.5 shadow-sm">
        {/* Tool Calls Execution Steps */}
        {message.tool_calls && message.tool_calls.length > 0 && (
          <div className="mb-3 space-y-1.5">
            <div className="flex items-center gap-1.5 text-[11px] font-semibold text-slate-500">
              <Sparkles className="w-3.5 h-3.5 text-violet-500" />
              <span>LangGraph Agent + RBAC 权限守卫执行链（{message.tool_calls.length} 步）</span>
            </div>
            {message.tool_calls.map((tc, i) => (
              <ToolCallCard key={tc.id || i} tool={tc} />
            ))}
          </div>
        )}

        {/* Answer Content */}
        {message.content ? (
          <div className="md-body">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>
              {message.content}
            </ReactMarkdown>
          </div>
        ) : (
          message.isStreaming && (
            <div className="flex items-center gap-2 text-sm text-slate-500 py-1">
              <Loader2 className="w-4 h-4 animate-spin text-indigo-500" />
              <span>Agent 正在进行 RBAC 权限校验并思考…</span>
            </div>
          )
        )}

        {/* RAG Citations */}
        <SourcesBar sources={message.sources} />
      </div>
    </div>
  );
}
