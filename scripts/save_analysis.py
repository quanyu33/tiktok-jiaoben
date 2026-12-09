import json
import sys
from datetime import datetime, timezone
from db import get_conn


def save_video_analysis(
    video_id: str,
    product_title: str,
    category_name: str,
    duration: int,
    raw_transcript_zh: str,
    attribution: str,
    attribution_reason: str,
    hook_type: str,
    hook_content: str,
    core_pain_point: str,
    selling_point_presentation: str,
    cta_phrase: str,
    emotion_rhythm: str,
    visual_summary: str,
    reusable_structure: str,
):
    now = datetime.now(timezone.utc).isoformat()
    conn = get_conn()
    cols = {r[1] for r in conn.execute("PRAGMA table_info(videos)").fetchall()}
    if "raw_transcript_zh" not in cols:
        conn.execute("ALTER TABLE videos ADD COLUMN raw_transcript_zh TEXT")

    conn.execute(
        """
        UPDATE products SET title = ?, category_name = ?, updated_at = ?
        WHERE product_id = (SELECT product_id FROM videos WHERE video_id = ?)
        """,
        (product_title, category_name, now, video_id),
    )
    conn.execute(
        """
        UPDATE videos SET category_name = ?, duration = ?, raw_transcript_zh = ?, status = 'analyzed', last_updated_at = ?
        WHERE video_id = ?
        """,
        (category_name, duration, raw_transcript_zh, now, video_id),
    )
    conn.execute(
        """
        INSERT OR REPLACE INTO video_analyses (
            video_id, attribution, attribution_reason, hook_type, hook_content,
            core_pain_point, selling_point_presentation, cta_phrase,
            emotion_rhythm, visual_summary, reusable_structure, analyzed_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            video_id,
            attribution,
            attribution_reason,
            hook_type,
            hook_content,
            core_pain_point,
            selling_point_presentation,
            cta_phrase,
            emotion_rhythm,
            visual_summary,
            reusable_structure,
            now,
        ),
    )
    conn.commit()
    conn.close()
    print(f"Saved analysis for video {video_id}")


if __name__ == "__main__":
    payload = json.loads(sys.stdin.read())
    save_video_analysis(**payload)
