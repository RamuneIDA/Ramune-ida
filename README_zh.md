# Ramune-ida

> **[开发中] 本项目正在积极开发中，API 和功能可能随时变更。**
>
> **主分支包含不稳定更新。如需稳定版本，请使用 tag 标注的 commit。**

Headless IDA Pro MCP Server —— 通过 [Model Context Protocol](https://modelcontextprotocol.io/) 将 IDA Pro 的逆向分析能力暴露给 AI Agent。

[English](README.md)

---

## 这是什么？

Ramune-ida 以 headless 模式运行 IDA Pro (idalib)，并将其封装为 MCP 服务器。Claude、Cursor 等 MCP 兼容客户端可以通过结构化工具调用来反编译函数、重命名符号、设置类型、执行任意 IDAPython。

## 核心设计

**进程分离** —— MCP Server 和 IDA 运行在不同进程中。Server 是纯 async Python；每个 IDA Worker 是单线程子进程，通过专用 fd-pair 管道（JSON line 协议）通信。从架构层面消灭线程安全问题。

**插件架构** —— 工具通过 metadata（描述、参数、tags）和 handler 函数定义。Server 启动时自动发现工具，动态生成 MCP tool 函数并分发调用到 Worker。添加新工具只需写一个 metadata 文件和 handler 实现——无样板注册代码。

**Worker 无状态** —— Worker 是一次性命令执行器。所有管理状态（任务队列、崩溃恢复）集中在 Project 层。Worker 崩溃后 Project 自动重启并重新打开 IDB，对使用者完全透明。

## 架构

```
MCP 客户端 (Claude / Cursor / ...)
    │  Streamable HTTP / SSE
    ▼
┌──────────────────────────────────┐
│  MCP Server (async Python)       │
│  FastMCP + Project 管理          │
│  插件发现 + 动态注册             │
└──────────────┬───────────────────┘
               │  fd-pair pipe (JSON lines)
         ┌─────┼─────┐
         ▼     ▼     ▼
      Worker Worker Worker
      idalib idalib idalib
      (插件 handler)
```

## 工具

Ramune-ida 提供 **28 个工具**（21 个插件工具 + 7 个会话工具），覆盖核心逆向工程工作流：

- **会话**（7）—— 项目生命周期、数据库打开/关闭、异步任务管理
- **分析**（4）—— 反编译、反汇编、交叉引用、二进制概览
- **标注**（3）—— 重命名符号、读写注释
- **数据**（2）—— 自动检测地址类型、读取原始字节
- **列表**（5）—— 枚举函数、字符串、导入、命名地址、类型（支持过滤）
- **搜索**（2）—— 正则搜索（strings/names/disasm）、字节模式搜索
- **类型**（3）—— 查看/设置函数/变量类型、声明 C 类型（struct/enum/typedef）
- **执行**（1）—— 执行任意 IDAPython（stdout/stderr 捕获）
- **撤销**（1）—— IDA 9.0+ 原生 undo

低频和探索性操作通过 `execute_python` 覆盖，它提供完整的 IDAPython 环境访问。

## 特性

- **元数据驱动插件系统** —— 启动时自动发现工具、动态 MCP 注册、外部插件文件夹
- **框架标签系统** —— `kind:read` / `kind:write` / `kind:unsafe`，写入工具自动创建 undo point
- **标签过滤** —— `--exclude-tags` 按标签、路径通配或名称隐藏 MCP 工具
- **优雅取消** —— SIGUSR1 + `sys.setprofile` hook → 5 秒看门狗 → SIGKILL 兜底
- **崩溃恢复** —— 自动从 IDA 组件文件恢复、回退到 `.i64`、定期 `.i64` 打包
- **输出截断** —— 超长输出自动截断，HTTP 端点下载完整内容
- **文件上传/下载** —— HTTP 端点传输二进制和 IDB

## 插件

Ramune-ida 通过 `<data-dir>/plugins/`（默认 `~/.ramune-ida/plugins/`）支持外部插件。放入包含 `metadata.py` + `handlers.py` 的插件文件夹并重启，工具自动出现。

详细指南参见[编写插件](docs/writing-plugins_zh.md)，包含 metadata 字段说明、框架标签、handler 约定、安全模型和完整示例。

## 快速开始

### 环境要求

- Python >= 3.10
- IDA Pro 9.0+（含 idalib）
- [uv](https://docs.astral.sh/uv/)（包管理器）

### 安装

```bash
git clone https://github.com/RamuneIDA/Ramune-ida.git
cd Ramune-ida
uv sync
```

### 运行

```bash
# 默认：Streamable HTTP，127.0.0.1:8000
uv run ramune-ida

# 指定地址和端口
uv run ramune-ida http://0.0.0.0:8745

# 使用 IDA 自带的 Python 启动 Worker
uv run ramune-ida --worker-python /opt/ida/python3

# SSE 模式（兼容旧版 MCP 客户端）
uv run ramune-ida sse://127.0.0.1:9000

# stdio 模式（MCP over stdin/stdout，不监听任何端口）
uv run ramune-ida stdio://

# 本地模式（见下方 "本地模式" 章节）
uv run ramune-ida --local stdio://
```

## 本地模式

默认情况下 Ramune-ida 把每个 project 放在 `<data-dir>/projects/<project_id>/`
下，并通过 HTTP 端点让客户端上传二进制 / 下载截断输出。这种设计适合容器化
部署，但在本地直接使用时比较繁琐。

加上 `--local` 后切换到更简单的磁盘布局：

- 所有 project 共用 **服务器 cwd** 作为 `work_dir`，不再创建隐藏的
  per-project 目录。
- `open_database` 接受绝对路径或相对 cwd 的路径，不需要先上传。
- `POST /files/...` 与 `GET /files/...` HTTP 端点 **全部禁用**（返回 404）。
- 截断后的工具输出落盘到 `<cwd>/.ramune-outputs/<project_id>/`，并以
  **磁盘绝对路径** 暴露给客户端，无需 HTTP 下载。
- `close_project` **绝不会** 删除 cwd，仅清理该 project 的
  `.ramune-outputs/<project_id>/` 子目录。
- 此模式下 `--web` 被强制关闭（Web UI 会枚举整个 cwd，不合适）。

典型的 stdio MCP 客户端配置（Claude Desktop / Cursor / Codex CLI）：

```json
{
  "mcpServers": {
    "ramune-ida": {
      "command": "uv",
      "args": ["run", "ramune-ida", "--local", "stdio://"],
      "cwd": "/path/to/your/reversing/workspace"
    }
  }
}
```

### MCP 客户端配置

Claude Desktop 或 Cursor 中添加：

```json
{
  "mcpServers": {
    "ramune-ida": {
      "type": "http",
      "url": "http://127.0.0.1:8000/mcp"
    }
  }
}
```

### 基本工作流

```
1. open_project()                          → 获取 project_id
2. open_database(project_id, "target.exe") → IDA 分析二进制文件
3. decompile(project_id, "main")           → 反编译 C 代码
4. rename(project_id, addr="main", new_name="entry_main")
5. set_type(project_id, addr="0x401000", type="int foo(char *buf, int len)")
6. execute_python(project_id, code)        → 执行任意 IDAPython 脚本
7. close_database(project_id)              → 保存并关闭
8. close_project(project_id)               → 清理
```

## 基于 `Authorization` 头的项目隔离（实验性 / 临时实现）

> **这是一个临时的、hack 性质的实现。接口、磁盘格式和整体思路可能在任何时候被修改或替换，恕不另行通知。** 仅为了在共享部署场景下提供最低限度的隔离而存在，请勿依赖。

当服务器以 HTTP 模式运行时，每个入站请求的 `Authorization` 头都会被捕获。请求若带有该头，服务器会执行一个非常小的 per-project ACL：

- `open_project` 会把调用者的 auth 字符串写入新建项目的 `<work_dir>/.auth`。
- 之后来自 *不同* auth 的任何针对该 `project_id` 的工具调用（包括 `open_project` 复用）都会被拒绝，返回 `project_id '<id>' is already in use`。
- `projects` 工具只列出当前 auth 拥有的项目，以及没有归属的（legacy）项目。
- **不带** `Authorization` 头的请求视为受信任，能看到/操作所有项目（旧行为）。
- `--local` 和 `stdio://` 模式没有 HTTP header，整个 ACL 直接跳过。

不做 token 校验、没有用户模型、没有 key 文件 —— auth 字符串纯粹被当作一个不透明的命名空间标识。如果需要真正的鉴权 / OAuth，请在 Ramune-ida 前部署反向代理（如 nginx）来处理。

HTTP 文件端点（`POST /files/...`、`GET /files/...`）**故意**不做这层 ACL —— 拿到 URL 的任何人都能读写文件。请把 `open_project` 返回的上传/下载 URL 视为能力凭证（capability token）来妥善保管。

## Web UI（实验性）

<img src="docs/web-ui-demo.gif" width="800" />

Ramune-ida 包含一个可选的 Web 界面，用于实时观测 AI Agent 活动和浏览 IDA 数据库状态。通过 `--web` 启用：

```bash
uv run ramune-ida --web
```

**功能：**

- IDA 风格线性反汇编（IDA View）—— 虚拟滚动 + 双向加载
- 反编译视图 —— tree-sitter C 语法高亮 + 行级同步
- Hex View —— 字节级选择、多格式复制、虚拟滚动
- 地址空间概览条 —— 按类型着色、缩放、点击跳转
- 右键上下文菜单 —— 所有面板统一（复制地址、Xrefs、跳转）
- 键盘快捷键 —— X=交叉引用、G=搜索、Esc=返回、鼠标侧键前进/后退
- 交叉引用面板 —— 手动查询模式
- Local Types 浏览器 —— 内联展开 C 定义、嵌套类型跳转
- 搜索面板 —— 正则 + 字节模式
- AI 实时活动流 —— 按工具类型展开详情
- 可拖拽 Dock 面板布局 —— 持久化状态
- 打开数据库后自动导航到 main/start

详见 [Web UI 文档](docs/web-ui_zh.md)。

> **注意**：Web UI 前端代码主要由 AI（Claude）编写，未经过充分的代码审查。

## 目录结构

所有数据存放在统一的数据目录下（默认 `~/.ramune-ida`，可通过 `--data-dir` 或 `RAMUNE_DATA_DIR` 配置）：

| 路径 | 说明 |
|---|---|
| `<data-dir>/projects/` | 项目工作目录（IDB 文件、输出） |
| `<data-dir>/plugins/` | 外部插件目录 |

## CLI 参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `url` | `http://127.0.0.1:8000` | 传输协议地址 |
| `--worker-python` | `python` | Worker 子进程使用的 Python 解释器 |
| `--worker-mem-limit` | `0` | 单个 Worker 内存上限，如 `4G`、`512M`（0 = 不限）。基于 `RLIMIT_DATA`，无需 cgroup 权限，容器内可用 |
| `--soft-limit` | `4` | 并发 Worker 建议上限 |
| `--hard-limit` | `8` | 并发 Worker 硬上限（0 = 不限） |
| `--data-dir` | `~/.ramune-ida` | 数据目录（项目 + 插件）（`RAMUNE_DATA_DIR`） |
| `--auto-save-interval` | `300` | 自动保存间隔秒数（0 = 禁用） |
| `--output-max-length` | `20000` | 工具输出截断字符数 |
| `--exclude-tags` | — | 逗号分隔的排除标签（支持 `::*` 通配） |
| `--web` | 关闭 | 启用 Web UI（同端口；`--local` 或 `stdio://` 下强制关闭） |
| `--local` | 关闭 | 本地模式：project 使用 cwd；禁用 `/files` 端点与 Web UI；输出以绝对路径暴露 |

## 构建

### 从源码

```bash
git clone https://github.com/RamuneIDA/Ramune-ida.git
cd Ramune-ida
uv sync
uv run ramune-ida
```

### 重新构建前端

需要 Node.js >= 18：

```bash
RAMUNE_BUILD_WEB=1 uv build
```

不设 `RAMUNE_BUILD_WEB` 时，`uv build` 使用仓库中预构建的前端文件。

### Docker

需要预先构建 `ida-pro:latest` 基础镜像（含 IDA Pro）

Dockerfile 使用多阶段构建 —— Node.js 构建前端，最终镜像仅包含 Python + IDA。默认启用 Web UI。

```bash
docker build -t ramune-ida .
docker run -p 8000:8000 ramune-ida
```

| 环境变量 | 默认值 | 说明 |
|---|---|---|
| `TRANSPORT` | `http://0.0.0.0:8000` | 传输协议地址 |
| `SOFT_LIMIT` | `4` | 并发 Worker 建议上限 |
| `HARD_LIMIT` | `8` | 并发 Worker 硬上限 |
| `RAMUNE_DATA_DIR` | `/data/ramune-ida` | 数据目录（项目 + 插件） |

## 许可证

MIT
