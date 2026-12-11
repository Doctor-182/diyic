# VRC 同传 · Next.js 控制台

这是 VRChat 实时同传项目唯一的网页前端，用 `Next.js` + `React` + `shadcn/ui` 实现，适合在电脑浏览器里管理整条语音链路。

## 1. 它包含什么

- **数据概览**：一张仪表盘汇总运行状态、当前链路数量、延迟指标和丢段情况。
- **实时转译**：查看 A 链、B 链的最新句子、延迟、引擎和错误，直接开关链路；右栏提供“快捷说一句”和“说话人”面板。
- **声音设备**：选择麦克风、输出设备、VRChat 回环，查看实时电平，播放测试音。
- **定制人设**：切换内置音色、克隆自己的声音、选择说话人设、调整语速。
- **屏幕识别**：框选 OCR 区域、抓一帧、查看裁图和识别结果。
- **配置中心**：语言方向、ASR 引擎、百炼 Key、精修/回声/预合成等开关。
- **主题外观**：在“更换主题”页切换 `shadcn/ui` 官方 `Neutral`、`Stone`、`Zinc`、`Mauve`、`Olive`、`Mist` 基础色；右上角太阳/月亮按钮单独切换明亮与黑暗模式，桌面侧栏可收起为图标栏并再次展开。
- **接口调试**：启动时读取后端 `/api/openapi.json`，自动同步新增或删除的接口；保留中文说明，支持直接编辑 JSON、发送请求、SSE 和图片响应。
- **预留入口**：侧栏预留“语言学习”的聊天记录、词汇抽查和“素材切片”的游玩录播、快速剪辑，当前显示“待上线”且不可点击。

## 2. 先启动后端

新前端只是界面，真正的语音处理仍在 Python 后端。先在 `work-vrc-diyic-backend` 目录设置环境变量并启动后端：

```powershell
# Windows PowerShell：进入后端目录后执行
cd .\work-vrc-diyic-backend
$env:PYTHONPATH = (Get-Location).Path
$env:PYTHONIOENCODING = 'utf-8'
$env:PYTHONUNBUFFERED = '1'
python -m vrdub.app
```

后端只监听本机 `http://127.0.0.1:8899/`，不会自动打开浏览器。配置、数据、日志固定写在后端目录的 `.config`、`.data`、`.log`，不需要设置 `VRDUB_ROOT` 或 `VRDUB_HOME`。等 `/api/health` 能看到 JSON，再启动新前端。

## 3. 启动新前端

### 3.1.Windows

```powershell
# 进入新前端目录
cd .\work-vrc-diyic-frontend\shadcn-web

# 首次运行安装依赖；之后依赖没变可以跳过
npm install

# 启动开发服务器，默认 http://127.0.0.1:3399
npm run dev
```

如果 `3399` 被占用，可以换端口：

```powershell
npm run dev -- -p 3400
```

### 3.2.Linux 或 Mac

```bash
# 进入新前端目录
cd work-vrc-diyic-frontend/shadcn-web

# 首次运行安装依赖；之后依赖没变可以跳过
npm install

# 启动开发服务器，默认 http://127.0.0.1:3399
npm run dev
```

## 4. 生产模式

```powershell
cd .\work-vrc-diyic-frontend\shadcn-web
npm install
npm run build
npm run start
```

`next start` 默认也监听 `3399`。如果后端不在默认地址，可以在启动前设置服务端环境变量：

```powershell
$env:VRDUB_BACKEND_URL = "http://127.0.0.1:8899"
npm run start
```

## 5. 跨域是怎么解决的

浏览器只访问 `http://127.0.0.1:3399`。前端所有请求先到同源的 `/api/backend/*`，再由 `src/app/api/backend/[...path]/route.ts` 在服务端转发到 `http://127.0.0.1:8899/api/*`。因此：

- **同源请求**：浏览器不需要直连 `8899`，不会触发跨域限制。
- **SSE 转发**：`/api/backend/events` 会保持流式响应，音频电平可以实时更新。
- **后端地址**：默认 `http://127.0.0.1:8899`；需要改端口时设置 `VRDUB_BACKEND_URL`。
- **Nginx 反代**：如果把前端放到域名下，只要把 `/api/backend` 反代到同一个 Next 服务即可，不需要额外 CORS 头。

## 6. 常用命令

```powershell
npm run dev        # 开发模式，热更新
npm run build      # 生产构建
npm run start      # 启动生产构建
npm run lint       # ESLint 检查
npm run typecheck  # TypeScript 类型检查
```

## 7. 目录说明

```text
src/
├─ app/                         Next.js App Router
│  ├─ api/backend/[...path]/    同源反向代理，解决跨域和 SSE
│  ├─ globals.css              Tailwind、六套官方主题色与全局样式
│  ├─ layout.tsx               页面 metadata、根布局和首屏主题脚本
│  └─ page.tsx                 挂载全局后端连接
├─ components/
│  ├─ ui/                      shadcn/ui 基础组件
│  ├─ views/                   8 个业务页面（含更换主题）
│  ├─ backend-provider.tsx     轮询状态、保存配置、Toast
│  ├─ ui-bits.tsx              页面通用卡片、状态标签、指标块
│  ├─ theme-provider.tsx       next-themes 明暗模式上下文
│  ├─ theme-toggle.tsx         顶部太阳/月亮切换按钮
│  ├─ ui-theme.tsx             官方基础色选择与 data-theme 同步
│  └─ workspace.tsx            侧栏、移动端导航、顶部快捷操作
└─ lib/
   ├─ api.ts                   所有后端请求封装
   ├─ endpoints.ts             接口调试页的 41 个内置接口说明（运行时与 OpenAPI 合并）
   ├─ format.ts                时间、版本、语言、数字格式化
   ├─ themes.ts                六套官方基础色与首屏主题脚本
   └─ types.ts                 后端状态和配置类型
```

## 8. 说明

- 这个前端不会自己拉起 Python 后端，也不会修改后端配置；它只通过 HTTP 调接口。
- 所有密钥都留在 Python 后端的 `.env.local` 中，浏览器只拿到“是否已配置”和尾号。
- 旧版 `web/` 已删除，后端只提供 API；新版控制台是唯一前端，不要同时启动多个前端进程修改同一条链路。
