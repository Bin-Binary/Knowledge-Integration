# Agent Frontend Console

基于 **React + TypeScript + Tailwind CSS** 构建的现代化 AI Agent 交互控制台，专为 FastAPI 流式（SSE）后端设计。支持多会话管理、全链路 `X-Trace-Id` 追踪、实时打字机输出、思考链/工具调用节点折叠展示及自定义 `User Profile` 调试。

---

## 📁 项目目录结构

```text
agent-frontend/
├── src/
│   ├── types/
│   │   └── agent.ts          # 对齐后端 ChatTurnRequest / StreamEvent 类型契约
│   ├── services/
│   │   ├── agentApi.ts       # Fetch POST SSE 流式解析器、AbortController 中断与健康检查
│   │   └── agentApi.test.ts  # SSE 半包粘包解析单元测试
│   ├── components/
│   │   └── EventBlock.tsx    # 可扩展节点事件渲染器（意图/路由/思考/工具调用）
│   ├── App.tsx               # 主状态机、会话管理与聊天布局
│   ├── index.css             # Tailwind CSS 入口样式
│   └── main.tsx              # React 挂载入口
├── start.sh                  # Linux / macOS 环境检测与一键启动脚本
├── start.ps1                 # Windows PowerShell 环境检测与一键启动脚本
├── package.json              # 项目依赖清单
└── README.md                 # 项目说明文档
```

---

## 🚀 一键环境检测与启动脚本

请根据你的操作系统，在项目根目录下创建对应的启动脚本并运行。脚本会自动执行以下检查与补全：
1. 检测 `Node.js` 与 `npm` 环境是否就绪；
2. 若缺少 `package.json` 或 `node_modules`，自动初始化并安装 `lucide-react`、`react-markdown`、`tailwindcss`、`vitest` 等核心依赖；
3. 自动检测并补全 `vite.config.ts` 与 `src/index.css` 的 Tailwind v4 配置；
4. 自动探测本地后端 `http://localhost:8000/health` 状态并给出提示；
5. 启动前端开发服务器（默认地址 `http://localhost:5173`）。

### 1. Linux / macOS 启动脚本 (`start.sh`)

在项目根目录创建 `start.sh` 并赋予执行权限（`chmod +x start.sh && ./start.sh`）：

```bash
#!/usr/bin/env bash
set -e

echo "=========================================="
echo "  🔍 Agent Frontend 环境检测与自动启动"
echo "=========================================="

# 1. 检测 Node.js 环境
if ! command -v node &> /dev/null; then
  echo "❌ [错误] 未检测到 Node.js，请先安装 Node.js (建议 v18 或更高版本): https://nodejs.org"
  exit 1
fi
echo "✅ Node.js 版本: $(node -v) | npm 版本: $(npm -v)"

# 2. 检测并自动补全 package.json
if [ ! -f "package.json" ]; then
  echo "⚠️ 未检测到 package.json，正在初始化基础配置..."
  npm init -y > /dev/null
  node -e '
    const fs = require("fs");
    const pkg = JSON.parse(fs.readFileSync("package.json", "utf8"));
    pkg.type = "module";
    pkg.scripts = {
      dev: "vite",
      build: "tsc -b && vite build",
      test: "vitest run",
      preview: "vite preview"
    };
    fs.writeFileSync("package.json", JSON.stringify(pkg, null, 2));
  '
fi

# 3. 检测并安装核心依赖
REQUIRED_PKGS=("react" "react-dom" "lucide-react" "react-markdown" "vite" "tailwindcss" "@tailwindcss/vite" "vitest")
MISSING_PKGS=0

for pkg in "${REQUIRED_PKGS[@]}"; do
  if [ ! -d "node_modules/$pkg" ]; then
    MISSING_PKGS=1
    break
  fi
done

if [ ! -d "node_modules" ] || [ $MISSING_PKGS -eq 1 ]; then
  echo "📦 检测到缺失依赖，正在自动补全安装..."
  npm install react react-dom lucide-react react-markdown
  npm install -D vite @vitejs/plugin-react typescript @types/react @types/react-dom tailwindcss @tailwindcss/vite vitest
else
  echo "✅ 所有前端依赖已就绪。"
fi

# 4. 检测并补全 Vite 与 Tailwind 配置
if [ ! -f "vite.config.ts" ]; then
  echo "⚙️ 自动生成 vite.config.ts..."
  cat << 'EOF' > vite.config.ts
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
})
EOF
fi

mkdir -p src
if [ ! -f "src/index.css" ] || ! grep -q "tailwindcss" "src/index.css"; then
  echo "🎨 自动配置 src/index.css..."
  echo '@import "tailwindcss";' > src/index.css
fi

# 5. 探测后端服务健康状态
echo "🌐 正在检测后端服务 (http://localhost:8000/health)..."
if curl -s --max-time 2 http://localhost:8000/health | grep -q "healthy"; then
  echo "✅ 后端服务运行正常 (Healthy)！"
else
  echo "⚠️ [提示] 暂未检测到本地 8000 端口后端响应，请确保 FastAPI 服务已启动或稍后在页面左侧修改 Backend URL。"
fi

# 6. 启动开发服务器
echo "🚀 正在启动前端开发服务器..."
npm run dev
```

---

### 2. Windows PowerShell 启动脚本 (`start.ps1`)

在项目根目录创建 `start.ps1`，右键“使用 PowerShell 运行”或在终端执行 `.\start.ps1`：

