"""七麦数据爬虫 - App 游戏排行榜

七麦数据有较强的反爬机制（JS 渲染 + token 校验），
需要 playwright 进行动态渲染抓取。
如未安装 playwright，会优雅降级为手动导入 CSV 模式。
"""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .base import BaseCrawler, DATA_DIR, GameInfo


class QimaiCrawler(BaseCrawler):
    """七麦数据 - App Store / 安卓游戏排行

    由于七麦有较强反爬，提供两种数据获取方式：
    1. playwright 自动抓取（需安装 playwright）
    2. 手动导入 CSV/JSON 文件（兜底方案）
    """

    source_name = "qimai"

    # 七麦游戏分类 ID
    CATEGORIES = {
        "all_games": "6014",       # 全部游戏
        "action": "7001",          # 动作游戏
        "casual": "7003",          # 休闲游戏
        "puzzle": "7012",          # 益智解谜
        "simulation": "7014",      # 模拟经营
        "strategy": "7017",        # 策略游戏
        "card": "7004",            # 卡牌游戏
        "role_playing": "7014",    # 角色扮演
    }

    def build_url(self, **kwargs: Any) -> str:
        category = kwargs.get("category", "all_games")
        cat_id = self.CATEGORIES.get(category, "6014")
        market = kwargs.get("market", "1")  # 1=App Store, 7=安卓
        date = kwargs.get("date", "")
        return f"https://www.qimai.cn/rank/marketRank/market/{market}/category/{cat_id}/date/{date}"

    def parse(self, html: str) -> list[GameInfo]:
        """解析七麦页面 HTML（需 playwright 获取渲染后页面）"""
        from bs4 import BeautifulSoup

        soup = BeautifulSoup(html, "html.parser")
        games: list[GameInfo] = []

        # 七麦排行榜的表格行
        rows = soup.select(".rank-table tbody tr, .table-wrapper tbody tr, table tbody tr")
        if not rows:
            return games

        for i, row in enumerate(rows, 1):
            cols = row.find_all("td")
            if len(cols) < 3:
                continue

            name_el = cols[1].find("a") or cols[1]
            name = name_el.get_text(strip=True) if name_el else ""
            if not name:
                continue

            # 尝试提取开发者
            developer = ""
            if len(cols) > 2:
                dev_el = cols[2].find("a") or cols[2]
                developer = dev_el.get_text(strip=True) if dev_el else ""

            games.append(
                GameInfo(
                    rank=i,
                    name=name,
                    developer=developer,
                    source="七麦数据",
                    category="App游戏",
                )
            )

        return games

    def crawl(self, use_cache: bool = True, **kwargs: Any) -> list[GameInfo]:
        """优先走缓存 → playwright → CSV 兜底"""
        url = self.build_url(**kwargs)

        if use_cache:
            cached = self._load_cache(url)
            if cached is not None:
                return [GameInfo(**g) for g in cached]

        # 尝试 playwright 动态渲染
        games = self._crawl_with_playwright(url)
        if games:
            self._save_cache(url, games)
            return games

        # 兜底：从 CSV 文件导入
        csv_path = kwargs.get("csv_path")
        if csv_path:
            games = self.load_from_csv(Path(csv_path))
            if games:
                self._save_cache(url, games)
            return games

        return []

    def _crawl_with_playwright(self, url: str) -> list[GameInfo]:
        """使用 playwright 渲染 JS 页面后解析"""
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            return []

        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(headless=True)
                page = browser.new_page()
                page.set_extra_http_headers({
                    "User-Agent": self._random_ua(),
                    "Accept-Language": "zh-CN,zh;q=0.9",
                })
                page.goto(url, wait_until="networkidle", timeout=30000)
                html = page.content()
                browser.close()
                return self.parse(html)
        except Exception:
            return []

    # 市场 ID → 平台标签
    MARKET_TAGS = {
        "1": "iOS游戏",
        "7": "安卓游戏",
    }

    def crawl_all_markets(self, use_cache: bool = True, csv_path: str | None = None) -> list[GameInfo]:
        """抓取 iOS + 安卓双市场的游戏排行，合并返回"""
        all_games: list[GameInfo] = []
        for market_id, platform_tag in self.MARKET_TAGS.items():
            games = self.crawl(use_cache=use_cache, market=market_id, csv_path=csv_path)
            for g in games:
                g.category = platform_tag
            all_games.extend(games)
        return all_games

    @staticmethod
    def load_from_csv(path: Path) -> list[GameInfo]:
        """从 CSV 文件手动导入游戏数据

        CSV 列格式：排名,游戏名,开发者,品类,简介
        """
        if not path.exists():
            return []
        games: list[GameInfo] = []
        with path.open(encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                games.append(
                    GameInfo(
                        rank=int(row.get("排名", row.get("rank", 0))),
                        name=row.get("游戏名", row.get("name", "")),
                        developer=row.get("开发者", row.get("developer", "")),
                        category=row.get("品类", row.get("category", "")),
                        description=row.get("简介", row.get("description", "")),
                        source="手动导入-CSV",
                    )
                )
        return games

    @staticmethod
    def load_from_json(path: Path) -> list[GameInfo]:
        """从 JSON 文件手动导入游戏数据"""
        if not path.exists():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        items = data if isinstance(data, list) else data.get("games", [])
        return [
            GameInfo(
                rank=item.get("rank", 0),
                name=item.get("name", ""),
                developer=item.get("developer", ""),
                category=item.get("category", ""),
                description=item.get("description", ""),
                source="手动导入-JSON",
            )
            for item in items
        ]
