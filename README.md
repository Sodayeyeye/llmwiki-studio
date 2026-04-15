# LLMWiki Studio

本项目是一个本地优先的知识编译平台。

它不是“上传文档后直接临时检索”的一次性问答工具，而是把原始文档持续编译成结构化 Wiki：

- 原始文档存放在 `workspace/sources/`
- 编译后的知识页存放在 `workspace/wiki/`
- 问答优先基于已编译的 Wiki 页面，而不是直接扫原文
- 支持本地 `Ollama` 和远程 `OpenAI-compatible` 模型
- 后端统一通过 `FastAPI` 提供 API
- 桌面端使用 `PyQt6`，只调用 API，不重复业务逻辑

## 1. 适合什么场景

- 个人知识库整理
- 项目资料沉淀与问答
- 本地文档长期维护
- 小到中等规模资料库的结构化编译
- 想优先使用本地模型，但保留切换远程 API 能力的场景

## 2. 项目结构

```text
app/
  api/                 FastAPI 路由
  core/                配置和应用组装
  desktop/             PyQt6 桌面端
  llm/                 模型 Provider
  models/              Pydantic 数据模型
  prompts/             外部化 Prompt 模板
  services/            核心业务流程
  storage/             文件和 SQLite 持久化
  utils/               通用工具
tests/                 测试
workspace/
  sources/             原始文档
  wiki/
    concepts/          编译后的概念页
    queries/           保存回写的问答页
    index.md           Wiki 索引
.llmwiki/
  config.yaml          本地私有配置（不建议提交）
  config.example.yaml  示例配置模板
  app.sqlite3          会话、模型预设和运行配置
```

## 3. 环境要求

- Python `3.12`
- Windows 本地桌面环境
- 本地 Ollama 时，需要 Ollama 服务正在运行
- 使用远程模型时，需要对应平台的 `base_url + api_key + model`

## 4. 安装

在项目根目录执行：

```bash
pip install -e .[dev]
```

## 5. 启动方式

启动后端：

```bash
llmwiki-studio-api
```

启动桌面端：

```bash
llmwiki-studio-desktop
```

启动后，接口文档地址：

- `http://127.0.0.1:8000/docs`
- `http://127.0.0.1:8000/redoc`

## 6. 配置与数据库

运行后会自动生成：

```text
.llmwiki/config.yaml
.llmwiki/app.sqlite3
```

推荐保留一份示例模板：

```yaml
workspace_path: D:/path/to/llmwiki-studio/workspace
#provider_type: ollama
#base_url: http://127.0.0.1:11434
#model: gemma4:e2b
#provider_type: openai_compatible
#base_url: https://api.minimaxi.com/v1
#model: MiniMax-M2.7
output_language: zh-CN
```

说明：

- `workspace_path` 是当前知识库工作区目录
- 当前真正生效的运行时配置保存在 `.llmwiki/app.sqlite3`
- `config.yaml` 更适合保留本地备注，不建议提交真实路径和密钥
- 首次启动时，如果数据库还不存在，程序会自动创建数据库并初始化配置
- 本地模式下 `api_key` 不参与调用
- 远程模式下建议在桌面端“设置”页中直接填写并保存

## 7. 本地 Ollama 与远程 API 如何切换

### 方式一：桌面端切换

打开桌面端的“设置”页后，可以直接点击：

- `本地 Ollama`
- `远程 API`

切换后会：

- 刷新当前 Provider 对应的模型预设列表
- 从 SQLite 中读取你已经保存过的模型
- `ollama` 模式自动隐藏 `API Key`
- 远程模式显示 `API Key` 遮罩值
- 支持“新增模型”，直接把新模型写入数据库

如果已经保存过远程密钥，界面会显示遮罩值，例如 `********1234`；
留空保存不会覆盖旧密钥。

### 方式二：手改配置文件

你也可以保留一个本地的 `.llmwiki/config.yaml` 作为备注模板：

```yaml
workspace_path: D:/data/llmwiki-studio/workspace
#provider_type: ollama
#base_url: http://127.0.0.1:11434
#model: gemma4:e2b
#provider_type: openai_compatible
#base_url: https://api.minimaxi.com/v1
#model: MiniMax-M2.7
#api_key: your_api_key_here
output_language: zh-CN
```

