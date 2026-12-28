import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from db import get_conn

BJT = timezone(timedelta(hours=8))


def to_bjt_date(iso_ts: str | None, fallback: str = "") -> str:
    if not iso_ts:
        return fallback
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(BJT).strftime("%Y-%m-%d")
    except Exception:
        return str(iso_ts)[:10]


def classify_codes(hook_type: str, selling: str, rhythm: str, cta: str) -> dict:
    ht = (hook_type or "").lower()
    sp = (selling or "").lower()
    rh = (rhythm or "").lower()
    ct = (cta or "").lower()

    h_codes = []
    if any(k in ht for k in ["送礼", "难挑礼物", "gift"]):
        h_codes.append("H1")
    if any(k in ht for k in ["汉堡", "错觉", "外观反转", "burger"]):
        h_codes.append("H2")
    if any(k in ht for k in ["猎奇", "行业秘密", "师傅", "secret", "trick"]):
        h_codes.append("H3")
    if any(k in ht for k in ["气球", "阶梯降价", "同理心"]):
        h_codes.append("H4")
    if any(k in ht for k in ["职业", "权威", "司机", "driver"]):
        h_codes.append("H5")
    if any(k in ht for k in ["情景剧", "对话", "skit"]):
        h_codes.append("H6")
    if any(k in ht for k in ["逼单", "委屈", "降价不买"]):
        h_codes.append("H7")
    if any(k in ht for k in ["反推销", "划走", "scroll"]):
        h_codes.append("H8")
    if not h_codes:
        h_codes.append("H9")

    s_code = "S1"
    if any(k in sp for k in ["1980", "年代", "三代", "演进"]):
        s_code = "S3"
    elif any(k in sp for k in ["旧品", "旧款", "踩雷", "残胶", "对比"]):
        s_code = "S4"
    elif any(k in sp for k in ["极端", "刹车盘", "实拍", "水下", "钓", "承重", "暴击", "视觉证明"]):
        s_code = "S2"
    elif any(k in sp for k in ["吐槽", "套装", "家人"]):
        s_code = "S6"
    elif any(k in sp for k in ["因为", "结果"]):
        s_code = "S5"

    r_code = "R1"
    if any(k in rh for k in ["猎奇", "打脸", "快切"]):
        r_code = "R2"
    elif any(k in rh for k in ["阶梯", "落差", "气球"]):
        r_code = "R3"
    elif any(k in rh for k in ["冲突", "暴击", "从众"]):
        r_code = "R4"
    elif any(k in rh for k in ["拌嘴", "情景", "幽默", "对话"]):
        r_code = "R5"

    c_codes = []
    if any(k in ct for k in ["christmas", "圣诞", "节日", "surprise", "gift"]):
        c_codes.append("C1")
    if any(k in ct for k in ["50%", "half price", "free shipping", "link is below", "半价"]):
        c_codes.append("C2")
    if any(k in ct for k in ["orange shopping cart", "小黄车", "cart"]):
        c_codes.append("C3")
    if any(k in ct for k in ["smart people", "聪明人", "order button"]):
        c_codes.append("C4")
    if any(k in ct for k in ["regret", "fast", "快", "后悔", "错过", "deal ends"]):
        c_codes.append("C5")
    if not c_codes:
        c_codes.append("C6")

    return {
        "h": "+".join(h_codes[:2]),
        "s": s_code,
        "r": r_code,
        "c": "+".join(c_codes[:2]),
    }


