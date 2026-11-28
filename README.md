# 企业制度 / 智能客服 Agent（NebulaTech Enterprise Agent）

基于 **Python + LangChain + LangGraph + Chroma（纯本地免 Docker）+ Flask API + React** 构建的企业制度与智能客服全栈 Agent 项目。

## 核心能力

1. **私有知识库（RAG · Chroma 本地持久化）**
   - 直接基于 Markdown 文档（`backend/knowledge_base/*.md`）切分并构建向量索引：
     - `employee_handbook.md`：《员工手册》（弹性工时、WFH、年假/病假/婚育假、差旅住宿与餐补报销、福利、信息安全）
     - `product_manual.md`：《产品说明书》（SmartHub Pro、CloudEdge X1、EnviroSense Mini 规格、配网、指示灯故障排查、保修条款）
     - `after_sales_sop.md`：《售后服务 SOP》（7 天无理由退货、15 天换新、保修费用、P0-P3 工单 SLA、客诉升级与邮件发送规范）
   - 支持在前端右侧控制台**在线查看/编辑/新增 Markdown 文档**并**一键重建 Chroma 向量索引**。

2. **Agent 扩展工具（LangGraph ReAct Tool Calling）**
   - `search_knowledge_base`：Chroma 语义检索 + 来源文档与章节溯源
   - `query_order`：**查订单 API**（本地 SQLite 订单库，自动核算签收天数、7 天退货/15 天换新/质保资格）
   - `create_ticket` / `query_ticket`：**提交工单 & 查询进度**（按 SOP 自动分配 P0-P3 优先级与 SLA，持久化至 SQLite）
   - `send_email`：**发邮件**（支持 `.env` 配置真实 SMTP 发送；未配置时自动写入本地发件箱并在前端「邮件」面板实时查看）

3. **前后端交互与可观测性**
   - **Flask API**：提供 SSE 流式对话（`/api/chat/stream`）、同步对话（`/api/chat`）、知识库管理与业务数据接口。
   - **React 前端**：实时展示 LangGraph 工具调用链（入参/出参折叠查看）、RAG 知识库引用溯源、业务控制台（知识库/订单/工单/发件箱实时联动）。

## 技术栈

- **语言与框架**：Python + LangChain + LangGraph
- **大模型与向量化**：`deepseek-v4.1-flash` + `text-embedding-v4`（DashScope OpenAI 兼容接口）
- **向量数据库**：Chroma（纯本地 `PersistentClient`，免 Docker 部署）
- **后端接口**：Flask + Flask-CORS + SQLite
- **前端交互**：React 18 + Vite + Tailwind CSS

## 快速启动

### 0. 环境准备与密钥配置
1. 复制环境变量模板并填入你的 API Key：
```powershell
Copy-Item backend\.env.example backend\.env
# 编辑 backend\.env，填入 LLM_API_KEY
```
2. 安装后端与前端依赖：
```powershell
# 后端依赖
cd backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt

# 前端依赖
cd ..\frontend
npm install
```

### 1. 启动 Flask 后端
```powershell
cd e:\Agent\backend
.\.venv\Scripts\python.exe app.py
```
后端默认监听 `http://127.0.0.1:5000`，首次启动会自动读取 `knowledge_base/*.md` 构建本地 Chroma 向量库。

### 2. 启动 React 前端
```powershell
cd e:\Agent\frontend
npm run dev
```
浏览器访问 `http://127.0.0.1:5173`。

也可直接运行根目录的一键启动脚本：
```powershell
.\start.ps1
```
