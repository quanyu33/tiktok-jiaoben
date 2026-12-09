import json
import sqlite3
from pathlib import Path
from db import get_conn

DASHBOARD_PATH = Path(
    "/home/antigravity/.gemini/jetski/brain/v1/default/jetski_remote_agents_3p_devbox/"
    "5c000c1a-33c3-466b-8ca5-ca8e02c282c5/tiktok_script_dashboard.html"
)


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


def rebuild_dashboard() -> Path:
    conn = get_conn()
    rows = conn.execute(
        """
        SELECT v.video_id, v.category_name, COALESCE(p.title, '') AS title,
               v.units_sold, v.play_count, v.duration, v.tiktok_url, v.fastmoss_url,
               COALESCE(v.archive_name, '待满50条归档') AS archive_name,
               v.is_compressed, v.raw_transcript, v.raw_transcript_zh,
               a.attribution, a.attribution_reason, a.hook_type, a.core_pain_point,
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

    pending_archive = conn.execute(
        "SELECT COUNT(*) FROM videos WHERE status='analyzed' AND is_compressed=0"
    ).fetchone()[0]
    total_archived = conn.execute(
        "SELECT COUNT(*) FROM videos WHERE status='analyzed' AND is_compressed=1"
    ).fetchone()[0]
    cats = sorted({r["category_name"] for r in rows})
    conn.close()

    videos_js = []
    for r in rows:
        reason = r["attribution_reason"] or ""
        is_dup = "[矩阵同配音复用" in reason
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
                "title": (r["title"] or r["video_id"])[:72],
                "sales": int(r["units_sold"] or 0),
                "plays": int(r["play_count"] or 0),
                "dur": int(r["duration"] or 0),
                "attr": r["attribution"] or "balanced",
                "url": r["tiktok_url"] or "",
                "fm": r["fastmoss_url"] or "",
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

    prefs_js = [{"type": r["rule_type"], "text": r["rule_text"]} for r in prefs_rows]
    cat_options = "\n".join(f'<option value="{c}">{c}</option>' for c in cats)

    html = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>TikTok 带货爆款脚本库看板 ({len(cats)}类目 · {len(videos_js)}条)</title>
  <script src="https://cdn.tailwindcss.com"></script>
  <style>
    :root {{
      --background: #f8fafc;
      --foreground: #0f172a;
      --card: #ffffff;
      --border: #e2e8f0;
      --primary: #2563eb;
      --primary-foreground: #ffffff;
      --muted-foreground: #64748b;
      --placeholder: #94a3b8;
      --success: #16a34a;
      --warning: #d97706;
      --error: #dc2626;
    }}
    @media (prefers-color-scheme: dark) {{
      :root {{
        --background: #0b1120;
        --foreground: #f1f5f9;
        --card: #111827;
        --border: #1e293b;
        --primary: #3b82f6;
        --primary-foreground: #ffffff;
        --muted-foreground: #94a3b8;
        --placeholder: #64748b;
        --success: #22c55e;
        --warning: #f59e0b;
        --error: #ef4444;
      }}
    }}
  </style>
</head>
<body class="bg-[var(--background)] text-[var(--foreground)] antialiased p-0 m-0">
  <div class="max-w-7xl mx-auto px-4 py-4 space-y-4">
    <div class="flex flex-wrap items-center justify-between gap-3 pb-3 border-b border-[var(--border)]">
      <div>
        <h1 class="text-lg font-semibold tracking-tight">TikTok 带货爆款脚本库看板</h1>
        <p class="text-xs text-[var(--muted-foreground)] mt-0.5">
          覆盖 {len(cats)} 个类目 · 已拆解 <span class="font-mono font-medium text-[var(--foreground)]">{len(videos_js)}</span> 条 · 已压缩归档 <span class="font-mono font-medium text-[var(--foreground)]">{total_archived}</span> 条 · 下批压缩进度 <span class="font-mono font-medium text-[var(--foreground)]">{pending_archive}/50</span>
        </p>
      </div>
      <div class="flex items-center gap-1.5 overflow-x-auto whitespace-nowrap">
        <button data-tab="videos" class="tab-btn px-3 py-1.5 rounded-md text-xs font-medium transition bg-[var(--primary)] text-[var(--primary-foreground)]">爆款脚本库 ({len(videos_js)})</button>
        <button data-tab="inspirations" class="tab-btn px-3 py-1.5 rounded-md text-xs font-medium transition bg-[var(--card)] border border-[var(--border)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]">脚本灵感分类</button>
        <button data-tab="prefs" class="tab-btn px-3 py-1.5 rounded-md text-xs font-medium transition bg-[var(--card)] border border-[var(--border)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]">审美偏好库 ({len(prefs_js)})</button>
      </div>
    </div>

    <div id="tab-videos" class="space-y-3">
      <div class="bg-[var(--card)] border border-[var(--border)] rounded-lg p-3 flex flex-wrap items-center gap-2.5 text-xs">
        <input id="search-input" type="text" placeholder="搜索商品名、Hook、编号(如H2/S3)、台词..." class="flex-1 min-w-[180px] px-3 py-1.5 rounded-md bg-[var(--background)] border border-[var(--border)] text-[var(--foreground)] placeholder:text-[var(--placeholder)] focus:outline-none" />
        <select id="cat-filter" class="px-2.5 py-1.5 rounded-md bg-[var(--background)] border border-[var(--border)] text-[var(--foreground)]">
          <option value="all">全部类目 ({len(cats)})</option>
          {cat_options}
        </select>
        <select id="attr-filter" class="px-2.5 py-1.5 rounded-md bg-[var(--background)] border border-[var(--border)] text-[var(--foreground)]">
          <option value="all">全部归因</option>
          <option value="balanced">双轮驱动</option>
          <option value="visual_driven">画面驱动</option>
          <option value="script_driven">脚本驱动</option>
        </select>
        <label class="flex items-center gap-1.5 cursor-pointer select-none px-2 py-1 rounded bg-[var(--background)] border border-[var(--border)]">
          <input id="hide-dups" type="checkbox" checked class="accent-[var(--primary)]" />
          <span>隐藏矩阵重复配音</span>
        </label>
        <span id="filtered-count" class="text-[var(--muted-foreground)] font-mono ml-auto"></span>
      </div>

      <div id="video-list-view" class="space-y-2.5">
        <div id="video-list" class="space-y-2.5"></div>
      </div>

      <div id="video-detail-view" class="hidden space-y-3">
        <div class="flex items-center justify-between gap-2">
          <button onclick="closeDetail()" class="px-3 py-1.5 rounded-md text-xs font-medium bg-[var(--card)] border border-[var(--border)] hover:border-[var(--primary)]">← 返回爆款列表</button>
          <span class="text-xs text-[var(--muted-foreground)]">点击右上角可复制中/英文完整脚本或跳转原视频</span>
        </div>
        <div id="video-detail" class="bg-[var(--card)] border border-[var(--border)] rounded-xl p-4 space-y-4"></div>
      </div>
    </div>

    <div id="tab-inspirations" class="hidden space-y-4">
      <div class="bg-[var(--card)] border border-[var(--primary)] rounded-xl p-3.5 space-y-2.5 sticky top-2 z-10 shadow-sm">
        <div class="flex flex-wrap items-center justify-between gap-2">
          <div>
            <div class="text-sm font-semibold">已选脚本灵感组合（勾选下方模块后一键复制发我）</div>
            <div id="combo-preview" class="text-xs text-[var(--muted-foreground)] mt-0.5">尚未勾选，请在下方 4 个维度中自由勾选你想组合的套路</div>
          </div>
          <div class="flex items-center gap-2 text-xs">
            <button onclick="clearCombo()" class="px-2.5 py-1.5 rounded-md bg-[var(--background)] border border-[var(--border)] hover:border-[var(--foreground)]">清空勾选</button>
            <button onclick="copyComboPrompt()" class="px-3 py-1.5 rounded-md font-medium bg-[var(--primary)] text-[var(--primary-foreground)] hover:opacity-90">一键复制组合指令</button>
          </div>
        </div>
      </div>
      <div id="inspiration-sections" class="space-y-4"></div>
    </div>

    <div id="tab-prefs" class="hidden grid grid-cols-1 md:grid-cols-2 gap-4"></div>
  </div>

  <div id="toast" class="fixed bottom-4 right-4 px-3.5 py-2 rounded-lg bg-[var(--primary)] text-[var(--primary-foreground)] text-xs font-medium shadow-lg opacity-0 pointer-events-none transition-opacity">已复制到剪贴板</div>

  <script>
    const VIDEOS = {json.dumps(videos_js, ensure_ascii=False)};
    const PREFS = {json.dumps(prefs_js, ensure_ascii=False)};
    const byId = Object.fromEntries(VIDEOS.map(v => [v.id, v]));
    const ATTR_LABEL = {{ balanced: "双轮驱动", visual_driven: "画面驱动", script_driven: "脚本驱动" }};
    let selectedId = VIDEOS[0]?.id || "";
    let scriptView = "both";

    function fmtNum(n) {{
      if (n >= 1000000) return (n / 1000000).toFixed(1) + "M";
      if (n >= 1000) return (n / 1000).toFixed(1) + "K";
      return String(n);
    }}

    function copyText(text) {{
      navigator.clipboard.writeText(text).then(() => {{
        const t = document.getElementById("toast");
        t.style.opacity = "1";
        setTimeout(() => (t.style.opacity = "0"), 1600);
      }});
    }}

    function getFilteredVideos() {{
      const q = document.getElementById("search-input").value.trim().toLowerCase();
      const cat = document.getElementById("cat-filter").value;
      const attr = document.getElementById("attr-filter").value;
      const hideDups = document.getElementById("hide-dups").checked;
      return VIDEOS.filter(v => {{
        if (hideDups && v.dup) return false;
        if (cat !== "all" && v.cat !== cat) return false;
        if (attr !== "all" && v.attr !== attr) return false;
        if (q) {{
          const hay = `${{v.title}} ${{v.hookType}} ${{v.hCode}} ${{v.sCode}} ${{v.rCode}} ${{v.cCode}} ${{v.zh}} ${{v.en}} ${{v.formula}} ${{v.cat}} ${{v.archive}}`.toLowerCase();
          if (!hay.includes(q)) return false;
        }}
        return true;
      }});
    }}

    function renderVideoList() {{
      const list = getFilteredVideos();
      document.getElementById("filtered-count").textContent = `显示 ${{list.length}} / ${{VIDEOS.length}} 条`;
      const container = document.getElementById("video-list");
      if (!list.length) {{
        container.innerHTML = `<div class="p-6 text-center text-xs text-[var(--muted-foreground)] bg-[var(--card)] border border-[var(--border)] rounded-lg">没有匹配条件的爆款脚本</div>`;
        return;
      }}
      container.innerHTML = list.map(v => {{
        const badgeCls = v.attr === "visual_driven"
          ? "text-[var(--warning)] border-[var(--warning)]"
          : v.attr === "script_driven"
            ? "text-[var(--success)] border-[var(--success)]"
            : "text-[var(--primary)] border-[var(--primary)]";
        return `
          <div onclick="openDetail('${{v.id}}')" class="cursor-pointer rounded-lg p-3.5 border transition bg-[var(--card)] border-[var(--border)] hover:border-[var(--primary)]">
            <div class="flex items-center justify-between gap-2 mb-1.5">
              <div class="flex items-center gap-1.5 flex-wrap">
                <span class="text-xs px-1.5 py-0.5 rounded bg-[var(--background)] border border-[var(--border)] text-[var(--muted-foreground)]">${{v.cat}}</span>
                <span class="text-xs px-1.5 py-0.5 rounded border ${{badgeCls}}">${{ATTR_LABEL[v.attr] || v.attr}}</span>
                ${{v.dup ? '<span class="text-xs px-1.5 py-0.5 rounded bg-[var(--background)] text-[var(--muted-foreground)]">矩阵复用</span>' : ''}}
              </div>
              <span class="text-xs font-mono font-semibold text-[var(--foreground)]">${{v.sales.toLocaleString()}} 单</span>
            </div>
            <div class="text-sm font-semibold leading-snug">${{v.title}}</div>
            <div class="text-xs text-[var(--muted-foreground)] mt-1">
              <span class="font-semibold text-[var(--foreground)]">Hook(<span class="font-mono text-[var(--primary)]">${{v.hCode}}</span>)</span>：${{v.hookType}}
            </div>
            <div class="text-xs text-[var(--foreground)] opacity-80 mt-2 p-2 rounded bg-[var(--background)] border border-[var(--border)] line-clamp-2 leading-relaxed">${{v.zh}}</div>
            <div class="flex items-center gap-3 mt-2 text-xs text-[var(--muted-foreground)] font-mono">
              <span>播放 ${{fmtNum(v.plays)}}</span>
              <span>时长 ${{v.dur}}s</span>
              <span class="ml-auto text-[var(--primary)] font-sans font-medium">查看完整中英脚本与拆解 →</span>
            </div>
          </div>
        `;
      }}).join("");
    }}

    function renderVideoDetail() {{
      const v = byId[selectedId];
      if (!v) return;
      document.getElementById("video-detail").innerHTML = `
        <div class="flex flex-wrap items-start justify-between gap-3 pb-3 border-b border-[var(--border)]">
          <div class="min-w-0 flex-1">
            <div class="flex items-center gap-2 flex-wrap mb-1">
              <span class="text-xs px-2 py-0.5 rounded bg-[var(--background)] border border-[var(--border)]">${{v.cat}}</span>
              <span class="text-xs px-2 py-0.5 rounded bg-[var(--background)] border border-[var(--border)] font-medium">${{ATTR_LABEL[v.attr] || v.attr}}</span>
              <span class="text-xs text-[var(--muted-foreground)] font-mono">${{v.dur}}s · 销量 ${{v.sales.toLocaleString()}} · 播放 ${{fmtNum(v.plays)}}</span>
            </div>
            <h2 class="text-base font-semibold leading-snug">${{v.title}}</h2>
            <div class="text-xs text-[var(--muted-foreground)] font-mono mt-0.5">归档编号：${{v.archive}}</div>
          </div>
          <div class="flex items-center gap-2">
            <a href="${{v.url}}" target="_blank" class="px-2.5 py-1.5 rounded-md text-xs font-medium bg-[var(--primary)] text-[var(--primary-foreground)] hover:opacity-90">看 TikTok 原视频</a>
            <a href="${{v.fm}}" target="_blank" class="px-2.5 py-1.5 rounded-md text-xs font-medium bg-[var(--background)] border border-[var(--border)] hover:border-[var(--foreground)]">FastMoss</a>
          </div>
        </div>

        <div class="rounded-lg p-3 bg-[var(--background)] border border-[var(--border)]">
          <div class="text-xs font-semibold text-[var(--muted-foreground)] mb-1">可跨品类复用公式</div>
          <div class="text-sm font-medium leading-relaxed">${{v.formula}}</div>
        </div>

        <div class="space-y-2.5">
          <div class="flex flex-wrap items-center justify-between gap-2">
            <div class="flex items-center gap-1 text-xs">
              <button onclick="setScriptView('both')" class="px-2.5 py-1 rounded ${{scriptView==='both'?'bg-[var(--primary)] text-[var(--primary-foreground)]':'bg-[var(--background)] border border-[var(--border)] text-[var(--muted-foreground)]'}}">中英对照</button>
              <button onclick="setScriptView('zh')" class="px-2.5 py-1 rounded ${{scriptView==='zh'?'bg-[var(--primary)] text-[var(--primary-foreground)]':'bg-[var(--background)] border border-[var(--border)] text-[var(--muted-foreground)]'}}">仅中文</button>
              <button onclick="setScriptView('en')" class="px-2.5 py-1 rounded ${{scriptView==='en'?'bg-[var(--primary)] text-[var(--primary-foreground)]':'bg-[var(--background)] border border-[var(--border)] text-[var(--muted-foreground)]'}}">仅英文</button>
            </div>
            <div class="flex items-center gap-1.5 text-xs">
              <button onclick="copyText(byId['${{v.id}}'].zh)" class="px-2.5 py-1 rounded bg-[var(--background)] border border-[var(--border)] hover:border-[var(--primary)]">一键复制中文</button>
              <button onclick="copyText(byId['${{v.id}}'].en)" class="px-2.5 py-1 rounded bg-[var(--background)] border border-[var(--border)] hover:border-[var(--primary)]">一键复制英文</button>
            </div>
          </div>

          <div class="space-y-2.5">
            ${{scriptView !== 'en' ? `<div class="p-3.5 rounded-lg bg-[var(--background)] border border-[var(--border)]"><div class="text-xs text-[var(--muted-foreground)] mb-1.5 font-medium">中文完整直译对照</div><p class="text-sm leading-7 whitespace-pre-wrap">${{v.zh}}</p></div>` : ''}}
            ${{scriptView !== 'zh' ? `<div class="p-3.5 rounded-lg bg-[var(--background)] border border-[var(--border)]"><div class="text-xs text-[var(--muted-foreground)] mb-1.5 font-medium">英文/原语种完整脚本</div><p class="text-sm leading-7 whitespace-pre-wrap">${{v.en}}</p></div>` : ''}}
          </div>
        </div>

        <div class="grid grid-cols-1 sm:grid-cols-2 gap-3 text-xs">
          <div class="p-3 rounded-lg bg-[var(--background)] border border-[var(--border)] sm:col-span-2">
            <div class="font-semibold text-[var(--muted-foreground)] mb-1">爆款归因说明（画面 vs 脚本）</div>
            <div class="text-sm leading-relaxed">${{v.reason}}</div>
          </div>
          <div class="p-3 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="font-semibold text-[var(--muted-foreground)] mb-1">前 3 秒 Hook 类型 <span class="font-mono text-[var(--primary)]">(${{v.hCode}})</span></div>
            <div class="leading-relaxed">${{v.hookType}}</div>
          </div>
          <div class="p-3 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="font-semibold text-[var(--muted-foreground)] mb-1">核心痛点</div>
            <div class="leading-relaxed">${{v.pain}}</div>
          </div>
          <div class="p-3 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="font-semibold text-[var(--muted-foreground)] mb-1">卖点呈现方式 <span class="font-mono text-[var(--primary)]">(${{v.sCode}})</span></div>
            <div class="leading-relaxed">${{v.selling}}</div>
          </div>
          <div class="p-3 rounded-lg bg-[var(--background)] border border-[var(--border)]">
            <div class="font-semibold text-[var(--muted-foreground)] mb-1">情绪节奏 <span class="font-mono text-[var(--primary)]">(${{v.rCode}})</span></div>
            <div class="leading-relaxed">${{v.rhythm}}</div>
          </div>
          <div class="p-3 rounded-lg bg-[var(--background)] border border-[var(--border)] sm:col-span-2">
            <div class="font-semibold text-[var(--muted-foreground)] mb-1">画面核心总结</div>
            <div class="leading-relaxed">${{v.visual}}</div>
          </div>
          <div class="p-3 rounded-lg bg-[var(--background)] border border-[var(--border)] sm:col-span-2">
            <div class="font-semibold text-[var(--muted-foreground)] mb-1">CTA 引导话术 <span class="font-mono text-[var(--primary)]">(${{v.cCode}})</span></div>
            <div class="leading-relaxed font-mono">${{v.cta}}</div>
          </div>
        </div>
      `;
    }}

    const INSPIRATIONS = [
      {{
        key: "hook", title: "一、前 3 秒 Hook 类型", desc: "按入库爆款归类，勾选后一键发我调用",
        items: [
          {{ code: "H1", name: "泛人群送礼痛点提问", example: "“你身边有没有那种特别难挑礼物的男生或亲友？”", tip: "只限性别不限垂类，拿最大送礼流量池" }},
          {{ code: "H2", name: "低价生活锚点 + 外观错觉反转", example: "“花一个汉堡的钱搞定礼物。这看起来像充电线/魔方，其实是……”", tip: "日常小额锚定低价+外观反差抓好奇心" }},
          {{ code: "H3", name: "猎奇视觉钩子 + 行业秘密话术", example: "“修车师傅/工程师永远不会告诉你的小窍门，看完你就懂了。”", tip: "配强反常识前3秒画面，极高停留率" }},
          {{ code: "H4", name: "扎气球 / 阶梯降价同理心逼单", example: "“之前30刀你没买我理解，降到20刀没买我也理解，但现在清仓价！”", tip: "先替用户找理由消除防备，再制造价格落差" }},
          {{ code: "H5", name: "权威建议 + 高频职业痛点直切", example: "“不管你有多少钱都建议每位司机备一个，跑送货简直是救星。”", tip: "借高频职业人群建立一秒信任" }},
          {{ code: "H6", name: "2人真实生活冲突情景剧", example: "“帮我拿一下扳手！— 干嘛不放这儿？— 放这儿会滑掉下来啊！”", tip: "0广告感，26秒日常拌嘴引入痛点" }},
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
          {{ code: "S6", name: "家人吐槽太贵 → 自然反转套装大促", example: "“肯定贵死了吧！— 单买贵，但我抢了多件套大促！”", tip: "幽默化解价格敏感，拉高客单价" }}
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

    const selectedCodes = new Set();
    function toggleInspiration(code) {{
      if (selectedCodes.has(code)) selectedCodes.delete(code); else selectedCodes.add(code);
      renderInspirations();
    }}
    function clearCombo() {{ selectedCodes.clear(); renderInspirations(); }}
    function getComboSummaryText() {{
      const parts = [];
      INSPIRATIONS.forEach(sec => {{
        const picked = sec.items.filter(it => selectedCodes.has(it.code));
        if (picked.length) parts.push(`${{sec.title.replace(/^[一二三四]、/, '')}}：${{picked.map(p => `[${{p.code}} ${{p.name}}]`).join(' + ')}}`);
      }});
      return parts.join("；");
    }}
    function copyComboPrompt() {{
      const summary = getComboSummaryText();
      if (!summary) {{ copyText("请先勾选至少 1 个灵感模块"); return; }}
      copyText(`请按以下脚本灵感组合为我写美区带货脚本（严格遵守 dabao-quan-standards，中英直译对照+一键复制块，零破折号）：\\n${{summary}}\\n产品信息：【在这里贴你的产品信息】`);
    }}

    function countByCode(field, code) {{
      let cnt = 0, sales = 0;
      VIDEOS.forEach(v => {{
        if ((v[field] || "").split("+").includes(code)) {{ cnt++; sales += v.sales; }}
      }});
      return cnt ? `${{cnt}}条 · ${{sales.toLocaleString()}}单` : "待扩充";
    }}

    function renderInspirations() {{
      const summary = getComboSummaryText();
      const previewEl = document.getElementById("combo-preview");
      previewEl.textContent = summary || "尚未勾选，请在下方 4 个维度中自由勾选你想组合的套路";
      previewEl.className = summary ? "text-xs text-[var(--foreground)] font-medium mt-1 leading-relaxed" : "text-xs text-[var(--muted-foreground)] mt-0.5";

      const fieldMap = {{ hook: "hCode", selling: "sCode", rhythm: "rCode", cta: "cCode" }};
      document.getElementById("inspiration-sections").innerHTML = INSPIRATIONS.map(sec => `
        <div class="bg-[var(--card)] border border-[var(--border)] rounded-xl p-4 space-y-3">
          <div class="flex flex-wrap items-baseline justify-between gap-2 pb-2 border-b border-[var(--border)]">
            <h3 class="text-sm font-semibold">${{sec.title}}</h3>
            <span class="text-xs text-[var(--muted-foreground)]">${{sec.desc}}</span>
          </div>
          <div class="grid grid-cols-1 md:grid-cols-2 gap-2.5">
            ${{sec.items.map(it => {{
              const checked = selectedCodes.has(it.code);
              const stat = countByCode(fieldMap[sec.key], it.code);
              return `
                <div onclick="toggleInspiration('${{it.code}}')" class="cursor-pointer block p-3 rounded-lg border transition ${{checked ? 'bg-[var(--background)] border-[var(--primary)] ring-1 ring-[var(--primary)]' : 'bg-[var(--background)] border-[var(--border)] hover:border-[var(--muted-foreground)]'}}">
                  <div class="flex items-start justify-between gap-2">
                    <div class="flex items-center gap-2">
                      <input type="checkbox" ${{checked ? 'checked' : ''}} class="accent-[var(--primary)] mt-0.5 pointer-events-none" />
                      <span class="text-xs font-mono font-semibold px-1.5 py-0.5 rounded bg-[var(--card)] border border-[var(--border)]">${{it.code}}</span>
                      <span class="text-sm font-semibold leading-snug">${{it.name}}</span>
                    </div>
                    <span class="text-xs font-mono text-[var(--muted-foreground)] whitespace-nowrap">${{stat}}</span>
                  </div>
                  <div class="text-xs text-[var(--foreground)] opacity-85 mt-2 leading-relaxed">${{it.example}}</div>
                  <div class="text-xs text-[var(--muted-foreground)] mt-1 leading-relaxed">适用：${{it.tip}}</div>
                </div>
              `;
            }}).join("")}}
          </div>
        </div>
      `).join("");
    }}

    function renderPrefs() {{
      const prefers = PREFS.filter(p => p.type === "prefer");
      const avoids = PREFS.filter(p => p.type === "avoid");
      document.getElementById("tab-prefs").innerHTML = `
        <div class="bg-[var(--card)] border border-[var(--border)] rounded-xl p-4 space-y-2.5">
          <h3 class="text-sm font-semibold text-[var(--success)]">正向偏好规则（${{prefers.length}} 条）</h3>
          <ul class="space-y-2 text-sm leading-relaxed">
            ${{prefers.map((p, idx) => `<li class="p-2.5 rounded-lg bg-[var(--background)] border border-[var(--border)]"><span class="font-mono text-xs text-[var(--muted-foreground)] mr-2">${{idx+1}}.</span>${{p.text}}</li>`).join("")}}
          </ul>
        </div>
        <div class="bg-[var(--card)] border border-[var(--border)] rounded-xl p-4 space-y-2.5">
          <h3 class="text-sm font-semibold text-[var(--error)]">避坑红线规则（${{avoids.length}} 条）</h3>
          <ul class="space-y-2 text-sm leading-relaxed">
            ${{avoids.map((p, idx) => `<li class="p-2.5 rounded-lg bg-[var(--background)] border border-[var(--border)]"><span class="font-mono text-xs text-[var(--muted-foreground)] mr-2">${{idx+1}}.</span>${{p.text}}</li>`).join("")}}
          </ul>
        </div>
      `;
    }}

    window.openDetail = (id) => {{
      selectedId = id; renderVideoDetail();
      document.getElementById("video-list-view").classList.add("hidden");
      document.getElementById("video-detail-view").classList.remove("hidden");
      window.scrollTo({{ top: 0, behavior: "smooth" }});
    }};
    window.closeDetail = () => {{
      document.getElementById("video-detail-view").classList.add("hidden");
      document.getElementById("video-list-view").classList.remove("hidden");
    }};
    window.setScriptView = (mode) => {{ scriptView = mode; renderVideoDetail(); }};

    document.querySelectorAll(".tab-btn").forEach(btn => {{
      btn.addEventListener("click", () => {{
        const target = btn.dataset.tab;
        document.querySelectorAll(".tab-btn").forEach(b => {{
          const active = b.dataset.tab === target;
          b.className = active
            ? "tab-btn px-3 py-1.5 rounded-md text-xs font-medium transition bg-[var(--primary)] text-[var(--primary-foreground)]"
            : "tab-btn px-3 py-1.5 rounded-md text-xs font-medium transition bg-[var(--card)] border border-[var(--border)] text-[var(--muted-foreground)] hover:text-[var(--foreground)]";
        }});
        ["videos", "inspirations", "prefs"].forEach(t => {{
          document.getElementById("tab-" + t).classList.toggle("hidden", t !== target);
        }});
      }});
    }});

    ["search-input", "cat-filter", "attr-filter", "hide-dups"].forEach(id => {{
      document.getElementById(id).addEventListener("input", renderVideoList);
      document.getElementById(id).addEventListener("change", renderVideoList);
    }});

    renderVideoList();
    renderInspirations();
    renderPrefs();
  </script>
</body>
</html>"""

    repo_index = Path(__file__).resolve().parent.parent / "index.html"
    repo_index.write_text(html, encoding="utf-8")
    print(f"Rebuilt GitHub Pages index.html with {len(videos_js)} videos -> {repo_index}")
    if DASHBOARD_PATH.parent.exists():
        DASHBOARD_PATH.write_text(html, encoding="utf-8")
        print(f"Rebuilt dashboard HTML with {len(videos_js)} videos -> {DASHBOARD_PATH}")
    return repo_index


if __name__ == "__main__":
    rebuild_dashboard()
