import json
import os
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
import requests
from db import get_conn

BASE_URL = "https://openapi.fastmoss.com"
MIN_CALL_INTERVAL = 0.5

CATEGORY_ID_MAP = {
    "汽车与摩托车": 23,
    "五金工具": 21,
    "运动与户外": 9,
    "手机与数码": 16,
    "居家日用": 10,
    "男装与男士内衣": 3,
    "玩具和爱好": 19,
    "厨房用品": 11,
    "家装建材": 22,
    "电脑办公": 15,
    "箱包": 7,
    "鞋靴": 6,
    "家纺布艺": 12,
    "家电": 13,
    "宠物用品": 17,
    "图书&杂志&音频": 26,
    "母婴用品": 18,
    "家具": 20,
}


def ensure_schema():
    """Ensure products table has last_video_sync_at column and category IDs are mapped."""
    conn = get_conn()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(products)").fetchall()}
    if "last_video_sync_at" not in cols:
        conn.execute("ALTER TABLE products ADD COLUMN last_video_sync_at TEXT")
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS daily_product_ranks (
            region TEXT, rank_date TEXT, category_id INTEGER, page_size INTEGER, products_json TEXT NOT NULL,
            PRIMARY KEY(region, rank_date, category_id, page_size)
        );
        CREATE TABLE IF NOT EXISTS daily_video_sync (
            region TEXT, rank_date TEXT, product_id TEXT, page_size INTEGER,
            PRIMARY KEY(region, rank_date, product_id, page_size)
        );
    """)
    for name_zh, fm_id in CATEGORY_ID_MAP.items():
        conn.execute(
            "UPDATE categories SET fastmoss_id = ? WHERE name_zh = ?",
            (fm_id, name_zh),
        )
    conn.commit()
    conn.close()


class FastMossClient:
    def __init__(self, api_key: str | None = None):
        self.api_key = (
            api_key
            or os.environ.get("FASTMOSS_OPENAPI_SECRET")
            or os.environ.get("FASTMOSS_API_KEY")
        )
        if not self.api_key:
            raise ValueError(
                "Missing FASTMOSS_OPENAPI_SECRET (or FASTMOSS_API_KEY) environment variable."
            )
        self.headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self.api_key}",
        }
        self._last_call_ts = 0.0

    def _pace(self):
        elapsed = time.monotonic() - self._last_call_ts
        if self._last_call_ts > 0 and elapsed < MIN_CALL_INTERVAL:
            time.sleep(MIN_CALL_INTERVAL - elapsed)
        self._last_call_ts = time.monotonic()

    def _request(self, method: str, endpoint: str, payload: dict | None = None, max_retries: int = 3) -> dict:
        url = f"{BASE_URL}{endpoint}"
        for attempt in range(1, max_retries + 1):
            self._pace()
            resp = requests.request(
                method,
                url,
                headers=self.headers,
                json=payload if method.upper() == "POST" else None,
                timeout=30,
            )
            if resp.status_code == 429 and attempt < max_retries:
                time.sleep(10 * attempt)
                continue
            resp.raise_for_status()
            data = resp.json()
            if data.get("code") not in (0, 200, None):
                raise RuntimeError(f"FastMoss API error on {endpoint}: {data}")
            return data.get("data", {})
        raise RuntimeError(f"FastMoss API failed after {max_retries} retries on {endpoint}")

    def _post(self, endpoint: str, payload: dict) -> dict:
        return self._request("POST", endpoint, payload=payload)

    def get_quota(self) -> dict:
        """Free endpoint: query remaining Open API call quota per endpoint."""
        return self._request("GET", "/account/quota")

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
        return data.get("list", []) if isinstance(data, dict) else []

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
        if isinstance(data, dict):
            return data.get("list", data.get("videos", [])) or []
        return []


def sync_enabled_categories(
    date_str: str | None = None,
    region: str = "US",
    top_products: int = 10,
    videos_per_product: int = 5,
) -> dict:
    """
    Sync all enabled categories via FastMoss Open API:
    1) Fetch daily top-selling products per enabled category (/product/v1/rank/topSelling).
    2) Refresh each product once per regional ranking date, including recurring products.
    3) Upsert products & videos into SQLite with deduplication, and append free /account/quota snapshot.
    """
    ensure_schema()
    now_dt = datetime.now(timezone.utc)
    now = now_dt.isoformat()
    if not date_str:
        date_str = (now_dt - timedelta(days=1)).strftime("%Y-%m-%d")

    client = FastMossClient()
    with closing(get_conn()) as conn:
        return _sync_daily(conn, client, date_str, region, top_products, videos_per_product, now)


def _sync_daily(conn, client, date_str, region, top_products, videos_per_product, now):
    cur = conn.cursor()
    enabled_cats = cur.execute(
        "SELECT fastmoss_id, name_zh FROM categories WHERE enabled = 1 AND fastmoss_id IS NOT NULL"
    ).fetchall()

    summary = {
        "date": date_str,
        "region": region,
        "api_calls": {"topSelling": 0, "videoList": 0},
        "categories": {},
    }

    for cat in enabled_cats:
        cat_id = cat["fastmoss_id"]
        cat_name = cat["name_zh"]

        cat_stats = {
            "products": 0,
            "new_videos": 0,
            "updated_videos": 0,
            "skipped_synced_products": 0,
            "top_product_titles": [],
        }

        rank_key = (region, date_str, cat_id, top_products)
        cached = cur.execute(
            "SELECT products_json FROM daily_product_ranks WHERE region=? AND rank_date=? AND category_id=? AND page_size=?",
            rank_key,
        ).fetchone()
        if cached:
            products = json.loads(cached[0])
        else:
            products = client.get_top_selling_products(
                category_id=cat_id, date_str=date_str, region=region, pagesize=top_products
            )
            summary["api_calls"]["topSelling"] += 1
            # An empty ranking may simply not have been published yet.
            if products:
                cur.execute("INSERT OR IGNORE INTO daily_product_ranks VALUES (?,?,?,?,?)",
                            (*rank_key, json.dumps(products, ensure_ascii=False)))
                conn.commit()

        for rank_idx, p in enumerate(products, start=1):
            pid = str(p.get("product_id", ""))
            if not pid:
                continue
            title = p.get("title", "")
            daily_sold = int(p.get("units_sold") or p.get("period_units_sold") or 0)
            cat_stats["top_product_titles"].append(f"#{rank_idx} {title[:55]} (日销:{daily_sold})")

            video_key = (region, date_str, pid, videos_per_product)
            if cur.execute(
                "SELECT 1 FROM daily_video_sync WHERE region=? AND rank_date=? AND product_id=? AND page_size=?",
                video_key,
            ).fetchone():
                cat_stats["products"] += 1
                cat_stats["skipped_synced_products"] += 1
                continue

            videos = client.get_product_videos(product_id=pid, pagesize=videos_per_product)
            summary["api_calls"]["videoList"] += 1
            cur.execute(
                """
                INSERT INTO products (
                    product_id, category_name, region, title, price,
                    daily_units_sold, daily_gmv, total_units_sold, total_gmv,
                    rank_date, rank_position, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(product_id) DO UPDATE SET
                    title=excluded.title,
                    price=excluded.price,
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
                    cat_name,
                    region,
                    title,
                    str(p.get("real_price") or p.get("price") or ""),
                    daily_sold,
                    float(p.get("gmv") or p.get("period_gmv") or 0),
                    int(p.get("total_units_sold") or 0),
                    float(p.get("total_gmv") or 0),
                    date_str,
                    rank_idx,
                    now,
                ),
            )
            cat_stats["products"] += 1

            for v in videos:
                vid = str(v.get("video_id", ""))
                if not vid:
                    continue
                vinfo = v.get("video", {}) if isinstance(v.get("video"), dict) else {}
                vmeta = v.get("video_meta", {}) if isinstance(v.get("video_meta"), dict) else {}
                eng = v.get("engagement_metrics", {}) if isinstance(v.get("engagement_metrics"), dict) else {}
                contrib = v.get("product_contribution", {}) if isinstance(v.get("product_contribution"), dict) else {}

                tiktok_url = vinfo.get("tiktok_url") or vmeta.get("tiktok_url") or v.get("tiktok_url") or ""
                fastmoss_url = vinfo.get("fastmoss_url") or vmeta.get("fastmoss_url") or v.get("fastmoss_url") or ""
                video_desc = vinfo.get("video_desc") or vmeta.get("caption_text") or v.get("video_desc") or ""
                duration = int(vinfo.get("duration") or vmeta.get("duration_seconds") or v.get("duration") or 0)
                is_ad = 1 if v.get("is_ad") else 0
                units_sold = int(contrib.get("window_units_sold") or v.get("units_sold") or 0)
                gmv = float(contrib.get("window_gmv") or v.get("gmv") or 0)
                play_count = int(eng.get("play_count") or v.get("play_count") or 0)
                digg_count = int(eng.get("like_count") or v.get("digg_count") or 0)
                comment_count = int(eng.get("comment_count") or v.get("comment_count") or 0)
                share_count = int(eng.get("share_count") or v.get("share_count") or 0)

                existing = cur.execute(
                    "SELECT video_id FROM videos WHERE video_id = ?", (vid,)
                ).fetchone()

                if existing:
                    cur.execute(
                        """
                        UPDATE videos SET
                            product_id = ?,
                            units_sold = ?, gmv = ?, play_count = ?,
                            digg_count = ?, comment_count = ?, share_count = ?,
                            tiktok_url = CASE WHEN tiktok_url = '' OR tiktok_url IS NULL THEN ? ELSE tiktok_url END,
                            fastmoss_url = CASE WHEN fastmoss_url = '' OR fastmoss_url IS NULL THEN ? ELSE fastmoss_url END,
                            video_desc = CASE WHEN video_desc = '' OR video_desc IS NULL THEN ? ELSE video_desc END,
                            duration = CASE WHEN duration = 0 OR duration IS NULL THEN ? ELSE duration END,
                            is_ad = ?,
                            last_updated_at = ?
                        WHERE video_id = ?
                        """,
                        (
                            pid,
                            units_sold,
                            gmv,
                            play_count,
                            digg_count,
                            comment_count,
                            share_count,
                            tiktok_url,
                            fastmoss_url,
                            video_desc,
                            duration,
                            is_ad,
                            now,
                            vid,
                        ),
                    )
                    cat_stats["updated_videos"] += 1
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
                            cat_name,
                            region,
                            tiktok_url,
                            fastmoss_url,
                            video_desc,
                            duration,
                            is_ad,
                            units_sold,
                            gmv,
                            play_count,
                            digg_count,
                            comment_count,
                            share_count,
                            date_str,
                            now,
                        ),
                    )
                    cat_stats["new_videos"] += 1

            cur.execute(
                "UPDATE products SET last_video_sync_at = ? WHERE product_id = ?",
                (now, pid),
            )
            # Commit the success marker atomically with the video upserts.
            cur.execute("INSERT OR IGNORE INTO daily_video_sync VALUES (?,?,?,?)", video_key)
            conn.commit()

        summary["categories"][cat_name] = cat_stats

    try:
        quota_data = client.get_quota()
        summary["remaining_quota"] = quota_data
        est_vid_daily = max(len(enabled_cats) * top_products, 1)
        summary["quota_alerts"] = evaluate_quota_alerts(
            quota_data,
            enabled_cat_count=max(len(enabled_cats), 7),
            est_daily_video_calls=est_vid_daily,
            warn_days=3,
        )
    except Exception as e:
        summary["remaining_quota_error"] = str(e)
    return summary


