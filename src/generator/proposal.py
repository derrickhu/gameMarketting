"""全案生成模块 - LLM 驱动的完整策划案生成"""

from __future__ import annotations

from pathlib import Path

from src.llm.client import LLMClient

PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "proposal_generation.txt"


def generate_proposal(
    market_analysis: str,
    track: str,
    platform: str,
    target_audience: str,
    monetization: str,
    llm: LLMClient,
) -> str:
    """基于市场分析结果生成完整策划案

    策划案过长，分两次调用 LLM：
    - 第一轮：生成 一~六 章（玩法/数值/关卡等核心设计）
    - 第二轮：生成 七~十二 章（留存/变现/买量/风险等商业化设计）
    """
    prompt_template = PROMPT_PATH.read_text(encoding="utf-8")

    full_prompt = prompt_template.format(
        market_analysis=market_analysis,
        track=track,
        platform=platform,
        target_audience=target_audience,
        monetization=monetization,
    )

    system_msg = (
        "你是顶级小游戏策划总监，精通微信小游戏和抖音小游戏的设计与商业化。"
        "请输出完整、专业、可落地的策划案，所有指标给出具体数值。"
        "输出格式为标准 Markdown，标题层级清晰。"
    )

    # 第一轮：核心设计部分（一~六章）
    part1_prompt = (
        full_prompt
        + "\n\n【重要】本轮请先输出 **第一章到第六章**（项目概述、用户画像、核心玩法、"
        "核心循环、关卡框架、数值体系）。后续章节将在下一轮输出。"
    )
    part1 = llm.chat(part1_prompt, system=system_msg, max_tokens=4096)

    # 第二轮：商业化与运营部分（七~十二章）
    part2_prompt = (
        f"你已经完成了策划案的前六章内容如下：\n\n{part1}\n\n"
        f"现在请继续输出 **第七章到第十二章**（留存机制、变现设计、买量方向、"
        f"竞品对标分析、开发排期建议、风险评估与应对）。\n\n"
        f"项目背景回顾：\n"
        f"- 赛道方向：{track}\n"
        f"- 目标平台：{platform}\n"
        f"- 目标用户：{target_audience}\n"
        f"- 变现模式：{monetization}\n\n"
        f"请确保后续章节与前六章的设计保持一致，给出具体数值指标。"
    )
    part2 = llm.chat(part2_prompt, system=system_msg, max_tokens=4096)

    return part1 + "\n\n" + part2
