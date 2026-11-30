import asyncio
import logging
import math
from pathlib import Path
from typing import AsyncIterator, Dict, List, Optional, Tuple

from pydantic import Field

from protocols import AgentProtocol, StructuredLLMProtocol
from components.internal_knowledge import (
    InternalKnowledgeEngineProtocol,
    PipelineEnvelope,
    ResolveProblem,
)
from schemas import (
    LLMOutputSchema,
    RouteContext,
    RouteDecision,
    AgentResponse,
    AgentStatus,
    AgentStep,
    AgentToken,
)
from infra import log_execution
from components.agents.registry import AgentPluginCatalog

logger = logging.getLogger(__name__)

_GOLDEN_AXIOM_A = "多层半透明釉彩罩染：以 4~6 层低透明度笔刷逐层叠加，模拟油画釉彩的光学混色深度"
_GOLDEN_AXIOM_B = "刮刀厚涂高度场侧逆光阴影：通过 impasto_height 累积构建微观 3D 高度场，基于法线梯度与侧逆光投射计算微阴影与高光"
_GOLDEN_AXIOM_C = "30%~45% 视觉留白：画面边缘 15%~22% 区域强制降采样起笔密度，保障负空间呼吸感"

_RETRIEVAL_KEYWORDS = "高级感 物理质感 辨识度 传播性"


class _BrushLayerSpec(LLMOutputSchema):
    layer_name: str = Field(..., description="画层语义名称，如 'background_wash' / 'mid_impasto' / 'highlight_glaze'")
    strokes: int = Field(..., ge=50, le=1200, description="本层笔触总数")
    length_px: int = Field(..., ge=15, le=200, description="单笔触平均长度（像素）")
    width_px: int = Field(..., ge=3, le=55, description="笔触平均宽度（像素）")
    opacity: float = Field(..., ge=0.05, le=0.95, description="单笔触透明度")
    impasto_height: float = Field(..., ge=0.05, le=2.0, description="厚涂高度系数，0.05 为薄釉，2.0 为极端厚涂")
    color_indices: List[int] = Field(
        ..., min_length=1, description="本层允许使用的调色板色彩索引列表（对应 palette_hex 的下标）"
    )


class _ProceduralPaintingRecipe(LLMOutputSchema):
    art_title: str = Field(..., description="作品标题")
    narrative_concept: str = Field(..., description="画面叙事概念与情绪氛围描述")
    canvas_bg_hex: str = Field(..., description="画布底色 HEX 值，如 '#1a1a2e'")
    palette_hex: List[str] = Field(..., min_length=4, max_length=6, description="调色板 HEX 色值列表（4~6 色）")
    focal_point_xy: Tuple[float, float] = Field(
        ..., description="视觉焦点坐标 (x_ratio, y_ratio)，值域 [0.0, 1.0]"
    )
    negative_space_ratio: float = Field(
        ..., ge=0.25, le=0.55, description="视觉留白比例，0.25~0.55"
    )
    light_angle_deg: float = Field(
        ..., ge=0.0, lt=360.0, description="主光源方向角度（度），0=正右，90=正上"
    )
    flow_turbulence: float = Field(
        ..., ge=0.5, le=4.0, description="涡旋流场湍流强度系数"
    )
    layers: List[_BrushLayerSpec] = Field(
        ..., min_length=3, max_length=4, description="画层规格列表（3~4 层）"
    )


def _hex_to_rgb(hex_str: str) -> Tuple[int, int, int]:
    h = hex_str.lstrip("#")
    return (int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16))


