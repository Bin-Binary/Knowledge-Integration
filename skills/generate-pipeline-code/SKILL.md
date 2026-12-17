---
name: generate-pipeline-code
description: |-
  自动规划并生成/修改光产品线（OSN1800/OSN9800/DC908）的流水线代码：cp2.0（.codehub 目录）与云龙 cb（cloudbuild 目录）的 yaml、脚本及其他配置，覆盖版本、代码检查、门禁三大业务。
  触发场景：生成流水线配置、修改流水线yaml、部署cp2工程、新增编译任务、新增设备类型、切换cp2、WeBuild迁移CP2、修改代码检查规则集/工具版本、门禁任务部署、版本号修改（pdt_version 刷新/恢复/主线切换）、CMC依赖文件修改（新增依赖/回收/组件切换/版本归档）、门禁环境工具配置更新（tools_config 条目级变更：工具升级/identifier更新/debug标记）。
  示例：为br_OSN1800_V100R023C10SPC100_hotfixes分支部署cp2版本级工程；在osn600_compile_gate.yml新增编译任务；将osn1800流水线版本从V100R026升级到V100R023；OSN9800四个子产品version_micro递增刷新；cmc/include 共享组件版本归档升级。
temperature: 0.3
permissions:
  - read_workspace
  - write_workspace
  - execute_commands
---

# 生成流水线代码

## 任务目标

实现目标应用范围内的流水线 yaml、脚本以及其他配置代码的**自动规划修改**。收到需求后，先检索知识库确认业务背景与范式，再按对应场景流程生成或修改代码，最后验证并提交 MR。

## 应用范围

| 维度 | 范围 |
|---|---|
| 流水线类型 | cp2.0（CloudPipeline 2.0，代码承载 `.codehub/`）、cb（CloudDragon Build 云龙，代码承载 `cloudbuild/`） |
| 产品 | osn1800、osn9800、dc908（及 ef3000/utc/ont/osn600 等同类产品） |
| 业务 | 版本（cp2 入口 + cb 执行）、代码检查（cp2 入口 + cb 执行）、门禁（cp2） |

## 典型场景与流程文档

按业务 → 场景定位处理流程，先读 `references/spec/` 对应文档再动手：

| 业务 | 场景 | 流程文档 |
|---|---|---|
| 版本 | WeBuild 版本流水线迁移 CP2 | `references/spec/version-webuild-to-cp2.md` |
| 版本 | 为 br_XXX 分支部署 cp2 版本级工程 | `references/spec/version-cp2revise.md` |
| 版本 | 云龙 fullbuild.yml 全量构建流水线生成/修改 | `references/spec/version-fullbuild-cloudbuild.md` |
| 版本 | 全量源码构建新增平台模块（manifest + 构建仓 + 构建仓脚本三仓联动） | `references/spec/fullbuild-add-platform-module.md` |
| 版本 | 新分支流水线配置部署（manifest + pipeline 双仓） | `references/spec/pipeline-branch-deploy.md` |
| 版本 | 版本号修改（pdt_version JSON 字段更新：刷新/恢复/主线切换） | `references/spec/version-number-revise.md` |
| 版本 | CMC 依赖文件修改（新增/回收/组件切换/版本归档） | `references/spec/cmc-dependency-revise.md` |
| 代码检查 | 代码检查流水线配置修改（版本/规则集/分支适配） | `references/spec/codecheck-yml-revise.md` |
| 代码检查 | 新增设备类型（pipeline 仓 + CI 仓） | `references/spec/codecheck-add-device.md` |
| 门禁 | 新增流水线编译/检查任务 | `references/spec/gate-add-pipeline-job.md` |
| 门禁 | 门禁环境工具配置修改（tools_config 条目级变更） | `references/spec/env-tools-config-revise.md` |
| 门禁 | OBL/WeBuild 门禁切换 CP2 | `references/spec/gate-obl-to-cp2.md` |
| 门禁 | codexml 切换仓库模式 | `references/spec/gate-codexml-to-repo.md` |
| 门禁 | workflow 重构优化范式 | `references/spec/gate-workflow-refactor.md` |
| 公共 | CI 代码修改与 MR 提交（中心仓/单仓） | `references/spec/ci-code-modification-mr.md` |
| 公共 | 上库操作（提交与 MR 合入申请，git mr / git mm upload） | `references/spec/upload-code-to-codehub.md` |

## 工作流程

### 步骤 0：需求澄清

