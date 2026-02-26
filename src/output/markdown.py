"""Markdown 输出模块 - Jinja2 模板渲染"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from jinja2 import Environment, FileSystemLoader

TEMPLATE_DIR = Path(__file__).resolve().parent.parent.parent / "templates"
OUTPUT_DIR = Path(__file__).resolve().parent.parent.parent / "output"


def _safe_filename(text: str) -> str:
    """将中文/特殊字符清理为安全文件名"""
    return "".join(c if c.isalnum() or c in "_-" else "_" for c in text)


def _ensure_output_dir() -> Path:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    return OUTPUT_DIR


def _get_env() -> Environment:
    return Environment(
        loader=FileSystemLoader(str(TEMPLATE_DIR)),
        keep_trailing_newline=True,
    )


# ============================================================
# 分析报告（全平台综合）
# ============================================================

def render_analysis_report(
    analysis: str,
    raw_data_summary: str,
    platforms: str,
    game_count: int,
    data_sources: str,
    model: str = "",
    token_usage: str = "",
) -> str:
    """渲染全平台市场分析报告（全自动，无需赛道参数）"""
    template = _get_env().get_template("analysis_report.md.j2")
    now = datetime.now()

    return template.render(
        title="全平台爆款市场分析报告（含收入排名）",
        date=now.strftime("%Y-%m-%d %H:%M"),
        platforms=platforms,
        game_count=game_count,
        data_sources=data_sources,
        raw_data_summary=raw_data_summary,
        analysis=analysis,
        model=model,
        token_usage=token_usage,
        filepath="<本文件路径>",
    )


def save_analysis_report(content: str) -> Path:
    """保存分析报告，返回文件路径"""
    out = _ensure_output_dir()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"analysis_全平台_{timestamp}.md"
    filepath = out / filename
    filepath.write_text(content, encoding="utf-8")

    # 回填实际路径到文件中
    patched = content.replace("<本文件路径>", str(filepath))
    filepath.write_text(patched, encoding="utf-8")

    return filepath


# ============================================================
# 策划案
# ============================================================

def render_proposal(
    market_analysis: str,
    proposal: str,
    track: str,
    platform: str,
    target_audience: str,
    monetization: str,
    model: str = "",
    token_usage: str = "",
) -> str:
    """渲染最终的 Markdown 策划案文档"""
    template = _get_env().get_template("proposal.md.j2")
    now = datetime.now()

    return template.render(
        title=f"《{track}》小游戏立项策划案",
        date=now.strftime("%Y-%m-%d %H:%M"),
        track=track,
        platform=platform,
        target_audience=target_audience,
        monetization=monetization,
        market_analysis=market_analysis,
        proposal=proposal,
        model=model,
        token_usage=token_usage,
    )


def save_proposal(content: str, track: str) -> Path:
    """保存策划案，返回文件路径"""
    out = _ensure_output_dir()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_track = _safe_filename(track)
    filename = f"proposal_{safe_track}_{timestamp}.md"
    filepath = out / filename
    filepath.write_text(content, encoding="utf-8")
    return filepath


# ============================================================
# 游戏研究报告
# ============================================================

def render_research_report(
    game_name: str,
    rating: float,
    rating_count: int,
    tags: str,
    research: str,
    proposal: str,
    model: str = "",
    token_usage: str = "",
) -> str:
    """渲染游戏研究报告"""
    template = _get_env().get_template("research_report.md.j2")
    now = datetime.now()

    return template.render(
        title=f"《{game_name}》深度研究 + 类似游戏策划案",
        date=now.strftime("%Y-%m-%d %H:%M"),
        game_name=game_name,
        rating=rating,
        rating_count=rating_count,
        tags=tags,
        research=research,
        proposal=proposal,
        model=model,
        token_usage=token_usage,
    )


def save_research_report(content: str, game_name: str) -> Path:
    """保存游戏研究报告"""
    out = _ensure_output_dir()
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_name = _safe_filename(game_name)
    filename = f"research_{safe_name}_{timestamp}.md"
    filepath = out / filename
    filepath.write_text(content, encoding="utf-8")
    return filepath
