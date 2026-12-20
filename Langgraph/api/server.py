import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import time
import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator, Dict, Optional, Protocol, runtime_checkable
from fastapi.staticfiles import StaticFiles 
from fastapi import APIRouter, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from langchain_core.messages import AIMessage

from schemas.base import StreamEvent
from schemas.api import ChatTurnRequest, ChatTurnResponse
from protocols import RawPayloadRepairerProtocol
from app import AgentApplication, build_user_memory_store
from infra.checkpoint import CheckpointBackendRegistry
from infra.maintenance import (
    GcScheduler,
    JsonlArchiveRecorder,
    build_checkpoint_gc,
    build_session_gc,
)
from api.middlewares import register_middlewares_and_handlers

logger = logging.getLogger("agent_app")
router = APIRouter()


@runtime_checkable
class AgentRuntimeProtocol(Protocol):
    """接入层视角下的 Agent 运行时最小契约（方便 API 单元测试注入 Mock）"""

    @property
    def sys_cfg(self) -> Any:
        ...

    @property
    def payload_repairer(self) -> RawPayloadRepairerProtocol:
        ...

    async def ainvoke_turn(
        self,
        session_id: str,
        user_message: str,
        user_profile: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        is_verbose: Optional[bool] = None,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> dict:
        ...

    def astream_turn(
        self,
        session_id: str,
        user_message: str,
        user_profile: Optional[Dict[str, Any]] = None,
        trace_id: Optional[str] = None,
        is_verbose: Optional[bool] = None,
        tenant_id: Optional[str] = None,
        user_id: Optional[str] = None,
    ) -> AsyncIterator[StreamEvent]:
        ...


@router.get("/health", tags=["System"])
async def health_check(request: Request):
    is_ready = getattr(request.app.state, "agent_app", None) is not None
    if not is_ready:
        raise HTTPException(status_code=503, detail="AgentApplication not initialized")
    return {"status": "healthy", "version": "1.0.0"}


@router.post("/v1/agent/chat", response_model=ChatTurnResponse, tags=["Agent"])
async def chat_turn_endpoint(payload: ChatTurnRequest, request: Request):
    trace_id = request.state.trace_id
    start_time = time.perf_counter()
    agent_app: AgentRuntimeProtocol = request.app.state.agent_app

    logger.info(
        "[RequestIn] trace_id=%s session_id=%s msg_len=%d",
        trace_id,
        payload.session_id,
        len(payload.user_message),
    )

    final_state = await asyncio.wait_for(
        agent_app.ainvoke_turn(
            session_id=payload.session_id,
            user_message=payload.user_message,
            user_profile=payload.user_profile,
            trace_id=trace_id,
            tenant_id=payload.tenant_id,
            user_id=payload.user_id,
        ),
        timeout=agent_app.sys_cfg.server.request_timeout_seconds,
    )

    latency_ms = round((time.perf_counter() - start_time) * 1000, 2)
    intent_obj = final_state.get("intent_result")
    route_obj = final_state.get("route_decision")

    logger.info(
        "[RequestOut] trace_id=%s session_id=%s latency_ms=%s intent=%s",
        trace_id,
        payload.session_id,
        latency_ms,
        intent_obj.intent if intent_obj else "NONE",
    )

    reply_text = final_state.get("final_response")
    if not reply_text and final_state.get("messages"):
        last_msg = final_state["messages"][-1]
        if isinstance(last_msg, AIMessage):
            reply_text = str(last_msg.content)
    if not reply_text:
        reply_text = final_state.get("rag_context")

    return ChatTurnResponse(
        trace_id=trace_id,
        session_id=payload.session_id,
        latency_ms=latency_ms,
        intent=intent_obj.model_dump() if intent_obj else None,
        route_decision=route_obj.model_dump() if route_obj else None,
        reply=reply_text,
    )


@router.post("/v1/agent/chat/stream", tags=["Agent"])
async def chat_stream_endpoint(payload: ChatTurnRequest, request: Request):
    """流式对话端点（SSE 打字机协议）：不破坏原有同步接口，正交扩展实时交互能力"""
    trace_id = request.state.trace_id
    start_time = time.perf_counter()
    agent_app: AgentRuntimeProtocol = request.app.state.agent_app
    timeout_sec = agent_app.sys_cfg.server.request_timeout_seconds

    logger.info(
        "[StreamRequestIn] trace_id=%s session_id=%s msg_len=%d",
        trace_id,
        payload.session_id,
        len(payload.user_message),
    )

    async def event_generator() -> AsyncIterator[str]:
        first_token_logged = False
        try:
            async with asyncio.timeout(timeout_sec):
                async for ev in agent_app.astream_turn(
                    session_id=payload.session_id,
                    user_message=payload.user_message,
                    user_profile=payload.user_profile,
                    trace_id=trace_id,
                    tenant_id=payload.tenant_id,
                    user_id=payload.user_id,
                ):
                    if await request.is_disconnected():
                        logger.info(
                            "[StreamClientDisconnected] trace_id=%s session_id=%s",
                            trace_id,
                            payload.session_id,
                        )
                        break

                    if not first_token_logged and ev.event == "token":
                        ttft_ms = round((time.perf_counter() - start_time) * 1000, 2)
                        logger.info(
                            "[StreamFirstToken] trace_id=%s session_id=%s ttft_ms=%s",
                            trace_id,
                            payload.session_id,
                            ttft_ms,
                        )
                        first_token_logged = True

                    yield f"event: {ev.event}\ndata: {ev.model_dump_json()}\n\n"

        except TimeoutError:
            logger.error(
                "[StreamTimeout] trace_id=%s session_id=%s timeout=%ss",
                trace_id,
                payload.session_id,
                timeout_sec,
            )
            timeout_ev = StreamEvent(
                event="error",
                data={
                    "trace_id": trace_id,
                    "error_code": "STREAM_EXECUTION_TIMEOUT",
                    "message": "Agent streaming response timed out.",
                },
            )
            yield f"event: {timeout_ev.event}\ndata: {timeout_ev.model_dump_json()}\n\n"

        except Exception as exc:
            # 捕获所有未预期异常并打印完整堆栈，防止 ASGI 连接非正常中断
            logger.error(
                "[StreamUnhandledError] trace_id=%s session_id=%s error=%s",
                trace_id,
                payload.session_id,
                exc,
                exc_info=True,
            )
            err_ev = StreamEvent(
                event="error",
                data={
                    "trace_id": trace_id,
                    "error_code": "STREAM_INTERNAL_ERROR",
                    "message": f"流式执行异常: {exc}",
                },
            )
            yield f"event: {err_ev.event}\ndata: {err_ev.model_dump_json()}\n\n"

        finally:
            total_ms = round((time.perf_counter() - start_time) * 1000, 2)
            logger.info(
                "[StreamRequestOut] trace_id=%s session_id=%s total_ms=%s",
                trace_id,
                payload.session_id,
                total_ms,
            )


    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "X-Trace-Id": trace_id,
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def create_app(agent_app: Optional[AgentRuntimeProtocol] = None) -> FastAPI:
    """应用工厂：支持外部注入测试替身，默认自动从配置文件装配"""
    runtime_app = agent_app or AgentApplication.from_config_files()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.agent_app = runtime_app
        sys_cfg = runtime_app.sys_cfg
        mcp_manager = getattr(runtime_app, "_mcp_manager", None)

        gc_scheduler: Optional[GcScheduler] = None
        l3_store = build_user_memory_store(sys_cfg)
        l3_fold_scheduler: Optional[GcScheduler] = None
        if l3_store is not None:
            l3_cfg = sys_cfg.execution_budget.l3
            if l3_cfg.fold_on_startup:
                await asyncio.to_thread(l3_store.run)
            l3_fold_scheduler = GcScheduler(l3_store, l3_cfg.fold_cron, name="l3-profile-fold")
            await l3_fold_scheduler.start()

        if sys_cfg.internal_knowledge.enabled:
            gc_cfg = sys_cfg.execution_budget.gc
            session_gc = build_session_gc(
                sys_cfg.execution_budget,
                runtime_root=sys_cfg.internal_knowledge.runtime_memory_root,
                recorder=JsonlArchiveRecorder(gc_cfg.archive_path),
            )
            if gc_cfg.on_startup:
                await asyncio.to_thread(session_gc.run)
            gc_scheduler = GcScheduler(session_gc, gc_cfg.cron)
            await gc_scheduler.start()

        checkpoint_gc = build_checkpoint_gc(sys_cfg.execution_budget.checkpoint)
        checkpoint_gc_scheduler: Optional[GcScheduler] = None
        if checkpoint_gc is not None:
            if sys_cfg.execution_budget.gc.on_startup:
                await asyncio.to_thread(checkpoint_gc.run)
            checkpoint_gc_scheduler = GcScheduler(
                checkpoint_gc, sys_cfg.execution_budget.gc.cron, name="checkpoint-gc"
            )
            await checkpoint_gc_scheduler.start()

        async with CheckpointBackendRegistry.open_for(sys_cfg.execution_budget.checkpoint) as saver:
            runtime_app.bind_checkpointer(saver)
            if mcp_manager is not None:
                await mcp_manager.startup()
                logger.info("[Startup] MCP ClientManager started.")

            logger.info(
                "[Startup] AgentApplication ready | Host=%s:%s | IntentModel=%s | Checkpoint=%s",
                sys_cfg.server.host,
                sys_cfg.server.port,
                sys_cfg.get_llm_profile("intent").model_name,
                sys_cfg.execution_budget.checkpoint.backend,
            )
            yield

            if checkpoint_gc_scheduler is not None:
                await checkpoint_gc_scheduler.stop()
                logger.info("[Shutdown] Checkpoint GC scheduler stopped.")

            if gc_scheduler is not None:
                await gc_scheduler.stop()
                logger.info("[Shutdown] Session GC scheduler stopped.")

            if l3_fold_scheduler is not None:
                await l3_fold_scheduler.stop()
                logger.info("[Shutdown] L3 profile fold scheduler stopped.")

            if mcp_manager is not None:
                await mcp_manager.shutdown()
                logger.info("[Shutdown] MCP ClientManager stopped.")

        logger.info("[Shutdown] Cleaning up AgentApplication resources...")

    application = FastAPI(title="Agent Server", version="1.0.0", lifespan=lifespan)

    register_middlewares_and_handlers(
        application,
        payload_repairer=runtime_app.payload_repairer,
    )
    application.add_middleware(
        CORSMiddleware,
        allow_origins=runtime_app.sys_cfg.server.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    # 前端markdown链接展示生成的图片
    static_dir = Path(__file__).resolve().parent.parent / "static"
    (static_dir / "generated_art").mkdir(parents=True, exist_ok=True)
    application.mount("/static", StaticFiles(directory=str(static_dir)), name="static")    
    application.include_router(router)
    return application


app = create_app()
