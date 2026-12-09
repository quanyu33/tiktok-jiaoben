import sqlite3
from pathlib import Path
from datetime import datetime

BASE_DIR = Path(__file__).resolve().parent.parent
DB_PATH = BASE_DIR / "data" / "workflow.db"

TARGET_CATEGORIES = [
    # (name_zh, name_en, fastmoss_id_placeholder, enabled_in_mvp)
    ("汽车与摩托车", "Automotive & Motorcycle", None, 1),
    ("五金工具", "Tools & Hardware", None, 1),
    ("运动与户外", "Sports & Outdoor", None, 0),
    ("手机与数码", "Phones & Electronics", None, 0),
    ("居家日用", "Home Supplies", None, 0),
    ("男装与男士内衣", "Menswear & Underwear", None, 0),
    ("玩具和爱好", "Toys & Hobbies", None, 0),
    ("厨房用品", "Kitchenware", None, 0),
    ("家装建材", "Home Improvement", None, 0),
    ("电脑办公", "Computers & Office Equipment", None, 0),
    ("箱包", "Luggage & Bags", None, 0),
    ("鞋靴", "Shoes", None, 0),
    ("家纺布艺", "Textiles & Soft Furnishings", None, 0),
    ("家电", "Household Appliances", None, 0),
    ("宠物用品", "Pet Supplies", None, 0),
    ("图书&杂志&音频", "Books, Magazines & Audio", None, 0),
    ("母婴用品", "Baby & Maternity", None, 0),
    ("家具", "Furniture", None, 0),
]


def get_conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH))
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    return conn


def init_db():
    conn = get_conn()
    cur = conn.cursor()

    cur.executescript(
        """
        CREATE TABLE IF NOT EXISTS categories (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            fastmoss_id INTEGER,
            name_zh TEXT NOT NULL UNIQUE,
            name_en TEXT,
            enabled INTEGER NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS products (
            product_id TEXT PRIMARY KEY,
            category_name TEXT NOT NULL,
            region TEXT NOT NULL DEFAULT 'US',
            title TEXT,
            price TEXT,
            daily_units_sold INTEGER DEFAULT 0,
            daily_gmv REAL DEFAULT 0,
            total_units_sold INTEGER DEFAULT 0,
            total_gmv REAL DEFAULT 0,
            rank_date TEXT,
            rank_position INTEGER,
            updated_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS videos (
            video_id TEXT PRIMARY KEY,
            product_id TEXT,
            category_name TEXT NOT NULL,
            region TEXT NOT NULL DEFAULT 'US',
            tiktok_url TEXT,
            fastmoss_url TEXT,
            video_desc TEXT,
            duration INTEGER DEFAULT 0,
            is_ad INTEGER DEFAULT 0,
            units_sold INTEGER DEFAULT 0,
            gmv REAL DEFAULT 0,
            play_count INTEGER DEFAULT 0,
            digg_count INTEGER DEFAULT 0,
            comment_count INTEGER DEFAULT 0,
            share_count INTEGER DEFAULT 0,
            local_video_path TEXT,
            local_audio_path TEXT,
            raw_transcript TEXT,
            has_speech INTEGER DEFAULT 1,
            status TEXT NOT NULL DEFAULT 'pending',
            first_seen_date TEXT NOT NULL,
            last_updated_at TEXT NOT NULL,
            FOREIGN KEY (product_id) REFERENCES products(product_id)
        );

        CREATE TABLE IF NOT EXISTS video_analyses (
            video_id TEXT PRIMARY KEY,
            attribution TEXT NOT NULL,          -- script_driven / visual_driven / balanced
            attribution_reason TEXT,
            hook_type TEXT,
            hook_content TEXT,
            core_pain_point TEXT,
            selling_point_presentation TEXT,
            cta_phrase TEXT,
            emotion_rhythm TEXT,
            visual_summary TEXT,
            reusable_structure TEXT,
            analyzed_at TEXT NOT NULL,
            FOREIGN KEY (video_id) REFERENCES videos(video_id)
        );

        CREATE TABLE IF NOT EXISTS weekly_formulas (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            week_label TEXT NOT NULL,
            formula_name TEXT NOT NULL,
            source_categories TEXT,
            applicable_categories TEXT,
            avg_duration_sec INTEGER,
            structure_template TEXT NOT NULL,
            hook_patterns TEXT,
            example_video_ids TEXT,
            notes TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS script_projects (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            product_name TEXT NOT NULL,
            category_name TEXT,
            language TEXT NOT NULL DEFAULT 'EN_US',
            product_params TEXT,
            product_advantages TEXT,
            product_features TEXT,
            mode TEXT NOT NULL DEFAULT 'standard', -- standard / clone_special
            special_instruction TEXT,
            reference_video_ids TEXT,
            status TEXT NOT NULL DEFAULT 'in_review', -- in_review / approved
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS script_versions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project_id INTEGER NOT NULL,
            version_num INTEGER NOT NULL,
            angle_label TEXT,
            target_duration_sec INTEGER,
            script_en TEXT NOT NULL,
            script_zh TEXT NOT NULL,
            source_formula TEXT,
            review_status TEXT NOT NULL DEFAULT 'pending', -- pending / approved / rejected
            review_comment TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (project_id) REFERENCES script_projects(id)
        );

        CREATE TABLE IF NOT EXISTS style_preferences (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rule_type TEXT NOT NULL, -- prefer / avoid
            category_scope TEXT NOT NULL DEFAULT 'all',
            rule_text TEXT NOT NULL,
            source_version_id INTEGER,
            created_at TEXT NOT NULL
        );
        """
    )

    for name_zh, name_en, fm_id, enabled in TARGET_CATEGORIES:
        cur.execute(
            """
            INSERT OR IGNORE INTO categories (fastmoss_id, name_zh, name_en, enabled)
            VALUES (?, ?, ?, ?)
            """,
            (fm_id, name_zh, name_en, enabled),
        )

    conn.commit()
    conn.close()
    print(f"Database initialized at {DB_PATH}")


if __name__ == "__main__":
    init_db()
