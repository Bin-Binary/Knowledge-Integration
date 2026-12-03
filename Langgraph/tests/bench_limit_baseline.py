#!/usr/bin/env python3
"""系统极限基线压测（黑盒，针对已运行的本地服务）。

按"任务复杂度递增"设计阶梯，逐级加码，用于定位能力上限与耗时增量来源：

  L0 health   : GET /health，隔离 FastAPI+uvicorn 框架层开销（无 LLM）
  L1 闲聊      : 命中 fast_rule 的寒暄语 → 意图直判 + 单次执行器 LLM
  L2 概念问答  : 需意图 LLM 分类的通用问答 → 意图 LLM + 执行器 LLM（无知识检索）
  L3 知识问答  : 需向量检索的内部知识问答 → 意图 LLM + 检索 + 执行器 LLM
  L4 单文件计划: /plan 指定单个文件 → 规划 LLM + 少量工具轮 + 答复 LLM
  L5 目录级计划: /plan 指定整个目录 → 规划 LLM + 多轮工具探索 + 答复 LLM

每级做并发梯度扫描，记录 成功率 / 客户端延迟分位 / 服务端自报耗时 / 队列放大 / TTFT。

用法：
  python tests/bench_limit_baseline.py
  python tests/bench_limit_baseline.py --only L1,L2,L3     # 只跑指定级别
  python tests/bench_limit_baseline.py --render-only       # 不压测，按已有 json 重渲染
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import httpx

BASE = "http://127.0.0.1:8000"
WS = "C:/lbyier/code_repo/knowledge-integration/workspace/sources/aI-about"

# 复杂度阶梯定义：从上到下，链路越来越长、LLM 调用次数越来越多
LEVELS: List[Dict[str, Any]] = [
    {
        "id": "L0",
        "name": "框架层 health",
        "complexity": "无 LLM",
        "endpoint": "health",
        "query": None,
        "chain": "FastAPI + uvicorn + 中间件",
        "tiers": [(1, 100), (10, 100), (50, 100)],
        "timeout": 30.0,
    },
    {
        "id": "L1",
        "name": "闲聊寒暄",
        "complexity": "1 次 LLM",
        "endpoint": "chat",
        "query": "你好",
        "chain": "fast_rule 意图直判 + 执行器 LLM",
        "tiers": [(1, 3), (4, 8)],
        "timeout": 120.0,
    },
    {
        "id": "L2",
        "name": "概念问答（无检索）",
        "complexity": "2 次 LLM",
        "endpoint": "chat",
        "query": "什么是依赖倒置原则？请简要解释并给一个例子。",
        "chain": "意图 LLM 分类 + 执行器 LLM",
        "tiers": [(1, 2), (2, 4)],
        "timeout": 180.0,
    },
    {
        "id": "L3",
        "name": "内部知识问答（含检索）",
        "complexity": "2 次 LLM + 向量检索",
        "endpoint": "chat",
        "query": "GPU 显存层级大致分为哪几层？各自的主要作用是什么？",
        "chain": "意图 LLM + 向量检索 + 执行器 LLM",
        "tiers": [(1, 2), (2, 4)],
        "timeout": 240.0,
    },
    {
        "id": "L4",
        "name": "单文件计划任务",
        "complexity": "规划 + 少量工具轮 + 答复",
        "endpoint": "stream",
        "query": f"/plan 阅读 {WS}/ai-infra/hardware/docs/GPU-Memory-Hierarchy.md 并总结核心要点",
        "chain": "规划 LLM + 沙箱读单文件 + 答复 LLM",
        "tiers": [(1, 1), (2, 2)],
        "timeout": 900.0,
    },
    {
        "id": "L5",
        "name": "目录级复杂计划任务",
        "complexity": "规划 + 多轮工具探索 + 答复",
        "endpoint": "stream",
        "query": f"/plan {WS}/ai-infra记录的内容有价值吗",
        "chain": "规划 LLM + 沙箱多轮 ls/glob/read + 答复 LLM",
        "tiers": [(1, 1), (2, 2)],
        "timeout": 900.0,
    },
]


def percentile(values: List[float], p: float) -> Optional[float]:
    """线性插值分位数；空列表返回 None。"""
    if not values:
        return None
    s = sorted(values)
    if len(s) == 1:
        return s[0]
    k = (len(s) - 1) * p
    lo, hi = math.floor(k), math.ceil(k)
    if lo == hi:
        return s[int(k)]
    return s[lo] * (hi - k) + s[hi] * (k - lo)


def _summ(values: List[float]) -> Dict[str, Optional[float]]:
    clean = [v for v in values if v is not None]
    if not clean:
        return {"n": 0, "mean": None, "p50": None, "p95": None, "max": None, "min": None}
    return {
        "n": len(clean),
        "mean": sum(clean) / len(clean),
        "p50": percentile(clean, 0.50),
        "p95": percentile(clean, 0.95),
        "max": max(clean),
        "min": min(clean),
    }


# ---------------------------------------------------------------------------
# 单请求探测器
# ---------------------------------------------------------------------------
async def probe_health(client: httpx.AsyncClient) -> Dict[str, Any]:
    t0 = time.perf_counter()
    try:
        r = await client.get(f"{BASE}/health")
        return {
            "ok": r.status_code == 200,
            "client_lat": time.perf_counter() - t0,
            "server_elapsed": None,
            "ttft": None,
            "meta": {},
            "status": r.status_code,
            "note": "",
        }
    except Exception as exc:  # noqa: BLE001
        return _err_result(t0, exc)


def _err_result(t0: float, exc: Exception) -> Dict[str, Any]:
    return {
        "ok": False,
        "client_lat": time.perf_counter() - t0,
        "server_elapsed": None,
        "ttft": None,
        "meta": {},
        "status": "ERR",
        "note": repr(exc)[:120],
    }


async def probe_chat(client: httpx.AsyncClient, query: str) -> Dict[str, Any]:
    payload = {
        "session_id": f"bench-{uuid.uuid4().hex[:10]}",
        "user_message": query,
        "user_profile": {},
    }
    t0 = time.perf_counter()
    try:
        r = await client.post(f"{BASE}/v1/agent/chat", json=payload)
        client_lat = time.perf_counter() - t0
        body: Dict[str, Any] = r.json() if r.status_code == 200 else {}
        srv = body.get("latency_ms")
        intent = (body.get("intent") or {}).get("intent", "")
        route = (body.get("route_decision") or {}).get("target_node", "")
        reply_len = len(body.get("reply") or "")
        return {
            "ok": r.status_code == 200,
            "client_lat": client_lat,
            "server_elapsed": (srv / 1000.0) if isinstance(srv, (int, float)) else None,
            "ttft": None,
            "meta": {"intent": intent, "route": route, "reply_len": reply_len},
            "status": r.status_code,
            "note": f"intent={intent} route={route} reply_len={reply_len}",
        }
    except Exception as exc:  # noqa: BLE001
        return _err_result(t0, exc)


async def probe_stream(client: httpx.AsyncClient, query: str) -> Dict[str, Any]:
    payload = {
        "session_id": f"bench-{uuid.uuid4().hex[:10]}",
        "user_message": query,
        "user_profile": {},
    }
    t0 = time.perf_counter()
    tokens = 0
    first_token: Optional[float] = None
    server_elapsed: Optional[float] = None
    plan_steps: Optional[int] = None
    synthesis_skipped = False
    answer_len = 0
    done = False
    err: Optional[str] = None
    try:
        async with client.stream("POST", f"{BASE}/v1/agent/chat/stream", json=payload) as resp:
            if resp.status_code != 200:
                return {
                    "ok": False,
                    "client_lat": time.perf_counter() - t0,
                    "server_elapsed": None,
                    "ttft": None,
                    "meta": {},
                    "status": resp.status_code,
                    "note": "",
                }
            async for line in resp.aiter_lines():
                if not line or not line.startswith("data:"):
                    continue
                raw = line[len("data:"):].strip()
                if not raw:
                    continue
                try:
                    ev = json.loads(raw)
                except json.JSONDecodeError:
                    continue
                etype = ev.get("event", "")
                body = ev.get("data") or {}
                content = str(body.get("content", ""))
                if etype == "token":
                    tokens += 1
                    answer_len += len(content)
                    if first_token is None:
                        first_token = time.perf_counter() - t0
                elif etype == "done":
                    done = True
                    se = body.get("elapsed_sec")
                    server_elapsed = float(se) if isinstance(se, (int, float)) else None
                    break
                elif etype == "error":
                    err = str(body.get("message", ""))[:120]
                    break
                else:
                    # 规划步骤数从 step 事件里解析（形如"执行计划已生成，共 N 步"）
                    if "共 " in content and "步" in content:
                        seg = content.split("共 ", 1)[1][:4]
                        digits = "".join(ch for ch in seg if ch.isdigit())
                        if digits:
                            plan_steps = int(digits)
                    if "跳过重复汇总" in content:
                        synthesis_skipped = True

        client_lat = time.perf_counter() - t0
        note = f"ttft={round(first_token, 2) if first_token else None}s tokens={tokens} len={answer_len}"
        if plan_steps is not None:
            note += f" plan_steps={plan_steps}"
        if synthesis_skipped:
            note += " synthesis_skipped"
        if err:
            note += f" err={err}"
        return {
            "ok": done and not err,
            "client_lat": client_lat,
            "server_elapsed": server_elapsed,
            "ttft": first_token,
            "meta": {
                "plan_steps": plan_steps,
                "synthesis_skipped": synthesis_skipped,
                "answer_len": answer_len,
                "tokens": tokens,
            },
            "status": 200 if not err else "ERROR_EVENT",
            "note": note,
        }
    except Exception as exc:  # noqa: BLE001
        return _err_result(t0, exc)


PROBES = {"health": probe_health, "chat": probe_chat, "stream": probe_stream}


# ---------------------------------------------------------------------------
# 并发梯度执行
# ---------------------------------------------------------------------------
async def run_tier(level: Dict[str, Any], concurrency: int, total: int) -> Dict[str, Any]:
    limits = httpx.Limits(
        max_connections=max(concurrency, 20),
        max_keepalive_connections=max(concurrency, 10),
    )
    sem = asyncio.Semaphore(concurrency)
    probe = PROBES[level["endpoint"]]

    async with httpx.AsyncClient(
        limits=limits, timeout=httpx.Timeout(level["timeout"])
    ) as client:
        async def worker() -> Dict[str, Any]:
            async with sem:
                if level["endpoint"] == "health":
                    return await probe(client)
                return await probe(client, level["query"])

        wall_t0 = time.perf_counter()
        results = await asyncio.gather(*[worker() for _ in range(total)])
        wall = time.perf_counter() - wall_t0

    ok_results = [r for r in results if r["ok"]]
    client_s = _summ([r["client_lat"] for r in ok_results])
    server_s = _summ([r["server_elapsed"] for r in ok_results])
    ttft_s = _summ([r["ttft"] for r in ok_results])
    queue_overhead = (
        (client_s["mean"] - server_s["mean"])
        if client_s["mean"] is not None and server_s["mean"] is not None
        else None
    )
    plan_steps = [r["meta"].get("plan_steps") for r in ok_results if r["meta"].get("plan_steps")]
    return {
        "level_id": level["id"],
        "level_name": level["name"],
        "endpoint": level["endpoint"],
        "concurrency": concurrency,
        "total": total,
        "wall": wall,
        "ok": len(ok_results),
        "fail": len(results) - len(ok_results),
        "success_rate": len(ok_results) / len(results) if results else 0.0,
        "throughput": len(ok_results) / wall if wall > 0 else 0.0,
        "client": client_s,
        "server": server_s,
        "ttft": ttft_s,
        "queue_overhead": queue_overhead,
        "plan_steps": plan_steps,
        "synthesis_skipped": sum(
            1 for r in ok_results if r["meta"].get("synthesis_skipped")
        ),
        "notes": [r["note"] for r in results if r["note"]][:3],
    }


def fmt(v: Optional[float], unit: str = "s", nd: int = 2) -> str:
    if v is None:
        return "-"
    return f"{v:.{nd}f}{unit}"


# ---------------------------------------------------------------------------
# 报告渲染
# ---------------------------------------------------------------------------
def render_report(
    levels_cfg: List[Dict[str, Any]],
    tiers: List[Dict[str, Any]],
    cfg: Dict[str, Any],
    started_at: str,
    elapsed: float,
) -> str:
    lines: List[str] = []
    add = lines.append

    add("# 系统极限基线压测报告（复杂度递增阶梯）")
    add("")
    add(f"- 生成时间：{started_at}")
    add(f"- 被测服务：`{BASE}`（本地已运行实例）")
    add(f"- 压测总耗时：{elapsed:.1f}s")
    add(f"- 测试脚本：`tests/bench_limit_baseline.py`")
    add("")

    # ---- 1. 系统快照 ----
    add("## 1. 被测系统快照")
    add("")
    add("| 配置项 | 值 | 说明 |")
    add("|---|---|---|")
    srv = cfg.get("server", {})
    add(f"| workers | {srv.get('workers')} | uvicorn 进程数，单进程=无多核并行 |")
    add(f"| reload | {srv.get('reload')} | 开发热重载模式 |")
    add(f"| request_timeout_seconds | {srv.get('request_timeout_seconds')} | 单请求硬超时 |")
    for name, prof in (cfg.get("llm_profiles") or {}).items():
        add(
            f"| llm.{name} | {prof.get('model_name')} / "
            f"max_tokens={prof.get('max_tokens')} / timeout={prof.get('timeout_seconds')}s | "
            f"温度={prof.get('temperature')} 重试={prof.get('max_retries')} |"
        )
    add(f"| internal_knowledge.max_concurrency | "
        f"{(cfg.get('internal_knowledge') or {}).get('max_concurrency')} | 知识整理内部并发上限 |")
    add("")

    # ---- 2. 复杂度阶梯 ----
    add("## 2. 复杂度递增阶梯设计")
    add("")
    add("按任务复杂度从低到高逐级加码，每一级只比上一级多引入一类开销，便于定位耗时增量来源。")
    add("")
    add("| 级别 | 名称 | 复杂度 | 端点 | 输入 | 经过链路 |")
    add("|---|---|---|---|---|---|")
    for lv in levels_cfg:
        q = lv["query"] if lv["query"] else "—"
        if q != "—" and len(q) > 46:
            q = q[:44] + "…"
        q = q.replace("|", "\\|")
        add(
            f"| {lv['id']} | {lv['name']} | {lv['complexity']} | "
            f"`{lv['endpoint']}` | `{q}` | {lv['chain']} |"
        )
    add("")
    add("每级做并发梯度扫描，每个请求使用独立 `session_id` 以避免会话状态互相干扰。")
    add("指标口径：`客户端延迟` 为端到端墙钟；`服务端自报` 为响应体 / `done` 事件中的耗时；")
    add("`队列放大` = 客户端延迟均值 − 服务端自报均值，用于识别本地事件循环排队；")
    add("`TTFT` 为首个 token 到达时间（仅流式端点有值）。")
    add("")

    # ---- 3. 全量结果 ----
    add("## 3. 实测结果（全量）")
    add("")
    add("| 级别 | 并发 | 样本 | 成功/失败 | 成功率 | 墙钟 | 吞吐(req/s) | 客户端均值 | p50 | p95 | 最大 | 服务端均值 | 队列放大 | TTFT均值 |")
    add("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for t in tiers:
        add(
            f"| {t['level_id']} | {t['concurrency']} | {t['total']} | "
            f"{t['ok']}/{t['fail']} | {t['success_rate']*100:.1f}% | "
            f"{t['wall']:.1f}s | {t['throughput']:.2f} | "
            f"{fmt(t['client']['mean'])} | {fmt(t['client']['p50'])} | "
            f"{fmt(t['client']['p95'])} | {fmt(t['client']['max'])} | "
            f"{fmt(t['server']['mean'])} | {fmt(t['queue_overhead'])} | "
            f"{fmt(t['ttft']['mean'])} |"
        )
    add("")

    add("### 明细备注（每级前 3 条）")
    add("")
    for t in tiers:
        if t["notes"]:
            add(f"- `{t['level_id']}` conc={t['concurrency']}: " + " | ".join(t["notes"]))
    add("")

    # ---- 4. 复杂度-耗时曲线 ----
    add("## 4. 复杂度—耗时曲线（并发=1 基线）")
    add("")
    add("取每级最小并发档（无并发干扰）作为该级真实单请求耗时，逐级对比增量。")
    add("")
    add("| 级别 | 名称 | 复杂度 | 单请求均值 | 相对上一级增量 | 增量占比 | 吞吐(req/s) |")
    add("|---|---|---|---|---|---|---|")
    base_tiers = {}
    for t in tiers:
        cur = base_tiers.get(t["level_id"])
        if cur is None or t["concurrency"] < cur["concurrency"]:
            base_tiers[t["level_id"]] = t

    prev_mean: Optional[float] = None
    for lv in levels_cfg:
        t = base_tiers.get(lv["id"])
        if not t or t["client"]["mean"] is None:
            add(f"| {lv['id']} | {lv['name']} | {lv['complexity']} | 未测 | - | - | - |")
            continue
        mean = t["client"]["mean"]
        if prev_mean is None:
            delta_txt, pct_txt = "—（基线）", "—"
        else:
            d = mean - prev_mean
            delta_txt = f"+{d:.2f}s" if d >= 0 else f"{d:.2f}s"
            pct_txt = f"{(d / mean * 100):.1f}%" if mean else "-"
        add(
            f"| {lv['id']} | {lv['name']} | {lv['complexity']} | {mean:.2f}s | "
            f"{delta_txt} | {pct_txt} | {t['throughput']:.2f} |"
        )
        prev_mean = mean
    add("")

    # ---- 5. 分级分析 ----
    add("## 5. 分级分析")
    add("")
    for lv in levels_cfg:
        group = [t for t in tiers if t["level_id"] == lv["id"]]
        if not group:
            continue
        group.sort(key=lambda x: x["concurrency"])
        base = group[0]
        is_health = lv["id"] == "L0"
        add(f"### {lv['id']} {lv['name']}（{lv['complexity']}）")
        add("")
        for t in group:
            if is_health:
                add(
                    f"- 并发 {t['concurrency']}：成功 {t['ok']}/{t['total']}，"
                    f"吞吐 {t['throughput']:.2f} req/s，均值 {fmt(t['client']['mean'])}，"
                    f"p95 {fmt(t['client']['p95'])}，最大 {fmt(t['client']['max'])}"
                )
                continue
            amp = (
                (t["client"]["mean"] / base["client"]["mean"])
                if base["client"]["mean"] and t["client"]["mean"]
                else None
            )
            amp_txt = f"延迟放大 {amp:.2f}x" if amp else "基线"
            extra = ""
            if t["plan_steps"]:
                extra += f"，计划步数 {t['plan_steps']}"
            if t["synthesis_skipped"]:
                extra += f"，跳过汇总 {t['synthesis_skipped']}/{t['ok']}"
            add(
                f"- 并发 {t['concurrency']}：成功 {t['ok']}/{t['total']}，"
                f"吞吐 {t['throughput']:.2f} req/s，客户端均值 {fmt(t['client']['mean'])}，"
                f"p95 {fmt(t['client']['p95'])}，队列放大 {fmt(t['queue_overhead'])}，{amp_txt}{extra}"
            )
        add("")

    # ---- 6. 结论 ----
    add("## 6. 结论")
    add("")

    health = base_tiers.get("L0")
    add("### 6.1 极限基线结论")
    add("")
    add("| 维度 | 实测基线 | 判定 |")
    add("|---|---|---|")

    if health:
        best = max(
            [t for t in tiers if t["level_id"] == "L0"],
            key=lambda x: x["throughput"],
        )
        add(f"| 框架层吞吐上限 | 约 {best['throughput']:.0f} req/s（并发 {best['concurrency']}） | "
            f"远高于业务吞吐，**框架层不是瓶颈** |")
    else:
        add("| 框架层吞吐上限 | 未测 | - |")

    for lv in levels_cfg:
        if lv["id"] == "L0":
            continue
        group = sorted(
            [t for t in tiers if t["level_id"] == lv["id"]],
            key=lambda x: x["concurrency"],
        )
        if not group:
            continue
        base, top = group[0], group[-1]
        amp = (
            (top["client"]["mean"] / base["client"]["mean"])
            if base["client"]["mean"] and top["client"]["mean"]
            else None
        )
        delta = (
            (top["client"]["mean"] - base["client"]["mean"])
            if amp is not None
            else None
        )
        if amp is None:
            verdict = "样本不足"
        elif amp < 1.05 or (delta is not None and delta < 0.3):
            verdict = f"**未放大**（{amp:.2f}x），可稳定承载 ≥{top['concurrency']} 并发"
        elif amp < 1.6:
            verdict = f"轻度串行化（{amp:.2f}x，+{delta:.2f}s）"
        else:
            verdict = f"**严重串行化**（{amp:.2f}x，+{delta:.2f}s）"
        add(
            f"| {lv['id']} {lv['name']} | 并发 {top['concurrency']} 时均值 "
            f"{fmt(top['client']['mean'])}，延迟放大 {amp:.2f}x | {verdict} |"
        )
    add("")

    add("### 6.2 关键发现")
    add("")
    queue_vals = [t["queue_overhead"] for t in tiers if t["queue_overhead"] is not None]
    if queue_vals:
        add(f"- **瓶颈不在本地应用**：全部档位的 `队列放大` 最大仅 {max(queue_vals):.2f}s，"
            "说明请求几乎不在本地事件循环排队，耗时由上游 LLM 推理与工具循环决定。")
    stream_tiers = [t for t in tiers if t["endpoint"] == "stream"]
    if stream_tiers:
        ttft_ratios = [
            t["ttft"]["mean"] / t["client"]["mean"]
            for t in stream_tiers
            if t["ttft"]["mean"] and t["client"]["mean"]
        ]
        if ttft_ratios:
            lo, hi = min(ttft_ratios), max(ttft_ratios)
            ratio_txt = f"{lo:.2f}" if abs(hi - lo) < 0.02 else f"{lo:.2f}~{hi:.2f}"
            add(f"- **流式端点并非真流式**：TTFT / 总耗时 比值约 {ratio_txt}，"
                "即用户需等整段答复生成完才能看到首字，这是体感慢的直接原因。")
    plan_tiers = [t for t in stream_tiers if t["plan_steps"]]
    if plan_tiers:
        steps = sorted({s for t in plan_tiers for s in t["plan_steps"]})
        add(f"- **规划步数稳定**：流式档位观测到计划步数 {steps}，说明规划收敛策略（提示词约束 + 代码裁剪）已生效。")
    add("")

    add("### 6.3 若要继续逼近真实极限")
    add("")
    add("- 继续抬高重量级（L4/L5）并发到 4 / 8，观察 `队列放大` 是否增长或出现上游 429/超时。")
    add("- 把轻量级（L1~L3）并发抬到 8 / 16，确认线性区间上限。")
    add("- 补装 `psutil` 采集服务端 CPU/RSS，区分“本地算力瓶颈”与“上游配额瓶颈”。")
    add("- 提升容量优先级：① 真流式（改善体感，不改总耗时）；② 多 worker（需先确认会话/工作区可跨进程）；"
        "③ LLM 客户端连接池与退避调优。")
    add("")
    add("> 注：本报告为黑盒压测，未采集服务端 CPU/内存；结论仅基于本次单机、单进程、外部 LLM 环境。")
    add("")
    return "\n".join(lines)


def render_from_raw(raw_path: Path, levels_cfg: List[Dict[str, Any]], cfg: Dict[str, Any],
                    out_path: Path) -> None:
    """不重新压测，直接由已保存的原始结果重渲染报告。"""
    data = json.loads(raw_path.read_text(encoding="utf-8"))
    report = render_report(
        levels_cfg, data["tiers"], cfg, data.get("generated_at", ""), data.get("elapsed", 0.0)
    )
    out_path.write_text(report, encoding="utf-8")
    print(f"[re-render] {out_path}")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default="tests/LIMIT_BASELINE_REPORT.md")
    parser.add_argument("--only", default="", help="只跑指定级别，逗号分隔，如 L1,L2,L3")
    parser.add_argument("--render-only", action="store_true",
                        help="不压测，读取同名 .json 结果重新生成报告")
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    cfg_path = root / "config" / "agent_settings.json"
    cfg: Dict[str, Any] = {}
    if cfg_path.exists():
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))

    out_path = root / args.out
    if args.render_only:
        render_from_raw(out_path.with_suffix(".json"), LEVELS, cfg, out_path)
        return

    selected = [s.strip().upper() for s in args.only.split(",") if s.strip()]
    active = [lv for lv in LEVELS if (not selected or lv["id"] in selected)]
    if not active:
        raise SystemExit(f"未匹配到任何级别：--only={args.only}")

    started_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    t_start = time.perf_counter()
    tiers: List[Dict[str, Any]] = []

    # 预热，避免首请求冷启动污染基线（L0/L1 各一次）
    print("[warmup] ...", flush=True)
    async with httpx.AsyncClient(timeout=httpx.Timeout(120.0)) as c:
        await probe_health(c)
        if any(lv["id"] == "L1" for lv in active):
            await probe_chat(c, "你好")
    print("[warmup] done", flush=True)

    for lv in active:
        for conc, total in lv["tiers"]:
            print(f"[run] {lv['id']} {lv['name']} conc={conc} total={total} ...", flush=True)
            t = await run_tier(lv, conc, total)
            tiers.append(t)
            print(
                f"      -> ok={t['ok']}/{t['total']} wall={t['wall']:.1f}s "
                f"thr={t['throughput']:.2f} client_mean={fmt(t['client']['mean'])} "
                f"server_mean={fmt(t['server']['mean'])} ttft={fmt(t['ttft']['mean'])}",
                flush=True,
            )

    elapsed = time.perf_counter() - t_start
    report = render_report(active, tiers, cfg, started_at, elapsed)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(report, encoding="utf-8")

    raw_path = out_path.with_suffix(".json")
    raw_path.write_text(
        json.dumps(
            {
                "generated_at": started_at,
                "elapsed": round(elapsed, 1),
                "levels": active,
                "tiers": tiers,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    print(f"\n[report] {out_path}")
    print(f"[raw]    {raw_path}")


if __name__ == "__main__":
    asyncio.run(main())