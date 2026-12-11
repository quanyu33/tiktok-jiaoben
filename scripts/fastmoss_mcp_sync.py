import json
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from db import get_conn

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

_LAST_CALL_TS = 0.0
MIN_CALL_INTERVAL = 1.7  # Keep comfortably under FastMoss 40 req/min rate limit


def update_category_ids():
    conn = get_conn()
    for name_zh, fm_id in CATEGORY_ID_MAP.items():
        conn.execute(
            "UPDATE categories SET fastmoss_id = ? WHERE name_zh = ?",
            (fm_id, name_zh),
        )
    conn.commit()
    conn.close()


def call_fastmoss(tool_name: str, args: dict, max_retries: int = 3) -> dict | list:
    global _LAST_CALL_TS
    cmd = [
        "fastmoss",
        "call",
        "--tool",
        tool_name,
        "--args",
        json.dumps(args, ensure_ascii=False),
        "--output",
        "data",
    ]
    for attempt in range(1, max_retries + 1):
        elapsed = time.monotonic() - _LAST_CALL_TS
        if _LAST_CALL_TS > 0 and elapsed < MIN_CALL_INTERVAL:
            time.sleep(MIN_CALL_INTERVAL - elapsed)
        _LAST_CALL_TS = time.monotonic()
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        if res.returncode == 0:
            return json.loads(res.stdout)
        err_text = (res.stderr.strip() or res.stdout.strip())
        if "rate limit" in err_text.lower() and attempt < max_retries:
            print(f"[fastmoss] Rate limit hit on {tool_name}, sleeping 62s (retry {attempt}/{max_retries})...", file=sys.stderr, flush=True)
            time.sleep(62)
            continue
        raise RuntimeError(f"fastmoss {tool_name} failed: {err_text}")
    raise RuntimeError(f"fastmoss {tool_name} failed after {max_retries} retries")


def sync_enabled_categories(
    date_str: str | None = None,
    region: str = "US",
    top_products: int = 10,
    videos_per_product: int = 5,
) -> dict:
    """
    Path B sync via FastMoss MCP CLI:
    1) Fetch daily top-selling products per enabled category (completed day, default yesterday).
    2) For each product, fetch top N associated videos sorted by units_sold desc.
    3) Upsert into SQLite with full deduplication.
    """
    key = os.environ.get("FASTMOSS_MCP_KEY")
    if key:
        subprocess.run(["fastmoss", "set", "api-key", key], capture_output=True, text=True, timeout=15)
    update_category_ids()
    if not date_str:
        # FastMoss daily rank requires completed day (yesterday)
        date_str = (datetime.now() - timedelta(days=1)).strftime("%Y-%m-%d")

    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    cur = conn.cursor()

    enabled_cats = cur.execute(
        "SELECT fastmoss_id, name_zh FROM categories WHERE enabled = 1 AND fastmoss_id IS NOT NULL"
    ).fetchall()

    summary = {"date": date_str, "region": region, "categories": {}}

    for cat in enabled_cats:
        cat_id = cat["fastmoss_id"]
        cat_name = cat["name_zh"]
        already_synced = cur.execute(
            "SELECT COUNT(*) FROM products WHERE category_name = ? AND rank_date = ?",
            (cat_name, date_str),
        ).fetchone()[0]
        if already_synced >= top_products:
            summary["categories"][cat_name] = {
                "products": already_synced,
                "new_videos": 0,
                "updated_videos": 0,
                "skipped_already_synced": True,
            }
            continue
        cat_stats = {"products": 0, "new_videos": 0, "updated_videos": 0, "top_product_titles": []}

        prod_data = call_fastmoss(
            "product_rank_top_selling",
            {
                "filter": {
                    "region": region,
                    "category_id": cat_id,
                    "date_type": "day",
                    "date_value": date_str,
                },
                "orderby": [{"field": "period_units_sold", "order": "desc"}],
                "page": 1,
                "pagesize": top_products,
            },
        )
        prod_list = prod_data.get("list", []) if isinstance(prod_data, dict) else []

        for rank_idx, p in enumerate(prod_list, start=1):
            pid = str(p.get("product_id", ""))
            if not pid:
                continue
            title = p.get("title", "")
            cat_stats["top_product_titles"].append(
                f"#{rank_idx} {title[:55]} (日销:{p.get('period_units_sold', p.get('units_sold', 0))})"
            )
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
                    int(p.get("period_units_sold") or p.get("units_sold") or 0),
                    float(p.get("period_gmv") or p.get("gmv") or 0),
                    int(p.get("total_units_sold") or 0),
                    float(p.get("total_gmv") or 0),
                    date_str,
                    rank_idx,
                    now,
                ),
            )
            cat_stats["products"] += 1

            vid_data = call_fastmoss(
                "product_video_list",
                {
                    "filter": {"product_id": pid, "time_range_days": 28},
                    "orderby": [{"field": "units_sold", "order": "desc"}],
                    "page": 1,
                    "pagesize": videos_per_product,
                },
            )
            vid_list = vid_data.get("videos", vid_data.get("list", [])) if isinstance(vid_data, dict) else []

            for v in vid_list:
                vid = str(v.get("video_id", ""))
                if not vid:
                    continue
                vmeta = v.get("video_meta", {}) if isinstance(v.get("video_meta"), dict) else {}
                eng = v.get("engagement_metrics", {}) if isinstance(v.get("engagement_metrics"), dict) else {}
                contrib = v.get("product_contribution", {}) if isinstance(v.get("product_contribution"), dict) else {}
                flags = v.get("traffic_flags", {}) if isinstance(v.get("traffic_flags"), dict) else {}

                tiktok_url = vmeta.get("tiktok_url") or v.get("tiktok_url") or ""
                fastmoss_url = vmeta.get("fastmoss_url") or v.get("fastmoss_url") or ""
                video_desc = vmeta.get("caption_text") or v.get("video_desc") or ""
                duration = int(vmeta.get("duration_seconds") or v.get("duration") or 0)
                is_ad = 1 if flags.get("is_ad", v.get("is_ad")) else 0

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

        conn.commit()
        summary["categories"][cat_name] = cat_stats

    conn.close()
    return summary


if __name__ == "__main__":
    top_p = int(sys.argv[1]) if len(sys.argv) > 1 else 2
    vids_p = int(sys.argv[2]) if len(sys.argv) > 2 else 5
    date_arg = sys.argv[3] if len(sys.argv) > 3 else None
    result = sync_enabled_categories(date_str=date_arg, top_products=top_p, videos_per_product=vids_p)
    print(json.dumps(result, ensure_ascii=False, indent=2))