def evaluate_quota_alerts(
    quota_data: dict,
    enabled_cat_count: int = 7,
    est_daily_video_calls: int = 70,
    warn_days: int = 3,
) -> dict:
    """Compute estimated days remaining and emit alerts when <= warn_days (3 days) remain."""
    endpoints = quota_data.get("endpoints", []) if isinstance(quota_data, dict) else []
    by_ep = {e.get("endpoint"): int(e.get("remaining", 0)) for e in endpoints if isinstance(e, dict)}
    top_rem = by_ep.get("/product/v1/rank/topSelling", 0)
    vid_rem = by_ep.get("/product/v1/videoList", 0)

    top_daily = max(enabled_cat_count, 1)
    vid_daily = max(est_daily_video_calls, 1)
    top_days = round(top_rem / top_daily, 1)
    vid_days = round(vid_rem / vid_daily, 1)

    alerts = []
    if top_rem <= top_daily * warn_days:
        alerts.append(
            f"⚠️ /product/v1/rank/topSelling 仅剩 {top_rem} 次（约够 {top_days} 天，<= {warn_days} 天预警线），请提前充值！"
        )
    if vid_rem <= vid_daily * warn_days:
        alerts.append(
            f"⚠️ /product/v1/videoList 仅剩 {vid_rem} 次（按日均 ~{vid_daily} 次估约够 {vid_days} 天，<= {warn_days} 天预警线），请提前充值！"
        )
    return {
        "warn_days": warn_days,
        "estimated_days_left": {
            "/product/v1/rank/topSelling": top_days,
            "/product/v1/videoList": vid_days,
        },
        "alerts": alerts,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] in ("--quota", "quota"):
        client = FastMossClient()
        q = client.get_quota()
        out = {"quota": q, "quota_alerts": evaluate_quota_alerts(q)}
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        top_p = int(sys.argv[1]) if len(sys.argv) > 1 else 10
        vids_p = int(sys.argv[2]) if len(sys.argv) > 2 else 5
        date_arg = sys.argv[3] if len(sys.argv) > 3 else None
        result = sync_enabled_categories(
            date_str=date_arg,
            top_products=top_p,
            videos_per_product=vids_p,
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