def rebuild_dashboard(public=False) -> Path:
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT v.video_id, v.category_name, COALESCE(p.title, '') AS title,
               v.units_sold, v.play_count, v.duration, v.tiktok_url,
               v.first_seen_date, a.analyzed_at,
               COALESCE(v.archive_name, '待周期归档') AS archive_name,
               v.is_compressed, v.raw_transcript, v.raw_transcript_zh,
               a.attribution, a.attribution_reason, a.hook_type, a.hook_content, a.core_pain_point,
               a.selling_point_presentation, a.cta_phrase, a.emotion_rhythm,
               a.visual_summary, a.reusable_structure
        FROM videos v
        LEFT JOIN products p ON v.product_id = p.product_id
        JOIN video_analyses a ON v.video_id = a.video_id
        WHERE v.status = 'analyzed'
        ORDER BY v.units_sold DESC
        """
    ).fetchall()

    prefs_rows = conn.execute(
        "SELECT rule_type, rule_text FROM style_preferences ORDER BY id DESC"
    ).fetchall()

    total_archived = conn.execute(
        "SELECT COUNT(*) FROM videos WHERE is_compressed=1"
    ).fetchone()[0]
    cats = sorted({r["category_name"] for r in rows})
    conn.close()

    videos_js = []
    total_sales = 0
    batch_counts: dict[str, int] = {}
    for r in rows:
        reason = r["attribution_reason"] or ""
        is_dup = "[矩阵同配音复用" in reason
        sales = int(r["units_sold"] or 0)
        total_sales += sales
        seen_date = r["first_seen_date"] or ""
        entered = to_bjt_date(r["analyzed_at"], fallback=seen_date)
        batch_date = seen_date or entered
        if batch_date:
            batch_counts[batch_date] = batch_counts.get(batch_date, 0) + 1
        codes = classify_codes(
            r["hook_type"],
            r["selling_point_presentation"],
            r["emotion_rhythm"],
            r["cta_phrase"],
        )
        videos_js.append(
            {
                "id": r["video_id"],
                "cat": r["category_name"],
                "dup": is_dup,
                "archive": r["archive_name"],
                "title": (r["title"] or r["video_id"])[:88],
                "sales": sales,
                "plays": int(r["play_count"] or 0),
                "dur": int(r["duration"] or 0),
                "attr": r["attribution"] or "balanced",
                "url": r["tiktok_url"] or "",
                "batchDate": batch_date,
                "seenDate": seen_date,
                "entered": entered,
                "hook": r["hook_content"] or "",
                "hookType": r["hook_type"] or "",
                "reason": reason,
                "pain": r["core_pain_point"] or "",
                "selling": r["selling_point_presentation"] or "",
                "cta": r["cta_phrase"] or "",
                "rhythm": r["emotion_rhythm"] or "",
                "visual": r["visual_summary"] or "",
                "formula": r["reusable_structure"] or "",
                "zh": r["raw_transcript_zh"] or "",
                "en": r["raw_transcript"] or "",
                "hCode": codes["h"],
                "sCode": codes["s"],
                "rCode": codes["r"],
                "cCode": codes["c"],
            }
        )

    if public or Path(__file__).with_name("library.json").exists():
        from public_library import merge_library
        videos_js = merge_library(videos_js, public)
        if public:
            snapshot_path = Path(__file__).with_name("featured.json")
            if snapshot_path.exists():
                snapshot = json.loads(snapshot_path.read_text(encoding="utf-8"))
                total_archived = snapshot.get("archivedCount", total_archived)
        cats = sorted({r['cat'] for r in videos_js})
        total_sales = sum(r['sales'] for r in videos_js)
        batch_counts = {}
        for entry in videos_js:
            key = entry['batchDate']
            batch_counts[key] = batch_counts.get(key, 0) + 1
    batch_dates = sorted(batch_counts.keys(), reverse=True)
    latest_batch = batch_dates[0] if batch_dates else ""
    latest_batch_count = batch_counts.get(latest_batch, 0)
    date_options = "\n".join(
        f'            <option value="{d}">{"最新一批 · " if idx == 0 else ""}{d} ({batch_counts[d]}条)</option>'
        for idx, d in enumerate(batch_dates)
    )

    prefs_js = [{"type": r["rule_type"], "text": r["rule_text"]} for r in prefs_rows]


    from gallery import gallery
    new_count, new_gallery = gallery(public=public)
    from script_batch import verify_gallery
    verify_gallery(new_gallery, videos_js)
    videos_json = json.dumps(videos_js, ensure_ascii=False).replace('<', r'\u003c')
    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>TikTok 爆款脚本研究台 · 已拆解 {len(videos_js)} 条</title>
  <meta name="description" content="美区 TikTok 爆款带货视频脚本库、多模态拆解、H/S/R/C 灵感配方与审美红线研究台。" />
  <link rel="preconnect" href="https://fonts.googleapis.com" />
  <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
  <link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;600&family=Noto+Sans+SC:wght@400;500;600;700&display=swap" rel="stylesheet" />
  <style>
    :root {{
      --bg: #f6f5f1;
      --surface: #ffffff;
      --surface-subtle: #f1efe9;
      --surface-hover: #f9f8f5;
      --surface-active: #fff7f4;
      --ink: #18181b;
      --ink-secondary: #52525b;
      --ink-muted: #8a8a93;
      --border: rgba(24, 24, 27, 0.09);
      --border-strong: rgba(24, 24, 27, 0.16);
      --accent: #d94826;
      --accent-hover: #bf3b1d;
      --accent-soft: rgba(217, 72, 38, 0.08);
      --accent-ring: rgba(217, 72, 38, 0.28);
      --badge-bal-bg: #eef2ff;
      --badge-bal-fg: #3730a3;
      --badge-vis-bg: #fef3c7;
      --badge-vis-fg: #92400e;
      --badge-scr-bg: #dcfce7;
      --badge-scr-fg: #166534;
      --success: #15803d;
      --success-soft: rgba(21, 128, 61, 0.09);
      --danger: #b91c1c;
      --danger-soft: rgba(185, 28, 28, 0.08);
      --shadow-sm: 0 1px 2px rgba(24, 24, 27, 0.04);
      --shadow-md: 0 8px 24px -6px rgba(24, 24, 27, 0.08), 0 2px 6px -2px rgba(24, 24, 27, 0.04);
      --radius-sm: 8px;
      --radius-md: 12px;
      --radius-lg: 16px;
      --font-sans: "Inter", "Noto Sans SC", -apple-system, BlinkMacSystemFont, "PingFang SC", sans-serif;
      --font-mono: "JetBrains Mono", ui-monospace, SFMono-Regular, Menlo, monospace;
    }}

    html[data-theme="dark"] {{
      --bg: #111113;
      --surface: #18181b;
      --surface-subtle: #212126;
      --surface-hover: #242429;
      --surface-active: rgba(240, 100, 73, 0.11);
      --ink: #f4f4f5;
      --ink-secondary: #a1a1aa;
      --ink-muted: #71717a;
      --border: rgba(255, 255, 255, 0.08);
      --border-strong: rgba(255, 255, 255, 0.16);
      --accent: #f06449;
      --accent-hover: #f57a62;
      --accent-soft: rgba(240, 100, 73, 0.14);
      --accent-ring: rgba(240, 100, 73, 0.35);
      --badge-bal-bg: rgba(99, 102, 241, 0.16);
      --badge-bal-fg: #a5b4fc;
      --badge-vis-bg: rgba(245, 158, 11, 0.16);
      --badge-vis-fg: #fcd34d;
      --badge-scr-bg: rgba(34, 197, 94, 0.15);
      --badge-scr-fg: #86efac;
      --success: #4ade80;
      --success-soft: rgba(74, 222, 128, 0.12);
      --danger: #f87171;
      --danger-soft: rgba(248, 113, 113, 0.12);
      --shadow-sm: 0 1px 2px rgba(0, 0, 0, 0.25);
      --shadow-md: 0 12px 28px -8px rgba(0, 0, 0, 0.45);
    }}

    * {{
      box-sizing: border-box;
    }}

    html, body {{
      margin: 0;
      padding: 0;
      background: var(--bg);
      color: var(--ink);
      font-family: var(--font-sans);
      font-size: 14px;
      line-height: 1.55;
      -webkit-font-smoothing: antialiased;
      -moz-osx-font-smoothing: grayscale;
    }}

    button, input, select {{
      font-family: inherit;
      color: inherit;
    }}

    a {{
      color: inherit;
      text-decoration: none;
    }}

    .mono {{
      font-family: var(--font-mono);
      font-variant-numeric: tabular-nums;
    }}

    /* Top Header */
    .topbar {{
      position: sticky;
      top: 0;
      z-index: 40;
      background: color-mix(in srgb, var(--bg) 86%, transparent);
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      border-bottom: 1px solid var(--border);
    }}

    .topbar-inner {{
      max-width: 1440px;
      margin: 0 auto;
      padding: 12px 24px;
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }}

    .brand {{
      display: flex;
      align-items: center;
      gap: 12px;
      min-width: 0;
    }}

    .brand-mark {{
      width: 34px;
      height: 34px;
      border-radius: 10px;
      background: var(--ink);
      color: var(--bg);
      display: grid;
      place-items: center;
      font-family: var(--font-mono);
      font-weight: 600;
      font-size: 13px;
      letter-spacing: -0.04em;
      flex-shrink: 0;
    }}

    .brand-text h1 {{
      margin: 0;
      font-size: 15px;
      font-weight: 700;
      letter-spacing: -0.02em;
      line-height: 1.25;
    }}

    .brand-sub {{
      font-size: 12px;
      color: var(--ink-muted);
      margin-top: 1px;
    }}

    .nav-group {{
      display: flex;
      align-items: center;
      gap: 10px;
    }}

    .segmented {{
      display: inline-flex;
      padding: 3px;
      border-radius: 10px;
      background: var(--surface-subtle);
      border: 1px solid var(--border);
      gap: 2px;
    }}

    .tab-btn {{
      border: none;
      background: transparent;
      color: var(--ink-secondary);
      font-size: 13px;
      font-weight: 500;
      padding: 6px 14px;
      border-radius: 7px;
      cursor: pointer;
      transition: all 0.16s ease;
      white-space: nowrap;
      display: inline-flex;
      align-items: center;
      gap: 6px;
    }}

    .tab-btn:hover {{
      color: var(--ink);
    }}

    .tab-btn.active {{
      background: var(--surface);
      color: var(--ink);
      font-weight: 600;
      box-shadow: var(--shadow-sm);
    }}

    .tab-count {{
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--ink-muted);
    }}

    .tab-btn.active .tab-count {{
      color: var(--accent);
    }}

    .theme-btn {{
      width: 34px;
      height: 34px;
      border-radius: 9px;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--ink-secondary);
      cursor: pointer;
      display: grid;
      place-items: center;
      transition: all 0.16s ease;
      flex-shrink: 0;
    }}

    .theme-btn:hover {{
      color: var(--ink);
      border-color: var(--border-strong);
    }}

    /* Main Container */
    .shell {{
      max-width: 1440px;
      margin: 0 auto;
      padding: 18px 24px 48px;
    }}

    /* Compact Metrics Strip */
    .metrics-strip {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 20px;
      flex-wrap: wrap;
      padding: 12px 18px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      margin-bottom: 16px;
      box-shadow: var(--shadow-sm);
    }}

    .metrics-items {{
      display: flex;
      align-items: center;
      gap: 28px;
      flex-wrap: wrap;
    }}

    .metric {{
      display: flex;
      align-items: baseline;
      gap: 8px;
    }}

    .metric-label {{
      font-size: 12px;
      color: var(--ink-muted);
    }}

    .metric-val {{
      font-family: var(--font-mono);
      font-size: 15px;
      font-weight: 600;
      letter-spacing: -0.02em;
    }}

    .archive-meter {{
      display: flex;
      align-items: center;
      gap: 10px;
      font-size: 12px;
      color: var(--ink-secondary);
    }}

    .meter-track {{
      width: 96px;
      height: 5px;
      border-radius: 99px;
      background: var(--surface-subtle);
      overflow: hidden;
    }}

    .meter-fill {{
      height: 100%;
      border-radius: 99px;
      background: var(--accent);
      width: 100%;
      transition: width 0.3s ease;
    }}

    /* Filter Toolbar */
    .toolbar {{
      display: flex;
      flex-direction: column;
      gap: 10px;
      margin-bottom: 16px;
    }}

    .toolbar-row {{
      display: flex;
      align-items: center;
      gap: 10px;
      flex-wrap: wrap;
    }}

    .search-box {{
      position: relative;
      flex: 1;
      min-width: 240px;
    }}

    .search-box svg {{
      position: absolute;
      left: 12px;
      top: 50%;
      transform: translateY(-50%);
      width: 15px;
      height: 15px;
      color: var(--ink-muted);
      pointer-events: none;
    }}

    .search-input {{
      width: 100%;
      height: 38px;
      padding: 0 42px 0 36px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      font-size: 13px;
      transition: border-color 0.15s ease, box-shadow 0.15s ease;
    }}

    .search-input::placeholder {{
      color: var(--ink-muted);
    }}

    .search-input:focus {{
      outline: none;
      border-color: var(--accent);
      box-shadow: 0 0 0 3px var(--accent-soft);
    }}

    .kbd-hint {{
      position: absolute;
      right: 10px;
      top: 50%;
      transform: translateY(-50%);
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--ink-muted);
      padding: 1px 6px;
      border-radius: 5px;
      border: 1px solid var(--border);
      background: var(--surface-subtle);
      pointer-events: none;
    }}

    .control-select {{
      height: 38px;
      padding: 0 12px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      font-size: 13px;
      color: var(--ink);
      cursor: pointer;
    }}

    .control-select:focus {{
      outline: none;
      border-color: var(--accent);
    }}

    .toggle-pill {{
      height: 38px;
      display: inline-flex;
      align-items: center;
      gap: 8px;
      padding: 0 12px;
      border-radius: 10px;
      border: 1px solid var(--border);
      background: var(--surface);
      font-size: 13px;
      color: var(--ink-secondary);
      cursor: pointer;
      user-select: none;
      transition: border-color 0.15s ease;
    }}

    .toggle-pill:hover {{
      border-color: var(--border-strong);
      color: var(--ink);
    }}

    .toggle-pill input {{
      accent-color: var(--accent);
      width: 14px;
      height: 14px;
      margin: 0;
    }}

    /* Category Pills */
    .cat-pills {{
      display: flex;
      align-items: center;
      gap: 6px;
      overflow-x: auto;
      padding-bottom: 2px;
      scrollbar-width: none;
    }}

    .cat-pills::-webkit-scrollbar {{
      display: none;
    }}

    .cat-pill {{
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--ink-secondary);
      padding: 5px 12px;
      border-radius: 99px;
      font-size: 12px;
      font-weight: 500;
      white-space: nowrap;
      cursor: pointer;
      transition: all 0.15s ease;
      display: inline-flex;
      align-items: center;
      gap: 5px;
    }}

    .cat-pill:hover {{
      border-color: var(--border-strong);
      color: var(--ink);
    }}

    .cat-pill.active {{
      background: var(--ink);
      color: var(--bg);
      border-color: var(--ink);
    }}

    .cat-pill .pill-n {{
      font-family: var(--font-mono);
      font-size: 11px;
      opacity: 0.68;
    }}

    .result-meta {{
      margin-left: auto;
      font-size: 12px;
      color: var(--ink-muted);
      white-space: nowrap;
    }}

    /* Master-Detail Workspace */
    .workspace {{
      display: grid;
      grid-template-columns: 420px minmax(0, 1fr);
      gap: 20px;
      align-items: start;
    }}

    .feed-pane {{
      position: sticky;
      top: 74px;
      display: flex;
      flex-direction: column;
      gap: 8px;
      height: calc(100vh - 96px);
      overflow-y: auto;
      padding-right: 4px;
    }}

    .feed-pane::-webkit-scrollbar {{
      width: 5px;
    }}

    .feed-pane::-webkit-scrollbar-thumb {{
      background: var(--border-strong);
      border-radius: 99px;
    }}

    .video-card {{
      position: relative;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      padding: 14px 16px;
      cursor: pointer;
      transition: all 0.16s ease;
      box-shadow: var(--shadow-sm);
    }}

    .video-card:hover {{
      border-color: var(--border-strong);
      background: var(--surface-hover);
      transform: translateY(-1px);
    }}

    .video-card.selected {{
      background: var(--surface-active);
      border-color: var(--accent-ring);
      box-shadow: 0 0 0 1px var(--accent-ring), var(--shadow-sm);
    }}

    .video-card.selected::before {{
      content: "";
      position: absolute;
      left: 0;
      top: 12px;
      bottom: 12px;
      width: 3px;
      border-radius: 0 3px 3px 0;
      background: var(--accent);
    }}

    .card-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 8px;
    }}

    .badges {{
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }}

    .badge {{
      display: inline-flex;
      align-items: center;
      padding: 2px 8px;
      border-radius: 6px;
      font-size: 11px;
      font-weight: 500;
      line-height: 1.4;
    }}

    .badge-cat {{
      background: var(--surface-subtle);
      color: var(--ink-secondary);
    }}

    .badge-bal {{
      background: var(--badge-bal-bg);
      color: var(--badge-bal-fg);
    }}

    .badge-vis {{
      background: var(--badge-vis-bg);
      color: var(--badge-vis-fg);
    }}

    .badge-scr {{
      background: var(--badge-scr-bg);
      color: var(--badge-scr-fg);
    }}

    .badge-code {{
      font-family: var(--font-mono);
      font-weight: 600;
      background: var(--accent-soft);
      color: var(--accent);
    }}

    .badge-dup {{
      background: var(--surface-subtle);
      color: var(--ink-muted);
    }}

    .sales-tag {{
      font-family: var(--font-mono);
      font-size: 13px;
      font-weight: 700;
      color: var(--ink);
      white-space: nowrap;
    }}

    .sales-tag span {{
      font-family: var(--font-sans);
      font-size: 11px;
      font-weight: 400;
      color: var(--ink-muted);
      margin-left: 2px;
    }}

    .card-title {{
      font-size: 14px;
      font-weight: 600;
      line-height: 1.4;
      color: var(--ink);
      margin: 0 0 6px;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}

    .card-hook {{
      font-size: 12px;
      color: var(--ink-secondary);
      line-height: 1.5;
      margin-bottom: 8px;
      display: -webkit-box;
      -webkit-line-clamp: 1;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}

    .card-opening {{
      font-size: 12.5px;
      color: var(--ink);
      opacity: 0.84;
      line-height: 1.55;
      padding-left: 9px;
      border-left: 2px solid var(--border-strong);
      margin-bottom: 10px;
      display: -webkit-box;
      -webkit-line-clamp: 2;
      -webkit-box-orient: vertical;
      overflow: hidden;
    }}

    .video-card.selected .card-opening {{
      border-left-color: var(--accent-ring);
    }}

    .card-foot {{
      display: flex;
      align-items: center;
      gap: 12px;
      font-size: 11px;
      color: var(--ink-muted);
      padding-top: 8px;
      border-top: 1px solid var(--border);
    }}

    .card-foot .codes-mini {{
      margin-left: auto;
      font-family: var(--font-mono);
      color: var(--ink-secondary);
    }}

    /* Detail Reading Pane */
    .detail-pane {{
      position: sticky;
      top: 74px;
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      box-shadow: var(--shadow-md);
      height: calc(100vh - 96px);
      overflow-y: auto;
      padding: 24px 28px;
    }}

    .detail-pane::-webkit-scrollbar {{
      width: 6px;
    }}

    .detail-pane::-webkit-scrollbar-thumb {{
      background: var(--border-strong);
      border-radius: 99px;
    }}

    .btn.mobile-back {{
      display: none;
      margin-bottom: 14px;
    }}

    .detail-header {{
      display: flex;
      align-items: flex-start;
      justify-content: space-between;
      gap: 16px;
      padding-bottom: 18px;
      border-bottom: 1px solid var(--border);
      flex-wrap: wrap;
    }}

    .detail-title {{
      margin: 8px 0 6px;
      font-size: 18px;
      font-weight: 700;
      letter-spacing: -0.02em;
      line-height: 1.35;
    }}

    .detail-meta {{
      display: flex;
      align-items: center;
      gap: 14px;
      flex-wrap: wrap;
      font-size: 12px;
      color: var(--ink-muted);
    }}

    .detail-actions {{
      display: flex;
      align-items: center;
      gap: 8px;
      flex-shrink: 0;
    }}

    .btn {{
      display: inline-flex;
      align-items: center;
      justify-content: center;
      gap: 6px;
      height: 34px;
      padding: 0 14px;
      border-radius: 9px;
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      border: 1px solid var(--border);
      background: var(--surface);
      color: var(--ink);
      transition: all 0.15s ease;
      white-space: nowrap;
    }}

    .btn:hover {{
      border-color: var(--border-strong);
      background: var(--surface-subtle);
    }}

    .btn-primary {{
      background: var(--accent);
      border-color: var(--accent);
      color: #ffffff;
    }}

    .btn-primary:hover {{
      background: var(--accent-hover);
      border-color: var(--accent-hover);
    }}

    .btn-ghost {{
      height: 30px;
      padding: 0 10px;
      font-weight: 500;
      color: var(--ink-secondary);
      background: var(--surface-subtle);
      border-color: transparent;
    }}

    .btn-ghost:hover {{
      color: var(--ink);
      border-color: var(--border);
    }}

    /* Formula Callout */
    .formula-callout {{
      margin: 18px 0 22px;
      padding: 14px 18px;
      border-radius: var(--radius-md);
      background: var(--accent-soft);
      border-left: 3px solid var(--accent);
    }}

    .section-eyebrow {{
      font-size: 11px;
      font-weight: 700;
      letter-spacing: 0.04em;
      text-transform: uppercase;
      color: var(--accent);
      margin-bottom: 5px;
    }}

    .formula-text {{
      font-size: 14px;
      font-weight: 600;
      line-height: 1.65;
      color: var(--ink);
    }}

    /* Script Reader */
    .script-section {{
      margin-bottom: 24px;
    }}

    .script-bar {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }}

    .script-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 14px;
    }}

    .script-grid.single {{
      grid-template-columns: 1fr;
    }}

    .script-box {{
      background: var(--surface-subtle);
      border-radius: var(--radius-md);
      padding: 16px 18px;
      border: 1px solid var(--border);
    }}

    .script-box-label {{
      font-size: 11px;
      font-weight: 600;
      color: var(--ink-muted);
      margin-bottom: 8px;
      display: flex;
      align-items: center;
      justify-content: space-between;
    }}

    .script-body {{
      margin: 0;
      font-size: 14px;
      line-height: 1.85;
      color: var(--ink);
      white-space: pre-wrap;
      word-break: break-word;
    }}

    /* Editorial Breakdown Grid */
    .breakdown-heading {{
      font-size: 13px;
      font-weight: 700;
      color: var(--ink);
      margin: 0 0 12px;
      padding-top: 18px;
      border-top: 1px solid var(--border);
    }}

    .breakdown-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 16px 24px;
    }}

    .breakdown-item {{
      padding-bottom: 14px;
      border-bottom: 1px solid var(--border);
    }}

    .breakdown-item.full {{
      grid-column: 1 / -1;
    }}

    .breakdown-item:last-child {{
      border-bottom: none;
      padding-bottom: 0;
    }}

    .bd-label {{
      font-size: 12px;
      font-weight: 600;
      color: var(--ink-muted);
      margin-bottom: 5px;
      display: flex;
      align-items: center;
      gap: 6px;
    }}

    .bd-val {{
      font-size: 13.5px;
      line-height: 1.7;
      color: var(--ink);
    }}

    .bd-val.cta-mono {{
      font-family: var(--font-mono);
      font-size: 13px;
      background: var(--surface-subtle);
      padding: 10px 12px;
      border-radius: 8px;
    }}

    /* Tab 2: Inspiration Composer */
    .composer-dock {{
      position: sticky;
      top: 72px;
      z-index: 20;
      background: color-mix(in srgb, var(--surface) 92%, transparent);
      backdrop-filter: blur(14px);
      -webkit-backdrop-filter: blur(14px);
      border: 1px solid var(--border-strong);
      border-radius: var(--radius-lg);
      padding: 16px 20px;
      margin-bottom: 20px;
      box-shadow: var(--shadow-md);
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 16px;
      flex-wrap: wrap;
    }}

    .composer-info {{
      flex: 1;
      min-width: 240px;
    }}

    .composer-title {{
      font-size: 14px;
      font-weight: 700;
      margin-bottom: 6px;
    }}

    .chip-row {{
      display: flex;
      align-items: center;
      gap: 6px;
      flex-wrap: wrap;
    }}

    .combo-chip {{
      display: inline-flex;
      align-items: center;
      gap: 6px;
      padding: 4px 10px;
      border-radius: 99px;
      background: var(--accent-soft);
      color: var(--accent);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
    }}

    .combo-chip:hover {{
      background: var(--accent);
      color: #ffffff;
    }}

    .recipe-tools, .recipe-foot {{ display:flex; align-items:center; flex-wrap:wrap; gap:10px; margin-bottom:20px }}
    #recipe-themes[hidden] {{ display:none }}
    #recipe-themes .btn {{ padding:5px 10px; font-size:12px; border-radius:16px }}
    #recipe-themes [aria-pressed="true"] {{ color:var(--accent); background:var(--accent-soft); border-color:var(--accent) }}
    .recipe-tools input {{ flex:1 1 240px; padding:0 12px; min-width:0 }}
    .recipe-foot {{ margin:auto 0 0; padding-top:10px; border-top:1px solid var(--border); justify-content:space-between; color:var(--ink-muted); font-size:12px }}
    .recipe-link {{ background:none; border:0; font:inherit; color:var(--accent); cursor:pointer; padding:4px }}
    .recipe-more {{ display:block; margin:12px auto }}
    .insp-grid .insp-card {{ display:flex; flex-direction:column; overflow-wrap:anywhere; min-width:0 }}
    .insp-card .insp-name {{ margin-bottom:8px; line-height:1.55 }}
    .insp-card .insp-check {{ padding:0; cursor:pointer; background:transparent }}
    .insp-card .insp-ex {{ margin-bottom:14px }}
    .combo-chip {{ max-width:100%; overflow-wrap:anywhere }}
    @media(max-width:640px) {{
      #tab-inspirations .composer-dock {{ position:static; padding:12px }}
      #tab-inspirations .composer-info {{ min-width:0; flex-basis:100% }}
      #tab-inspirations .insp-grid {{ grid-template-columns:minmax(0,1fr) }}
    }}
    .insp-section {{
      margin-bottom: 24px;
    }}

    .insp-head {{
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 12px;
      margin-bottom: 12px;
      padding-bottom: 8px;
      border-bottom: 1px solid var(--border);
      flex-wrap: wrap;
    }}

    .insp-head h2 {{
      margin: 0;
      font-size: 15px;
      font-weight: 700;
    }}

    .insp-head span {{
      font-size: 12px;
      color: var(--ink-muted);
    }}

    .insp-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
      gap: 12px;
    }}

    .insp-card {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      padding: 15px 16px;
      cursor: pointer;
      transition: all 0.15s ease;
      box-shadow: var(--shadow-sm);
    }}

    .insp-card:hover {{
      border-color: var(--border-strong);
      transform: translateY(-1px);
    }}

    .insp-card.checked {{
      background: var(--surface-active);
      border-color: var(--accent);
      box-shadow: 0 0 0 1px var(--accent-ring);
    }}

    .insp-top {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 8px;
      margin-bottom: 8px;
    }}

    .insp-name-wrap {{
      display: flex;
      align-items: center;
      gap: 8px;
    }}

    .insp-check {{
      width: 16px;
      height: 16px;
      border-radius: 5px;
      border: 1.5px solid var(--border-strong);
      display: grid;
      place-items: center;
      font-size: 11px;
      color: #fff;
      flex-shrink: 0;
      transition: all 0.14s ease;
    }}

    .insp-card.checked .insp-check {{
      background: var(--accent);
      border-color: var(--accent);
    }}

    .insp-name {{
      font-size: 14px;
      font-weight: 600;
    }}

    .insp-stat {{
      font-family: var(--font-mono);
      font-size: 11px;
      color: var(--ink-muted);
      white-space: nowrap;
    }}

    .insp-ex {{
      font-size: 13px;
      color: var(--ink);
      line-height: 1.6;
      margin-bottom: 6px;
    }}

    .insp-tip {{
      font-size: 12px;
      color: var(--ink-muted);
      line-height: 1.5;
    }}

    /* Tab 3: Preferences Rulebook */
    .prefs-grid {{
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 20px;
    }}

    .pref-col {{
      background: var(--surface);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      padding: 22px 24px;
      box-shadow: var(--shadow-sm);
    }}

    .pref-header {{
      display: flex;
      align-items: center;
      justify-content: space-between;
      padding-bottom: 14px;
      margin-bottom: 14px;
      border-bottom: 1px solid var(--border);
    }}

    .pref-title {{
      margin: 0;
      font-size: 15px;
      font-weight: 700;
      display: flex;
      align-items: center;
      gap: 8px;
    }}

    .dot {{
      width: 8px;
      height: 8px;
      border-radius: 50%;
    }}

    .dot-ok {{ background: var(--success); }}
    .dot-no {{ background: var(--danger); }}

    .pref-list {{
      list-style: none;
      margin: 0;
      padding: 0;
    }}

    .pref-list li {{
      display: flex;
      gap: 12px;
      padding: 12px 0;
      border-bottom: 1px solid var(--border);
      font-size: 13.5px;
      line-height: 1.65;
    }}

    .pref-list li:last-child {{
      border-bottom: none;
      padding-bottom: 0;
    }}

    .pref-num {{
      font-family: var(--font-mono);
      font-size: 12px;
      font-weight: 600;
      color: var(--ink-muted);
      width: 24px;
      flex-shrink: 0;
      padding-top: 2px;
    }}

    .hidden {{
      display: none !important;
    }}

    .empty-state {{
      padding: 48px 20px;
      text-align: center;
      color: var(--ink-muted);
      background: var(--surface);
      border: 1px dashed var(--border-strong);
      border-radius: var(--radius-md);
    }}

    /* Toast */
    .toast {{
      position: fixed;
      bottom: 24px;
      right: 24px;
      z-index: 60;
      padding: 10px 16px;
      border-radius: 10px;
      background: var(--ink);
      color: var(--bg);
      font-size: 13px;
      font-weight: 500;
      box-shadow: var(--shadow-md);
      opacity: 0;
      transform: translateY(8px);
      pointer-events: none;
      transition: all 0.2s ease;
    }}

    .toast.show {{
      opacity: 1;
      transform: translateY(0);
    }}

    /* Responsive Breakpoints */
    @media (max-width: 1080px) {{
      .workspace {{
        grid-template-columns: 1fr;
      }}
      .feed-pane {{
        position: static;
        height: auto;
        padding-right: 0;
      }}
      .detail-pane {{
        position: static;
        height: auto;
        padding: 20px;
      }}
      .workspace.mobile-reading .feed-pane {{
        display: none;
      }}
      .workspace:not(.mobile-reading) .detail-pane {{
        display: none;
      }}
      .btn.mobile-back {{
        display: inline-flex;
      }}
      .script-grid {{
        grid-template-columns: 1fr;
      }}
      .prefs-grid {{
        grid-template-columns: 1fr;
      }}
    }}

    @media (max-width: 640px) {{
      .topbar-inner, .shell {{
        padding-left: 14px;
        padding-right: 14px;
      }}
      .breakdown-grid {{
        grid-template-columns: 1fr;
      }}
      .metrics-items {{
        gap: 16px;
      }}
    }}
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <div class="brand">
        <div class="brand-mark">TK</div>
        <div class="brand-text">
          <h1>TikTok 爆款脚本研究台</h1>
          <div class="brand-sub">美区带货多模态拆解 · H/S/R/C 配方库</div>
        </div>
      </div>

      <div class="nav-group">
        <nav class="segmented" role="tablist">
          <button data-tab="new" class="tab-btn active">最新采集 <span class="tab-count">{new_count}</span></button>
          <button data-tab="videos" class="tab-btn">爆款脚本库 <span class="tab-count">{len(videos_js)}</span></button>
          <button data-tab="inspirations" class="tab-btn">灵感配方台</button>
          <button data-tab="prefs" class="tab-btn">审美偏好库 <span class="tab-count">{len(prefs_js)}</span></button>
        </nav>
        <button id="theme-toggle" class="theme-btn" title="切换浅色/深色主题" aria-label="切换浅色/深色主题">◐</button>
      </div>
    </div>
  </header>

  <main class="shell">
    {new_gallery}
    <section class="metrics-strip hidden" aria-label="核心统计">
      <div class="metrics-items">
        <div class="metric">
          <span class="metric-label">覆盖类目</span>
          <span class="metric-val">{len(cats)}</span>
        </div>
        <div class="metric">
          <span class="metric-label">已拆解脚本</span>
          <span class="metric-val">{len(videos_js)}</span>
        </div>
        <div class="metric">
          <span class="metric-label">追踪总销量</span>
          <span class="metric-val">{total_sales:,}</span>
        </div>
        <div class="metric">
          <span class="metric-label">最新拆解榜单</span>
          <span class="metric-val" style="color:var(--accent)">{latest_batch} <span style="font-size:12px;font-weight:500;">(+{latest_batch_count})</span></span>
        </div>
        <div class="metric">
          <span class="metric-label">已压缩归档</span>
          <span class="metric-val">{total_archived}</span>
        </div>
      </div>
      <div class="archive-meter">
        <span>每 3 天检查归档</span>

        <span class="mono" style="font-weight:600;color:var(--ink)">保留现有播放画质</span>
      </div>
    </section>

    <!-- TAB 1: VIDEOS -->
    <section id="tab-videos" class="hidden">
      <div class="toolbar">
        <div class="toolbar-row">
          <div class="search-box">
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><circle cx="11" cy="11" r="8"/><path d="m21 21-4.3-4.3"/></svg>
            <input id="search-input" class="search-input" type="text" placeholder="搜索商品名、Hook、日期 (如2026-12-10)、编号 (H2/S3)..." />
            <span class="kbd-hint">/</span>
          </div>
          <select id="date-filter" class="control-select" aria-label="榜单日期筛选">
            <option value="all">全部榜单日期</option>
{date_options}
          </select>
          <select id="attr-filter" class="control-select" aria-label="归因筛选">
            <option value="all">全部归因</option>
            <option value="balanced">双轮驱动</option>
            <option value="visual_driven">画面驱动</option>
            <option value="script_driven">脚本驱动</option>
          </select>
          <select id="sort-filter" class="control-select" aria-label="排序方式">
            <option value="date_desc">按最新榜单优先</option>
            <option value="sales_desc">按总销量降序</option>
            <option value="plays_desc">按播放降序</option>
            <option value="dur_asc">按时长从短到长</option>
          </select>
          <label class="toggle-pill">
            <input id="hide-dups" type="checkbox" checked />
            <span>隐藏矩阵复用</span>
          </label>
        </div>

        <div class="toolbar-row">
          <div id="cat-pills" class="cat-pills"></div>
          <span id="filtered-count" class="result-meta mono"></span>
        </div>
      </div>

      <div id="workspace" class="workspace">
        <div id="video-list" class="feed-pane"></div>
        <article id="video-detail-pane" class="detail-pane">
          <button onclick="closeMobileDetail()" class="btn mobile-back">← 返回脚本列表</button>
          <div id="video-detail"></div>
        </article>
      </div>
    </section>

    <!-- TAB 2: INSPIRATIONS -->
    <section id="tab-inspirations" class="hidden">
      <div class="composer-dock">
        <div class="composer-info">
          <div class="composer-title">脚本灵感配方组合</div>
          <div id="combo-preview" class="chip-row"></div>
        </div>
        <div style="display:flex;gap:8px;">
          <button onclick="clearCombo()" class="btn">清空</button>
          <button onclick="copyComboPrompt()" class="btn btn-primary">一键复制创作指令</button>
        </div>
      </div>
      <div class="recipe-tools">
        <input id="recipe-search" class="search-input" type="search" placeholder="搜类型、商品、编号或日期" aria-label="搜索配方"/>
        <select id="recipe-group" class="control-select" aria-label="配方环节">
          <option value="">全部环节</option><option value="hook">开头</option><option value="selling">卖点</option><option value="rhythm">节奏</option><option value="cta">收尾</option>
        </select>
        <select id="recipe-mode" class="control-select" aria-label="配方来源">
          <option value="all">全部类型</option><option value="new">本批新增</option><option value="classic">原版配方</option>
        </select>
      </div>
      <div id="recipe-themes" class="recipe-tools" aria-label="常见手法"></div>
      <div id="inspiration-sections"></div>
    </section>

    <!-- TAB 3: PREFERENCES -->
    <section id="tab-prefs" class="hidden prefs-grid"></section>
  </main>

  <div id="toast" class="toast">已复制到剪贴板</div>

  <script>
    const VIDEOS = {videos_json};
    const PREFS = {json.dumps(prefs_js, ensure_ascii=False)};
    const CATS = {json.dumps(cats, ensure_ascii=False)};
    const LATEST_BATCH = {json.dumps(latest_batch, ensure_ascii=False)};
    const byId = Object.fromEntries(VIDEOS.map(v => [v.id, v]));
    const ATTR_LABEL = {{ balanced: "双轮驱动", visual_driven: "画面驱动", script_driven: "脚本驱动" }};
    const ATTR_CLASS = {{ balanced: "badge-bal", visual_driven: "badge-vis", script_driven: "badge-scr" }};

    let activeCat = "all";
    let selectedId = "";
    let scriptView = "both";

    // Theme init
    const savedTheme = localStorage.getItem("tk_dash_theme");
    const prefersDark = window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches;
    document.documentElement.setAttribute("data-theme", savedTheme || (prefersDark ? "dark" : "light"));
    document.getElementById("theme-toggle").addEventListener("click", () => {{
      const cur = document.documentElement.getAttribute("data-theme");
      const next = cur === "dark" ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      localStorage.setItem("tk_dash_theme", next);
    }});

    // Keyboard '/' to focus search
    document.addEventListener("keydown", (e) => {{
      if (e.key === "/" && document.activeElement.tagName !== "INPUT") {{
        e.preventDefault();
        document.getElementById("search-input").focus();
      }}
    }});

    function esc(s) {{
      return String(s || "").replace(/[&<>"']/g, c => ({{ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }}[c]));
    }}

    function fmtNum(n) {{
      if (n >= 1000000) return (n / 1000000).toFixed(1) + "M";
      if (n >= 1000) return (n / 1000).toFixed(1) + "K";
      return String(n);
    }}

    function shortDate(d) {{
      return d && d.length >= 10 ? d.slice(5) : (d || "");
    }}

    function showToast(msg) {{
      const t = document.getElementById("toast");
      t.textContent = msg || "已复制到剪贴板";
      t.classList.add("show");
      clearTimeout(window.__toastTimer);
      window.__toastTimer = setTimeout(() => t.classList.remove("show"), 1800);
    }}

    function copyText(text, msg) {{
      navigator.clipboard.writeText(text).then(() => showToast(msg || "已复制到剪贴板"));
    }}

    function renderCatPills() {{
      const hideDups = document.getElementById("hide-dups").checked;
      const dateVal = document.getElementById("date-filter").value;
      const base = VIDEOS.filter(v => {{
        if (hideDups && v.dup) return false;
        if (dateVal !== "all" && v.batchDate !== dateVal) return false;
        return true;
      }});
      const counts = {{}};
      base.forEach(v => {{ counts[v.cat] = (counts[v.cat] || 0) + 1; }});

      const pills = [
        `<button class="cat-pill ${{activeCat === 'all' ? 'active' : ''}}" onclick="setCat('all')">全部 <span class="pill-n">${{base.length}}</span></button>`
      ];
      CATS.forEach(c => {{
        const n = counts[c] || 0;
        pills.push(`<button class="cat-pill ${{activeCat === c ? 'active' : ''}}" onclick="setCat('${{esc(c)}}')">${{esc(c)}} <span class="pill-n">${{n}}</span></button>`);
      }});
      document.getElementById("cat-pills").innerHTML = pills.join("");
    }}

    window.setCat = (c) => {{
      activeCat = c;
      renderCatPills();
      renderVideoList();
    }};

    function getFilteredVideos() {{
      const q = document.getElementById("search-input").value.trim().toLowerCase();
      const dateVal = document.getElementById("date-filter").value;
      const attr = document.getElementById("attr-filter").value;
      const sort = document.getElementById("sort-filter").value;
      const hideDups = document.getElementById("hide-dups").checked;

      const list = VIDEOS.filter(v => {{
        if (hideDups && v.dup) return false;
        if (dateVal !== "all" && v.batchDate !== dateVal) return false;
        if (activeCat !== "all" && v.cat !== activeCat) return false;
        if (attr !== "all" && v.attr !== attr) return false;
        if (q) {{
          const hay = `${{v.title}} ${{v.hookType}} ${{v.hCode}} ${{v.sCode}} ${{v.rCode}} ${{v.cCode}} ${{v.zh}} ${{v.en}} ${{v.formula}} ${{v.cat}} ${{v.archive}} ${{v.batchDate}} ${{v.seenDate}}`.toLowerCase();
          const codes = [v.hCode,v.sCode,v.rCode,v.cCode,...Object.values(v.recipeCodes||{{}})].join("+").toLowerCase().split("+");
          if (/^[hsrc][0-9]+$/.test(q) ? !codes.includes(q) : !hay.includes(q)) return false;
        }}
        return true;
      }});

      if (sort === "date_desc") {{
        list.sort((a, b) => (b.batchDate || "").localeCompare(a.batchDate || "") || (b.sales - a.sales));
      }} else if (sort === "plays_desc") {{
        list.sort((a, b) => b.plays - a.plays);
      }} else if (sort === "dur_asc") {{
        list.sort((a, b) => (a.dur || 999) - (b.dur || 999));
      }} else {{
        list.sort((a, b) => b.sales - a.sales);
      }}
      return list;
    }}

    function renderVideoList() {{
      const list = getFilteredVideos();
      document.getElementById("filtered-count").textContent = `${{list.length}} / ${{VIDEOS.length}} 条`;
      const container = document.getElementById("video-list");

      if (!list.length) {{
        container.innerHTML = `<div class="empty-state">没有匹配条件的爆款脚本，试试切换日期、类目或清空关键词</div>`;
        document.getElementById("video-detail").innerHTML = `<div class="empty-state" style="border:none;">左侧暂无可预览脚本</div>`;
        return;
      }}

      if (!list.some(v => v.id === selectedId)) {{
        selectedId = list[0].id;
      }}

      container.innerHTML = list.map(v => {{
        const isSel = v.id === selectedId;
        const isNew = v.batchDate && v.batchDate === LATEST_BATCH;
        const dateBadge = isNew
          ? `<span class="badge badge-code">${{esc(shortDate(v.batchDate))}} 新</span>`
          : (v.batchDate ? `<span class="badge badge-cat mono">${{esc(shortDate(v.batchDate))}}</span>` : '');
        return `
          <div onclick="selectVideo('${{v.id}}')" class="video-card ${{isSel ? 'selected' : ''}}">
            <div class="card-top">
              <div class="badges">
                ${{dateBadge}}
                <span class="badge badge-cat">${{esc(v.cat)}}</span>
                <span class="badge ${{ATTR_CLASS[v.attr] || 'badge-bal'}}">${{ATTR_LABEL[v.attr] || v.attr}}</span>
                ${{v.dup ? '<span class="badge badge-dup">矩阵复用</span>' : ''}}
              </div>
              <div class="sales-tag">${{v.sales.toLocaleString()}}<span>单</span></div>
            </div>
            <h3 class="card-title">${{esc(v.title)}}</h3>
            <div class="card-hook"><span class="badge badge-code" style="margin-right:6px;">${{esc(v.recipeCodes?.hook || v.hCode)}}</span>${{esc(v.hookType)}}</div>
            ${{v.zh ? `<div class="card-opening">${{esc(v.zh)}}</div>` : ''}}
            <div class="card-foot mono">
              <span>播放 ${{fmtNum(v.plays)}}</span>
              <span>时长 ${{v.dur}}s</span>
              <span class="codes-mini">${{esc(v.recipeCodes?.selling || v.sCode)}} · ${{esc(v.recipeCodes?.rhythm || v.rCode)}} · ${{esc(v.recipeCodes?.cta || v.cCode)}}</span>
            </div>
          </div>
        `;
      }}).join("");

      renderVideoDetail();
    }}

    function renderVideoDetail() {{
      const v = byId[selectedId];
      if (!v) return;
      const isSingle = scriptView !== "both";
      const isNew = v.batchDate && v.batchDate === LATEST_BATCH;
      document.getElementById("video-detail").innerHTML = `
        <div class="detail-header">
          <div style="min-width:0;flex:1;">
            <div class="badges">
              ${{isNew ? `<span class="badge badge-code">最新榜单 · ${{esc(v.batchDate)}}</span>` : (v.batchDate ? `<span class="badge badge-cat mono">榜单 ${{esc(v.batchDate)}}</span>` : '')}}
              <span class="badge badge-cat">${{esc(v.cat)}}</span>
              <span class="badge ${{ATTR_CLASS[v.attr] || 'badge-bal'}}">${{ATTR_LABEL[v.attr] || v.attr}}</span>
              <span class="badge badge-code">${{esc(Object.values(v.recipeCodes||{{}}).join(" · "))}}</span>
            </div>
            <h2 class="detail-title">${{esc(v.title)}}</h2>
            <div class="detail-meta mono">
              <span>销量 <strong style="color:var(--ink)">${{v.sales.toLocaleString()}}</strong></span>
              <span>播放 <strong style="color:var(--ink)">${{fmtNum(v.plays)}}</strong></span>
              <span>时长 <strong style="color:var(--ink)">${{v.dur}}s</strong></span>
              ${{v.entered ? `<span>拆解入库 <strong style="color:var(--ink)">${{esc(v.entered)}}</strong></span>` : ''}}
              <span>归档 ${{esc(v.archive)}}</span>
            </div>
          </div>
          <div class="detail-actions">
            ${{v.url ? `<a href="${{esc(v.url)}}" target="_blank" rel="noopener" class="btn btn-primary">TikTok 原视频 ↗</a>` : ''}}
          </div>
        </div>

        <div class="formula-callout">
          <div class="section-eyebrow">可跨品类复用公式</div>
          <div class="formula-text">${{esc(v.formula)}}</div>
        </div>

        <div class="script-section">
          <div class="script-bar">
            <div class="segmented">
              <button onclick="setScriptView('both')" class="tab-btn ${{scriptView==='both'?'active':''}}">双语对照</button>
              <button onclick="setScriptView('zh')" class="tab-btn ${{scriptView==='zh'?'active':''}}">仅中文</button>
              <button onclick="setScriptView('en')" class="tab-btn ${{scriptView==='en'?'active':''}}">仅原文</button>
            </div>
            <div style="display:flex;gap:6px;">
              <button onclick="copyText(byId['${{v.id}}'].zh, '已复制中文脚本')" class="btn btn-ghost">复制中文</button>
              <button onclick="copyText(byId['${{v.id}}'].en, '已复制原文脚本')" class="btn btn-ghost">复制原文</button>
            </div>
          </div>

          <p style="font-size:12px;color:var(--ink-secondary);margin:8px 0">原声转写可能有误。产品参数、安全说法、价格与优惠来自达人口述，使用前请核实。</p>
          <div class="script-grid ${{isSingle ? 'single' : ''}}">
            ${{scriptView !== 'en' ? `
              <div class="script-box">
                <div class="script-box-label"><span>${{v.en ? '中文译文' : '画面脚本'}}</span><span class="mono">ZH</span></div>
                <p class="script-body">${{esc(v.zh)}}</p>
              </div>
            ` : ''}}
            ${{scriptView !== 'zh' ? `
              <div class="script-box">
                <div class="script-box-label"><span>原声自动转写</span><span class="mono">原文</span></div>
                <p class="script-body">${{esc(v.en || '未识别到口播，请看画面拆解')}}</p>
              </div>
            ` : ''}}
          </div>
        </div>

        <h3 class="breakdown-heading">多模态拆解详情</h3>
        <div class="breakdown-grid">
          <div class="breakdown-item full">
            <div class="bd-label">爆款归因（画面 vs 脚本）</div>
            <div class="bd-val">${{esc(v.reason)}}</div>
          </div>
          <div class="breakdown-item">
            <div class="bd-label">开场钩子 <span class="badge badge-code">${{esc(v.recipeCodes?.hook || v.hCode)}}</span></div>
            <div class="bd-val">${{esc(v.hookType)}}<p style="margin-top:6px;overflow-wrap:anywhere">${{esc(v.hook)}}</p></div>
          </div>
          <div class="breakdown-item">
            <div class="bd-label">核心痛点</div>
            <div class="bd-val">${{esc(v.pain)}}</div>
          </div>
          <div class="breakdown-item">
            <div class="bd-label">卖点呈现方式 <span class="badge badge-code">${{esc(v.recipeCodes?.selling || v.sCode)}}</span></div>
            <div class="bd-val">${{esc(v.selling)}}</div>
          </div>
          <div class="breakdown-item">
            <div class="bd-label">情绪节奏 <span class="badge badge-code">${{esc(v.recipeCodes?.rhythm || v.rCode)}}</span></div>
            <div class="bd-val">${{esc(v.rhythm)}}</div>
          </div>
          <div class="breakdown-item full">
            <div class="bd-label">画面核心总结</div>
            <div class="bd-val">${{esc(v.visual)}}</div>
          </div>
          <div class="breakdown-item full">
            <div class="bd-label">CTA 引导话术 <span class="badge badge-code">${{esc(v.recipeCodes?.cta || v.cCode)}}</span></div>
            <div class="bd-val cta-mono">${{esc(v.cta)}}</div>
          </div>
        </div>
      `;
    }}

    window.showBreakdown = (id) => {{
      const v = byId[id];
      if (!v) return;
      document.getElementById("clipDialog").close();
      document.querySelector('[data-tab="videos"]').click();
      activeCat = "all";
      document.getElementById("search-input").value = "";
      document.getElementById("date-filter").value = v.batchDate;
      document.getElementById("attr-filter").value = "all";
      scriptView = "both";
      renderCatPills();
      window.selectVideo(id);
      document.getElementById("video-detail-pane").scrollTop = 0;
      document.querySelector(".video-card.selected")?.scrollIntoView({{block:"nearest"}});
    }};
    window.selectVideo = (id) => {{
      selectedId = id;
      renderVideoList();
      if (window.innerWidth <= 1080) {{
        document.getElementById("workspace").classList.add("mobile-reading");
        window.scrollTo({{ top: 0, behavior: "smooth" }});
      }}
    }};

    window.closeMobileDetail = () => {{
      document.getElementById("workspace").classList.remove("mobile-reading");
    }};

    window.setScriptView = (mode) => {{
      scriptView = mode;
      renderVideoDetail();
    }};

    // Tab 2: Inspirations
    const INSPIRATIONS = [
      {{
        key: "hook", title: "一、前 3 秒 Hook 类型", desc: "按入库爆款归类，点击勾选组合",
        items: [
          {{ code: "H1", name: "泛人群送礼痛点提问", example: "“你身边有没有那种特别难挑礼物的男生或亲友？”", tip: "只限性别不限垂类，拿最大送礼流量池" }},
          {{ code: "H2", name: "低价生活锚点 + 外观错觉反转", example: "“花一个汉堡的钱搞定礼物。这看起来像充电线/魔方，其实是……”", tip: "日常小额锚定低价+外观反差抓好奇心" }},
          {{ code: "H3", name: "猎奇视觉钩子 + 行业秘密话术", example: "“修车师傅/工程师永远不会告诉你的小窍门，看完你就懂了。”", tip: "配强反常识前3秒画面，极高停留率" }},
          {{ code: "H4", name: "扎气球 / 阶梯降价同理心逼单", example: "“之前30刀你没买我理解，降到20刀没买我也理解，但现在清仓价！”", tip: "先替用户找理由消除防备，再制造价格落差" }},
          {{ code: "H5", name: "权威建议 + 高频职业痛点直切", example: "“不管你有多少钱都建议每位司机备一个，跑送货简直是救星。”", tip: "借高频职业人群建立一秒信任" }},
          {{ code: "H6", name: "2人真实生活冲突情景剧", example: "“帮我拿一下扳手！干嘛不放这儿？放这儿会滑掉下来啊！”", tip: "0广告感，26秒日常拌嘴引入痛点" }},
          {{ code: "H7", name: "情绪化商家 3 步清仓逼单", example: "“我都降价了你还没买，给了包邮你还嫌贵，那现在5折包邮呢！”", tip: "委屈反问式强互动，配合满排现货拉捡漏欲" }},
          {{ code: "H8", name: "反推销高价假设反转", example: "“如果这东西卖20美元我肯定划走，但现在……”", tip: "站到用户一边破防备，再反转推产品" }},
          {{ code: "H9", name: "直切生活痛点 / 强对比演示开场", example: "直接拍痛点翻车现场或一秒前后对比效果", tip: "适合家居/厨房/家电/清洁等强视觉效果品" }}
        ]
      }},
      {{
        key: "selling", title: "二、卖点呈现方式", desc: "拒绝念说明书，让观众一秒听懂好用在哪",
        items: [
          {{ code: "S1", name: "自用复购背书 + 生活场景穷举", example: "“家里已经有一个天天用，这次又买一个。平时喜欢A/B/C一定会常用。”", tip: "打消品质顾虑与吃灰顾虑" }},
          {{ code: "S2", name: "极端视觉证明（一秒看懂硬实力）", example: "垂直车门吸刹车盘；水下/深孔实拍钓出真螺丝", tip: "比口播念10遍参数管用100倍" }},
          {{ code: "S3", name: "1980 → 2000 → 2026 三代演进对比", example: "老款痛点 → 过渡款痛点 → 新款一次解决双痛点", tip: "自带时代升级降维打击感" }},
          {{ code: "S4", name: "暴击 3 类旧品踩雷痛点对比", example: "旧款1坏叶片、旧款2挡视线、旧款3留恶心残胶", tip: "痛打劣质旧方案，顺理成章换代" }},
          {{ code: "S5", name: "先抛痛点解放结果 + “因为…”带出结构", example: "“充气针也不会弄丢，因为它在机身里自带了气针收纳仓。”", tip: "泉亲测最顺滑的素人口语顺序" }},
          {{ code: "S6", name: "家人吐槽太贵 → 自然反转套装大促", example: "“肯定贵死了吧！单买贵，但我抢了多件套大促！”", tip: "幽默化解价格敏感，拉高客单价" }}
        ]
      }},
      {{
        key: "rhythm", title: "三、情绪节奏", desc: "控制 25–60 秒起承转合与听觉爽感",
        items: [
          {{ code: "R1", name: "轻松共鸣 → 干脆实用爽感 → 温暖促单", example: "前3秒温和发问 → 中段利落讲爽点 → 结尾温暖收尾", tip: "最稳常青节奏" }},
          {{ code: "R2", name: "0-3s强猎奇抓人 → 快节奏实拍打脸 → 收割", example: "强反差硬控 → 高频多场景快切 → 直推小黄车", tip: "完播率极高，适合工具/汽配/家电" }},
          {{ code: "R3", name: "阶梯降价制造落差 → 高能实拍 → 限时抢购", example: "先拉满捡漏冲动 → 再用实拍证明值回票价", tip: "大促清仓转化爆发力强" }},
          {{ code: "R4", name: "强势观点/冲突开场 → 痛点暴击 → 从众催单", example: "强观点抓人 → 吐槽旧品 → 解压演示 → 聪明人都买了", tip: "红海刚需品抢占替换需求" }},
          {{ code: "R5", name: "26秒生活拌嘴幽默反转 → 顺手安利送亲戚", example: "短平快双人对话，笑点刚落就出产品", tip: "极易触发自然流评论区互动" }}
        ]
      }},
      {{
        key: "cta", title: "四、CTA 引导话术", desc: "最后 5 秒临门一脚转化下单",
        items: [
          {{ code: "C1", name: "节日倒计时 + 趁打折送惊喜", example: "仅在有明确节日时使用", tip: "送礼季/父亲节/生日万能收尾" }},
          {{ code: "C2", name: "折扣包邮 + 活动结束前点下方链接", example: "仅在有明确促销时使用", tip: "直接干脆的促销收尾" }},
          {{ code: "C3", name: "价值对比 + 直指橙色小黄车", example: "“看到左下角那个橙色小黄车一定要点进去看看”", tip: "明确视觉动作指令，无大促也能用" }},
          {{ code: "C4", name: "聪明人早就点下单了（从众催单）", example: "“Smart people have already hit that order button.”", tip: "轻挑衅从众心理，不依赖具体折扣" }},
          {{ code: "C5", name: "卖得超快 / 怕错过后悔式紧迫感", example: "“卖得太快了，链接放左下角了趁有货赶紧看。”", tip: "轻催单，自然口播通用" }},
          {{ code: "C6", name: "通用实用收尾（无促销纯种草）", example: "“真的省心太多，有需要的点左下角直接看。”", tip: "日常非大促期默认安全收尾" }}
        ]
      }}
    ];

    // The source of truth is the final merged script library, including historical rows.
    const fields = {{hook:"hCode", selling:"sCode", rhythm:"rCode", cta:"cCode"}};
    const ordered = [...VIDEOS].sort((a,b) => (a.batchDate||"").localeCompare(b.batchDate||"") || a.id.localeCompare(b.id));
    const clean = value => String(value||"").trim().replace(/\\s+/g," ");
    const brief = (text,n) => text.length>n ? text.slice(0,n)+"…" : text;
    function recipeName(v,key) {{
      const text = clean(key==="hook" ? v.hookType : v[key]);
      if (!text) return "";
      // Optional explicit labels in free-text analysis fields can introduce any new type.
      const label = text.match(/^【([^】]+)】/);
      if (label && key!=="hook") return clean(label[1]);
      if (key==="selling") return text.split(/[。；]/)[0] || text;
      if (key!=="cta") return text;
      if (/未识别到明确的口头购买引导/.test(text)) return "画面收尾 · 无明确口头引导";
      if (/^(收尾原文|引导与收尾原文)/.test(text) || /^[a-záéíóú¿¡]/i.test(text)) {{
        const beats = clean(v.rhythm).split(/→|->|⇒/).map(clean).filter(Boolean);
        if (beats.length>1) return beats.at(-1);
      }}
      return text.split(/[。；]/)[0] || text;
    }}
    for (const section of INSPIRATIONS) {{
      const key = section.key, field = fields[key];
      const prefix = field[0].toUpperCase();
      const types = new Map();
      section.classics = section.items;
      for (const it of section.classics) {{
        it.rows = VIDEOS.filter(v=>v[field]?.split("+").includes(it.code));
        it.classic = true;
      }}
      for (const v of ordered) {{
        const name = recipeName(v,key);
        if (!name) continue;
        const token = name.normalize("NFKC").toLowerCase().replace(/\\s*([+→])\\s*/g,"$1");
        if (!types.has(token)) types.set(token,{{name, code:prefix+(section.classics.length+types.size+1),rows:[]}});
        const it = types.get(token);
        it.rows.push(v);
        (v.recipeCodes ??= {{}})[key] = it.code;
      }}
      section.dynamic = [...types.values()];
      for (const it of section.dynamic) {{
        it.rows.sort((a,b)=> (b.batchDate||"").localeCompare(a.batchDate||"") || b.sales-a.sales);
        const v = it.rows[0];
        it.first = it.rows.at(-1).batchDate;
        it.example = clean(v[key])===it.name ? v.formula : v[key];
        it.prompt = key==="cta" ? it.name+"（参考收尾 "+v.cta+"）" : it.name;
      }}
      section.dynamic.sort((a,b)=>(b.first||"").localeCompare(a.first||"") || b.rows.length-a.rows.length || b.rows[0].sales-a.rows[0].sales);
      section.items = [...section.dynamic,...section.classics];
    }}
    const recipeSearch = document.getElementById("recipe-search");
    const recipeMode = document.getElementById("recipe-mode");
    const recipeGroup = document.getElementById("recipe-group");
    // Shortcuts only. The complete catalogue is always built from the rows above.
    const techniques = "反转 反问 对比 开箱 悬念 避坑 实测 送礼 降价 对话 演示 吐槽 揭晓 误会 挑战 自检 复购 试用 特写 拆箱 揭秘 求助 夸张 叫停 提问 冲突 猎奇 双关".split(" ");
    let technique = "";
    function filterTechnique(word) {{
      technique = technique===word ? "" : word;
      resetRecipes();
    }}
    const limits = {{}};
    function resetRecipes() {{
      for (const section of INSPIRATIONS) limits[section.key]=6;
      renderInspirations();
    }}
    recipeSearch.addEventListener("input",()=>{{ technique=""; resetRecipes(); }});
    recipeGroup.addEventListener("change",()=>{{ technique=""; resetRecipes(); }});
    recipeMode.addEventListener("change",()=>{{ technique=""; resetRecipes(); }});
    function expandRecipes(key) {{
      limits[key] = (limits[key]||6)+18;
      renderInspirations();
    }}
    function recipeSource(code) {{
      document.querySelector('[data-tab="videos"]').click();
      activeCat = "all";
      document.getElementById("search-input").value = code;
      document.getElementById("date-filter").value = "all";
      document.getElementById("attr-filter").value = "all";
      document.getElementById("hide-dups").checked = false;
      scriptView = "both";
      renderCatPills();
      window.selectVideo(itemByCode[code].rows[0].id);
      document.getElementById("video-detail-pane").scrollTop = 0;
      document.querySelector(".video-card.selected")?.scrollIntoView({{block:"nearest"}});
    }}
    const selectedCodes = new Set();
    const itemByCode = Object.fromEntries(INSPIRATIONS.flatMap(s => s.items.map(i => [i.code, i])));

    window.toggleInspiration = (code) => {{
      if (selectedCodes.has(code)) selectedCodes.delete(code);
      else selectedCodes.add(code);
      renderInspirations();
    }};

    window.clearCombo = () => {{
      selectedCodes.clear();
      renderInspirations();
    }};

    function getComboSummaryText() {{
      const parts = [];
      INSPIRATIONS.forEach(sec => {{
        const picked = sec.items.filter(it => selectedCodes.has(it.code));
        if (picked.length) parts.push(`${{sec.title.replace(/^[一二三四]、/, '')}}：${{picked.map(p => `[${{p.code}} ${{p.prompt || p.name}}]`).join(' + ')}}`);
      }});
      return parts.join("；");
    }}

    window.copyComboPrompt = () => {{
      const summary = getComboSummaryText();
      if (!summary) {{ showToast("请先勾选至少 1 个灵感模块"); return; }}
      copyText(
        `请按以下脚本灵感组合为我写美区带货脚本（严格遵守 dabao-quan-standards，中英直译对照+一键复制块，零破折号）：\\n${{summary}}\\n产品信息：【在这里贴你的产品信息】`,
        "已复制组合创作指令"
      );
    }};

    function renderInspirations() {{
      const previewEl = document.getElementById("combo-preview");
      if (selectedCodes.size === 0) {{
        previewEl.innerHTML = `<span style="font-size:12px;color:var(--ink-muted);">点击下方卡片勾选 H / S / R / C 模块，即可一键生成带货脚本指令</span>`;
      }} else {{
        previewEl.innerHTML = [...selectedCodes].map(code => {{
          const it = itemByCode[code];
          return `<span class="combo-chip" onclick="toggleInspiration('${{code}}')">${{code}} · ${{esc(brief(it?.name || '',22))}} ×</span>`;
        }}).join("");
      }}

      const q = recipeSearch.value.trim().toLowerCase();
      const mode = recipeMode.value;
      const names = INSPIRATIONS.filter(s=>!recipeGroup.value||s.key===recipeGroup.value)
        .flatMap(s=>s.dynamic.filter(it=>mode!=="new"||it.first===LATEST_BATCH).map(it=>it.name));
      const common = techniques.map(word=>[word,names.filter(name=>name.includes(word)).length])
        .filter(pair=>pair[1]).sort((a,b)=>b[1]-a[1]).slice(0,8);
      const themes = document.getElementById("recipe-themes");
      themes.hidden = mode==="classic" || !common.length;
      themes.innerHTML = common.map(([word,n])=>`<button class="btn" aria-pressed="${{word===technique}}" onclick="filterTechnique('${{word}}')">${{word}} · ${{n}}</button>`).join("");
      document.getElementById("inspiration-sections").innerHTML = INSPIRATIONS.map(sec => {{
        if (recipeGroup.value && recipeGroup.value!==sec.key) return "";
        const items = (mode==="classic"?sec.classics:sec.dynamic).filter(it=>
          (!technique || it.name.includes(technique)) &&
          (mode!=="new" || it.first===LATEST_BATCH) &&
          (!q || (/^[hsrc][0-9]+$/.test(q) ? it.code.toLowerCase()===q : it.name.toLowerCase().includes(q) ||
            it.rows.some(v=>[v.cat,v.title,v.batchDate,v[sec.key],v.formula].join(" ").toLowerCase().includes(q)))));
        if (!items.length) return "";
        const limit = mode==="classic" ? items.length : limits[sec.key]||6;
        return `<div class="insp-section">
          <div class="insp-head"><h2>${{sec.title}} · ${{items.length}}</h2><span>${{mode==="classic"?"原版配方":"创意变体 · 按首次入库日期排序"}}</span></div>
          <div class="insp-grid">${{items.slice(0,limit).map(it=>{{
            const checked = selectedCodes.has(it.code);
            const v=it.rows[0];
            const sales=it.rows.reduce((n,r)=>n+r.sales,0);
            return `<div class="insp-card ${{checked?"checked":""}}" onclick="toggleInspiration('${{it.code}}')">
              <div class="insp-top"><div class="insp-name-wrap">
                <button type="button" class="insp-check" aria-label="选择 ${{it.code}}" aria-pressed="${{checked}}">${{checked?"✓":""}}</button>
                <span class="badge badge-code">${{it.code}}</span>
                ${{it.first && it.first===LATEST_BATCH?'<span class="badge badge-code">新</span>':""}}
              </div><span class="insp-stat">${{it.rows.length}} 条 · ${{sales.toLocaleString()}} 单</span></div>
              <div class="insp-name">${{esc(it.name)}}</div>
              <div class="insp-ex">${{esc(it.example)}}</div>
              ${{it.tip?`<div class="insp-tip">${{esc(it.tip)}}</div>`:""}}
              ${{v?`<div class="recipe-foot"><span>${{esc(v.cat)}} · ${{esc(v.batchDate)}}</span><button class="recipe-link" onclick="event.stopPropagation();recipeSource('${{it.code}}')">查看脚本 ↗</button></div>`:""}}
            </div>`;
          }}).join("")}}</div>
          ${{items.length>limit?`<button class="btn recipe-more" onclick="expandRecipes('${{sec.key}}')">展开更多 · 还有 ${{items.length-limit}} 项</button>`:""}}
        </div>`;
      }}).join("") || '<div class="empty-state">没有匹配的配方，试试其他关键词或切换到全部类型。</div>';
    }}
    function renderPrefs() {{
      const prefers = PREFS.filter(p => p.type === "prefer");
      const avoids = PREFS.filter(p => p.type === "avoid");
      document.getElementById("tab-prefs").innerHTML = `
        <div class="pref-col">
          <div class="pref-header">
            <h2 class="pref-title"><span class="dot dot-ok"></span>正向偏好（坚持做）</h2>
            <span class="mono" style="font-size:12px;color:var(--ink-muted)">${{prefers.length}} 条</span>
          </div>
          <ul class="pref-list">
            ${{prefers.map((p, idx) => `<li><span class="pref-num">${{String(idx+1).padStart(2,'0')}}</span><span>${{esc(p.text)}}</span></li>`).join("")}}
          </ul>
        </div>
        <div class="pref-col">
          <div class="pref-header">
            <h2 class="pref-title"><span class="dot dot-no"></span>避坑红线（绝不做）</h2>
            <span class="mono" style="font-size:12px;color:var(--ink-muted)">${{avoids.length}} 条</span>
          </div>
          <ul class="pref-list">
            ${{avoids.map((p, idx) => `<li><span class="pref-num">${{String(idx+1).padStart(2,'0')}}</span><span>${{esc(p.text)}}</span></li>`).join("")}}
          </ul>
        </div>
      `;
    }}

    // Tab switching
    document.querySelectorAll(".topbar .tab-btn").forEach(btn => {{
      btn.addEventListener("click", () => {{
        const target = btn.dataset.tab;
        document.querySelectorAll(".topbar .tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === target));
        document.querySelector(".metrics-strip").classList.toggle("hidden",target==="new");
        ["new","videos", "inspirations", "prefs"].forEach(t => {{
          document.getElementById("tab-" + t).classList.toggle("hidden", t !== target);
        }});
      }});
    }});

    document.getElementById("search-input").addEventListener("input", renderVideoList);
    document.getElementById("date-filter").addEventListener("change", () => {{
      renderCatPills();
      renderVideoList();
    }});
    document.getElementById("attr-filter").addEventListener("change", renderVideoList);
    document.getElementById("sort-filter").addEventListener("change", renderVideoList);
    document.getElementById("hide-dups").addEventListener("change", () => {{
      renderCatPills();
      renderVideoList();
    }});

    renderCatPills();
    renderVideoList();
    renderInspirations();
    renderPrefs();
    function openScriptLibrary() {{
      if (location.hash==='#inspirations') {{ document.querySelector('[data-tab="inspirations"]').click(); return; }}
      if (!location.hash.startsWith('#scripts')) return;
      document.querySelector('[data-tab="videos"]').click();
      const date = location.hash.split('/')[1];
      const filter = document.getElementById('date-filter');
      filter.value = Array.from(filter.options).some(o=>o.value===date) ? date : 'all';
      filter.dispatchEvent(new Event('change'));
    }}
    window.addEventListener('hashchange', openScriptLibrary);
    openScriptLibrary();
  </script>
</body>
</html>"""

    repo_index = Path(__file__).resolve().parent.parent / "index.html"
    repo_index.write_text(html, encoding="utf-8")
    print(f"Rebuilt GitHub Pages index.html with {len(videos_js)} videos -> {repo_index}")
    return repo_index


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--public", action="store_true")
    parser.add_argument("--details-from", type=Path, help="Local dashboard with approved text for the public selection")
    args = parser.parse_args()
    if args.details_from:
        if not args.public:
            parser.error("--details-from requires --public")
        from gallery import sync_public_details
        from public_library import sync_library
        sync_library(args.details_from)
        sync_public_details(args.details_from)
    rebuild_dashboard(public=args.public)
