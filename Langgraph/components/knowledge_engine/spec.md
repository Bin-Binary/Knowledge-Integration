
---
## 示例句
> 1. 画师用炭笔在纸面上轻轻勾勒出头部的球体轮廓
> 2. 先旋转球体以确定中轴线的倾斜角度
> 3. 中轴线的倾斜直接决定了五官的透视方向
> 4. 球体是基础几何体，画师通过旋转它来观察侧面

## 输入
> 完整的句子 + 目标激活词

* **完整的句子** ：保留完整句法依存上下文的原始自然语言句子，不可截断为孤立短语碎片。
  * **句法依存**: 指句子内部词语之间的语法支配与修饰关系网络（如主谓、动宾、定中、状中等结构）。保留完整句子可确保模型准确追踪远距离论元、判断共指指代（如示例 4 中的“它”回指前文的“球体”），以及识别非显性论元的句法位置
* **目标激活词** ：在句子中唯一标出表面词形及跨度（支持动词、名词、形容词、副词或多词表达 MWE），作为本次抽取的语义锚点
  * **表面词形**：帧激发词的候选表面形式
  * **词形跨度**：目标词在原句中的精确字符起止坐标（如 [1, 3) 代表“旋转”），严格隔离多动作句子的注意力边界、消除同形词歧义，并为下游构建无歧义的结构化数据
  * **多词表达 MWE**: 多词表达 MWE（Multi-Word Expression）：由两个或以上词项组合而成、整体作为一个单一语义单元激发同一语义帧的固定或半固定搭配（包括连续搭配与非连续搭配）。如例句1，勾勒 = 描线条的动作、出 = 原本的意思是“从里面到外面”（比如“走出房间”）。在这里，出 并不是“走出去”，而是和 勾勒 死死绑在一起，表示“通过画线条，让原本不存在的轮廓显现出来”。不能只把 勾勒 当目标词、把 出 扔掉，也不能给 出 单独标一个“离开（Departing）”语义帧，而是要把 勾勒出 打包成一个整体，作为 1 个 Target LU。

### 从完整句子到目标激活词的选取
> 规范中列出的“支持动词、名词、形容词、副词或多词表达 MWE”指的是准入的语法白名单（即这些词性都有资格当目标词），而不是说句子里每一个名词或形容词都要作为动作/事件去抽取

* **分词、词性标注与 MWE 合并（生成粗候选）**：先对完整句子做分词（Tokenization）、词性标注（POS Tagging）与句法依存分析，同时根据多词表达词表把多词表达（MWE）先捆绑起来。例如：`画师 / 用 / 炭笔 / 在 / 纸面 / 上 / 轻轻 / 勾勒出 / 头部 / 的 / 球体 / 轮廓`，这里 勾勒 + 出 会被 MWE 规则优先合并为单个候选词项 勾勒出（Span: [11, 14)），避免把 出 拆成独立动词
  * **多词表达词表**：不依赖静态穷举的固定搭配词典，命中直推 + AI识别器结合完整句法依存上下文，自动判定具有单一完整事件语义的连续或非连续词组（如动补结构“勾勒出”、虚义动词结构“进行……旋转”），将其合并为单个候选单元，离线更新多词表达词表
* **激活词过滤（剔除纯实体与功能词）**: 不是所有名词、形容词都激发语义帧。系统对照预定义的 LU 词典（Lexicon） 进行匹配过滤.
  * **LU 词典（Lexicon）**：处理方式同多词表达词表
  * **剔除功能词/虚词**: 如介词“用”“在”、助词“的”、连词“以”等（直接丢弃）
  * **剔除纯物理实体名词（Entity Nouns）**: 如“画师”“炭笔”“纸面”“球体”。它们通常只充当别人框架里的角色（FE），自身不激发事件/状态帧（除非是关系名词如“母亲”或事件名词如“倾斜”）
  * **保留有效的激活词**: *动作/状态动词*：如 勾勒出、旋转、确定、决定、观察； *事件/属性名词*：如 倾斜（第 3 句中作为名词，但本质是几何姿态事件）、透视；*描述性形容词/副词*：如“快速”“对称”（仅当本体库为它们建了对应的语义帧时才保留）
