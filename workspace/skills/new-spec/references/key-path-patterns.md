# 关键路径识别模式

## 概述

在探索代码仓时，AI应基于任务目标识别关键路径，避免盲目遍历整个代码库。本文档提供常见场景的关键路径模式供参考。

---

## 一、通用排除目录

以下目录通常与业务逻辑无关，探索时应忽略：

| 目录 | 说明 |
|------|------|
| `.git/` | Git元数据 |
| `node_modules/` | 依赖包 |
| `build/` | 构建产物 |
| `dist/` | 打包产物 |
| `.venv/` / `venv/` | Python虚拟环境 |
| `__pycache__/` | Python缓存 |
| `.idea/` / `.vscode/` | IDE配置 |
| `vendor/` | 第三方依赖 |

---

## 二、按领域分类的关键路径

### 2.1 流水线/构建相关

| 任务目标 | 关键路径 |
|----------|----------|
| 了解流水线结构 | `pipeline-workflow/`、`ci-config/`、`.gitlab-ci.yml`、`Jenkinsfile` |
| 了解构建流程 | `CMakeLists.txt`、`package-config.json`、`source-config.json` |
| 了解交付配置 | `delivery-config.json`、`HWX_delivery_info.json` |

### 2.2 前端/后端服务相关

| 任务目标 | 关键路径 |
|----------|----------|
| 了解服务架构 | `src/main/`、`services/`、`controllers/` |
| 了解API接口 | `src/api/`、`routes/`、`endpoints/` |
| 了解数据模型 | `src/models/`、`domain/`、`entities/` |

### 2.3 文档/配置相关

| 任务目标 | 关键路径 |
|----------|----------|
| 了解项目规范 | `docs/`、`SPEC.md`、`README.md` |
| 了解配置管理 | `config/`、`conf/`、`.env*` |

---

## 三、关键文件识别

### 3.1 入口文件特征

- `main.go`、`main.java`、`main.ts`、`app.js`、`index.js`
- `main.rs`、`main.py`、`Program.cs`
- `app.dart`、`main.dart`

### 3.2 配置文件特征

- `package.json`、`Cargo.toml`、`go.mod`、`pom.xml`、`build.gradle`
- `CMakeLists.txt`、`Makefile`、`BUILD`
- `*.config.js`、`*.config.ts`、`application.yml`、`application.properties`

### 3.3 测试文件特征

- `*_test.go`、`*Test.java`、`*.test.ts`、`*.spec.ts`
- `test/`、`tests/`、`__tests__/`

---

## 四、探索策略

### 4.1 BFS vs DFS

| 场景 | 推荐策略 |
|------|----------|
| 寻找特定类型的文件 | DFS（深度优先） |
| 了解整体结构 | BFS（广度优先） |
| 定位问题根因 | DFS（沿调用链深入） |
| 获取概览 | BFS（逐层展开） |

### 4.2 探索深度控制

- 通常探索到第3-4层目录即可获取关键信息
- 遇到关键文件时，深入查看其内容
- 无关目录立即跳过，不深入遍历

### 4.3 关键路径推断流程

```
用户描述 → 提取领域关键词 →
├── 是构建/流水线相关？ → 关注 CMakeLists.txt、配置文件
├── 是服务/API相关？ → 关注 src/、routes/、controllers/
├── 是文档/规范相关？ → 关注 docs/、README.md
└── 是通用探索？ → 从项目根目录结构开始，按需深入
```

---

## 五、实际代码仓示例

### 5.1 OSN9800 CI项目结构

```
OSN9800_CI/
├── cmake/                  # 关键：构建配置
│   ├── superbuild/
│   └── ...
├── src/                    # 关键：源代码
├── docs/                   # 文档
├── scripts/                # 脚本
└── tests/                  # 测试
```

### 5.2 Node.js项目结构

```
project/
├── src/                    # 关键：源代码
│   ├── controllers/        # 控制器
│   ├── services/           # 服务
│   └── models/             # 模型
├── config/                 # 配置
├── tests/                  # 测试
└── package.json            # 关键：依赖和脚本
```

---

## 六、实践建议

1. **先广度后深度**：先用Glob快速扫描目录结构，确定关键路径后再深入
2. **跳过无效路径**：遇到排除目录立即跳过，不浪费时间
3. **关注配置文件**：配置文件通常包含项目结构和依赖信息
4. **沿调用链探索**：找到关键入口后，沿调用链深入理解逻辑
5. **善用grep**：知道要找什么时，直接用grep比遍历更高效
