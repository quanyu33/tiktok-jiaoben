import os
import json
import requests
from datetime import datetime, timezone
from db import get_conn

BASE_URL = "https://openapi.fastmoss.com"


class FastMossClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = api_key or os.environ.get("FASTMOSS_API_KEY")
        if not self.api_key:
            raise ValueError("Missing FASTMOSS_API_KEY environment variable.")
        self.headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }

    def _post(self, endpoint: str, payload: dict) -> dict:
        url = f"{BASE_URL}{endpoint}"
        resp = requests.post(url, headers=self.headers, json=payload, timeout=30)
        resp.raise_for_status()
        data = resp.json()
        if data.get("code") not in (0, None):
            raise RuntimeError(f"FastMoss API error on {endpoint}: {data}")
        return data.get("data", {})

    def get_top_selling_products(
        self,
        category_id: int,
        date_str: str,
        region: str = "US",
        pagesize: int = 10,
    ) -> list[dict]:
        """Path B Step 1: Daily top-selling products in a category."""
        payload = {
            "filter": {
                "region": region,
                "category_id": category_id,
                "date_info": {"type": "day", "value": date_str},
            },
            "orderby": [{"field": "units_sold", "order": "desc"}],
            "page": 1,
            "pagesize": pagesize,
        }
        data = self._post("/product/v1/rank/topSelling", payload)
        return data.get("list", [])

    def get_product_videos(
        self,
        product_id: str,
        pagesize: int = 5,
    ) -> list[dict]:
        """Path B Step 2: Top N associated videos sorted by units_sold desc."""
        payload = {
            "filter": {"product_id": str(product_id)},
            "orderby": {"field": "units_sold", "order": "desc"},
            "page": 1,
            "pagesize": pagesize,
        }
        data = self._post("/product/v1/videoList", payload)
        return data.get("list", [])


def sync_category_path_b(
    client: FastMossClient,
    category_name: str,
    category_id: int,
    date_str: str,
    region: str = "US",
    top_products: int = 10,
    videos_per_product: int = 5,
) -> dict:
    """Fetch top products & their top videos, with full deduplication in SQLite."""
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    cur = conn.cursor()

    products = client.get_top_selling_products(
        category_id=category_id,
        date_str=date_str,
        region=region,
        pagesize=top_products,
    )

    stats = {"products": 0, "new_videos": 0, "updated_videos": 0}

    for rank_idx, p in enumerate(products, start=1):
        pid = str(p.get("product_id"))
        cur.execute(
            """
            INSERT INTO products (
                product_id, category_name, region, title, price,
                daily_units_sold, daily_gmv, total_units_sold, total_gmv,
                rank_date, rank_position, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(product_id) DO UPDATE SET
                daily_units_sold=excluded.daily_units_sold,
                daily_gmv=excluded.daily_gmv,
                total_units_sold=excluded.total_units_sold,
                total_gmv=excluded.total_gmv,
                rank_date=excluded.rank_date,
                rank_position=excluded.rank_position,
                updated_at=excluded.updated_at
            """,
            (
                pid,
                category_name,
                region,
                p.get("title", ""),
                p.get("real_price", ""),
                p.get("units_sold", 0),
                p.get("gmv", 0),
                p.get("total_units_sold", 0),
                p.get("total_gmv", 0),
                date_str,
                rank_idx,
                now,
            ),
        )
        stats["products"] += 1

        videos = client.get_product_videos(product_id=pid, pagesize=videos_per_product)
        for v in videos:
            vid = str(v.get("video_id"))
            vinfo = v.get("video", {}) or {}
            existing = cur.execute(
                "SELECT video_id FROM videos WHERE video_id = ?", (vid,)
            ).fetchone()

            if existing:
                cur.execute(
                    """
                    UPDATE videos SET
                        units_sold = ?, gmv = ?, play_count = ?,
                        digg_count = ?, comment_count = ?, share_count = ?,
                        last_updated_at = ?
                    WHERE video_id = ?
                    """,
                    (
                        v.get("units_sold", 0),
                        v.get("gmv", 0),
                        v.get("play_count", 0),
                        v.get("digg_count", 0),
                        v.get("comment_count", 0),
                        v.get("share_count", 0),
                        now,
                        vid,
                    ),
                )
                stats["updated_videos"] += 1
            else:
                cur.execute(
                    """
                    INSERT INTO videos (
                        video_id, product_id, category_name, region,
                        tiktok_url, fastmoss_url, video_desc, duration, is_ad,
                        units_sold, gmv, play_count, digg_count, comment_count,
                        share_count, status, first_seen_date, last_updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                    """,
                    (
                        vid,
                        pid,
                        category_name,
                        region,
                        vinfo.get("tiktok_url", ""),
                        vinfo.get("fastmoss_url", ""),
                        vinfo.get("video_desc", ""),
                        vinfo.get("duration", 0),
                        v.get("is_ad", 0),
                        v.get("units_sold", 0),
                        v.get("gmv", 0),
                        v.get("play_count", 0),
                        v.get("digg_count", 0),
                        v.get("comment_count", 0),
                        v.get("share_count", 0),
                        date_str,
                        now,
                    ),
                )
                stats["new_videos"] += 1

    conn.commit()
    conn.close()
    return stats
