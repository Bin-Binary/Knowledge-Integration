---
title: {{title}}
type: architecture
created: {{created}}
updated: {{updated}}
repo: {{repo}}
confidence: <!-- 填:high|medium|low -->
status: active
---

# {{title}}
> <!-- 填:技术栈 / 分层 / 最重要的入口,前三行让 agent 抓住全貌 -->

## 架构分层
<!-- 
撰写指引:
- 以mermaid图描述代码仓的分层架构，每层标注职责说明
- 分层粒度依据代码仓实际的目录组织方式确定
- 示例:
  ```mermaid
  flowchart TD
      Shell[命令行/网管适配层] --> Core[业务核心层]
      Core --> Platform[平台公共层]
      Platform --> HW[硬件适配层]
  ```
-->

## 目录结构
<!-- 
撰写指引:
- 以目录树展示代码仓物理路径，深度控制在体现架构分层的层级（2~3层）
- 每个目录标注职责说明
- 示例:
  ```
  {repo}/
  ├── {dir1}/            # {目录职责}
  │   ├── src/           # 源码实现
  │   └── include/       # 头文件
  ├── {dir2}/            # {目录职责}
  └── {dir3}/            # {目录职责}
  ```
-->

## 构建体系
<!-- 
撰写指引:
- 说明构建系统类型（CMake/Make/Autotools等）
- 列举关键构建文件的位置与作用（如 CMakeLists.txt, build.sh）
- 说明发布包（Package）划分及各发布包包含的核心编译目标
- 示例:
  - 构建系统: CMake
  - 入口脚本: build/build.sh <ARCH_TYPE> <BUILD_TARGET>
  - 发布包: {package_name}（包含 {source_file1}, {source_file2} 等）
-->

## 核心模块（仓库路由）
<!-- 
撰写指引:
- 列举代码仓内的核心模块，每条包含：模块名 → 目录位置 → 职责说明 → 子模块设计页链接
- 模块粒度对应代码仓中具备独立目录的编译单元或功能单元
- 示例:
  - {子模块名} → `{源码目录}` → {职责说明} → [[repos/{repo}/submodules/{topic}/子模块设计]]
-->
