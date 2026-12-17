# 知识查询语义路由表

本表是 `okl-query` 选择检索策略的唯一来源。每次查询先匹配语义路由，再执行检索；不得先搜索、后倒推策略。

## 路由选择规则

1. 从问题中提取意图和实体：业务词、场景、模块、仓、类、函数、字段、接口、协议、消息、错误、配置及变更动作。
2. 按“明确变更/故障/跨边界/运行链/实现定位/架构边界/约束资源/测试评审/业务场景”的优先级选主路由。
3. 一个问题包含多个意图时，选一个 `primary_route`，其余作为 `secondary_routes`；先完成主路由，再仅用辅助路由补缺失维度。
4. 匹配不唯一时，优先选择能覆盖用户最终交付物的路由。例如“改字段后怎么测试”以 `impact-analysis` 为主、`verification-review` 为辅。
5. 检索前确定 `route_id`、命中信号、入口页和首轮动作。它们是执行态信息，不加入最终 YAML，除非用户要求展示检索过程。

## 公共检索动作

- 先由 `okl.mjs resolve` 定位 `{kb-root}`。
- 全局或多仓问题先读 `index.md`、`global/architecture/system-architecture.md` 和 `global/architecture/coverage.md`；局部精确定位问题无需机械加载全局页。
- 用 `rg` 对问题实体做全文 + frontmatter 检索，命中 `title`、`aliases`、`sources`、关系字段、标题和正文，得到锚点页。
- 沿 frontmatter 关系字段（`producer`、`consumer`、`depends-on`、`entry-point`、`related-*`）和正文双链/反链扩展；反链可用 `okl-cli` 的 `backlinks`。
- 路由表中的“源码回溯”触发条件与 `SKILL.md` 的通用答案充分性检查取并集，任一命中就读源码。

## 语义路由表