收集必要信息并确认后再推进：

| 信息 | 说明 | 示例 |
|---|---|---|
| 业务/场景 | 版本/代码检查/门禁，cp2 还是 cb | 门禁新增编译任务 |
| 目标分支 | 分支名或分支关键词 | br_OSN1800_V100R023C10SPC100_hotfixes |
| 目标产品 | 18/98/908 等 | osn1800 |
| 修改内容 | 新增/修改/删除的 job、变量、规则集等 | 新增 compile_xxx 任务 |
| DTS 单号 | MR 提交必需 | DTS2026011224552 |

### 步骤 1：知识检索（强制）

**【强制】任何流水线代码生成/修改前，必须先用 `okl-query` 检索知识库**，确认：

1. 业务背景与流程：`code-kb/global/framework/`（版本业务/门禁业务/代码检查业务/CP2流水线/云龙流水线）
2. 已有范式与契约：`code-kb/global/contracts/`、`code-kb/global/domains/`
3. 产品仓实现：`code-kb/repos/OSN9800_CI/`（submodules、flows）

禁止凭猜测或惯性思维直接改写，必须先确认规范。

### 步骤 2：定位并下载代码

根据目标仓管理方式下载代码：

- **中心仓（git-mm）**：`git mm init -u <manifest> -b <分支> -m <xml> -g <group>` → `git mm sync` → `git mm start <本地分支> --all`
- **单仓（git）**：`git clone -b <分支> <url>`

相关代码仓清单见 `references/codehubs/codehub-list.md`。

### 步骤 3：生成/修改代码

按场景读取 `references/spec/` 对应流程文档，严格执行其中的范式与步骤。通用要点：

- cp2.0 配置位于目标仓 `.codehub/` 下：`actions/`、`envs/`、`vars/`、`workflows/`（version/mr/fullcode/personal）、`config/job_trigger/`
- 云龙配置位于 `cloudbuild/` 下：`fullbuild.yml`（主入口 condition 路由）+ `function_*.yml`（功能子流水线）
- 代码检查配置位于 `.codecheck/` 下
- **严禁跳过场景识别**（hotfix/release/feature），分支关键词决定处理分支
- **修改前基线比对（强制）**：修改前先 `git log` 定位需求对应 commit → 确认目标仓当前态（是否已处目标态）→ 界定本次改动文件集与配套（vars+workflow 联动、主脚本+被调模块同改）→ 确定目标值的精确来源（产品版本表/基线映射/commit diff），**禁止臆造版本号、哈希、identifier 等精确值**。判读基线是否"已目标态"后再动手，避免漏改/错改文件。

### 步骤 4：验证

- 文件结构：`.codehub/` 四类文件（actions/envs/vars/workflows）完整，命名合规
- 引用完整性：grep 所有 `${{ vars.xxx }}` / `${{ env.xxx }}` 变量，确认 vars/envs 已定义
- 语法规范：对照 `references/common/cp2-codehub-structure.md` 的语法要点
- 触发文件：`if: job_trigger("xxx.xml")` 引用的 xml 必须存在于 `config/job_trigger/`

### 步骤 5：提交 MR

- 获取 DTS 单号
- 中心仓：`git mm upload -y`；单仓：`git mr -y`；禁止 `git push`（公共仓不允许独立创建 MR）
- 提交信息格式：`[AI生成][CodeAgent][<仓标识>] <修改简述>` + `[issue id]<DTS单号>`

## 失败模式规避（评测沉淀）

