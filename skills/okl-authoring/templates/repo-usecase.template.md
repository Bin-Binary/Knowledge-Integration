---
title: {{title}}
type: repo-usecase
created: {{created}}
updated: {{updated}}
repo: {{repo}}
sources:
  - <!-- 入口path:func() -->
confidence: <!-- high|medium|low -->
status: active
entry-point:
  - <!-- path:func() -->
domain:
  - <!-- 业务域 -->
---

# {{场景名称}}

**场景ID**: <!-- OKL-USERINPUT: 代码中无场景ID概念，需人工命名 --> {{scene-id}}  
**模块**: {{模块路径}}  
**分类**: <!-- OKL-USERINPUT: 函数签名可提供线索(GET/POST)，但"批量""定时""兜底"等分类需人工判定 --> 查询/写入/批量/定时/回调/兜底  
**入口**: {{入口函数}}  

## 业务流程概览
<!-- OKL-USERINPUT: 调用链可逆向提取，但"业务步骤描述"需人工组织语言，代码无法自动生成业务语义 -->

**流程列表**
1. 步骤1描述
2. 步骤2描述

**流程图**
```mermaid
graph TD
    A[开始] --> B[步骤1]
    B --> C[步骤2]
    C --> D[结束]
```

## 整体架构

```mermaid
sequenceDiagram
    participant A as 上游
    participant B as 本场景
    participant C as 下游
    A->>B: 输入数据
    B->>C: 输出数据
```

## 前置约束

**环境要求**
<!-- OKL-USERINPUT: 运行环境与依赖服务就绪条件，代码不表达"需要哪些服务先就绪"，需人工归纳 -->
- 运行环境、依赖服务、配置开关

**输入校验**
- 参数合法性、权限、资源就绪判断

## 详细业务流程

1. **步骤1**: {{行为描述}} `[标签:自由新增|照搬或调用|模糊待澄清|需进一步拆解]`
   <!-- OKL-USERINPUT: 步骤标签需人工判断(是新增/复用/待澄清/需拆解)，代码无法表达逻辑归属；"照搬或调用"须写明 path:func() -->
   - 操作: 模块/服务
   - 读写: 资源明细
   - 调用: 函数/接口
   - 分支: 条件逻辑
   - 标签说明:
     - 自由新增: 无外部依赖，说明处理逻辑
     - 照搬或调用: 可复用代码位置 `path:func()`
     - 模糊待澄清: 需澄清处理过程，参考入口 `path:func()`
     - 需进一步拆解: 需识别内部逻辑并定性

2. **步骤2**: ...

## 输入输出

**输入数据格式**
<!-- OKL-USERINPUT: 参数类型可提取，来源(前端/上游)和业务约束需人工补充 -->
| 类型 | 字段 | 数据结构 | 来源 | 必填 | 约束 |
|-----|-----|---------|-----|-----|-----|
| HTTP | | | 前端 | | |

**输出数据格式**
<!-- OKL-USERINPUT: 写DB/发事件可从代码看到，但持久化与触发的业务含义需人工说明 -->
- 返回结构、持久化、事件触发

**时序图**
```mermaid
sequenceDiagram
    Note over A,B: 数据流转说明
```

## 异常处理
<!-- OKL-USERINPUT: 回滚策略代码中极少显式实现，需人工补充；错误码的业务含义需人工标注 -->

| 触发条件 | 错误类型 | 处理逻辑 | 回滚策略 | 错误码 |
|---------|---------|---------|---------|-------|
| 参数为空 | 校验异常 | 返回报错 | 无 | 40001 |

## 资源交互

| 资源 | 标识 | 操作 | 消耗特征 |
|-----|-----|-----|---------|
| MySQL | 表名 | 读/写 | 低IO |

## 关联场景
<!-- OKL-USERINPUT: 场景间业务关系代码无法表达，前置/后置双链需人工建立 -->

- 前置: [[场景链接]]
- 后置: [[场景链接]]

---

# 示例：启用VLAN MAC学习

