#!/usr/bin/env python3
"""小游戏 AI 策划案生成工具 - 两阶段工作流

阶段一：全平台市场分析（无需指定赛道，AI 自动归类）
    python main.py analyze
    → 全平台爬取 → 保存原始数据 → AI 自动品类归类 + 综合分析 → 输出报告

    # 复用已有数据（跳过爬取）
    python main.py analyze --data output/rawdata_xxx.json

阶段二：生成策划案
    python main.py generate --report output/analysis_xxx.md \\
        --track "消除+宠物养成" --platform "微信小游戏" \\
        --target "20-30岁女性" --monetization "IAA混合变现"
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import yaml
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from src.analyzer.game_research import research_and_generate
from src.analyzer.market import (
    analyze_market,
    collect_platforms,
    collect_sources,
    format_game_data_for_report,
)
from src.crawler.base import GameInfo, load_raw_data, save_raw_data
from src.crawler.qimai import QimaiCrawler
from src.crawler.taptap import TapTapCrawler
from src.crawler.xigua import XiguaCrawler
from src.generator.proposal import generate_proposal
from src.llm.client import LLMClient
from src.output.markdown import (
    render_analysis_report,
    render_proposal,
    render_research_report,
    save_analysis_report,
    save_proposal,
    save_research_report,
)

console = Console()
CONFIG_PATH = Path(__file__).parent / "config.yaml"


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        console.print("[red]错误：找不到 config.yaml 配置文件[/red]")
        sys.exit(1)
    with CONFIG_PATH.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def init_llm(config: dict, model_override: str | None = None) -> LLMClient:
    llm_cfg = config.get("llm", {})
    if model_override:
        llm_cfg["model"] = model_override

    api_key = llm_cfg.get("api_key", "")
    if not api_key or api_key == "your-api-key-here":
        console.print("[red]错误：请在 config.yaml 中配置有效的 LLM API Key[/red]")
        console.print("提示：推荐使用 DeepSeek（https://platform.deepseek.com/）注册获取免费额度")
        sys.exit(1)

    llm = LLMClient.from_config(llm_cfg)
    console.print(f"  模型: {llm.model} | 接口: {llm.base_url}\n")
    return llm


# ============================================================
# 全平台爬虫
# ============================================================

def do_crawl(config: dict, csv_path: str | None) -> list[GameInfo]:
    """全平台爬取"""
    console.print(Panel("📊 全平台爬取小游戏/手游榜单数据", style="bold cyan"))

    all_games: list[GameInfo] = []
    crawler_cfg = config.get("crawler", {})
    sources = crawler_cfg.get("sources", {})

    crawler_kwargs = dict(
        request_delay=crawler_cfg.get("request_delay", 2),
        max_retries=crawler_cfg.get("max_retries", 3),
        timeout=crawler_cfg.get("timeout", 30),
        cache_hours=crawler_cfg.get("cache_hours", 24),
    )

    # 西瓜数据 → 微信小游戏日榜（7天×3页）
    if sources.get("xigua", True):
        console.print("  → [微信小游戏] 西瓜数据日榜（7天 × 3页）...")
        try:
            xigua = XiguaCrawler(**crawler_kwargs)
            games = xigua.crawl_multiple_days(days=7, pages=3, use_cache=True)
            console.print(f"    ✓ {len(games)} 款微信小游戏")
            all_games.extend(games)
        except Exception as e:
            console.print(f"    [red]✗ 失败: {e}[/red]")

    # TapTap → 热门榜 + 热卖/收入榜 + 热玩榜
    if sources.get("taptap", True):
        console.print("  → [TapTap] 热门榜 + 热卖/收入榜 + 热玩榜（各2页）...")
        try:
            taptap = TapTapCrawler(**crawler_kwargs)
            games = taptap.crawl_rankings(
                rank_types=["download", "sell", "played"],
                pages=2,
                use_cache=True,
            )
            sell_count = sum(1 for g in games if g.rank_type == "热卖榜")
            console.print(f"    ✓ {len(games)} 款 TapTap 游戏（其中收入榜 {sell_count} 款）")
            all_games.extend(games)
        except Exception as e:
            console.print(f"    [red]✗ 失败: {e}[/red]")

    # 七麦数据 → iOS/安卓
    if sources.get("qimai", False):
        console.print("  → [iOS/安卓] 七麦数据游戏排行榜...")
        try:
            qimai = QimaiCrawler(**crawler_kwargs)
            games = qimai.crawl_all_markets(use_cache=True, csv_path=csv_path)
            if games:
                console.print(f"    ✓ {len(games)} 款 iOS/安卓游戏")
                all_games.extend(games)
            else:
                console.print("    [yellow]⚠ 未获取到（需 playwright 或 --csv）[/yellow]")
        except Exception as e:
            console.print(f"    [red]✗ 失败: {e}[/red]")

    if not all_games:
        console.print("[red]错误：未获取到任何数据[/red]")
        sys.exit(1)

    platforms = collect_platforms(all_games)
    console.print(f"\n  [green]共计 {len(all_games)} 款游戏 | 平台: {platforms}[/green]\n")

    _print_top_games(all_games[:15])
    return all_games


def _print_top_games(games: list[GameInfo]) -> None:
    table = Table(title="全平台数据预览", show_lines=False)
    table.add_column("#", style="bold", width=4)
    table.add_column("游戏名称", style="cyan", min_width=14)
    table.add_column("平台", width=12)
    table.add_column("榜单", width=8)
    table.add_column("排名", justify="center", width=6)
    table.add_column("评分", justify="center", width=6)
    table.add_column("标签", max_width=16)
    table.add_column("曝光量", justify="right", width=10)

    for i, g in enumerate(games, 1):
        tags = "、".join(g.tags[:2]) if g.tags else "-"
        table.add_row(
            str(i),
            g.name[:14],
            g.category or "-",
            g.rank_type or "-",
            f"#{g.rank}",
            f"{g.rating}" if g.rating else "-",
            tags,
            f"{g.exposure:,}" if g.exposure else "-",
        )

    console.print(table)
    console.print()


# ============================================================
# 阶段一：analyze
# ============================================================

def cmd_analyze(args: argparse.Namespace) -> None:
    console.print(
        Panel(
            "[bold]阶段一：全平台爆款自动分析[/bold]\n"
            "全平台爬取 → 保存原始数据 → AI 自动品类归类 + 收入分析 → 输出报告",
            style="bold blue",
            title="🎮 AiDesign · analyze",
        )
    )

    config = load_config()

    # 1. 获取数据：从已有文件 或 实时爬取
    if args.data:
        data_path = Path(args.data)
        if not data_path.exists():
            console.print(f"[red]错误：数据文件不存在: {data_path}[/red]")
            sys.exit(1)
        console.print(f"  📂 从已有数据加载: {data_path}")
        games = load_raw_data(data_path)
        platforms = collect_platforms(games)
        console.print(f"  共 {len(games)} 款游戏 | 平台: {platforms}\n")
        raw_data_path = data_path
    else:
        games = do_crawl(config, args.csv)

        # 保存原始数据
        console.print(Panel("💾 保存原始数据", style="bold cyan"))
        raw_data_path = save_raw_data(games, label="全平台")
        csv_path = raw_data_path.with_suffix(".csv")
        console.print(f"  ✓ JSON: {raw_data_path}")
        console.print(f"  ✓ CSV:  {csv_path}")
        console.print(f"  (后续可用 [cyan]--data \"{raw_data_path}\"[/cyan] 复用此数据)\n")

    # 2. AI 分析（全自动，无需指定赛道）
    llm = init_llm(config, args.model)
    console.print(Panel("🔍 AI 全平台爆款自动分析", style="bold cyan"))
    console.print("  模式: 全品类自动归类 + 收入维度交叉分析")
    console.print("  正在调用大模型分析，预计 30-90 秒...\n")

    analysis = analyze_market(
        games=games,
        llm=llm,
    )
    console.print("  [green]✓ 分析完成[/green]\n")

    # 3. 渲染报告
    raw_data_summary = format_game_data_for_report(games)
    platforms = collect_platforms(games)
    data_sources = collect_sources(games)

    content = render_analysis_report(
        analysis=analysis,
        raw_data_summary=raw_data_summary,
        platforms=platforms,
        game_count=len(games),
        data_sources=data_sources,
        model=llm.model,
        token_usage=llm.usage.summary(),
    )

    filepath = save_analysis_report(content)

    console.print(
        Panel(
            f"[green bold]✅ 完成！[/green bold]\n\n"
            f"📊 原始数据: {raw_data_path}\n"
            f"📊 原始数据(CSV): {raw_data_path.with_suffix('.csv')}\n"
            f"📄 分析报告: {filepath}\n"
            f"📊 Token 用量: {llm.usage.summary()}\n\n"
            f"[bold]下一步:[/bold]\n"
            f"  1. 查看原始数据或分析报告\n"
            f'  2. 用同一数据重新分析: [cyan]python main.py analyze --data "{raw_data_path}"[/cyan]\n'
            f'  3. 生成策划案: [cyan]python main.py generate --report "{filepath}" --track "赛道" --platform "平台"[/cyan]',
            style="bold green",
            title="分析完成",
        )
    )


# ============================================================
# 阶段二：generate
# ============================================================

def cmd_generate(args: argparse.Namespace) -> None:
    console.print(
        Panel(
            "[bold]阶段二：策划案生成[/bold]\n"
            "基于分析报告 + 你的决策 → AI 生成完整策划案",
            style="bold blue",
            title="🎮 AiDesign · generate",
        )
    )

    report_path = Path(args.report)
    if not report_path.exists():
        console.print(f"[red]错误：找不到分析报告: {report_path}[/red]")
        sys.exit(1)

    market_analysis = report_path.read_text(encoding="utf-8")
    console.print(f"  📄 已加载分析报告: {report_path}\n")

    config = load_config()
    llm = init_llm(config, args.model)

    console.print(Panel("📝 AI 全案策划生成", style="bold cyan"))
    console.print(f"  赛道: {args.track} | 平台: {args.platform} | 用户: {args.target} | 变现: {args.monetization}")
    console.print("  正在生成（分两轮，预计 1-3 分钟）...\n")

    proposal = generate_proposal(
        market_analysis=market_analysis,
        track=args.track,
        platform=args.platform,
        target_audience=args.target,
        monetization=args.monetization,
        llm=llm,
    )
    console.print("  [green]✓ 策划案生成完成[/green]\n")

    content = render_proposal(
        market_analysis=market_analysis,
        proposal=proposal,
        track=args.track,
        platform=args.platform,
        target_audience=args.target,
        monetization=args.monetization,
        model=llm.model,
        token_usage=llm.usage.summary(),
    )

    filepath = save_proposal(content, args.track)
    console.print(
        Panel(
            f"[green bold]✅ 策划案已生成！[/green bold]\n\n"
            f"📄 文件: {filepath}\n"
            f"📊 Token: {llm.usage.summary()}",
            style="bold green",
            title="生成完成",
        )
    )


# ============================================================
# 阶段三：research（单款游戏深度研究）
# ============================================================

def _resolve_app_id(game_name: str | None, app_id: str | None) -> tuple[str, str]:
    """解析游戏名或 app_id，返回 (app_id, display_name)"""
    import re as _re

    if app_id:
        return app_id, game_name or f"TapTap App #{app_id}"

    if not game_name:
        console.print("[red]错误：请提供 --game 或 --app-id[/red]")
        sys.exit(1)

    # 如果用户输入的是 TapTap URL，提取 app_id
    url_match = _re.search(r"taptap\.cn/app/(\d+)", game_name)
    if url_match:
        return url_match.group(1), game_name

    # 从已有的 TapTap 缓存数据中查找
    from pathlib import Path as _Path
    data_dir = _Path(__file__).parent / "data"
    if data_dir.exists():
        import json as _json
        for cache_file in data_dir.glob("taptap_*.json"):
            try:
                data = _json.loads(cache_file.read_text(encoding="utf-8"))
                for g in data.get("games", []):
                    if g.get("name") == game_name and g.get("extra", {}).get("app_id"):
                        return g["extra"]["app_id"], game_name
            except Exception:
                continue

    # 从 output 中的原始数据查找
    output_dir = _Path(__file__).parent / "output"
    if output_dir.exists():
        import json as _json
        for raw_file in sorted(output_dir.glob("rawdata_*.json"), reverse=True):
            try:
                data = _json.loads(raw_file.read_text(encoding="utf-8"))
                for g in data.get("games", []):
                    if g.get("name") == game_name and g.get("extra", {}).get("app_id"):
                        return g["extra"]["app_id"], game_name
            except Exception:
                continue

    console.print(f"[yellow]未在已有数据中找到「{game_name}」的 TapTap app_id[/yellow]")
    console.print("请提供 --app-id 参数，或先运行 analyze 抓取数据")
    console.print(f"示例：python main.py research --app-id 720041 --game \"{game_name}\"")
    sys.exit(1)


def cmd_research(args: argparse.Namespace) -> None:
    console.print(
        Panel(
            "[bold]单款游戏深度研究[/bold]\n"
            "抓取游戏全面数据 → AI 深度分析 → 生成类似游戏策划案",
            style="bold blue",
            title="🎮 AiDesign · research",
        )
    )

    # 1. 解析 app_id
    app_id, display_name = _resolve_app_id(args.game, args.app_id)
    console.print(f"  🎯 目标游戏: {display_name}")
    console.print(f"  📱 TapTap App ID: {app_id}\n")

    # 2. 抓取游戏详情 + 评论
    config = load_config()
    crawler_cfg = config.get("crawler", {})
    taptap = TapTapCrawler(
        request_delay=crawler_cfg.get("request_delay", 2),
        max_retries=crawler_cfg.get("max_retries", 3),
        timeout=crawler_cfg.get("timeout", 30),
    )

    console.print(Panel("📊 抓取游戏详情与评论", style="bold cyan"))
    console.print("  → 抓取 TapTap 详情页...")
    detail = taptap.fetch_game_detail(app_id)
    console.print(f"    ✓ {detail.name} | 评分 {detail.rating}（{detail.rating_count} 评）")
    console.print(f"    标签: {', '.join(detail.tags[:8])}")
    console.print(f"    购买量: {detail.purchase_count} | 关注: {detail.follower_count}")

    console.print("  → 抓取热门评论...")
    detail.reviews = taptap.fetch_game_reviews(app_id, max_reviews=8)
    console.print(f"    ✓ {len(detail.reviews)} 条热门评论\n")

    # 3. 获取市场上下文（从已有的排行数据）
    market_context = _build_market_context(detail, app_id)

    # 4. AI 分析
    llm = init_llm(config, args.model)
    console.print(Panel("🔍 AI 深度研究 + 策划案生成", style="bold cyan"))
    console.print(f"  第一步: 《{detail.name}》深度研究（预计 60-120 秒）...")

    research, proposal = research_and_generate(
        detail=detail,
        market_context=market_context,
        llm=llm,
    )
    console.print("  ✓ 深度研究完成")
    console.print("  ✓ 类似游戏策划案完成\n")

    # 5. 渲染并保存报告
    content = render_research_report(
        game_name=detail.name,
        rating=detail.rating,
        rating_count=detail.rating_count,
        tags=", ".join(detail.tags),
        research=research,
        proposal=proposal,
        model=llm.model,
        token_usage=llm.usage.summary(),
    )

    filepath = save_research_report(content, detail.name)

    console.print(
        Panel(
            f"[green bold]✅ 完成！[/green bold]\n\n"
            f"📄 研究报告 + 策划案: {filepath}\n"
            f"📊 Token 用量: {llm.usage.summary()}\n\n"
            f"报告包含：\n"
            f"  Part 1: 《{detail.name}》深度研究\n"
            f"  Part 2: 类似游戏完整策划案",
            style="bold green",
            title="研究完成",
        )
    )


def _build_market_context(detail, app_id: str) -> str:
    """从已有排行数据构建市场上下文"""
    from pathlib import Path as _Path
    import json as _json

    output_dir = _Path(__file__).parent / "output"
    context_lines = []

    # 查找最新的原始数据文件
    if output_dir.exists():
        raw_files = sorted(output_dir.glob("rawdata_*.json"), reverse=True)
        for raw_file in raw_files[:1]:
            try:
                data = _json.loads(raw_file.read_text(encoding="utf-8"))
                games = data.get("games", [])

                # 查找目标游戏在各榜单的排名
                for g in games:
                    if g.get("name") == detail.name or g.get("extra", {}).get("app_id") == app_id:
                        rt = g.get("rank_type", "")
                        rank = g.get("rank", 0)
                        extra = g.get("extra", {})
                        if extra.get("revenue_rank"):
                            context_lines.append(f"- TapTap 收入排名: #{extra['revenue_rank']}")
                        if extra.get("download_rank"):
                            context_lines.append(f"- TapTap 下载排名: #{extra['download_rank']}")
                        if extra.get("active_rank"):
                            context_lines.append(f"- TapTap 活跃排名: #{extra['active_rank']}")
                        if rt and rank:
                            context_lines.append(f"- {rt}: #{rank}")

                # 查找同品类游戏
                if detail.tags:
                    similar = []
                    for g in games:
                        if g.get("name") != detail.name:
                            g_tags = set(g.get("tags", []))
                            if g_tags & set(detail.tags[:3]):
                                similar.append(f"{g['name']}（{g.get('rank_type', '')} #{g.get('rank', '?')}）")
                    if similar:
                        context_lines.append(f"\n同品类竞品（基于标签匹配）：{', '.join(similar[:10])}")

            except Exception:
                continue

    if context_lines:
        return "该游戏在近期市场排行中的位置：\n" + "\n".join(context_lines)
    return "暂无市场排行数据（可先运行 `python main.py analyze` 获取）"


# ============================================================
# CLI
# ============================================================

def main() -> None:
    parser = argparse.ArgumentParser(
        description="小游戏 AI 策划案生成工具",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    sub = parser.add_subparsers(dest="command", help="可用命令")

    # ---- analyze ----
    p_a = sub.add_parser(
        "analyze",
        help="阶段一：全平台爬取 + AI 自动品类归类 + 收入分析 → 输出报告",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py analyze                                              # 全自动：爬取+分析
  python main.py analyze --data output/rawdata_xxx.json               # 复用已有数据
  python main.py analyze --data output/rawdata_xxx.json --model gpt-4 # 换模型重新分析
        """,
    )
    p_a.add_argument("--data", default=None, help="已有的原始数据 JSON 文件路径（跳过爬取）")
    p_a.add_argument("--csv", default=None, help="手动导入 CSV（七麦兜底）")
    p_a.add_argument("--model", default=None, help="覆盖 config 中的模型")

    # ---- generate ----
    p_g = sub.add_parser(
        "generate",
        help="阶段二：基于分析报告 → 生成完整策划案",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py generate --report output/analysis_xxx.md \\
    --track "消除+宠物养成" --platform "微信小游戏" \\
    --target "20-30岁女性" --monetization "IAA混合变现"
        """,
    )
    p_g.add_argument("--report", required=True, help="分析报告文件路径")
    p_g.add_argument("--track", required=True, help="选定的赛道方向")
    p_g.add_argument("--platform", required=True, help="目标平台")
    p_g.add_argument("--target", default="20-35岁", help="目标用户")
    p_g.add_argument("--monetization", default="IAA混合变现", help="变现模式")
    p_g.add_argument("--model", default=None, help="覆盖 config 中的模型")

    # ---- research ----
    p_r = sub.add_parser(
        "research",
        help="单款游戏深度研究 → 全面数据 + AI 分析 + 类似游戏策划案",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
示例:
  python main.py research --game "潜水员戴夫"                   # 按名称查找（需先 analyze）
  python main.py research --app-id 720041                       # 直接指定 TapTap App ID
  python main.py research --app-id 720041 --game "潜水员戴夫"   # 两者都指定
        """,
    )
    p_r.add_argument("--game", default=None, help="游戏名称（从已有数据中查找 app_id）")
    p_r.add_argument("--app-id", default=None, help="TapTap App ID（直接指定，如 720041）")
    p_r.add_argument("--model", default=None, help="覆盖 config 中的模型")

    args = parser.parse_args()

    if args.command == "analyze":
        cmd_analyze(args)
    elif args.command == "generate":
        cmd_generate(args)
    elif args.command == "research":
        cmd_research(args)
    else:
        parser.print_help()
        console.print("\n[bold]工作流：[/bold]")
        console.print("  1. [cyan]python main.py analyze[/cyan]  → 全平台爬取 + AI 自动归类分析（含收入排名）")
        console.print("  2. 查看原始数据(JSON/CSV) 和分析报告")
        console.print('  3. [cyan]python main.py analyze --data output/rawdata_xxx.json[/cyan]  → 复用数据重新分析')
        console.print('  4. [cyan]python main.py generate --report output/analysis_xxx.md --track "赛道" --platform "平台"[/cyan]  → 出策划案')
        console.print("")
        console.print("[bold]单款游戏深度研究：[/bold]")
        console.print('  [cyan]python main.py research --game "潜水员戴夫"[/cyan]  → 深度研究 + 类似游戏策划案')
        console.print("  [cyan]python main.py research --app-id 720041[/cyan]  → 直接指定 TapTap App ID")


if __name__ == "__main__":
    main()