但建议你把真正的切换动作放在桌面端完成，因为当前运行时读取的是 SQLite，而不是直接读取这个 YAML。

## 8. 基本使用流程

### 1）上传文档

在“文档”页上传本地文件或导入 URL。

支持：

- Markdown
- TXT
- PDF
- DOCX
- URL 抓取

文档会被统一整理成 `workspace/sources/<分类>/xxx.md`。

### 2）编译 Wiki

上传文档后，点击“编译 Wiki”。

编译会做这些事：

- 扫描 `sources/`
- 增量检测新增和修改过的文档
- 抽取概念
- 生成 `wiki/concepts/*.md`
- 更新 `wiki/index.md`

它不是每次都全量重编，而是优先做增量处理。

### 3）运行 Lint

`Lint` 是质量检查，不是生成流程。

它主要检查：

- 断链
- 空页面
- 摘要缺失
- 孤儿页
- 引用问题

### 4）问答

问答流程不是直接把原始文档全文塞给模型，而是：

1. 先看 `wiki/index.md` 和候选页面摘要
2. 选择相关页面
3. 再读取相关 Wiki 页全文
4. 基于会话历史和页面内容生成答案

这样做的目标是让问答更稳定、更可维护。

### 5）保存回答

如果某次回答质量不错，可以保存到：

```text
workspace/wiki/queries/
```

这样后续问答也可以复用这些沉淀内容。

## 9. 这个项目的核心设计

- `API-first`：桌面端、未来 Web 端、脚本端都统一走 API
- `Local-first`：优先支持本地 Ollama，同时兼容远程模型
- `Knowledge Compiler`：从 source 编译成 Wiki，而不是单次检索
- `Prompt Externalization`：Prompt 放在 `app/prompts/`，不写死在代码里
- `Incremental Compile`：通过状态和哈希减少重复编译
- `Chapter Slicing`：长文档先切片，再按概念生成页面，减少内容串页
- `Desktop Friendly`：PyQt6 桌面端直接切换本地/远程模式，更适合日常使用

## 10. 当前主要页面

- 设置页：工作区、Provider、模型、接口地址、API Key、健康检查
- 文档页：上传文件、导入 URL、查看来源列表
- 编译页：启动编译、运行 Lint、查看任务进度和日志
- 问答页：提问、查看会话、保存最近回答
- Wiki 页：查看概念页、问答页和索引

## 11. 常见问题

### 上传后为什么还看不到 Wiki 页面？

因为上传只是在保存原始文档，真正生成知识页还需要执行一次“编译 Wiki”。

### 编译和 Lint 有什么区别？

- 编译：生成或更新 Wiki 页面
- Lint：检查已有 Wiki 的质量

### 为什么 API Key 不直接明文显示？

界面只显示遮罩值，是为了避免误暴露敏感信息。
如果需要替换密钥，直接在设置页重新输入并保存即可。

## 12. 开发验证

本项目当前建议使用以下命令做基础验证：

```bash
python -m pytest -q
python -m compileall app tests
```

如果你准备继续扩展这个项目，建议优先从以下方向演进：

- Web 前端
- 问答后台任务化
- 多工作区管理
- 更强的 PDF / OCR 能力
- 更细粒度的章节切片与概念聚合策略

## 13. 发布到 GitHub 前要做什么

本项目包含本地数据、聊天记录和模型配置，发布到 GitHub 前建议：

- 不要提交 `workspace/`
- 不要提交 `.llmwiki/config.yaml`
- 不要提交 `.llmwiki/app.sqlite3`
- 不要提交日志、缓存和 IDE 文件

建议保留并提交：

- `app/`
- `tests/`
- `pyproject.toml`
- `README.md`
- `.llmwiki/config.example.yaml`

项目根目录已经提供推荐的 `.gitignore`，会默认忽略这些本地敏感文件。

如果其他人克隆你的仓库后第一次运行：

- 程序会自动创建 `.llmwiki/app.sqlite3`
- 程序会自动初始化需要的表结构
- 用户只需要自己配置工作区、Ollama 或远程 API 即可