```powershell
$ErrorActionPreference = "Stop"

Write-Host "==========================================" -ForegroundColor Cyan
Write-Host "  [Agent Frontend] Env Check & Auto Start " -ForegroundColor Cyan
Write-Host "==========================================" -ForegroundColor Cyan

# 1. Check Node.js
if (-not (Get-Command node -ErrorAction SilentlyContinue)) {
    Write-Host "[ERROR] Node.js not found. Please install Node.js (v18+): https://nodejs.org" -ForegroundColor Red
    exit 1
}
Write-Host "[OK] Node.js: $(node -v) | npm: $(npm -v)" -ForegroundColor Green

# 2. Check & Generate clean package.json directly (avoid npm init README encoding issue)
if (-not (Test-Path "package.json")) {
    Write-Host "[INFO] Generating package.json..." -ForegroundColor Yellow
    $pkgContent = @'
{
  "name": "agent-frontend",
  "private": true,
  "version": "0.1.0",
  "type": "module",
  "scripts": {
    "dev": "vite",
    "build": "tsc -b && vite build",
    "test": "vitest run",
    "preview": "vite preview"
  }
}
'@
    [System.IO.File]::WriteAllText("$PWD\package.json", $pkgContent)
}

# 3. Check & Install Dependencies
$requiredPkgs = @("react", "react-dom", "lucide-react", "react-markdown", "vite", "tailwindcss", "@tailwindcss/vite", "vitest")
$missing = $false

foreach ($pkg in $requiredPkgs) {
    if (-not (Test-Path "node_modules\$pkg")) {
        $missing = $true
        break
    }
}

if (-not (Test-Path "node_modules") -or $missing) {
    Write-Host "[INFO] Installing dependencies (this may take a minute)..." -ForegroundColor Yellow
    npm install react react-dom lucide-react react-markdown
    npm install -D vite @vitejs/plugin-react typescript @types/react @types/react-dom tailwindcss @tailwindcss/vite vitest
} else {
    Write-Host "[OK] All dependencies are ready." -ForegroundColor Green
}

# 4. Check & Generate Vite, TS, CSS, and Entry HTML/TSX files
if (-not (Test-Path "vite.config.ts")) {
    Write-Host "[INFO] Generating vite.config.ts..." -ForegroundColor Yellow
    $viteConfig = @'
import { defineConfig } from 'vite'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'

export default defineConfig({
  plugins: [react(), tailwindcss()],
})
'@
    [System.IO.File]::WriteAllText("$PWD\vite.config.ts", $viteConfig)
}

if (-not (Test-Path "tsconfig.json")) {
    Write-Host "[INFO] Generating tsconfig.json..." -ForegroundColor Yellow
    $tsConfig = @'
{
  "compilerOptions": {
    "target": "ES2020",
    "useDefineForClassFields": true,
    "lib": ["ES2020", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "allowImportingTsExtensions": true,
    "isolatedModules": true,
    "moduleDetection": "force",
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true
  },
  "include": ["src"]
}
'@
    [System.IO.File]::WriteAllText("$PWD\tsconfig.json", $tsConfig)
}

if (-not (Test-Path "index.html")) {
    Write-Host "[INFO] Generating index.html..." -ForegroundColor Yellow
    $indexHtml = @'
<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>Agent Console</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
'@
    [System.IO.File]::WriteAllText("$PWD\index.html", $indexHtml)
}

if (-not (Test-Path "src")) {
    New-Item -ItemType Directory -Force -Path "src" | Out-Null
}

if (-not (Test-Path "src\index.css")) {
    Write-Host "[INFO] Generating src\index.css..." -ForegroundColor Yellow
    [System.IO.File]::WriteAllText("$PWD\src\index.css", '@import "tailwindcss";')
}

if (-not (Test-Path "src\main.tsx")) {
    Write-Host "[INFO] Generating src\main.tsx..." -ForegroundColor Yellow
    $mainTsx = @'
import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.tsx'
import './index.css'

ReactDOM.createRoot(document.getElementById('root')!).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
'@
    [System.IO.File]::WriteAllText("$PWD\src\main.tsx", $mainTsx)
}

# 5. Check Backend Health
Write-Host "[INFO] Checking backend health (http://localhost:8000/health)..." -ForegroundColor Cyan
try {
    $res = Invoke-RestMethod -Uri "http://localhost:8000/health" -TimeoutSec 2 -ErrorAction Stop
    if ($res.status -eq "healthy") {
        Write-Host "[OK] Backend service is Healthy!" -ForegroundColor Green
    }
} catch {
    Write-Host "[WARN] Backend not responding on port 8000. Make sure FastAPI is running or update Backend URL in UI." -ForegroundColor Yellow
}

# 6. Start Dev Server
Write-Host "[START] Starting frontend dev server..." -ForegroundColor Green
npm run dev

```

---

## 🛠️ 常用命令

| 命令 | 说明 |
| :--- | :--- |
| `npm run dev` | 启动本地开发服务器（默认 `http://localhost:5173`） |
| `npm run test` | 运行 Vitest 流式 SSE 解析单元测试 |
| `npm run build` | 执行 TypeScript 类型检查并打包生产环境静态资源至 `dist/` |

---

## 🔌 后端联调注意事项

1. **跨域配置 (CORS)**：请确保后端 `sys_cfg.server.cors_origins` 中包含前端开发地址（如 `"http://localhost:5173"` 或 `"*"`）。
2. **自定义事件扩展**：如需为后端新增的 `StreamEvent.event` 类型（如 `rag_source`、`thought`）定制专属图标，只需修改 `src/components/EventBlock.tsx` 中的 `getIcon()` 映射规则即可。
