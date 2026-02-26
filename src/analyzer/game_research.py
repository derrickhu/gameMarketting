"""单款游戏深度研究 + 类似游戏策划案生成"""

from __future__ import annotations

from pathlib import Path

from src.crawler.taptap import TapTapGameDetail
from src.llm.client import LLMClient

PROMPT_DIR = Path(__file__).resolve().parent.parent.parent / "prompts"


def research_and_generate(
    detail: TapTapGameDetail,
    market_context: str,
    llm: LLMClient,
) -> tuple[str, str]:
    """两步式：先深度研究目标游戏，再生成类似游戏策划案

    返回 (research_report, proposal)
    """
    # 第一步：深度研究
    research = _deep_research(detail, market_context, llm)

    # 第二步：基于研究生成策划案
    proposal = _generate_similar_proposal(detail, research, llm)

    return research, proposal


def _deep_research(
    detail: TapTapGameDetail,
    market_context: str,
    llm: LLMClient,
) -> str:
    """深度研究目标游戏"""
    prompt_path = PROMPT_DIR / "game_research.txt"
    template = prompt_path.read_text(encoding="utf-8")

    game_data = detail.summary_for_llm()

    prompt = template.format(
        game_name=detail.name,
        game_data=game_data,
        market_context=market_context,
    )

    system_msg = (
        f"你是资深游戏行业分析师，正在对《{detail.name}》进行全方位深度研究。"
        "请基于提供的 TapTap 详情页数据、玩家真实评论和市场上下文，"
        "给出专业、全面、有深度的分析报告。"
        "输出标准 Markdown 格式。"
    )

    return llm.chat(prompt, system=system_msg, max_tokens=8192)


def _generate_similar_proposal(
    detail: TapTapGameDetail,
    research: str,
    llm: LLMClient,
) -> str:
    """基于研究报告生成类似游戏策划案"""
    prompt_path = PROMPT_DIR / "similar_proposal.txt"
    template = prompt_path.read_text(encoding="utf-8")

    prompt = template.format(
        game_name=detail.name,
        research_report=research,
        game_tags=", ".join(detail.tags),
        game_rating=detail.rating,
    )

    system_msg = (
        f"你是资深游戏策划总监，正在基于对《{detail.name}》的深度研究，"
        "设计一款有差异化竞争力的类似游戏。"
        "策划案必须完整、可落地、有创新，而非简单模仿。"
        "请输出一份完整的立项策划案，格式为标准 Markdown。"
    )

    return llm.chat(prompt, system=system_msg, max_tokens=8192)
