# MUSE SWAP Workbench

[English Documentation](./README.en.md)

本地优先的 AI 视频人物替换工作台（FastAPI + React 19 + SQLite + Playwright CDP），提供从视频导入、人物扫片识别、分镜交接包（ZIP）自动生成校验、到推送至 Muse 渲染与本地上下对比合成的一体化流程。

## 效果展示

### 案例一：室内说唱 MV 整人替换

左：原片 ｜ 右：替换后成片（`1440×1080 @ 60fps`，全片 704 帧对齐）

![Before and After Demo - Rap MV](./assets/demo/iceman_preview.gif)

原片 / 五视图角色参考 / 替换后成片：

![Original, Character Reference, and Swapped](./assets/demo/iceman_poster.jpg)

完整带原声高清视频（GitHub Release 附件）：
- [上下对比版（4.6 MB，`iceman_comparison.mp4`）](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/iceman_comparison.mp4)
- [替换成片（7.8 MB，`iceman_swapped.mp4`）](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/iceman_swapped.mp4)
- [原片素材（24.1 MB，`iceman_original.mp4`）](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/iceman_original.mp4)

### 案例二：球场庆祝多人互动替换（含拥抱遮挡与运动模糊）

左：原片 ｜ 右：替换后成片（`1920×1080 @ 30fps`，全片 361 帧对齐）

![Before and After Demo - Stadium Celebration](./assets/demo/enzo_preview.gif)

![Original vs Swapped - Occlusion Frame](./assets/demo/enzo_poster.jpg)

完整带原声高清视频（GitHub Release 附件）：
- [上下对比版（7.2 MB，`enzo_comparison.mp4`）](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/enzo_comparison.mp4)
- [替换成片（19.3 MB，`enzo_swapped.mp4`）](https://github.com/xiaoAChenn/muse-swap-workbench/releases/download/v1.0.0/enzo_swapped.mp4)

## 核心特性

- **零外部 Skill 依赖**：内置精简的视频抽帧、切点检测、网格拼图生成、提示词模板渲染、SHA256 校验与 `< 25 MB` 自动压码率打包器（`backend/app/packager/`）。
- **可插拔双 AI 引擎**：
  - `agy` CLI（本机安装 Antigravity CLI 时自动优先调用，支持动态拉取模型与思考强度）。
  - **直连多模态 API**（无 CLI 时开箱即用）：支持 **OpenAI 兼容接口**（OpenAI、OpenRouter、Qwen VL、Doubao 等）与 **Google Gemini 原生 REST API**，API Key 脱敏存储并内置「测试连接」按钮。
- **跨平台工具自动探测**：FFmpeg 自动按 `runtime/ffmpeg/`（便携包内置）→ 系统 `PATH` 原生 → Windows `WSL` 兜底顺序探测；浏览器自动探测 Chrome / Chromium / Edge。
- **多账号隔离 & 可热改选择器**：每个 Muse 账号使用独立持久化浏览器 Profile 目录，遇登录或验证码自动暂停交由人工接管；页面选择器外置于 `data/muse_selectors.json`，可在设置页直接修改生效。
- **隐私安全**：所有任务数据、角色图片、SQLite 数据库与浏览器登录态均只保存在本地 `data/` 目录，已被 `.gitignore` 严格忽略。

## 工作流

```text
上传本地视频 → 内置 packager 抽帧/切点检测/生成网格图
             → AI 引擎识别人物（扫片模式）或直接绑定角色
             → AI 引擎生成分镜计划 plan.json
             → 内置 packager 切片 + 渲染提示词 + SHA256 校验 + 打包 handoff.zip (<25MB)
             → 通过独立 Chrome/Edge Profile 推送 ZIP 与首轮提示词至 Muse
             → 下载成片后回传本地，一键合成纯净上下对比版 MP4
```

## 快速开始

### 方式一：Windows 免安装便携包

1. 从 Releases 下载 `muse-swap-workbench-win64-portable.zip` 并解压到任意目录。
2. 双击 `start.bat`，服务启动后会自动打开 `http://127.0.0.1:18765`。
3. 如便携包未附带 FFmpeg，请先在系统安装 FFmpeg 并加入 `PATH`（或将其放入 `runtime/ffmpeg/`）。

### 方式二：从源码运行（开发者）

前置要求：Python 3.11+、Node.js 20+、`pnpm`、FFmpeg、Chrome/Edge。

```powershell
# 1. 克隆仓库
git clone https://github.com/xiaoAChenn/muse-swap-workbench.git
cd muse-swap-workbench

# 2. 一键初始化虚拟环境、安装依赖并构建前端（Windows）
.\scripts\setup_dev.ps1

# 3. 启动工作台
.\start.bat
```

macOS / Linux 手动启动：

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r backend/requirements.txt
cd frontend && pnpm install --frozen-lockfile && pnpm build && cd ..
python backend/run_server.py
```

## 配置 AI 执行引擎

打开浏览器进入 **「账号与设置」**：

1. **自动模式（默认）**：检测到本机 `agy` CLI 时优先使用；否则回退到已配置的 API Key。
2. **多模态 API**：选择「OpenAI 兼容接口」或「Gemini 原生接口」，填写 Base URL、模型名与 API Key，点击「测试连接」验证通过后保存。
3. **本机 `agy` CLI**：留空路径时自动探测 `PATH`，也可填入绝对路径并刷新模型列表。

环境变量覆盖说明详见 [`.env.example`](./.env.example)。

## 构建 Windows 便携包

项目内置可复现的便携包构建脚本（自动拉取 Python 3.12 Embeddable、安装后端依赖、构建前端并输出到 `release/`）：

```powershell
# 标准便携包（不包含 ffmpeg，体积较小）
.\scripts\build_portable.ps1

# 附带本机 ffmpeg/ffprobe（开箱即用）
.\scripts\build_portable.ps1 -IncludeFFmpeg
```

## 开源许可

本项目基于 [MIT License](./LICENSE) 开源。使用本工具处理视频与调用第三方 AI 服务时，请遵守相关平台条款、肖像权及版权规定。
