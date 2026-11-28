import React, { useState } from 'react';
import {
  BookOpen,
  Package,
  Ticket,
  Mail,
  RefreshCw,
  Plus,
  Trash2,
  Eye,
  Save,
  X,
  CheckCircle2,
  Clock,
  Send,
  FileCode2,
} from 'lucide-react';
import { api } from '../api';

const PRIORITY_STYLE = {
  P0: 'bg-red-100 text-red-700 border-red-200',
  P1: 'bg-orange-100 text-orange-700 border-orange-200',
  P2: 'bg-blue-100 text-blue-700 border-blue-200',
  P3: 'bg-slate-100 text-slate-600 border-slate-200',
};

const ORDER_STATUS_STYLE = {
  已签收: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  运输中: 'bg-sky-50 text-sky-700 border-sky-200',
  已取消: 'bg-slate-100 text-slate-500 border-slate-200',
};

export default function InspectorPanel({
  activeTab,
  setActiveTab,
  kbDocs,
  kbIndex,
  orders,
  tickets,
  emails,
  onRefreshAll,
  onQuickPrompt,
}) {
  const [reindexing, setReindexing] = useState(false);
  const [editingDoc, setEditingDoc] = useState(null); // { filename, content, isNew }
  const [savingDoc, setSavingDoc] = useState(false);
  const [expandedEmail, setExpandedEmail] = useState(null);
  const [toast, setToast] = useState('');

  const showToast = (msg) => {
    setToast(msg);
    setTimeout(() => setToast(''), 2800);
  };

  const handleReindex = async () => {
    setReindexing(true);
    try {
      const res = await api.reindexKb();
      await onRefreshAll();
      showToast(`Chroma 索引重建完成：${res.index.doc_count} 篇文档，${res.index.chunk_count} 个向量分块`);
    } catch (e) {
      showToast(`重建失败：${e.message}`);
    } finally {
      setReindexing(false);
    }
  };

  const handleOpenDoc = async (filename) => {
    try {
      const res = await api.readKbDoc(filename);
      setEditingDoc({ filename: res.filename, content: res.content, isNew: false });
    } catch (e) {
      showToast(`读取失败：${e.message}`);
    }
  };

  const handleSaveDoc = async () => {
    if (!editingDoc?.filename.trim() || !editingDoc?.content.trim()) {
      showToast('文件名和内容不能为空');
      return;
    }
    setSavingDoc(true);
    try {
      await api.saveKbDoc(editingDoc.filename, editingDoc.content, true);
      setEditingDoc(null);
      await onRefreshAll();
      showToast('文档已保存并同步更新 Chroma 索引');
    } catch (e) {
      showToast(`保存失败：${e.message}`);
    } finally {
      setSavingDoc(false);
    }
  };

  const handleDeleteDoc = async (filename) => {
    if (!window.confirm(`确认删除知识库文档 ${filename} 并重建索引吗？`)) return;
    try {
      await api.deleteKbDoc(filename);
      await onRefreshAll();
      showToast(`已删除 ${filename}`);
    } catch (e) {
      showToast(`删除失败：${e.message}`);
    }
  };

  const handleTicketStatus = async (ticketId, status) => {
    try {
      await api.updateTicketStatus(ticketId, status);
      await onRefreshAll();
      showToast(`工单 ${ticketId} 已更新为「${status}」`);
    } catch (e) {
      showToast(`更新失败：${e.message}`);
    }
  };

  const tabs = [
    { id: 'kb', label: '知识库', icon: BookOpen, count: kbDocs.length },
    { id: 'orders', label: '订单', icon: Package, count: orders.length },
    { id: 'tickets', label: '工单', icon: Ticket, count: tickets.length },
    { id: 'emails', label: '邮件', icon: Mail, count: emails.length },
  ];

  return (
    <aside className="w-[380px] shrink-0 border-l border-slate-200 bg-white flex flex-col h-full">
      {/* Tabs Header */}
      <div className="px-3 pt-3 pb-2 border-b border-slate-200 bg-slate-50/70">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-500">
            业务数据与知识库控制台
          </h2>
          <button
            type="button"
            onClick={onRefreshAll}
            title="刷新数据"
            className="p-1 rounded hover:bg-slate-200/70 text-slate-500 hover:text-slate-800 transition-colors"
          >
            <RefreshCw className="w-3.5 h-3.5" />
          </button>
        </div>
        <div className="grid grid-cols-4 gap-1 bg-slate-200/60 p-1 rounded-lg">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                onClick={() => setActiveTab(tab.id)}
                className={`flex items-center justify-center gap-1 py-1.5 px-1 rounded-md text-xs font-medium transition-all ${
                  active
                    ? 'bg-white text-indigo-700 shadow-sm'
                    : 'text-slate-600 hover:text-slate-900'
                }`}
              >
                <Icon className="w-3.5 h-3.5 shrink-0" />
                <span>{tab.label}</span>
                <span
                  className={`text-[10px] px-1 rounded-full ${
                    active ? 'bg-indigo-100 text-indigo-700' : 'bg-slate-300/70 text-slate-600'
                  }`}
                >
                  {tab.count}
                </span>
              </button>
            );
          })}
        </div>
      </div>

      {toast && (
        <div className="mx-3 mt-2 px-3 py-2 rounded-lg bg-slate-900 text-white text-xs flex items-center gap-1.5">
          <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0" />
          <span>{toast}</span>
        </div>
      )}

      {/* Tab Body */}
      <div className="flex-1 overflow-y-auto p-3 space-y-2.5">
        {/* 1. Knowledge Base Tab */}
        {activeTab === 'kb' && (
          <>
            <div className="p-3 rounded-xl bg-indigo-50/70 border border-indigo-100 space-y-2">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-indigo-900">
                  Chroma 本地向量库（免 Docker）
                </span>
                <span className="text-[11px] font-medium px-2 py-0.5 rounded-full bg-white text-indigo-700 border border-indigo-200">
                  {kbIndex?.chunk_count ?? 0} 分块
                </span>
              </div>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() =>
                    setEditingDoc({
                      filename: 'new_policy.md',
                      content: '# 新文档标题\n\n## 一、核心规则\n- 在此编写 Markdown 知识内容...\n',
                      isNew: true,
                    })
                  }
                  className="flex-1 inline-flex items-center justify-center gap-1 py-1.5 px-2.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium transition-colors"
                >
                  <Plus className="w-3.5 h-3.5" />
                  新增 MD 文档
                </button>
                <button
                  type="button"
                  disabled={reindexing}
                  onClick={handleReindex}
                  className="flex-1 inline-flex items-center justify-center gap-1 py-1.5 px-2.5 rounded-lg bg-white hover:bg-indigo-50 text-indigo-700 border border-indigo-200 text-xs font-medium transition-colors disabled:opacity-60"
                >
                  <RefreshCw className={`w-3.5 h-3.5 ${reindexing ? 'animate-spin' : ''}`} />
                  {reindexing ? '索引中…' : '重建索引'}
                </button>
              </div>
            </div>

            {kbDocs.map((doc) => (
              <div
                key={doc.filename}
                className="p-3 rounded-xl border border-slate-200 hover:border-indigo-300 bg-white transition-colors"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <div className="flex items-center gap-1.5">
                      <FileCode2 className="w-4 h-4 text-indigo-500 shrink-0" />
                      <span className="text-xs font-bold text-slate-800 truncate">
                        {doc.title}
                      </span>
                    </div>
                    <div className="text-[11px] text-slate-400 mt-0.5">
                      {doc.filename} · {doc.char_count} 字
                    </div>
                  </div>
                  <div className="flex items-center gap-1 shrink-0">
                    <button
                      type="button"
                      onClick={() => handleOpenDoc(doc.filename)}
                      className="p-1.5 rounded-md hover:bg-indigo-50 text-slate-500 hover:text-indigo-600"
                      title="查看/编辑 Markdown"
                    >
                      <Eye className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteDoc(doc.filename)}
                      className="p-1.5 rounded-md hover:bg-red-50 text-slate-400 hover:text-red-600"
                      title="删除文档"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            ))}
          </>
        )}

        {/* 2. Orders Tab */}
        {activeTab === 'orders' && (
          <>
            <div className="text-[11px] text-slate-500 px-1">
              内置 SQLite 订单库，供 Agent「查订单 API」实时检索与售后资格校验：
            </div>
            {orders.map((order) => (
              <div
                key={order.order_id}
                className="p-3 rounded-xl border border-slate-200 bg-white space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-mono font-bold text-slate-800">
                    {order.order_id}
                  </span>
                  <span
                    className={`text-[11px] px-2 py-0.5 rounded-full border font-medium ${
                      ORDER_STATUS_STYLE[order.status] || 'bg-slate-100 text-slate-600 border-slate-200'
                    }`}
                  >
                    {order.status}
                  </span>
                </div>
                <div className="text-xs font-medium text-slate-700">
                  {order.product_name} × {order.quantity}（¥{order.total_amount}）
                </div>
                <div className="text-[11px] text-slate-500 space-y-0.5">
                  <div>
                    客户：{order.customer_name} · {order.customer_phone}
                  </div>
                  <div>邮箱：{order.customer_email}</div>
                  <div>
                    下单：{order.order_date}
                    {order.delivered_date ? ` · 签收：${order.delivered_date}` : ''}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    onQuickPrompt(`帮我查一下订单 ${order.order_id} 的详细信息和当前售后资格。`)
                  }
                  className="mt-1 w-full py-1.5 rounded-lg bg-slate-100 hover:bg-indigo-50 hover:text-indigo-700 text-slate-600 text-[11px] font-medium transition-colors"
                >
                  让 Agent 查询此订单 →
                </button>
              </div>
            ))}
          </>
        )}

        {/* 3. Tickets Tab */}
        {activeTab === 'tickets' && (
          <>
            {tickets.length === 0 ? (
              <div className="py-12 text-center text-xs text-slate-400 space-y-2">
                <Ticket className="w-8 h-8 mx-auto text-slate-300" />
                <p>暂无售后工单</p>
                <p className="text-[11px]">让 Agent 帮客户处理售后问题时会自动创建工单</p>
              </div>
            ) : (
              tickets.map((t) => (
                <div
                  key={t.ticket_id}
                  className="p-3 rounded-xl border border-slate-200 bg-white space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-xs font-mono font-bold text-slate-800">
                      {t.ticket_id}
                    </span>
                    <span
                      className={`text-[11px] px-2 py-0.5 rounded-full border font-semibold ${
                        PRIORITY_STYLE[t.priority] || PRIORITY_STYLE.P2
                      }`}
                    >
                      {t.priority} · {t.category}
                    </span>
                  </div>
                  <div className="text-xs font-semibold text-slate-800">{t.title}</div>
                  <div className="text-[11px] text-slate-600 leading-relaxed">
                    {t.description}
                  </div>
                  <div className="text-[11px] text-slate-500 pt-1 border-t border-slate-100 space-y-0.5">
                    {t.order_id && <div>关联订单：{t.order_id}</div>}
                    {t.customer_name && (
                      <div>
                        客户：{t.customer_name} {t.customer_email ? `(${t.customer_email})` : ''}
                      </div>
                    )}
                    <div className="flex items-center gap-1 text-indigo-600">
                      <Clock className="w-3 h-3" />
                      <span>SLA：{t.sla}</span>
                    </div>
                  </div>
                  <div className="flex items-center justify-between pt-1">
                    <span className="text-[10px] text-slate-400">{t.created_at}</span>
                    <select
                      value={t.status}
                      onChange={(e) => handleTicketStatus(t.ticket_id, e.target.value)}
                      className="text-[11px] border border-slate-200 rounded-md px-2 py-0.5 bg-slate-50 text-slate-700 focus:outline-none focus:border-indigo-400"
                    >
                      <option value="已受理待处理">已受理待处理</option>
                      <option value="处理中">处理中</option>
                      <option value="已解决">已解决</option>
                    </select>
                  </div>
                </div>
              ))
            )}
          </>
        )}

        {/* 4. Emails Tab */}
        {activeTab === 'emails' && (
          <>
            {emails.length === 0 ? (
              <div className="py-12 text-center text-xs text-slate-400 space-y-2">
                <Mail className="w-8 h-8 mx-auto text-slate-300" />
                <p>发件箱为空</p>
                <p className="text-[11px]">当 Agent 调用「发邮件」工具时，邮件会实时记录在此</p>
              </div>
            ) : (
              emails.map((em) => {
                const isOpen = expandedEmail === em.email_id;
                return (
                  <div
                    key={em.email_id}
                    className="p-3 rounded-xl border border-slate-200 bg-white space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[11px] font-mono text-slate-500">
                        {em.email_id}
                      </span>
                      <span className="inline-flex items-center gap-1 text-[10px] px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 border border-emerald-200 font-medium">
                        <Send className="w-2.5 h-2.5" />
                        {em.delivery_mode === 'smtp' ? 'SMTP已发' : '本地发件箱'}
                      </span>
                    </div>
                    <div className="text-xs font-bold text-slate-800">{em.subject}</div>
                    <div className="text-[11px] text-slate-500">
                      收件人：<span className="font-mono text-slate-700">{em.to_email}</span>
                    </div>
                    {(em.related_order_id || em.related_ticket_id) && (
                      <div className="flex flex-wrap gap-1">
                        {em.related_order_id && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-sky-50 text-sky-700">
                            订单: {em.related_order_id}
                          </span>
                        )}
                        {em.related_ticket_id && (
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-50 text-amber-700">
                            工单: {em.related_ticket_id}
                          </span>
                        )}
                      </div>
                    )}
                    <button
                      type="button"
                      onClick={() => setExpandedEmail(isOpen ? null : em.email_id)}
                      className="text-[11px] text-indigo-600 hover:underline font-medium"
                    >
                      {isOpen ? '收起邮件正文' : '查看邮件正文'}
                    </button>
                    {isOpen && (
                      <div className="p-2.5 rounded-lg bg-slate-50 border border-slate-200 text-xs text-slate-700 whitespace-pre-wrap leading-relaxed">
                        {em.body}
                      </div>
                    )}
                    <div className="text-[10px] text-slate-400">{em.created_at}</div>
                  </div>
                );
              })
            )}
          </>
        )}
      </div>

      {/* Markdown Editor Modal */}
      {editingDoc && (
        <div className="fixed inset-0 z-50 bg-slate-900/50 backdrop-blur-xs flex items-center justify-center p-4">
          <div className="bg-white rounded-2xl shadow-2xl w-full max-w-3xl max-h-[85vh] flex flex-col overflow-hidden">
            <div className="px-5 py-3.5 border-b border-slate-200 flex items-center justify-between">
              <div className="flex items-center gap-2">
                <FileCode2 className="w-4 h-4 text-indigo-600" />
                <span className="text-sm font-bold text-slate-800">
                  {editingDoc.isNew ? '新增知识库 Markdown 文档' : `编辑文档：${editingDoc.filename}`}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setEditingDoc(null)}
                className="p-1 rounded-lg hover:bg-slate-100 text-slate-500"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <div className="p-4 flex-1 flex flex-col gap-3 overflow-hidden">
              {editingDoc.isNew && (
                <div>
                  <label className="block text-xs font-medium text-slate-600 mb-1">
                    文件名（.md）
                  </label>
                  <input
                    type="text"
                    value={editingDoc.filename}
                    onChange={(e) =>
                      setEditingDoc({ ...editingDoc, filename: e.target.value })
                    }
                    className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg focus:outline-none focus:border-indigo-500"
                    placeholder="例如：security_policy.md"
                  />
                </div>
              )}
              <textarea
                value={editingDoc.content}
                onChange={(e) =>
                  setEditingDoc({ ...editingDoc, content: e.target.value })
                }
                className="flex-1 min-h-[380px] w-full p-3 text-xs font-mono leading-relaxed border border-slate-300 rounded-xl focus:outline-none focus:border-indigo-500 resize-none"
              />
            </div>
            <div className="px-5 py-3 border-t border-slate-200 bg-slate-50 flex items-center justify-between">
              <span className="text-xs text-slate-500">
                保存后将自动写入 knowledge_base/ 并重建 Chroma 向量索引
              </span>
              <div className="flex gap-2">
                <button
                  type="button"
                  onClick={() => setEditingDoc(null)}
                  className="px-3.5 py-1.5 rounded-lg border border-slate-300 text-xs font-medium text-slate-700 hover:bg-slate-100"
                >
                  取消
                </button>
                <button
                  type="button"
                  disabled={savingDoc}
                  onClick={handleSaveDoc}
                  className="inline-flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-700 text-white text-xs font-medium disabled:opacity-60"
                >
                  <Save className="w-3.5 h-3.5" />
                  {savingDoc ? '保存并索引中…' : '保存并重建索引'}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}
    </aside>
  );
}
