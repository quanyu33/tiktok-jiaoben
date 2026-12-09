from pathlib import Path
import math
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from db import get_conn

EXPORT_DIR = Path(__file__).resolve().parent.parent / "data" / "exports"

HEADER_FILL = PatternFill(start_color="1E293B", end_color="1E293B", fill_type="solid")
HEADER_FONT = Font(name="Microsoft YaHei", size=11, bold=True, color="FFFFFF")
BODY_FONT = Font(name="Microsoft YaHei", size=10, color="1E293B")
ZEBRA_FILL = PatternFill(start_color="F8FAFC", end_color="F8FAFC", fill_type="solid")
THIN_BORDER = Border(
    left=Side(style="thin", color="E2E8F0"),
    right=Side(style="thin", color="E2E8F0"),
    top=Side(style="thin", color="E2E8F0"),
    bottom=Side(style="thin", color="E2E8F0"),
)


def style_sheet(ws, col_widths: dict[int, int]):
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    ws.row_dimensions[1].height = 28

    for col_idx, width in col_widths.items():
        col_letter = openpyxl.utils.get_column_letter(col_idx)
        ws.column_dimensions[col_letter].width = width

    for row_idx, row in enumerate(ws.iter_rows(), start=1):
        max_lines = 1
        for col_idx, cell in enumerate(row, start=1):
            cell.border = THIN_BORDER
            if row_idx == 1:
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
                cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            else:
                cell.font = BODY_FONT
                if row_idx % 2 == 1:
                    cell.fill = ZEBRA_FILL
                cell.alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
                val = str(cell.value or "")
                w = max(col_widths.get(col_idx, 18) - 2, 10)
                est_lines = sum(max(1, math.ceil(len(line) * 1.35 / w)) for line in val.split("\n"))
                if est_lines > max_lines:
                    max_lines = est_lines
        if row_idx > 1:
            ws.row_dimensions[row_idx].height = min(max(24, max_lines * 16 + 8), 260)


def export_excel() -> Path:
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = EXPORT_DIR / "viral_scripts_database.xlsx"
    conn = get_conn()

    wb = openpyxl.Workbook()

    # Sheet 1: Viral Videos & Analyses
    ws1 = wb.active
    ws1.title = "爆款原稿与拆解"
    ws1.append(
        [
            "归档编号",
            "类目",
            "商品名称",
            "销量",
            "播放量",
            "时长(秒)",
            "爆款归因",
            "归因说明",
            "前3秒Hook类型",
            "完整爆款原脚本(中文对照)",
            "完整爆款原脚本(英文)",
            "核心痛点",
            "卖点呈现方式",
            "CTA引导话术",
            "情绪节奏",
            "画面核心总结",
            "可复用脚本结构",
            "TikTok链接",
            "视频ID",
        ]
    )

    rows = conn.execute(
        """
        SELECT COALESCE(v.archive_name, '待满50条归档') AS archive_name,
               v.category_name, p.title AS product_title,
               v.units_sold, v.play_count, v.duration,
               a.attribution, a.attribution_reason, a.hook_type,
               v.raw_transcript_zh, v.raw_transcript,
               a.core_pain_point, a.selling_point_presentation, a.cta_phrase,
               a.emotion_rhythm, a.visual_summary, a.reusable_structure,
               v.tiktok_url, v.video_id
        FROM videos v
        LEFT JOIN products p ON v.product_id = p.product_id
        LEFT JOIN video_analyses a ON v.video_id = a.video_id
        ORDER BY v.units_sold DESC
        """
    ).fetchall()

    attr_map = {"visual_driven": "画面驱动", "script_driven": "脚本驱动", "balanced": "双轮驱动"}
    for r in rows:
        vals = list(r)
        vals[6] = attr_map.get(vals[6], vals[6] or "")
        ws1.append(vals)

    style_sheet(
        ws1,
        {
            1: 16, 2: 14, 3: 32, 4: 10, 5: 12, 6: 10,
            7: 12, 8: 36, 9: 24, 10: 46, 11: 46,
            12: 28, 13: 34, 14: 30, 15: 28, 16: 36,
            17: 36, 18: 30, 19: 22,
        },
    )

    # Sheet 2: Generated Scripts & Review History
    ws2 = wb.create_sheet("脚本产出与审核版本")
    ws2.append(
        [
            "产品名",
            "版本号",
            "切入角度",
            "建议时长(秒)",
            "审核状态",
            "中文对照稿",
            "英文口播稿",
            "审核批注",
            "创建时间",
        ]
    )
    srows = conn.execute(
        """
        SELECT p.product_name, 'V' || sv.version_num, sv.angle_label, sv.target_duration_sec,
               CASE sv.review_status WHEN 'approved' THEN '已通过定稿' WHEN 'rejected' THEN '已打回' ELSE '待审核' END,
               sv.script_zh, sv.script_en, sv.review_comment, sv.created_at
        FROM script_versions sv
        JOIN script_projects p ON sv.project_id = p.id
        ORDER BY p.id DESC, sv.version_num DESC
        """
    ).fetchall()
    for r in srows:
        ws2.append(list(r))

    style_sheet(ws2, {1: 28, 2: 10, 3: 24, 4: 12, 5: 14, 6: 48, 7: 48, 8: 36, 9: 22})

    # Sheet 3: Style Preferences
    ws3 = wb.create_sheet("个人审美偏好库")
    ws3.append(["ID", "类型", "适用类目", "规则内容", "创建时间"])
    prows = conn.execute(
        """
        SELECT id, CASE rule_type WHEN 'prefer' THEN '✅ 偏好规则' ELSE '🚫 避坑规则' END,
               category_scope, rule_text, created_at
        FROM style_preferences ORDER BY id DESC
        """
    ).fetchall()
    for r in prows:
        ws3.append(list(r))

    style_sheet(ws3, {1: 8, 2: 14, 3: 12, 4: 68, 5: 22})

    wb.save(str(out_path))
    conn.close()
    print(f"Exported styled Excel to {out_path}")
    return out_path


if __name__ == "__main__":
    export_excel()