* **入队调度（Loop / Batch Execution）**：
  把原始句子复制 k 份，每次只注入 1 个目标词的跨度（Span），按从左到右的顺序（或并行线程）依次送入下游抽取模块：
	* **Task 2-A**：句子: "先旋转球体以确定中轴线的倾斜角度" + Target: "旋转" [1, 3)
	* **Task 2-B**：句子: "先旋转球体以确定中轴线的倾斜角度" + Target: "确定" [6, 8)

### 语义消歧
> 从目标激活词到确定语义帧
一个激活词是“帧激活词的候选表面形式”可能对应多个语义帧。
以`先旋转球体以确定中轴线的倾斜角度`中的 确定 为例。在语义帧库中，“确定”可能枚举出 3 个候选 LU.
* **Certainty**：确定.v → Certainty（确信帧）：内心非常肯定某件事（如“我确定他来了”）
* **Deciding**: 确定.v → Deciding（决策帧）：在多个方案中拍板决定（如“确定最终人选”）
* **Finding_out / Assessing**：确定.v → Finding_out / Assessing（测定/查明帧）：通过观察或测量弄清楚某个客观数值或状态（如“确定中轴线的倾斜角度”）

#### 分支A，有候选语义帧且可以匹配
核心逻辑：完全依赖 LLM 的语义理解能力，结合上下文与候选帧定义进行多维匹配。
* **价配模式匹配(句法结构消歧)**：语境与句法结构语义消歧：让 LLM 结合完整句子的语境及搭配结构判断词义倾向。例如：“确定”后面接的是客观测量属性（“中轴线的倾斜角度”），结合前文动作“旋转球体”，自然排除了表达主观心理信念的用法（如“确定[他会来]”）
* **核心论元的语义类型消歧**: 检查动作执行者与受事在上下文中所属的本体类别。例如：受事是“倾斜角度”（空间几何测量属性），隐含执行者是“画师”（人类操作者），前置手段是“旋转球体”（观察动作）
* **核心 FE 槽位匹配度消歧**：对照候选帧 FrameObj 的 definition 与 Core FEs 定义，验证句子中的关键成分能否严丝合缝地填入槽位且不违背语义约束. 例如：塞入 Certainty：角度不是心理信念，不匹配；塞入 Finding_out / Assessing：Cognizer（画师）通过 Means（旋转球体）测定了 Phenomenon（倾斜角度），完全匹配

#### 分支B，有候选帧，但核心结构冲突
核心逻辑：当现有候选帧无法准确表达当前动作的语义内涵或世界状态时，执行以下裂变规则：

* **核心槽位数量与类型不同**: 如果一个词的某种用法需要引入全新的必要参与者，而旧帧的 Core FE 装不下，必须裂变。
* **体貌与阶段结果蕴含不同**: 指事件在时间轴上的阶段（Phase）或结果状态蕴含（Entailment）不同——即一个词侧重“动作正在进行的过程（未完成体/过程）”，而另一个词蕴含“动作已经达成最终状态或不可逆结果（完成体/结果）”。如果两者在状态蕴含上存在本质差异，必须裂变（或通过 Precedes 关系建立时序子帧）.例如： “寻找（Seeking）”与“找到（Locating）”。“画师在寻找透视灭点”不蕴含已经找到；而“画师找到了透视灭点”强蕴含目标已确定，二者核心结果状态不同，必须分属不同语义帧
* **参与者视角与侧重点不同**: 如果同一帧里的两个 Core FE 在同一个句子里永远不能同时出现，说明这个帧其实混杂了两个不同视角，必须裂变
* **背景预设与前置条件不同**: 事件发生之前，世界状态必须满足的隐含前提（Presupposition）不同——即在动词动作发生前，核心参与者原本处于什么状态，或施事者是否具备某种前置授权/条件。即使表面动作相似，只要前置状态完全相反，就必须裂变. 例如: 例如“修复（Repairing）”与“建造/创建（Creating）”。二者表面上都是“让物体变得完整可用”，但 Creating 的前置条件是“物体原本不存在”（如“画师勾勒出球体”）；而 Repairing 的背景预设是“物体原本存在但处于损坏/偏差状态”（如“画师修正了歪斜的中轴线”）。前置条件截然相反，必须裂变为独立框架
* **核心语义焦点发生系统性偏移**: 即使两个词表面动作领域相近，但如果它们的核心操作对象（核心受事的语义角色）发生根本性错位，导致无法共用同一套 Core FEs 定义，必须裂变。例如：“涂抹[阴影区域]”的核心受事是载体表面（Surface），而“绘制[头部的轮廓]”的核心受事是生成成品（Created_entity），二者核心焦点不同，不能强行合并