**场景ID**: mac-learning-enable  
**模块**: l2ss_maclearn.c  
**分类**: 写入  
**入口**: L2SS_InnerMacLearnSet  
**术语**: [[glossary.md#mac-learning]]

## 业务流程概览

**流程列表**
1. 校验固定VLAN约束
2. 保存配置到数据库
3. 同步到MSC硬件

**流程图**
```mermaid
graph TD
    A[接收启用请求] --> B{校验固定VLAN}
    B -->|通过| C[保存到数据库]
    B -->|拒绝| D[返回错误]
    C --> E[同步到MSC硬件]
    E --> F[返回成功]
```

## 整体架构

```mermaid
sequenceDiagram
    participant CLI as CLI接口
    participant ML as MacLearning
    participant DB as 数据库
    participant MSC as MSC硬件
    CLI->>ML: 启用MAC学习请求
    ML->>ML: 校验固定VLAN
    ML->>DB: 写入VLAN位图
    ML->>MSC: 同步硬件配置
    ML->>CLI: 返回成功
```

## 前置约束

**环境要求**
- 系统已初始化
- 单板已添加
- 板卡索引有效

**输入校验**
- VLAN位图有效性校验
- 固定VLAN（0, 4094, 4095）不可禁用
- 系统保留VLAN范围不可禁用

## 详细业务流程

1. **校验固定VLAN约束**
   - 操作: L2SS_ClearFixedBit
   - 读写: 无
   - 调用: l2ss_maclearn.c:204
   - 分支: if (固定VLAN) return ERROR
   - 标签说明: 可复用代码位置 `l2ss_maclearn.c:L2SS_ClearFixedBit`

2. **保存配置到数据库**
   - 操作: 写入数据库
   - 读写: RID_L2SS_VLAN_MAC_LEARN_TBL
   - 调用: DB写入接口
   - 分支: 无
   - 标签说明: 无外部依赖，直接写入VLAN位图到数据库

3. **同步到MSC硬件**
   - 操作: 硬件同步
   - 读写: MSC寄存器
   - 调用: MSC同步接口
   - 分支: if (全VLAN禁用) 联动关闭未知单播抑制
   - 标签说明: 可复用代码位置 `l2ss_maclearn.c:L2SS_InnMacLearnConsiderCableBundle`

## 输入输出

**输入数据格式**
| 类型 | 字段 | 数据结构 | 来源 | 必填 | 约束 |
|-----|-----|---------|-----|-----|-----|
| 函数参数 | bIndex | int | 调用方 | 是 | 有效板卡索引 |
| 函数参数 | bitmap | L2ssVlanBitmap | 调用方 | 是 | VLAN位图，bit=0启用 |

**输出数据格式**
- 返回值: 成功/失败状态码
- 持久化: RID_L2SS_VLAN_MAC_LEARN_TBL表
- 事件触发: MSC硬件配置变更

**时序图**
```mermaid
sequenceDiagram
    Note over CLI,ML: 输入: bIndex, bitmap
    Note over ML,DB: 写入: VLAN位图配置
    Note over ML,MSC: 同步: 硬件寄存器
```

## 异常处理

| 触发条件 | 错误类型 | 处理逻辑 | 回滚策略 | 错误码 |
|---------|---------|---------|---------|-------|
| 固定VLAN禁用 | 约束违反 | 拒绝并返回错误 | 无 | INV-001 |
| 保留VLAN禁用 | 约束违反 | 拒绝并返回错误 | 无 | INV-002 |
| 板卡索引无效 | 参数校验异常 | 返回错误 | 无 | - |

## 资源交互

| 资源 | 标识 | 操作 | 消耗特征 |
|-----|-----|-----|---------|
| 数据库 | RID_L2SS_VLAN_MAC_LEARN_TBL | 写 | 单条写入，低IO |
| 硬件 | MSC寄存器 | 写 | 寄存器写入，低延迟 |

## 关联场景

- 前置: [[单板添加场景]]
- 后置: [[MAC绑定场景]]
