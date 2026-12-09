import re
import shutil
import subprocess
from pathlib import Path
from datetime import datetime, timezone
from db import get_conn

BASE_DIR = Path(__file__).resolve().parent.parent
VIDEO_DIR = BASE_DIR / "data" / "videos"
ARCHIVE_DIR = BASE_DIR / "data" / "videos_archived"
BATCH_THRESHOLD = 50


def ensure_archive_columns():
    """Safely add archive_name and is_compressed columns if missing."""
    conn = get_conn()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
    if "archive_name" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN archive_name TEXT")
    if "is_compressed" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN is_compressed INTEGER NOT NULL DEFAULT 0")
    conn.commit()
    conn.close()


def sanitize_filename(text: str, max_len: int = 36) -> str:
    text = re.sub(r'[\\/:*?"<>|\s]+', "_", (text or "item").strip())
    text = re.sub(r"_+", "_", text).strip("_")
    return text[:max_len] or "item"


def build_archive_name(first_seen_date: str, category_name: str, video_id: str, product_title: str) -> str:
    date_part = (first_seen_date or "00000000").replace("-", "")
    cat_part = sanitize_filename(category_name, 16)
    prod_part = sanitize_filename(product_title, 32)
    return f"{date_part}_{cat_part}_{video_id}_{prod_part}"


def compress_video(src: Path, dst: Path) -> bool:
    """Compress video to lightweight 540p H.264/AAC MP4 for fast side-by-side preview."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not installed; please install ffmpeg first.")

    cmd = [
        "ffmpeg",
        "-y",
        "-i",
        str(src),
        "-vf",
        "scale=-2:min(540\\,ih)",
        "-c:v",
        "libx264",
        "-crf",
        "28",
        "-preset",
        "veryfast",
        "-c:a",
        "aac",
        "-b:a",
        "96k",
        "-movflags",
        "+faststart",
        str(dst),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    return res.returncode == 0 and dst.exists() and dst.stat().st_size > 0


def check_and_run_batch_archive(force: bool = False) -> dict:
    """Trigger batch rename & compression once >= 50 uncompressed analyzed videos accumulate."""
    ensure_archive_columns()
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT v.video_id, v.first_seen_date, v.category_name, v.local_video_path,
               COALESCE(p.title, '') AS product_title
        FROM videos v
        LEFT JOIN products p ON v.product_id = p.product_id
        WHERE v.status = 'analyzed' AND v.is_compressed = 0 AND v.local_video_path IS NOT NULL
        ORDER BY v.first_seen_date ASC, v.video_id ASC
        """
    ).fetchall()

    pending_count = len(rows)
    if not force and pending_count < BATCH_THRESHOLD:
        conn.close()
        return {
            "triggered": False,
            "pending_count": pending_count,
            "threshold": BATCH_THRESHOLD,
        }

    batch = rows if force else rows[:BATCH_THRESHOLD]
    archived = 0
    now = datetime.now(timezone.utc).isoformat()

    for r in batch:
        src = Path(r["local_video_path"])
        if not src.exists():
            continue
        base_name = build_archive_name(
            r["first_seen_date"], r["category_name"], r["video_id"], r["product_title"]
        )
        dst = ARCHIVE_DIR / f"{base_name}.mp4"
        if compress_video(src, dst):
            if src != dst and src.exists():
                src.unlink()
            conn.execute(
                """
                UPDATE videos
                SET archive_name = ?, local_video_path = ?, is_compressed = 1, last_updated_at = ?
                WHERE video_id = ?
                """,
                (base_name, str(dst), now, r["video_id"]),
            )
            archived += 1

    conn.commit()
    conn.close()
    return {
        "triggered": True,
        "archived_count": archived,
        "remaining_pending": pending_count - archived,
    }


if __name__ == "__main__":
    print(check_and_run_batch_archive(force=False))
