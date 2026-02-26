"""爬虫基类 - 统一请求/重试/缓存/反爬处理"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import time
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx

_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:128.0) Gecko/20100101 Firefox/128.0",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.5 Safari/605.1.15",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/125.0.0.0 Safari/537.36",
]

DATA_DIR = Path(__file__).resolve().parent.parent.parent / "data"
OUTPUT_DIR = Path(__file__).resolve().parent.parent.parent / "output"


@dataclass
class GameInfo:
    """单款游戏的结构化数据"""

    rank: int
    name: str
    description: str = ""
    developer: str = ""
    category: str = ""      # 平台/品类标签（微信小游戏/iOS游戏/安卓游戏/TapTap）
    rank_type: str = ""     # 榜单类型（热门榜/热卖榜/日榜 等）
    rating: float = 0.0     # 评分（TapTap 等平台）
    tags: list = field(default_factory=list)  # 玩法标签
    exposure: int = 0       # 曝光量
    trend: str = ""         # 排名变化趋势
    source: str = ""        # 数据来源
    extra: dict = field(default_factory=dict)  # 扩展字段

    def to_dict(self) -> dict:
        return {
            "rank": self.rank,
            "name": self.name,
            "description": self.description,
            "developer": self.developer,
            "category": self.category,
            "rank_type": self.rank_type,
            "rating": self.rating,
            "tags": self.tags,
            "exposure": self.exposure,
            "trend": self.trend,
            "source": self.source,
            "extra": self.extra,
        }


# ============================================================
# 原始数据持久化（JSON + CSV）
# ============================================================

def save_raw_data(games: list[GameInfo], label: str = "all") -> Path:
    """将爬取的原始数据保存为 JSON 文件，返回文件路径"""
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe_label = "".join(c if c.isalnum() or c in "_-" else "_" for c in label)
    filepath = OUTPUT_DIR / f"rawdata_{safe_label}_{timestamp}.json"

    data = {
        "crawled_at": datetime.now().isoformat(),
        "total_count": len(games),
        "platforms": sorted({g.category for g in games if g.category}),
        "sources": sorted({g.source for g in games if g.source}),
        "games": [g.to_dict() for g in games],
    }
    filepath.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    # 同时导出 CSV 方便 Excel 查看
    csv_path = filepath.with_suffix(".csv")
    _export_csv(games, csv_path)

    return filepath


def _export_csv(games: list[GameInfo], path: Path) -> None:
    """导出 CSV（含收入排名、下载排名、活跃排名）"""
    fieldnames = [
        "排名", "游戏名称", "平台", "榜单类型", "评分", "标签",
        "收入排名", "下载排名", "活跃排名",
        "曝光量", "开发者", "简介", "数据来源",
        "上榜天数", "文章数", "公众号数",
    ]
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for g in games:
            writer.writerow({
                "排名": g.rank,
                "游戏名称": g.name,
                "平台": g.category,
                "榜单类型": g.rank_type,
                "评分": g.rating or "",
                "标签": "、".join(g.tags) if g.tags else "",
                "收入排名": g.extra.get("revenue_rank", ""),
                "下载排名": g.extra.get("download_rank", ""),
                "活跃排名": g.extra.get("active_rank", ""),
                "曝光量": g.exposure or "",
                "开发者": g.developer,
                "简介": g.description,
                "数据来源": g.source,
                "上榜天数": g.extra.get("appear_days", ""),
                "文章数": g.extra.get("max_article_count") or g.extra.get("article_count", ""),
                "公众号数": g.extra.get("max_account_count") or g.extra.get("account_count", ""),
            })


def load_raw_data(path: Path) -> list[GameInfo]:
    """从 JSON 文件加载原始数据"""
    data = json.loads(path.read_text(encoding="utf-8"))
    items = data.get("games", [])
    return [GameInfo(**item) for item in items]


# ============================================================
# 爬虫基类
# ============================================================

class BaseCrawler(ABC):
    """爬虫基类"""

    source_name: str = "unknown"

    def __init__(
        self,
        request_delay: float = 2.0,
        max_retries: int = 3,
        timeout: float = 30.0,
        cache_hours: int = 24,
    ) -> None:
        self.request_delay = request_delay
        self.max_retries = max_retries
        self.timeout = timeout
        self.cache_hours = cache_hours
        DATA_DIR.mkdir(parents=True, exist_ok=True)

    def _random_ua(self) -> str:
        return random.choice(_USER_AGENTS)

    def _default_headers(self) -> dict[str, str]:
        return {
            "User-Agent": self._random_ua(),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
        }

    def _cache_key(self, url: str) -> str:
        return hashlib.md5(url.encode()).hexdigest()

    def _cache_path(self, url: str) -> Path:
        return DATA_DIR / f"{self.source_name}_{self._cache_key(url)}.json"

    def _load_cache(self, url: str) -> list[dict] | None:
        path = self._cache_path(url)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            cached_at = datetime.fromisoformat(data.get("cached_at", ""))
            if datetime.now() - cached_at < timedelta(hours=self.cache_hours):
                return data.get("games", [])
        except (json.JSONDecodeError, ValueError):
            pass
        return None

    def _save_cache(self, url: str, games: list[GameInfo]) -> None:
        path = self._cache_path(url)
        data = {
            "source": self.source_name,
            "url": url,
            "cached_at": datetime.now().isoformat(),
            "count": len(games),
            "games": [g.to_dict() for g in games],
        }
        path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    def fetch_html(self, url: str) -> str:
        for attempt in range(1, self.max_retries + 1):
            try:
                time.sleep(self.request_delay + random.uniform(0, 1))
                with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                    resp = client.get(url, headers=self._default_headers())
                    resp.raise_for_status()
                    return resp.text
            except Exception as e:
                if attempt == self.max_retries:
                    raise RuntimeError(
                        f"[{self.source_name}] 请求失败 {url}（已重试 {self.max_retries} 次）: {e}"
                    ) from e
                time.sleep(self.request_delay * attempt)
        return ""

    @abstractmethod
    def parse(self, html: str) -> list[GameInfo]:
        ...

    @abstractmethod
    def build_url(self, **kwargs: Any) -> str:
        ...

    def crawl(self, use_cache: bool = True, **kwargs: Any) -> list[GameInfo]:
        url = self.build_url(**kwargs)
        if use_cache:
            cached = self._load_cache(url)
            if cached is not None:
                return [GameInfo(**g) for g in cached]
        html = self.fetch_html(url)
        games = self.parse(html)
        self._save_cache(url, games)
        return games
