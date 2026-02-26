"""市场分析模块 - LLM 驱动的全平台榜单数据自动归类分析"""

from __future__ import annotations

from pathlib import Path

from src.crawler.base import GameInfo
from src.llm.client import LLMClient

PROMPT_PATH = Path(__file__).resolve().parent.parent.parent / "prompts" / "market_analysis.txt"


def collect_platforms(games: list[GameInfo]) -> str:
    platforms = sorted({g.category for g in games if g.category})
    return "、".join(platforms) if platforms else "未知"


def collect_sources(games: list[GameInfo]) -> str:
    sources = sorted({g.source for g in games if g.source})
    return "、".join(sources) if sources else "未知"


def _rank_label(g: GameInfo) -> str:
    """生成收入/下载/活跃排名标签"""
    labels = []
    rev = g.extra.get("revenue_rank")
    dl = g.extra.get("download_rank")
    act = g.extra.get("active_rank")
    if rev:
        labels.append(f"收入#{rev}")
    if dl:
        labels.append(f"下载#{dl}")
    if act:
        labels.append(f"活跃#{act}")
    return " ".join(labels) if labels else "-"


def _group_games_by_chart(games: list[GameInfo]) -> dict[str, list[GameInfo]]:
    """按榜单类型分组，收入榜优先"""
    groups: dict[str, list[GameInfo]] = {}
    for g in games:
        key = g.rank_type or g.source or "其他"
        groups.setdefault(key, []).append(g)

    # 收入榜排最前面
    priority = {"热卖榜": 0, "热门榜": 1, "热玩榜": 2, "日榜": 3}
    return dict(sorted(groups.items(), key=lambda kv: priority.get(kv[0], 99)))


def format_game_data_for_llm(games: list[GameInfo]) -> str:
    """格式化为 LLM 可读的表格（按榜单分组，收入榜优先，无截断）"""
    if not games:
        return "（暂无榜单数据）"

    grouped = _group_games_by_chart(games)
    sections: list[str] = []

    for chart_name, chart_games in grouped.items():
        section_lines = [f"\n#### 【{chart_name}】共 {len(chart_games)} 款\n"]
        section_lines.append("| 排名 | 游戏名称 | 平台 | 收入/下载/活跃排名 | 评分 | 标签 | 上榜天数 | 曝光量 | 文章数 | 简介 |")
        section_lines.append("|------|----------|------|-------------------|------|------|---------|--------|--------|------|")
        for g in chart_games:
            desc = g.description[:50] + "..." if len(g.description) > 50 else g.description
            exposure = f"{g.exposure:,}" if g.exposure else "-"
            rating = f"{g.rating}" if g.rating else "-"
            tags = "、".join(g.tags[:4]) if g.tags else "-"
            appear = g.extra.get("appear_days", "-")
            total = g.extra.get("total_days", "?")
            appear_str = f"{appear}/{total}" if appear != "-" else "-"
            article = g.extra.get("max_article_count") or g.extra.get("article_count") or "-"
            rank_info = _rank_label(g)
            section_lines.append(
                f"| {g.rank} | {g.name} | {g.category} "
                f"| {rank_info} | {rating} | {tags} | {appear_str} | {exposure} | {article} "
                f"| {desc} |"
            )
        sections.append("\n".join(section_lines))

    return "\n".join(sections)


def format_game_data_for_report(games: list[GameInfo]) -> str:
    """格式化为人类可读的摘要（按榜单分组，收入榜优先）"""
    if not games:
        return "暂无数据"

    platforms = collect_platforms(games)
    sources = collect_sources(games)

    lines = [
        f"共采集到 **{len(games)}** 款游戏数据",
        f"（覆盖平台：{platforms} | 数据源：{sources} | 近期聚合去重）\n",
    ]

    grouped = _group_games_by_chart(games)
    idx = 0
    for chart_name, chart_games in grouped.items():
        lines.append(f"\n#### 【{chart_name}】{len(chart_games)} 款\n")
        lines.append("| # | 游戏名称 | 平台 | 排名 | 收入/下载排名 | 评分 | 标签 | 上榜天数 | 曝光量 | 文章数 | 简介 |")
        lines.append("|---|----------|------|------|-------------|------|------|---------|--------|--------|------|")
        for g in chart_games:
            idx += 1
            desc = g.description[:35] + "..." if len(g.description) > 35 else g.description
            exposure = f"{g.exposure:,}" if g.exposure else "-"
            rating = f"{g.rating}" if g.rating else "-"
            tags = "、".join(g.tags[:3]) if g.tags else "-"
            appear = g.extra.get("appear_days", "-")
            total = g.extra.get("total_days", "?")
            appear_str = f"{appear}/{total}天" if appear != "-" else "-"
            article = g.extra.get("max_article_count") or g.extra.get("article_count") or "-"
            rank_info = _rank_label(g)
            lines.append(
                f"| {idx} | **{g.name}** | {g.category} | #{g.rank} "
                f"| {rank_info} | {rating} | {tags} | {appear_str} | {exposure} | {article} | {desc} |"
            )
    return "\n".join(lines)


def analyze_market(
    games: list[GameInfo],
    llm: LLMClient,
) -> str:
    """执行全平台市场自动分析（无需指定赛道，AI 自动归类）"""
    prompt_template = PROMPT_PATH.read_text(encoding="utf-8")

    crawled_data = format_game_data_for_llm(games)
    platforms = collect_platforms(games)
    sources = collect_sources(games)

    # 统计各榜单覆盖情况
    sell_count = sum(1 for g in games if g.extra.get("revenue_rank"))
    download_count = sum(1 for g in games if g.extra.get("download_rank"))
    active_count = sum(1 for g in games if g.extra.get("active_rank"))
    wx_count = sum(1 for g in games if "微信" in g.category)

    data_overview = (
        f"覆盖平台：{platforms}\n"
        f"数据来源：{sources}\n"
        f"样本量：{len(games)} 款游戏\n"
        f"  - 微信小游戏日榜数据：{wx_count} 款（7天聚合去重，含曝光量、文章数）\n"
        f"  - TapTap 热卖/收入榜：{sell_count} 款（按买断制销售额排名 — 核心收入指标）\n"
        f"  - TapTap 热门/下载榜：{download_count} 款（按下载热度排名）\n"
        f"  - TapTap 热玩/活跃榜：{active_count} 款（按活跃玩家数排名）"
    )

    prompt = prompt_template.format(
        crawled_data=crawled_data,
        platforms=platforms,
        sources=sources,
        game_count=len(games),
        data_overview=data_overview,
    )

    system_msg = (
        "你是资深小游戏与手游行业分析师，精通微信小游戏、抖音小游戏和移动端手游市场。"
        "请基于提供的全平台真实榜单数据做深度分析。"
        "核心要求：\n"
        "1. 自动将所有游戏归类到具体品类赛道（消除/放置/卡牌/模拟经营/射击/二次元/休闲/棋牌…），不要遗漏\n"
        "2. TapTap 热卖榜排名 = 该游戏的收入排名（越靠前收入越高），这是关键的商业价值指标\n"
        "3. 收入分析是本报告的核心，必须有单独的收入维度深度分析\n"
        "4. 数据要具体、结论要明确、推荐要有优先级\n"
        "5. 输出格式为标准 Markdown"
    )

    return llm.chat(prompt, system=system_msg, max_tokens=8192)
