"""TapTap 爬虫 - 排行榜 + 游戏详情页 + 评论

数据源:
  - taptap.cn/top/download  热门/下载榜（按下载热度）
  - taptap.cn/top/sell      热卖/收入榜（按买断制销售额）
  - taptap.cn/top/played    热玩榜（按活跃玩家数）
  - taptap.cn/app/{id}      游戏详情页（评分、标签、介绍、购买量）
  - taptap.cn/app/{id}/review  游戏评论（玩家反馈）
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from bs4 import BeautifulSoup

from .base import BaseCrawler, GameInfo


@dataclass
class TapTapGameDetail:
    """TapTap 游戏详情页结构化数据"""

    app_id: str = ""
    name: str = ""
    rating: float = 0.0
    rating_count: int = 0
    description: str = ""
    developer: str = ""
    publisher: str = ""
    tags: list[str] = field(default_factory=list)
    purchase_count: str = ""
    follower_count: str = ""
    download_rank: str = ""
    age_rating: str = ""
    release_date: str = ""
    platforms: list[str] = field(default_factory=list)
    developer_note: str = ""
    reviews: list[dict] = field(default_factory=list)
    url: str = ""

    def summary_for_llm(self) -> str:
        """格式化为 LLM 可读的摘要"""
        lines = [
            f"## 游戏基本信息",
            f"- 游戏名称：{self.name}",
            f"- TapTap 评分：{self.rating}（{self.rating_count} 条评价）",
            f"- 开发商：{self.developer}",
            f"- 发行商：{self.publisher}",
            f"- 玩法标签：{', '.join(self.tags)}",
            f"- 购买量：{self.purchase_count}",
            f"- 关注数：{self.follower_count}",
            f"- 当前下载排名：{self.download_rank}",
            f"- 适用年龄：{self.age_rating}",
            f"- 上线日期：{self.release_date}",
            f"- 平台：{', '.join(self.platforms)}",
            f"- TapTap 链接：{self.url}",
            f"\n## 官方介绍\n{self.description}",
        ]
        if self.developer_note:
            lines.append(f"\n## 开发者的话\n{self.developer_note}")

        if self.reviews:
            lines.append(f"\n## 玩家评论（{len(self.reviews)} 条热门评论）\n")
            for i, r in enumerate(self.reviews, 1):
                playtime = r.get("playtime", "")
                text = r.get("text", "")
                lines.append(f"### 评论 {i}" + (f"（游戏时长 {playtime}）" if playtime else ""))
                lines.append(text[:800])
                if len(text) > 800:
                    lines.append("...")
                lines.append("")

        return "\n".join(lines)


class TapTapCrawler(BaseCrawler):
    """TapTap 排行榜爬虫

    支持多种榜单：
    - download: 热门榜（按下载热度）
    - sell: 热卖榜（按收入/销售额）— 核心收入数据来源
    - played: 热玩榜（按活跃人数）
    - new: 新品榜
    """

    source_name = "taptap"

    RANK_TYPES = {
        "download": ("热门榜", "按下载热度排名"),
        "sell": ("热卖榜", "按买断制游戏销售收入排名"),
        "played": ("热玩榜", "按活跃玩家数排名"),
        "new": ("新品榜", "新游戏"),
    }

    def build_url(self, **kwargs: Any) -> str:
        rank = kwargs.get("rank_type", "download")
        page = kwargs.get("page", 1)
        if page > 1:
            return f"https://www.taptap.cn/top/{rank}?page={page}"
        return f"https://www.taptap.cn/top/{rank}"

    def parse(self, html: str) -> list[GameInfo]:
        """解析 TapTap 排行榜页面"""
        soup = BeautifulSoup(html, "html.parser")
        games: list[GameInfo] = []

        links = soup.find_all("a", href=re.compile(r"/app/\d+"))

        seen_names: set[str] = set()
        rank = 0

        for link in links:
            name = link.get_text(strip=True)
            if not name or len(name) > 30 or name in seen_names:
                continue
            if len(name) < 2:
                continue

            seen_names.add(name)
            rank += 1

            # 提取 app_id 供后续可能的详情页抓取
            href = link.get("href", "")
            app_id_match = re.search(r"/app/(\d+)", href)
            app_id = app_id_match.group(1) if app_id_match else ""

            # 评分
            rating = 0.0
            parent = link.parent
            if parent:
                rating_el = parent.find(string=re.compile(r"^\d+\.\d+$"))
                if rating_el:
                    try:
                        rating = float(rating_el.strip())
                    except ValueError:
                        pass

            # 玩法标签
            tags: list[str] = []
            if parent:
                tag_links = parent.find_all("a", href=re.compile(r"/tag/"))
                tags = [t.get_text(strip=True) for t in tag_links if t.get_text(strip=True)]

            # 平台标记（移动/电脑 等）
            platform_text = ""
            if parent:
                text_content = parent.get_text(" ", strip=True)
                if "移动/电脑" in text_content:
                    platform_text = "移动/电脑"
                elif "电脑" in text_content:
                    platform_text = "电脑"

            games.append(
                GameInfo(
                    rank=rank,
                    name=name,
                    rating=rating,
                    tags=tags,
                    source="TapTap",
                    category="手游(TapTap)",
                    extra={
                        "app_id": app_id,
                        "device_platform": platform_text,
                    },
                )
            )

        return games

    def crawl_rankings(
        self,
        rank_types: list[str] | None = None,
        pages: int = 2,
        use_cache: bool = True,
    ) -> list[GameInfo]:
        """抓取多个榜单类型，合并返回

        每款游戏标记所属榜单类型和对应排名。
        收入榜(sell)游戏额外标记 revenue_rank，下载榜标记 download_rank。
        """
        if rank_types is None:
            rank_types = ["download", "sell", "played"]

        all_games: list[GameInfo] = []

        for rt in rank_types:
            type_label = self.RANK_TYPES.get(rt, (rt, ""))[0]
            for page in range(1, pages + 1):
                try:
                    games = self.crawl(use_cache=use_cache, rank_type=rt, page=page)
                    page_offset = (page - 1) * len(games)
                    for i, g in enumerate(games):
                        g.rank_type = type_label
                        actual_rank = page_offset + g.rank
                        g.rank = actual_rank
                        # 按榜单类型写入对应排名字段
                        if rt == "sell":
                            g.extra["revenue_rank"] = actual_rank
                        elif rt == "download":
                            g.extra["download_rank"] = actual_rank
                        elif rt == "played":
                            g.extra["active_rank"] = actual_rank
                    all_games.extend(games)
                except Exception:
                    continue

        return all_games

    # ============================================================
    # 游戏详情页 + 评论
    # ============================================================

    def find_app_id(self, game_name: str, crawled_games: list[GameInfo] | None = None) -> str | None:
        """从已有数据中查找游戏的 TapTap app_id"""
        if crawled_games:
            for g in crawled_games:
                if g.name == game_name and g.extra.get("app_id"):
                    return g.extra["app_id"]
        return None

    def fetch_game_detail(self, app_id: str) -> TapTapGameDetail:
        """抓取 TapTap 游戏详情页"""
        url = f"https://www.taptap.cn/app/{app_id}"
        html = self.fetch_html(url)
        detail = self._parse_detail_page(html)
        detail.app_id = app_id
        detail.url = url
        return detail

    def _parse_detail_page(self, html: str) -> TapTapGameDetail:
        """解析游戏详情页 HTML"""
        soup = BeautifulSoup(html, "html.parser")
        detail = TapTapGameDetail()

        # 游戏名称
        title_tag = soup.find("title")
        if title_tag:
            title_text = title_tag.get_text(strip=True)
            detail.name = title_text.split(" - ")[0].strip()

        # 评分
        text_content = soup.get_text(" ", strip=True)

        # 提取标签
        tag_links = soup.find_all("a", href=re.compile(r"/tag/"))
        detail.tags = list(dict.fromkeys(
            t.get_text(strip=True) for t in tag_links if t.get_text(strip=True)
        ))

        # 评分：独立出现在游戏名后，如 "潜水员戴夫 9.0 官方入驻"
        if detail.name:
            rating_match = re.search(
                re.escape(detail.name) + r"\s+(\d+\.\d+)", text_content
            )
            if rating_match:
                detail.rating = float(rating_match.group(1))
        # 评价数：格式 "评价 7379" 或 "7379个评价" 或 "7379 条"
        cnt_match = re.search(r"评价\s*(\d+)", text_content)
        if cnt_match:
            detail.rating_count = int(cnt_match.group(1))
        else:
            cnt_match2 = re.search(r"(\d+)\s*个评价", text_content)
            if cnt_match2:
                detail.rating_count = int(cnt_match2.group(1))

        # 购买量
        buy_match = re.search(r"购买\s*([\d.]+\s*万?)", text_content)
        if buy_match:
            detail.purchase_count = buy_match.group(1).strip()

        # 关注数
        follow_match = re.search(r"关注\s*([\d.]+\s*万?)", text_content)
        if follow_match:
            detail.follower_count = follow_match.group(1).strip()

        # 下载排名
        rank_match = re.search(r"[热门下载]*榜\s*#(\d+)", text_content)
        if rank_match:
            detail.download_rank = f"#{rank_match.group(1)}"

        # 年龄
        age_match = re.search(r"适用年龄\s*(\d+\+?)", text_content)
        if age_match:
            detail.age_rating = age_match.group(1)

        # 上线日期
        date_match = re.search(r"上线日期\s*([\d-]+)", text_content)
        if date_match:
            detail.release_date = date_match.group(1)

        # 平台
        for platform in ["安卓", "iOS", "PC端"]:
            if platform in text_content:
                detail.platforms.append(platform)

        # 开发者和发行商（格式："发行 心动 开发 Mintrocket"）
        pub_dev = re.search(r"发行\s+(\S+)\s+开发\s+(\S+)", text_content)
        if pub_dev:
            detail.publisher = pub_dev.group(1).strip()
            detail.developer = pub_dev.group(2).strip()
        else:
            # 备用：分别匹配（跳过"开发者中心"）
            dev_match = re.search(r"开发\s+([A-Za-z\u4e00-\u9fff][\w\s]{1,30}?)(?:\s+先行|\s+供应)", text_content)
            if dev_match:
                detail.developer = dev_match.group(1).strip()
            pub_match = re.search(r"发行\s+([A-Za-z\u4e00-\u9fff][\w\s]{1,15}?)\s+开发", text_content)
            if pub_match:
                detail.publisher = pub_match.group(1).strip()

        # 游戏描述：从标签后、"发行"前的区段提取
        last_tag = detail.tags[-1] if detail.tags else ""
        desc_start = text_content.find(last_tag) + len(last_tag) if last_tag else 0
        desc_end = text_content.find("发行", desc_start) if "发行" in text_content[desc_start:] else len(text_content)
        desc_block = text_content[desc_start:desc_end].strip()
        if len(desc_block) > 50:
            detail.description = desc_block[:2000]
        else:
            # 备用：找最长的文本块
            all_text_blocks = []
            for p in soup.find_all(["p", "div"]):
                t = p.get_text(strip=True)
                if 100 < len(t) < 3000 and "版本" not in t[:20]:
                    all_text_blocks.append(t)
            if all_text_blocks:
                detail.description = max(all_text_blocks, key=len)[:2000]

        # 开发者的话
        dev_note_match = re.search(r"开发者的话(.{10,500}?)(?:更多|操作系统|供应商)", text_content)
        if dev_note_match:
            detail.developer_note = dev_note_match.group(1).strip()

        return detail

    def fetch_game_reviews(self, app_id: str, max_reviews: int = 8) -> list[dict]:
        """抓取游戏热门评论"""
        url = f"https://www.taptap.cn/app/{app_id}/review?order=hot"
        html = self.fetch_html(url)
        return self._parse_reviews(html, max_reviews)

    def _parse_reviews(self, html: str, max_reviews: int = 8) -> list[dict]:
        """解析评论页 HTML"""
        soup = BeautifulSoup(html, "html.parser")
        reviews: list[dict] = []

        review_links = soup.find_all("a", href=re.compile(r"/review/\d+"))

        # 先从整个 HTML 文本提取所有游戏时长
        text_content = soup.get_text(" ", strip=True)
        playtimes = re.findall(r"游戏时长\s*([\d.]+)\s*小时", text_content)
        playtime_idx = 0

        seen_ids: set[str] = set()
        for link in review_links:
            href = link.get("href", "")
            rid_match = re.search(r"/review/(\d+)", href)
            if not rid_match:
                continue
            rid = rid_match.group(1)
            if rid in seen_ids:
                continue

            text = link.get_text(strip=True)
            if not text or len(text) < 20:
                continue

            seen_ids.add(rid)

            # 按顺序匹配游戏时长
            playtime = ""
            if playtime_idx < len(playtimes):
                playtime = f"{playtimes[playtime_idx]}小时"
                playtime_idx += 1

            reviews.append({
                "review_id": rid,
                "text": text[:1500],
                "playtime": playtime,
            })

            if len(reviews) >= max_reviews:
                break

        return reviews

    def research_game(self, app_id: str) -> TapTapGameDetail:
        """一站式获取游戏详情 + 评论"""
        detail = self.fetch_game_detail(app_id)
        detail.reviews = self.fetch_game_reviews(app_id)
        return detail