| route_id | 问题语义与典型问法 | 入口视图 / 页面 | 检索动作 | 扩展规则 | 源码回溯触发 | 完成 / 停止条件 |
|---|---|---|---|---|---|---|
| `business-scenario` | 业务含义、场景目标、为什么这样设计、端到端如何完成；“这块业务是什么”“某场景怎么运作” | 用例 + 逻辑：`global/use-cases/`、`repos/{repo}/usecases/`、`global/domains/`、`glossary.md` | 以业务词/actor/状态为锚点，先读 use-case/domain，再核对关联 flow 和 contract | use-case → flows/contracts/domains → overview/submodule | 页面只有职责描述，缺业务规则、前置条件、结果、状态含义或关键分支 | 已说明 actor、目标、业务规则、主行为弧、相关域/流程/契约及证据 |
| `architecture-boundary` | 系统结构、模块职责、仓边界、依赖关系；“模块怎么划分”“A 和 B 什么关系” | 逻辑 + 实现：`global/architecture/`、`overview.md`、`architecture.md`、`submodules/`、`coverage.md` | 先读系统/仓架构，再以模块名和依赖实体定位 overview/submodule | `depends-on`、`related-submodules`、contracts、反链；跨仓时回到 coverage 校验完整性 | 职责/边界只由命名推断，依赖方向不清，或 coverage 显示未摄入/待接合 | 已给出职责边界、上下游依赖、公开入口、关键契约和已知盲区 |
| `implementation-location` | 找实现、找入口、在哪修改、类/函数/字段/API 在哪；“这段逻辑在哪”“要改哪些文件” | 实现：`overview.md`、`architecture.md`、`submodules/`、`api-surface.md`、`data-models.md`、`sources` | 精确搜索符号/别名/源文件，读公开入口与 sources，定位文件和函数 | 锚点 → submodule/flow/data-model/api → callers/反链；需要时补运行路由 | 找不到精确符号，页面未给入口/调用者，或只能定位到模块不能定位文件函数 | 已定位 repo、模块、文件、函数/类型及其职责；若问“在哪改”还需列相邻改点 |
| `runtime-flow` | 执行顺序、调用链、状态迁移、分支、重试、时序；“请求怎么跑”“某状态如何变化” | 运行：`flows/`、`candidate-flow.md`、`human-interfaces.md`，必要时 use-case | 从入口/事件/消息定位 flow，按主干 → 分支 → 数据结构阅读 | flow → branches/data structures/cross-boundary → contracts → 对端 flow/submodule | 缺关键步骤、分支条件、状态迁移、payload、异常/重试或对端处理 | 已串起入口、主干、关键分支、状态/数据变化、跨边界收发与结果 |
| `contract-cross-boundary` | 接口、协议、消息、RPC/MQ/event/socket/TLV、producer/consumer；“谁发谁收”“字段如何穿边界” | 契约：`global/contracts/`、`api-surface.md`、`api-depend.md` | 以接口/消息/字段为锚点，先读 contract，再核对收发两端 | producer/consumer → 两端 overview/submodule/flows → 跨边界数据流；`status: partial` 必记缺口 | 任一端无证据、payload/版本/字段语义不清、contract 为 partial 或两端描述冲突 | 已说明契约类型、版本、收发方、payload/关键字段、两端处理和盲区 |
| `impact-analysis` | 修改字段/接口/结构/配置后的影响范围；“改 X 会影响什么”“trace impact” | 从被改实体进入：contracts、`data-models.md`、`api-surface.md`、submodule/overview | 定位被改实体后做关系图遍历，不以一两页结论代替影响传播 | producer/consumer、depends-on、related-*、entry-point、正文反链逐跳扩到 flows → use-cases；收尾读 constraints/resource-analysis | 任一传播边缺证据、跨边界只找到一端、命中 partial、字段收发语义或测试影响不清 | 已列受影响 flows、契约、模块、数据结构、跨边界两端、测试、风险和知识缺口 |
| `debug-fault` | 错误、异常、失败、日志、故障定位、为何发生；“报错原因”“某状态卡住” | 运行 + 实现：flows、constraints、resource-analysis、human-interfaces、contracts、submodules | 以错误码/日志/异常状态为锚点，还原触发条件和失败路径 | 失败分支 → 上游输入/配置 → 下游处理 → contract/资源/状态；必要时结合实现定位 | KB 无错误条件/分支处理/日志来源，运行页互相矛盾，或无法解释观测现象 | 已给出可证实的原因链、触发条件、受影响状态、定位点、验证方法和不确定性 |
| `constraint-config-resource` | 配置、规格、限制、资源、性能、并发、容量、风险；“默认值是什么”“资源是否够” | 实现：`specifications.md`、`constraints.md`、`resource-analysis.md`、`data-models.md` | 精确搜索配置/规格/资源名，核对定义、默认值、单位、作用域和使用点 | 配置/约束 → submodule/flow/data-model → contract/architecture；风险问题补反链 | 值/单位/默认值/生效条件/读取方无证据，或资源计算只有结论无来源 | 已说明定义、取值、作用域、生效路径、资源/风险影响及证据 |
| `verification-review` | 测试设计、评审检查、验收点、风险验证；“应该测什么”“检视哪些点” | 用例 + 运行 + 契约：use-cases、flows、contracts、constraints、coverage | 从目标变更/场景读取验收点、分支、契约和约束，形成验证维度 | use-case → flows/branches/contracts → affected modules/data models；若含变更，以 impact 路由结果为输入 | 无法从证据得到预期行为、边界值、异常分支或跨边界两端结果 | 已覆盖正常/异常/边界/回归场景、跨边界一致性、风险和知识盲区 |

## 多路由组合

- 主路由控制入口、首轮动作和停止条件；辅助路由只补主路由未覆盖的答案维度。
- `impact-analysis` 与其他路由组合时通常为主路由，因为影响传播决定检索边界。
- `debug-fault` + `runtime-flow`：先按故障锚点还原失败链，再用运行路由补全正常路径作对照。
- `contract-cross-boundary` + `runtime-flow`：契约路由先确认边界和两端，再追收发两端 flow。
- 不得把“多路由”解释为扫描所有目录；每次扩展必须由实体、关系边或答案缺口驱动。