def _sync_render_painting(recipe: _ProceduralPaintingRecipe, output_path: Path, canvas_size: int) -> str:
    import numpy as np
    from PIL import Image

    W = H = canvas_size
    canvas = np.zeros((H, W, 3), dtype=np.float64)
    height_field = np.zeros((H, W), dtype=np.float64)

    bg_rgb = np.array(_hex_to_rgb(recipe.canvas_bg_hex), dtype=np.float64)
    canvas[:, :] = bg_rgb

    palette_rgb = [np.array(_hex_to_rgb(c), dtype=np.float64) for c in recipe.palette_hex]

    light_rad = math.radians(recipe.light_angle_deg)
    light_dir = np.array([math.cos(light_rad), math.sin(light_rad)])

    focal_x = int(recipe.focal_point_xy[0] * W)
    focal_y = int(recipe.focal_point_xy[1] * H)

    y_coords, x_coords = np.mgrid[0:H, 0:W]
    edge_dist = np.minimum(
        np.minimum(x_coords, W - 1 - x_coords),
        np.minimum(y_coords, H - 1 - y_coords),
    ).astype(np.float64)
    margin_px = int(canvas_size * recipe.negative_space_ratio * 0.5)

    for layer_spec in recipe.layers:
        rng_layer = np.random.default_rng(hash(layer_spec.layer_name) & 0xFFFFFFFF)
        color_pool = [palette_rgb[i] for i in layer_spec.color_indices if i < len(palette_rgb)]
        if not color_pool:
            color_pool = palette_rgb

        strokes = layer_spec.strokes
        length_px = layer_spec.length_px
        width_px = layer_spec.width_px
        opacity = layer_spec.opacity
        impasto_h = layer_spec.impasto_height
        turbulence = recipe.flow_turbulence

        for _ in range(strokes):
            cx = rng_layer.normal(loc=focal_x, scale=W * 0.3)
            cy = rng_layer.normal(loc=focal_y, scale=H * 0.3)
            if cx < margin_px or cx > W - margin_px or cy < margin_px or cy > H - margin_px:
                if rng_layer.random() < 0.75:
                    continue

            angle = rng_layer.uniform(0, 2 * math.pi)
            half_len = length_px / 2.0
            n_samples = max(4, length_px // 4)
            brush_color = color_pool[rng_layer.integers(0, len(color_pool))].copy()

            for s in range(n_samples):
                t = (s / (n_samples - 1)) - 0.5
                px_center = cx + t * half_len * math.cos(angle)
                py_center = cy + t * half_len * math.sin(angle)

                twist = turbulence * math.sin(t * math.pi * 2.0 + cx * 0.01 + cy * 0.01)
                px_center += twist * math.sin(angle + math.pi / 2) * 3.0
                py_center += twist * math.cos(angle + math.pi / 2) * 3.0

                half_w = width_px / 2.0
                ix_min = max(0, int(px_center - half_w))
                ix_max = min(W, int(px_center + half_w) + 1)
                iy_min = max(0, int(py_center - half_w))
                iy_max = min(H, int(py_center + half_w) + 1)

                if ix_min >= ix_max or iy_min >= iy_max:
                    continue

                local_x = np.arange(ix_min, ix_max) - px_center
                local_y = np.arange(iy_min, iy_max) - py_center
                lx_grid, ly_grid = np.meshgrid(local_x, local_y)
                dist_sq = lx_grid ** 2 + ly_grid ** 2
                brush_r = half_w
                mask = np.exp(-dist_sq / (2.0 * (brush_r * 0.5) ** 2))
                mask[dist_sq > brush_r ** 2] = 0.0
                mask *= opacity * (1.0 - 0.3 * abs(t))

                if mask.max() < 1e-6:
                    continue

                region_c = canvas[iy_min:iy_max, ix_min:ix_max]
                region_h = height_field[iy_min:iy_max, ix_min:ix_max]
                m3 = mask[:, :, np.newaxis]
                region_c[:] = region_c * (1.0 - m3) + brush_color[np.newaxis, np.newaxis, :] * m3
                region_h[:] = region_h + mask * impasto_h

    dy, dx = np.gradient(height_field)
    grad_mag = np.sqrt(dx ** 2 + dy ** 2) + 1e-10
    nx = -dx / grad_mag
    ny = -dy / grad_mag

    shade_dot = nx * light_dir[0] + ny * light_dir[1]
    ambient = 0.55
    diffuse = np.clip(shade_dot, 0.0, 1.0) * 0.30
    specular_power = 16.0
    spec = np.clip(shade_dot, 0.0, 1.0) ** specular_power * 0.25

    height_norm = np.clip(height_field / max(height_field.max(), 1e-6), 0.0, 1.0)

    shadow_factor = ambient + diffuse
    shadow_factor = np.clip(shadow_factor, 0.35, 1.15)

    for c in range(3):
        canvas[:, :, c] = canvas[:, :, c] * shadow_factor + 255.0 * spec * height_norm

    canvas = np.clip(canvas, 0, 255).astype(np.uint8)

    output_path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.fromarray(canvas, mode="RGB")
    img.save(str(output_path), format="PNG", compress_level=6)

    return str(output_path)


@AgentPluginCatalog.register_plugin(
    agent_id="procedural_art_agent",
    description="程序化艺术生成执行器：融合黄金美学规范与纯 Python 物理光学笔刷渲染引擎，将情绪与画面灵感编译为高质感油画/插画作品",
    plannable=True,
    default_llm_role="executor",
)
class ProceduralArtAgent(AgentProtocol):

    def __init__(
        self,
        llm_client: StructuredLLMProtocol,
        knowledge_engine: Optional[InternalKnowledgeEngineProtocol] = None,
        output_dir: str | Path = "static/generated_art",
        canvas_size: int = 1200,
    ) -> None:
        self._llm = llm_client
        self._knowledge_engine = knowledge_engine
        self._output_dir = Path(output_dir)
        self._canvas_size = canvas_size

    @property
    def agent_id(self) -> str:
        return "procedural_art_agent"

    async def _resolve_aesthetic_context(self, context: RouteContext) -> str:
        rag_text = context.rag_context
        if rag_text:
            return rag_text

        if self._knowledge_engine is not None:
            try:
                problem = ResolveProblem(
                    problem_id=f"art_retrieve_{id(context)}",
                    problem=_RETRIEVAL_KEYWORDS,
                )
                envelope = PipelineEnvelope(
                    trace_id=f"art_tr_{id(context)}",
                    problem_resolution=problem,
                )
                result = await self._knowledge_engine.fast_retrieve(envelope)
                if result.problem_resolution and result.problem_resolution.resultant_situation:
                    retrieved = result.problem_resolution.resultant_situation
                    if retrieved.strip():
                        return retrieved

            except Exception:
                logger.warning("[ProceduralArtAgent] knowledge_engine.fast_retrieve failed, falling back to golden axioms")

        return "\n".join([_GOLDEN_AXIOM_A, _GOLDEN_AXIOM_B, _GOLDEN_AXIOM_C])

    def _build_compiler_messages(
        self, context: RouteContext, aesthetic_context: str
    ) -> List[Dict[str, str]]:
        system_prompt = (
            "你是一位精通程序化油画渲染的编译器。将用户的情绪/灵感描述与美学规范编译为物理渲染配方。\n"
            f"【黄金美学规范】\n{aesthetic_context}\n\n"
            f"【输出格式要求】\n{_ProceduralPaintingRecipe.to_prompt_guide()}"
        )
        messages: List[Dict[str, str]] = [
            {"role": "system", "content": system_prompt},
        ]
        for msg in context.safe_history:
            if msg.role in ("user", "assistant"):
                messages.append({"role": msg.role, "content": msg.content})
        messages.append({"role": "user", "content": context.current_input})
        return messages

    async def _execute_with_stream(
        self, context: RouteContext, decision: RouteDecision
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        aesthetic_context = await self._resolve_aesthetic_context(context)
        yield AgentStep(
            step_index=1,
            thought="解析/检索美学规范完成",
            action="resolve_aesthetic_context",
            observation=aesthetic_context[:200] + ("..." if len(aesthetic_context) > 200 else ""),
        )

        messages = self._build_compiler_messages(context, aesthetic_context)
        recipe = await self._llm.generate_structured(messages, _ProceduralPaintingRecipe)
        yield AgentStep(
            step_index=2,
            thought="编译物理渲染配方完成",
            action="compile_painting_recipe",
            observation=f"标题: {recipe.art_title} | 层数: {len(recipe.layers)} | 留白比: {recipe.negative_space_ratio:.2f}",
        )

        art_filename = f"{recipe.art_title.replace(' ', '_')}_{id(context) & 0xFFFF:04x}.png"
        output_path = self._output_dir / art_filename

        saved_path = await asyncio.to_thread(
            _sync_render_painting, recipe, output_path, self._canvas_size
        )
        yield AgentStep(
            step_index=3,
            thought="后台线程池渲染完成",
            action="sync_render_painting",
            observation=saved_path,
        )
        web_path = f"/static/generated_art/{art_filename}"
        summary = (
            f"### 🎨 《{recipe.art_title}》\n\n"
            f"![{recipe.art_title}]({web_path})\n\n"
            f"> **视觉隐喻**：{recipe.narrative_concept}\n\n"
            f"- **主色板**：{' · '.join(f'`{c}`' for c in recipe.palette_hex)}\n"
            f"- **留白比例**：`{recipe.negative_space_ratio:.0%}` ｜ **侧逆光角**：`{recipe.light_angle_deg}°`"
        )

        yield AgentToken(content=summary)

        yield AgentResponse(
            status=AgentStatus.COMPLETED,
            final_answer=summary,
            steps=[
                AgentStep(
                    step_index=1,
                    thought="解析/检索美学规范完成",
                    action="resolve_aesthetic_context",
                    observation=aesthetic_context[:200] + ("..." if len(aesthetic_context) > 200 else ""),
                ),
                AgentStep(
                    step_index=2,
                    thought="编译物理渲染配方完成",
                    action="compile_painting_recipe",
                    observation=f"标题: {recipe.art_title} | 层数: {len(recipe.layers)}",
                ),
                AgentStep(
                    step_index=3,
                    thought="后台线程池渲染完成",
                    action="sync_render_painting",
                    observation=saved_path,
                ),
            ],
            metadata={
                "art_title": recipe.art_title,
                "output_path": saved_path,
                "canvas_size": self._canvas_size,
                "num_layers": len(recipe.layers),
                "palette_hex": recipe.palette_hex,
                "negative_space_ratio": recipe.negative_space_ratio,
            },
        )

    @log_execution("ProceduralArtAgent.run")
    async def run(self, context: RouteContext, decision: RouteDecision) -> AgentResponse:
        final_response: AgentResponse | None = None
        async for item in self._execute_with_stream(context, decision):
            if isinstance(item, AgentResponse):
                final_response = item
        assert final_response is not None
        return final_response

    async def stream(
        self, context: RouteContext, decision: RouteDecision
    ) -> AsyncIterator[AgentStep | AgentToken | AgentResponse]:
        async for item in self._execute_with_stream(context, decision):
            yield item
