---
title: {{title}}
type: human-interfaces
created: {{created}}
updated: {{updated}}
repo: {{repo}}
sources:
  - <!-- 填:CLI/MIB/SNMP/配置界面定义或处理入口 -->
confidence: <!-- 填:high|medium|low -->
status: active
---

# {{repo}} 人机接口
> <!-- 填:本仓提供给人或运维系统操作/观测的 CLI、MIB、SNMP 等接口 -->

## CLI
| 命令 | 参数 | 处理入口 | 作用 | 风险 |
|---|---|---|---|---|
<!-- 填:无 CLI 时说明无证据或删本节 -->

## MIB / SNMP
| OID | 对象名 | 类型 | 读写 | 状态 | MIB文件 | 处理入口 | 含义 |
|---|---|---|---|---|---|---|---|
<!-- 填:MIB/SNMP 对象;无则说明无证据或删本节 -->

### 字段说明
- **OID**: 对象的数字标识符
- **对象名**: MIB中定义的对象名称，如 `hwStaticMacTable`、`hwMacExpire`
- **类型**: `Table`（表对象）/ `Scalar`（叶子对象）
- **读写**: `R`（只读）/ `R/W`（可读写）/ `R/Create`（可创建）
- **状态**: `current`（当前使用）/ `deprecated`（已废弃）/ `obsolete`（过时）
- **MIB文件**: 对象所属的MIB模块名
- **处理入口**: 处理该MIB操作的代码文件或函数入口
- **含义**: 对象的功能描述

### 示例
| OID | 对象名 | 类型 | 读写 | 状态 | MIB文件 | 处理入口 | 含义 |
|---|---|---|---|---|---|---|---|
| 1.3.6.1.4.1.2011.5.14.3.2 | hwIpdslamBindIpTable | Table | R/W | current |  HUAWEI-ETHERLIKE-EXT-MIB | mibtree_bssp_iascfg.c | IP地址绑定表(IPv4/IPv6)，绑定服务端口的许可IP |
| 1.3.6.1.4.1.2011.5.14.1.3 | hwMacExpire | Scalar | R/W | current | HUAWEI-ETHERLIKE-EXT-MIB | - | 动态MAC老化时间(范围:1000-100000000厘秒) |


## YANG
| CMO宏 | XPath路径 | 处理入口 | 含义 |
|-------|-----------|----------|------|
| <!-- 填:CMO宏 --> | <!-- 填 XPath:<module>:<container>/<leaf> --> | <!-- 填: CMO处理类所在代码文件 --> | <!-- 填:配置项功能描述 --> |
<!-- 填:无 YANG 时说明无证据或删本节 -->

### 示例
| CMO宏 | XPath路径 | 处理入口 | 含义 |
|-------|-----------|----------|------|
| CMO_OMSHL_L2QOS_NETCONF_COS_QUEUE_MAP_COS0 | bbf-qos-traffic-mngt-profiles:cos-queue-map/cos0 | ntcf_bbf_cos_queue_map.cpp | COS0队列映射配置 |
| CMOTBL_OMSHL_L2QOS_NETCONF_QUEUE_SCHEDULER_WRR_QUEUE0_WEIGHT | bbf-qos-traffic-mngt-profiles:queue-scheduler/queue-scheduling-type/wrr/queue0-weight | ntcf_bbf_qos_queue_scheduler.cpp | WRR队列0权重配置 |

## 运维操作约束
<!-- 填:权限、幂等、回滚、误操作风险、与流程/契约的关系 -->
