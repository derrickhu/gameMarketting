"""西瓜数据爬虫 - 微信小游戏日榜

数据源: data.xiguaji.com/MiniAppRank/40/{page}/{date}.html
字段: 排名、小程序名、简介、涉及文章篇数、曝光量、对应公众号数
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from bs4 import BeautifulSoup

from .base import BaseCrawler, GameInfo


class XiguaCrawler(BaseCrawler):
    """西瓜数据 - 微信小游戏排行榜"""

    source_name = "xigua"

    CATEGORIES = {
        "game": 40,
        "shopping": 42,
        "life": 31,
        "education": 26,
        "all": -1,
    }

    def build_url(self, **kwargs: Any) -> str:
        date_str = kwargs.get("date")
        if not date_str:
            date_str = (datetime.now() - timedelta(days=2)).strftime("%Y%m%d")
        category = kwargs.get("category", "game")
        cat_id = self.CATEGORIES.get(category, 40)
        page = kwargs.get("page", 1)
        return f"https://data.xiguaji.com/MiniAppRank/{cat_id}/{page}/{date_str}.html"

    def parse(self, html: str) -> list[GameInfo]:
        soup = BeautifulSoup(html, "html.parser")
        games: list[GameInfo] = []

        table = soup.find("table")
        if not table:
            return games

        rows = table.find_all("tr")
        for row in rows[1:]:
            cols = row.find_all("td")
            if len(cols) < 6:
                continue

            rank_text = cols[0].get_text(strip=True)
            try:
                rank = int(rank_text)
            except ValueError:
                continue

            name = cols[1].get_text(strip=True)
            description = cols[2].get_text(strip=True)

            # 涉及文章篇数
            article_text = cols[3].get_text(strip=True).replace(",", "")
            try:
                article_count = int(article_text)
            except ValueError:
                article_count = 0

            # 曝光量
            exposure_text = cols[4].get_text(strip=True).replace(",", "")
            try:
                exposure = int(exposure_text)
            except ValueError:
                exposure = 0

            # 对应公众号数
            account_text = cols[5].get_text(strip=True).replace(",", "")
            try:
                account_count = int(account_text)
            except ValueError:
                account_count = 0

            games.append(
                GameInfo(
                    rank=rank,
                    name=name,
                    description=description,
                    exposure=exposure,
                    source="西瓜数据",
                    category="微信小游戏",
                    rank_type="日榜",
                    extra={
                        "article_count": article_count,
                        "account_count": account_count,
                    },
                )
            )

        return games

    def crawl_multiple_days(
        self,
        days: int = 7,
        pages: int = 3,
        use_cache: bool = True,
    ) -> list[GameInfo]:
        """爬取最近多天、多页的数据，合并去重

        pages: 每天抓取的页数（每页约 20 款），默认 3 页 ≈ 60 款/天
        """
        all_games: dict[str, GameInfo] = {}
        day_sets: dict[str, set[str]] = {}
        # 累加曝光量、文章数等
        total_exposure: dict[str, int] = {}
        max_article: dict[str, int] = {}
        max_account: dict[str, int] = {}

        for i in range(2, 2 + days):
            date_str = (datetime.now() - timedelta(days=i)).strftime("%Y%m%d")
            for page in range(1, pages + 1):
                try:
                    day_games = self.crawl(use_cache=use_cache, date=date_str, page=page)
                    for g in day_games:
                        day_sets.setdefault(g.name, set()).add(date_str)
                        total_exposure[g.name] = total_exposure.get(g.name, 0) + g.exposure
                        max_article[g.name] = max(max_article.get(g.name, 0), g.extra.get("article_count", 0))
                        max_account[g.name] = max(max_account.get(g.name, 0), g.extra.get("account_count", 0))
                        if g.name not in all_games or g.rank < all_games[g.name].rank:
                            all_games[g.name] = g
                except Exception:
                    continue

        result = sorted(
            all_games.values(),
            key=lambda g: (-len(day_sets.get(g.name, set())), g.rank),
        )

        for g in result:
            g.extra["appear_days"] = len(day_sets.get(g.name, set()))
            g.extra["total_days"] = days
            g.extra["total_exposure"] = total_exposure.get(g.name, 0)
            g.extra["max_article_count"] = max_article.get(g.name, 0)
            g.extra["max_account_count"] = max_account.get(g.name, 0)

        return result