| 失败模式 | 表现 | 规避方法 |
|---|---|---|
| 版本值/哈希臆造 | 占位符或猜值（-T/-M/-S 错值、identifier 编造） | 精确值一律从仓内基线/历史 commit diff/产品版本表获取，禁止臆造 |
| 升降方向误判 | 版本需求是降级/回退，推导成升级 | 修改前对比需求文字方向与仓内历史提交范式，不预设"总是升级" |
| off-by-one 基准错位 | micro 与 B 编号基准错位 | micro 从目标 cmc 串的 B 编号解析，不从旧值 +1 猜测 |
| 基线状态误判 | 基线已处目标态仍重复修改 / 漏改 | 步骤 3 基线比对：git log 定位 commit → 确认当前态 → 界定文件集 |
| 刷新型提交误判 | 仅刷新触发、无实质变更的提交被当成实质修改 | 区分"刷新型"与"实质变更"；条目内部变更（identifier/版本对/删除条目）需逐条检查 |
| 参数未对齐范式 | 新增任务参数结构与同仓既有任务不一致 | 新增任务必须参考同仓同类任务模板复制参数结构（-P/-T/-M/-S/-C） |
| 跨提交过度推导 | 把多个历史提交的修改合并进一次推导 | 以单一需求对应 commit 的 diff 为界，不跨提交合并 |
| 同类文件全集遗漏 | 版本适配/升级只改单一文件，遗漏同仓同语义同构文件（如只改 `osn9800_check_gate.yml` 漏 `osn9800_cloudbuild_buildcheck_gate.yml`） | 修改前 grep 同类型/同语义文件全集（如 `*check_gate*.yml`），确认所有应同步修改的目标文件再动手 |
| 透传双端联动遗漏 | 参数透传/子流水线调用只改触发方，遗漏被触发方（如只改 daily 透传 tag_name/products，漏 hlt_version 的 inputs 默认值同步） | 参数透传类修改必须检查调用方与被调用方两端；被调用方 inputs 默认值/参数定义如有变更需同步 |
| 自动刷新提交态锚定偏移 | 自动刷新类需求锚定错误提交态（推到相邻递增提交或后续主线切换态），after 值整体偏移 | 锚定需求对应 commit 的当次态；仓内多条相似递增提交并存时，结合需求方向词与日期/顺序定位目标 commit，不取"最新态"；micro 从目标 cmc 串 B 编号解析，不从旧值+1 猜测 |

## 关键规范

| 项 | 规范 |
|---|---|
| 凭证 | `credentialIds: "['1','2']"`（写法固定） |
| 参数组 | `BUILD_PROJECT_GROUP_PARAM_ID: "[1,2]"` |
| 容器镜像 | 必须使用基于镜像模板制作的镜像，禁止使用基础镜像 |
| runs-on | `./cloudbuild_fullcode_16u@latest`（`@latest` 固定写法） |
| fullcode 仓库 | 不能配置 push 触发 |
| workflows 命名 | 名称不能以数字开头 |
| `on.workflow_dispatch.branches` | 严禁使用 `**` 通配符，必须填写具体分支 |
| 明文 token | 禁止明文，必须使用私密参数 `${{ secrets.xxx }}` |

## 知识框架索引（okl-query 检索指引）

按 `ci-frame.md` 知识地图定位知识：

1. 确定业务归属顶层分类：CI工具 / 构建环境 / 源码管理 / 版本业务 / 门禁业务 / 代码检查业务 / 个人构建业务
2. 通过 `code-kb/global/framework/` 对应框架页找到子分类与关键知识
3. 关联到产品仓 `code-kb/repos/` 与流程 `code-kb/repos/*/flows/`

场景参考：CI 业务知识体系全景见 `knowledges/ci/frame.md`。

## references 目录结构

```
generate-pipeline-code/
|-- SKILL.md                          # 本文件：工作流程、典型场景、规范
|-- references/                       # 各场景处理流程、相关知识、代码仓
    |-- README.md                     # references 索引
    |-- spec/                         # 各场景处理流程（蒸馏自实例任务与他人spec）
    |   |-- version-webuild-to-cp2.md
    |   |-- version-cp2revise.md
    |   |-- version-fullbuild-cloudbuild.md
    |   |-- pipeline-branch-deploy.md
    |   |-- version-number-revise.md
    |   |-- cmc-dependency-revise.md
    |   |-- codecheck-yml-revise.md
    |   |-- codecheck-add-device.md
    |   |-- gate-add-pipeline-job.md
    |   |-- env-tools-config-revise.md
    |   |-- gate-obl-to-cp2.md
    |   |-- gate-codexml-to-repo.md
    |   |-- gate-workflow-refactor.md
    |   |-- ci-code-modification-mr.md
    |   `-- upload-code-to-codehub.md
    |-- common/                       # 跨场景通用知识（语法、下载、凭证、命名）
    |   |-- cp2-codehub-structure.md
    |   |-- cloudbuild-cb.md
    |   |-- git-mm-workflow.md
    |   |-- credentials-and-params.md
    |   `-- naming-conventions.md
    `-- codehubs/                     # 相关代码仓清单
        `-- codehub-list.md
```

## 相关代码仓

见 `references/codehubs/codehub-list.md`（manifest 中心仓、pipeline 仓、build 仓、pdt_version 仓等，含管理方式与用途）。