但以下情形不能进行裂变：
* **纯语法、词性与语态差异**: 例如：refactor.v、refactoring.n、refactored 与中文“重构”“结构调整”必须合并在同一个多词表达词表中
* **标量或正反义两极**：例如: high_latency 与 low_latency、cache_hit 与 cache_miss 共享相同核心 FE，必须合并在同一标量状态框架中
* **纯语域、方言或同义缩写**: 例如：口语/书面语差异与缩写（k8s / kubernetes）归入同一框架的 lex_units 或 多词表达词表

#### 分支C，冷启动或无任何候选帧覆盖
* **补充代表性语料**: AI 联网检索该主题 15 条典型例句，观察其在不同业务语境下的核心语义要素；无检索能力则优雅结束并提示人工补充
* **归纳概念场景与参与角色**: 抽象出事件背后的完整背景场景（definition），确定“缺少该参与者则事件在概念上不成立”的要素，定为 is_core: true 的核心框架元素；时间、地点、方式等通用修饰定为 is_core: false 的外围元素
* **校验核心语义角色一致性**：检查所有拟加入该帧 lex_units 的近义词，确保它们在语义上都能自然映射出相同的 Core FEs 集合，且共享相同的动作前置条件与结果蕴含
* **建立框架间继承关系**：新帧不能是孤岛，必须通过框架关系挂接到现有框架关系网络中（例如绘画的 Hatching_shading 帧继承自通用的 Creating 或 Placing 帧）

#### 分支D，冷启动
* **基于framenet_v17语料库生成候选帧种子**：用离线脚本提取 framenet_v17 中的框架名称、定义（definition）、核心/外围槽位（frame_elements）及继承关系（relations），直接转换为标准的 frames/<frame_name>.json（丢弃原库中的 XML 句法价配统计），作为系统启动的初始知识底座，后续演进走分支 B、C 逻辑

---

## 二级提交
1. 一阶段半实例化（预处理产出）：在激活词选取与入队阶段，系统生成包含 text_raw + prev_sentences（前文滑窗） + target_spans + candidate_lu 的 TaskSkeleton（内存中流转，此时 Frame 与 roles 均未确定）
2. 二阶段加载与提交（消歧后执行）：
* **槽位填充与共指消解**：语义消歧锁定唯一 FrameObj 后，LLM 拉取该帧的 Core / Peripheral FE 定义，完成显性角色跨度抽取（text）；同时结合 prev_sentences 对代词（如“它”）或表层省略的核心角色进行上下文共指还原，输出标准实体名至 resolved_entity 字段（彻底抛弃 CNI/DNI/INI 学术标签）
* **原子提交（Commit）**：校验通过后执行落盘——若发现新词元则原子追加至 frames/<frame_name>.json 的 lex_units 并同步刷新内存 LU 倒排索引；同时将最终实例追加写入 instances/<source_info_id>.jsonl，直接沉淀为 Agent 的事件知识图谱底座

---

