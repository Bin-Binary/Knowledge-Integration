# global-relate — 工作区视图层提升(域 / 契约 / 用例,只新增页)

把仓内发现提升进三个工作区级视图,**域、契约、用例三者都在本 stage 范围内,不是只做前两个**。修复孤儿视图,发现新的加一页,不回改已有页叙事。

本 stage 无引擎产物闸门,靠自报完成——标 done 前必须**逐一**扫过逻辑视图、契约视图、用例视图这三个,把应建的域/契约/用例页建齐(含修复孤儿视图);漏做用例视图和漏做域/契约视图一样算没完成。token 用量不是提前收尾的理由;确无够格页(无跨边界契约、无够格用例场景)时,先在 `coverage.md` 记为盲区再标 done,不得空手 `pipeline done`。完成后 `pipeline done global-relate --repo {repo}`。

1. 逻辑视图 → `global/domains/{业务域}.md`:从 glossary、overview/submodule 职责、README 领域语言聚类业务域,定义概念、不变量、状态、相邻域,链向实现该域的流程。
2. 契约视图 → `global/contracts/{契约名}.md`:把跨边界契约(HTTP/RPC、MQ topic、event、协议消息、TLV/frame)提升为独立契约页,记消息标识、payload schema、producer/consumer、接收方发现证据。建页用 `scaffold contract` 获取骨架文本填好后 Write。
   - 只找到一端时用 `scaffold contract --partial --side {producer|consumer} --known {repo} --evidence {证据}`:它建 partial 页并自动在 coverage 待接合边表记录,未知端留空,不编造假对端。
3. 用例视图 → `global/use-cases/{场景}.md`:从 `candidate-flow.md` 与 `repos/{repo}/usecases/` 找够格当 agent 入口的多 flow / 跨仓端到端场景,`scaffold use-case` 获取骨架文本,以编排+链接为主填好后 Write。
   - 防呆:单 flow 能讲完的不建(留作运行视图 `flow`);仓内单场景已有 repo-usecase 的,仅当够格当入口时再升一页 global 并链回该 repo-usecase,不复制内容。判据以 `references/view-model.md` 用例视图防呆规则为准。
   - 跨仓端到端只见一端时,先在 `coverage.md` 记为盲区,不造假对端(与 `scaffold contract --partial` 同机制)。
4. 深度端到端字段映射留给 deep-analysis,这里只提升定义。
