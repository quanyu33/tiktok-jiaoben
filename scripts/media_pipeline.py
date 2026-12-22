import subprocess
import sys
from pathlib import Path
from datetime import datetime, timezone
from db import get_conn

VIDEO_DIR = Path(__file__).resolve().parent.parent / "data" / "videos"


def download_video(video_id: str, tiktok_url: str) -> Path | None:
    """Download TikTok video using yt-dlp."""
    if not video_id.isdigit() or not tiktok_url.startswith("https://www.tiktok.com/"):
        return None
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)
    out_path = VIDEO_DIR / f"{video_id}.mp4"
    if out_path.exists() and out_path.stat().st_size > 0:
        return out_path

    cmd = [
        sys.executable,
        "-m",
        "yt_dlp",
        "-f",
        "mp4/best[ext=mp4]/best",
        "--no-playlist",
        "--socket-timeout",
        "20",
        "--retries",
        "2",
        "-o",
        str(out_path),
        tiktok_url,
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0 or not out_path.exists() or out_path.stat().st_size == 0:
        print(f"[download_video] Failed for {video_id}: {res.stderr.strip()[:200]}", flush=True)
        return None
    return out_path


def process_pending_videos(limit: int = 20, whisper_model: str = "base", *, batch=None, manual=False) -> dict:
    """Download and transcribe pending videos, loading WhisperModel once for speed."""
    from faster_whisper import WhisperModel

    conn = get_conn()
    rows = conn.execute(
        """
        WITH ranked AS (
            SELECT video_id, tiktok_url, category_name, units_sold,
                   ROW_NUMBER() OVER (PARTITION BY category_name ORDER BY units_sold DESC) AS rn
            FROM videos
            WHERE status = 'pending' AND (? IS NULL OR first_seen_date=?)
              AND ((?=1 AND product_id LIKE 'manual_%') OR
                   (?=0 AND region='US' AND units_sold>500 AND play_count>100000))
              AND tiktok_url IS NOT NULL AND tiktok_url != ''
        )
        SELECT video_id, tiktok_url, category_name
        FROM ranked
        ORDER BY rn ASC, units_sold DESC
        LIMIT ?
        """,
        (batch,batch,int(manual),int(manual),limit),
    ).fetchall()

    if not rows:
        conn.close()
        return {"processed": 0, "transcribed": 0, "skipped_no_speech": 0, "failed": 0, "items": []}

    try:
        model = WhisperModel(whisper_model, device="cpu", compute_type="int8", local_files_only=True)
    except (FileNotFoundError, OSError):
        if whisper_model != "base":
            raise
        print("Using locally cached Whisper small for offline transcription.")
        model = WhisperModel("small", device="cpu", compute_type="int8", local_files_only=True)
    summary = {"processed": 0, "transcribed": 0, "skipped_no_speech": 0, "failed": 0, "items": []}

    for idx, row in enumerate(rows, start=1):
        vid = row["video_id"]
        url = row["tiktok_url"]
        now = datetime.now(timezone.utc).isoformat()
        if not url:
            summary["failed"] += 1
            continue

        print(f"[{idx}/{len(rows)}] Downloading {vid} ({row['category_name']})...", flush=True)
        video_path = download_video(vid, url)
        if not video_path:
            conn.execute(
                "UPDATE videos SET status = 'download_failed', last_updated_at = ? WHERE video_id = ?",
                (now, vid),
            )
            conn.commit()
            summary["failed"] += 1
            continue

        try:
            segments, _ = model.transcribe(str(video_path), vad_filter=True)
            lines = [seg.text.strip() for seg in segments if seg.text.strip()]
            transcript = " ".join(lines).strip()
            has_speech = len(transcript.split()) >= 5
            new_status = "transcribed" if has_speech else "skipped_no_speech"

            conn.execute(
                """
                UPDATE videos SET
                    local_video_path = ?,
                    raw_transcript = ?,
                    has_speech = ?,
                    status = ?,
                    last_updated_at = ?
                WHERE video_id = ?
                """,
                (str(video_path), transcript, 1 if has_speech else 0, new_status, now, vid),
            )
            conn.commit()
            summary["processed"] += 1
            if has_speech:
                summary["transcribed"] += 1
            else:
                summary["skipped_no_speech"] += 1
            summary["items"].append(
                {
                    "video_id": vid,
                    "category": row["category_name"],
                    "status": new_status,
                    "words": len(transcript.split()),
                    "preview": transcript[:100],
                }
            )
            print(f"    -> {new_status} ({len(transcript.split())} words)", flush=True)
        except Exception as e:
            print(f"    -> Transcribe error for {vid}: {e}", flush=True)
            conn.execute(
                "UPDATE videos SET local_video_path = ?, status = 'transcribe_failed', last_updated_at = ? WHERE video_id = ?",
                (str(video_path), now, vid),
            )
            conn.commit()
            summary["failed"] += 1

    conn.close()
    return summary


if __name__ == "__main__":
    lim = int(sys.argv[1]) if len(sys.argv) > 1 else 20
    print(process_pending_videos(limit=lim))