## 数据模型
> 持久化
###  frame层（frames/<frame_name>.json）
定义世界观（概念、核心/外围槽位、帧间继承关系、词表），示例
``` json
{
  "frame_name": "Creating_outline",
  "definition": "通过绘画工具在载体表面勾勒出物体轮廓或几何形态，使其从无到有显现的过程。",
  "status": "auto_learned",
  "hit_count": 1,
  "last_seen_at": 1735387560.0,
  "lex_units": [
    "勾勒出.v",
    "勾勒.v",
    "draw.v",
    "进行...旋转.v"
  ],
  "frame_elements": [
    {
      "name": "Creator",
      "definition": "执行绘制动作的主体（如画师）。",
      "is_core": true
    },
    {
      "name": "Created_entity",
      "definition": "被勾勒出来的物体或轮廓成品（如头部的球体轮廓）。",
      "is_core": true
    },
    {
      "name": "Instrument",
      "definition": "使用的绘画工具（如炭笔）。",
      "is_core": false
    },
    {
      "name": "Surface",
      "definition": "承载线条的介质表面（如纸面）。",
      "is_core": false
    }
  ],
  "relations": [
    {
      "relation_type": "Inherits from",
      "target_frame": "Creating"
    }
  ]
}

```
### 实例层（instances/<source_info_id>.jsonl —— 二阶段提交最终落盘）
示例 resolved_entity 字段用于存放上下文共指消解后的标准实体名——比如原文是“它”，text 存 "它"，resolved_entity 存 "球体"
```jsonl
{
  "anno_id": "anno_0001",
  "frame_name": "Creating_outline",
  "lu": "勾勒出.v",
  "text_raw": "画师用炭笔在纸面上轻轻勾勒出头部的球体轮廓",
  "target_spans": [{ "text": "勾勒出", "start": 11, "end": 14 }],
  "roles": {
    "Creator": { "text": "画师", "resolved_entity": "画师" },
    "Created_entity": { "text": "头部的球体轮廓", "resolved_entity": "头部的球体轮廓" },
    "Instrument": { "text": "炭笔", "resolved_entity": "炭笔" },
    "Surface": { "text": "纸面", "resolved_entity": "纸面" }
  }
}
```

> 运行态内存/缓存对象
### 初始化阶段构建全局只读表
* **框架索引，frame_name -> FrameObj**
词和语义不是一对一
```json
{
  "Creating_outline": {
    "frame_name": "Creating_outline",
    "definition": "通过绘画工具在载体表面勾勒出物体轮廓或几何形态，使其从无到有显现的过程。",
    "status": "verified",
    "lex_units": [
      "勾勒出.v",
      "勾勒.v",
      "draw.v",
      "进行...旋转.v"
    ],
    "frame_elements": [
      {
        "name": "Creator",
        "definition": "执行绘制动作的主体（如画师）。",
        "is_core": true
      },
      {
        "name": "Created_entity",
        "definition": "被勾勒出来的物体或轮廓成品（如头部的球体轮廓）。",
        "is_core": true
      },
      {
        "name": "Instrument",
        "definition": "使用的绘画工具（如炭笔）。",
        "is_core": false
      },
      {
        "name": "Surface",
        "definition": "承载线条的介质表面（如纸面）。",
        "is_core": false
      }
    ],
    "relations": [
      {
        "relation_type": "Inherits from",
        "target_frame": "Creating"
      }
    ]
  },
  "Finding_out": {
    "frame_name": "Finding_out",
    "definition": "认知主体通过观察、测量或调查，弄清楚某个客观数值、事实或状态的过程。",
    "status": "verified",
    "lex_units": [
      "确定.v",
      "查明.v",
      "测定.v"
    ],
    "frame_elements": [
      {
        "name": "Cognizer",
        "definition": "执行观察或测量动作的主体。",
        "is_core": true
      },
      {
        "name": "Phenomenon",
        "definition": "被查明或测定的客观状态、数值或现象。",
        "is_core": true
      },
      {
        "name": "Means",
        "definition": "用来查明事实的具体手段或前置动作。",
        "is_core": false
      }
    ],
    "relations": []
  }
}

```
* **lu倒排索引，lu -> frame_name**

