import re
import sys
from datetime import datetime, timezone
from db import get_conn, init_db
from media_pipeline import process_pending_videos


def extract_video_id(url: str) -> str:
    m = re.search(r"/video/(\d+)", url)
    if m:
        return m.group(1)
    raise ValueError(f"Cannot extract video_id from URL: {url}")


def ingest_urls(items: list[tuple[str, str, str]]):
    """items: list of (url, category_name, product_title)"""
    init_db()
    conn = get_conn()
    now = datetime.now(timezone.utc).isoformat()
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

    for url, category_name, product_title in items:
        vid = extract_video_id(url)
        clean_url = url.split("?")[0]
        pid = f"manual_{vid}"

        conn.execute(
            """
            INSERT OR IGNORE INTO products (
                product_id, category_name, region, title, rank_date, updated_at
            ) VALUES (?, ?, 'US', ?, ?, ?)
            """,
            (pid, category_name, product_title, today, now),
        )

        conn.execute(
            """
            INSERT OR IGNORE INTO videos (
                video_id, product_id, category_name, region, tiktok_url,
                status, first_seen_date, last_updated_at
            ) VALUES (?, ?, ?, 'US', ?, 'pending', ?, ?)
            """,
            (vid, pid, category_name, clean_url, today, now),
        )

    conn.commit()
    conn.close()
    return process_pending_videos(limit=len(items), whisper_model="base",batch=today,manual=True)


if __name__ == "__main__":
    sample_items = [
        (
            "https://www.tiktok.com/@diyasarkar3519/video/7715484944369339661?is_from_webapp=1&sender_device=pc",
            "汽车与摩托车",
            "待从视频确认",
        ),
        (
            "https://www.tiktok.com/@mr.fixlt/video/7715098834610785566?is_from_webapp=1&sender_device=pc",
            "五金工具",
            "待从视频确认",
        ),
    ]
    results = ingest_urls(sample_items)
    for r in results:
        print(r)