```json
{
  "勾勒出.v": [
    "Creating_outline"
  ],
  "勾勒.v": [
    "Creating_outline"
  ],
  "draw.v": [
    "Creating_outline"
  ],
  "进行...旋转.v": [
    "Creating_outline"
  ],
  "确定.v": [
    "Certainty",
    "Deciding",
    "Finding_out"
  ],
  "查明.v": [
    "Finding_out"
  ]
}

```

### 一阶段提交、半实例化结构（TaskSkeleton —— 内存中流转，不落盘）
示例、`prev_sentences` 仅用于指代消解和隐含主语补全（不用于触发新的目标词），配合二阶段提交的`resolved_entity`
```json
{
  "task_id": "task_doc01_line01_01",
  "line_no": 1,
  "prev_sentences": [
    "球体是基础几何体，画师通过旋转它来观察侧面"
  ],
  "text_raw": "画师用炭笔在纸面上轻轻勾勒出头部的球体轮廓",
  "candidate_lu": "勾勒出.v",
  "target_spans": [
    {
      "span_text": "勾勒出",
      "start": 11,
      "end": 14
    }
  ],
  "candidate_frames": [
    "Creating_outline"
  ],
  "bind_status": "Created"
}
``` 

## 四分支五数据模型
### 时序图
sequenceDiagram
    autonumber
    actor User as 业务语料输入 / 离线脚本
    participant DiskFrame as [持久化1] frames/*.json<br/>(框架定义层)
    participant MemFrame as [内存1] FrameObj主索引<br/>(frame_name -> Frame)
    participant MemLU as [内存2] LU倒排索引<br/>(lu -> List[frame_name])
    participant Engine as 抽取与演化引擎<br/>(LLM + 调度器)
    participant Skeleton as [内存3] TaskSkeleton<br/>(半实例化骨架)
    participant DiskInst as [持久化2] instances/*.jsonl<br/>(实例图谱层)

    %% ==================== 阶段 0：初始化 ====================
    rect rgb(240, 248, 255)
        Note over DiskFrame, MemLU: 阶段 0：引擎启动与全局内存注册表初始化
        DiskFrame->>MemFrame: 全量扫描加载 frames/*.json (O(1) 零I/O读取)
        MemFrame->>MemLU: 遍历 lex_units 自动反向聚合生成 lu -> frames 映射
    end

    %% ==================== 阶段 1：一阶段半实例化 ====================
    rect rgb(245, 245, 245)
        Note over User, Skeleton: 阶段 1：一阶段预处理与路由 (半实例化)
        User->>Engine: 输入文本 (切分单句 + prev_sentences滑窗 + Target Span)
        Engine->>MemLU: 查询 candidate_lu 对应的候选框架列表
        MemLU-->>Engine: 返回 candidate_frames (可能为空或含多个候选)
        Engine->>Skeleton: 生成内存对象 TaskSkeleton (bind_status="Created")
    end

    %% ==================== 阶段 2：四大分支决策 ====================
    rect rgb(255, 250, 240)
        Note over MemFrame, Skeleton: 阶段 2：语义消歧与本体演化四大分支
        Skeleton->>Engine: 传入 TaskSkeleton 驱动 LLM 推理

        alt 分支 A：有候选帧且语义匹配 (常规消歧)
            Engine->>MemFrame: 按 candidate_frames 拉取所有候选 FrameObj 定义
            MemFrame-->>Engine: 返回 definition 与 Core/Peripheral FEs
            Engine->>Engine: LLM 结合语境、论元类型与槽位定义锁定唯一 Frame
        else 分支 B：有候选帧但核心结构冲突 (触发框架裂变)
            Engine->>MemFrame: 比对现有 FrameObj (发现前提/体貌/核心焦点冲突)
            Engine->>DiskFrame: 遵循裂变铁律，创建裂变子帧新文件 (status="auto_learned")
            DiskFrame->>MemFrame: 内存锁热更新：写入新 FrameObj
            DiskFrame->>MemLU: 内存锁热更新：绑定新 LU 路由
        else 分支 C：冷启动 / 无任何候选帧覆盖 (自主建帧)
            Engine->>Engine: 联网检索15条典型例句 -> 归纳场景、Core FEs 与继承关系
            Engine->>DiskFrame: 生成全新 frames/<new_frame>.json (status="auto_learned")
            DiskFrame->>MemFrame: 内存锁热更新：写入新 FrameObj
            DiskFrame->>MemLU: 内存锁热更新：绑定新 LU 路由
        else 分支 D：冷启动种子初始化 (离线批处理)
            User->>DiskFrame: 脚本解析 framenet_v17 转换为初始 frames/*.json
            Note right of DiskFrame: 后续演进统一汇入分支 B / C 逻辑
        end
    end

    %% ==================== 阶段 3：二阶段加载与提交 ====================
    rect rgb(240, 255, 240)
        Note over MemFrame, DiskInst: 阶段 3：二阶段加载 (Hydration) 与原子提交 (Commit)
        Engine->>MemFrame: 拉取最终锁定 Frame 的完整 FE 槽位定义
        MemFrame-->>Engine: 返回目标 FrameObj 约束
        Engine->>Skeleton: 结合 prev_sentences 完成角色抽取与共指还原 (resolved_entity)
        
        opt 若发现该 LU 尚未收录在目标帧的 lex_units 中
            Engine->>DiskFrame: 原子追加新词元至 frames/<frame_name>.json
            Engine->>MemFrame: 内存锁热更新：同步更新 FrameObj.lex_units
            Engine->>MemLU: 内存锁热更新：同步更新 LU 倒排索引
        end

        Engine->>DiskInst: 原子追加写入完整实例 (含 target_spans 与 roles)
        Engine->>Skeleton: 销毁内存中的临时 TaskSkeleton (生命周期结束)
    end

## 字段填充
### 1. Frame 层（`frames/<frame_name>.json`）

| 字段名 | 数据类型 | 首次填充时机 | 后续更新时机 | 生产者 / 负责模块 |
| :--- | :--- | :--- | :--- | :--- |
| **`frame_name`** | `string` | **分支 B**（裂变建新帧）、**分支 C**（冷启动建帧）或 **分支 D**（脚本导入种子） | **永不修改**（全局唯一主键，若废弃则新建并做关系重定向） | LLM 建帧器 / 离线导入脚本 |
| **`definition`** | `string` | 同上（建帧时生成包含背景场景、前置条件与结果蕴含的完整定义） | 人工审核订正，或发现概念边界模糊时微调 | LLM 建帧器 / 领域专家 |
| **`status`** | `enum` | 建帧时（分支 B/C）填 `"auto_learned"`（观察期）；分支 D 种子库导入或人工预置填 `"verified"` | 1. **自动转正**：当 `hit_count >= promotion_threshold`（如 3 次独立验证）时，自动晋升为 `"verified"`；<br>2. **软淘汰**：超时未复现（僵尸清理）或被合并淘汰后，更新为 `"deprecated"` 并归档。 | `JsonFrameRepository` 异步写队列 |
| **`hit_count`** | `int` | 分支 B/C 建帧时初始化为 `1`；分支 D 种子库导入时可省略或置为默认基数 | **阶段 2（分支 A 命中）或阶段 3（Commit 挂载新词）**：每次被独立语料成功匹配并提交时，异步队列执行 `hit_count += 1` | `JsonFrameRepository` 异步写队列 |
| **`last_seen_at`** | `float` | 建帧时填入当前 Unix 时间戳（`time.time()`） | 每次被语料命中并触发 `hit_count` 累加时同步刷新，用于启动时的僵尸 TTL（如 30 天）惰性清理判定 | `JsonFrameRepository` 异步写队列 |
| **`lex_units`** | `list[str]` | 建帧时填入触发本次建帧的初始词元（或分支 C 检索归纳出的同义词组） | **二阶段提交（Commit）**：发现新词元属于该帧但未收录时，执行**原子追加（Append）**并同步刷新内存倒排索引 | LLM / 二阶段提交器 |
| **`frame_elements`**<br>`(name, definition, is_core)` | `list[obj]` | 建帧时同步定义好所有的核心（`is_core: true`）与外围（`is_core: false`）角色槽位 | **严格锁定**（若发现 Core FE 必须增删，应触发**分支 B 裂变**而非直接篡改原帧，防历史实例失效） | LLM 建帧器 / 领域专家 |
| **`relations`**<br>`(relation_type, target_frame)` | `list[obj]` | 建帧时挂载至现有框架网络（如 `Inherits from`、`Precedes`） | 当新帧裂变产生，或离线图谱拓扑重构时补充关联边 | LLM 建帧器 / 本体治理脚本 |


---

### 2. 实例层（`instances/<source_info_id>.jsonl`）
> **核心原则**：Append-Only（仅追加落盘），所有字段均在**二阶段提交（Commit）**这一刻一次性完整填充并落盘。

| 字段名 | 数据类型 | 填充时机 | 字段来源与映射逻辑 |
| :--- | :--- | :--- | :--- |
| **`anno_id`** | `string` | **二阶段提交（落盘前瞬间）** | 系统全局发号器生成的唯一实例 ID（如 `anno_0001`） |
| **`frame_name`** | `string` | **阶段 2 消歧/建帧锁定后** | 从 `TaskSkeleton` 继承最终锁定的唯一语义帧名称 |
| **`lu`** | `string` | **阶段 1 预处理生成** | 直接继承自 `TaskSkeleton.candidate_lu`（标准化词元+词性，如 `勾勒出.v`） |
| **`text_raw`** | `string` | **阶段 1 预处理生成** | 直接继承自 `TaskSkeleton.text_raw`（未截断的原始完整自然语言句子） |
| **`target_spans`**<br>`(span_text, start, end)` | `list[obj]` | **阶段 1 预处理生成** | 直接继承自 `TaskSkeleton.target_spans`（支持连续词与非连续 MWE 跨度） |
| **`roles`**<br>`(fe_name -> {text, resolved_entity})` | `dict[str, obj]` | **阶段 3 二阶段加载（Hydration）** | LLM 对照锁定帧的 `frame_elements` 定义进行槽位填充：<br>• **`text`**：原句中显性出现的精确文本片段；若主语/宾语在表层被省略，填 `null`。<br>• **`resolved_entity`**：结合 `prev_sentences` 滑窗进行指代消解或省略还原后的标准实体名（直接供 Agent 图谱建边）。 |

---

## 二、 运行态内存层（3 个瞬态/缓存模型）

### 3. 框架主索引（`FrameObj` 字典：`frame_name -> FrameObj`）

| 字段 / 键值对 | 首次填充时机 | 热更新时机 |
| :--- | :--- | :--- |
| **全量字典键值对** | **阶段 0（引擎启动初始化）**：全量扫描磁盘 `frames/*.json` 加载进内存 | **内存锁热更新**：<br>1. **分支 B / C** 写入新帧文件后，立即将新 `FrameObj` 写入字典；<br>2. **阶段 3（Commit）** 追加新词元至磁盘后，同步更新内存中对应 `FrameObj.lex_units`。 |

---

### 4. LU 倒排索引（`lu -> List[frame_name]`）

| 字段 / 键值对 | 首次填充时机 | 热更新时机 |
| :--- | :--- | :--- |
| **`lu`（Key）与 `List[frame_name]`（Value）** | **阶段 0（引擎启动初始化）**：遍历内存中所有 `FrameObj.lex_units` 自动反向聚合生成 | **内存锁热更新**：<br>1. **分支 B / C** 产生新帧及词元时，同步向对应 `lu` 列表追加 `frame_name`；<br>2. **阶段 3（Commit）** 挂载新词元至目标帧时，同步更新此倒排映射。 |

---

### 5. 半实例化任务骨架（`TaskSkeleton` —— 内存中流转，用完即毁）

| 字段名 | 数据类型 | 填充时机 | 生命周期与流转说明 |
| :--- | :--- | :--- | :--- |
| **`task_id`** | `string` | **阶段 1（入队调度时）** | 按 `文档ID + 行号 + 动作序号` 唯一生成，用于追踪并发执行状态 |
| **`line_no`** | `int` | **阶段 1（文本切句时）** | 记录当前句子在原始文档中的行号定位 |
| **`prev_sentences`** | `list[str]` | **阶段 1（文本切句时）** | 截取当前句前 2~3 句的滑窗只读文本（首行时为空数组），专供阶段 3 指代消解 |
| **`text_raw`** | `string` | **阶段 1（文本切句时）** | 保留完整上下文的原始单句文本 |
| **`candidate_lu`** | `string` | **阶段 1（分词与 MWE 合并后）** | 经虚词与纯实体过滤后保留的有效激活词标准形式（如 `勾勒出.v`） |
| **`target_spans`** | `list[obj]` | **阶段 1（分词与 MWE 合并后）** | 目标激活词在 `text_raw` 中的精确字符起止坐标 |
| **`candidate_frames`** | `list[str]` | **阶段 1（路由查询时）** | 拿着 `candidate_lu` 查询内存 **LU 倒排索引** 直接填入（若未命中则为空数组，触发分支 C） |
| **`bind_status`** | `enum` | **阶段 1 初始化 -> 阶段 3 终结** | 状态机流转：<br>• 阶段 1 刚创建时填 `"Created"`；<br>• 阶段 2 锁定/新建框架后变更为 `"Frame_Locked"`；<br>• 阶段 3 落盘 `instances/*.jsonl` 成功后变更为 `"Committed"` 并销毁对象。 |

## 附录 
> 价配模式的作用与机制
* **构建“三元组”实现层**: 标注的本质是记录每一个框架元素（FE）在真实句子中的实现方式，形式上表现为一组三元组（FE, GF, PT）的集合, 
  * **价配模式不是单独罗列这些标签，而是把同一句子中所有共现的 <FE, GF, PT> 三元组打包成一个整体组合**

* **词典索引条目**: 官方手册将“标注例句（Annotated Sentences）”视为数据库的基石，而价配模式表则是词典条目（Lexical Entry）的核心摘要
  * **对大量手注的例句进行自动归纳与汇总，提炼出某个词元在特定框架下的所有合法价配组合及出现频次**
  * **这使得词典编纂者和 NLP 系统无需逐条翻阅成百上千条原始例句，就能一目了然地掌握该词元“通常带几个论元”、“哪些论元必须同时出现”以及“各自用什么句法形式表达”**

* **处理语义与句法的不对称性及“零形回指”（Null Instantiation）**： 手册和相关官方文献特别强调，FrameNet 的价配处理区别于传统句法词典，它依赖认知框架来解释“语义上存在、但句法上未出现”的现象
  * **当某个核心框架元素在表层句子中被省略时（即 Null Instantiation，分为明确零形回指 DNI、非明确零形回指 INI 和构式零形回指 CNI），价配模式依然会将其纳入该句的组合模式中，并标记其省略类型**
  * **保障了语义结构的完整性，解释了为何某些句子在表层缺少宾语或主语时依然符合该词元的语义配价规律**

* **为跨词汇对比提供实证依据**: 同一框架下的不同词元虽然共享相同的概念角色（FE），但它们的句法表现往往存在差异
价配模式通过语料库证据，客观揭示了:
  * **哪些核心 FE 倾向于在句法上“合流”（Conflation）或“并入”（Incorporation）到目标词本身**
  * **同框架近义词在句法搭配上的细微限制（例如某些动词强制要求某个 FE 出现，而另一个近义动词则允许其省略）**
