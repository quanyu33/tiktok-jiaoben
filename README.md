# TikTok 带货爆款脚本库 & 自动化工作流

本仓库保存美区 TikTok 爆款带货视频脚本库（7 大启用类目）及自动采集、多模态拆解与看板生成脚本。

## 目录结构
- `index.html`：独立网页版爆款脚本库看板（已配置 GitHub Pages 独立浅色/深色样式，支持按类目、归因、H/S/R/C 灵感编号检索）
- `data/workflow.db`：SQLite 数据库（含类目映射、爆款商品/视频、多模态脚本拆解、审美偏好库）
- `data/exports/viral_scripts_database.xlsx`：格式化 Excel 导出表
- `scripts/`：采集与处理流水线
  - `fastmoss_mcp_sync.py`：FastMoss 日榜 Top10 商品 -> Top5 关联视频增量去重同步
  - `media_pipeline.py`：yt-dlp 下载 + faster-whisper 转写 + 纯 BGM 过滤
  - `save_analysis.py`：多模态拆解持久化
  - `batch_archive.py`：满 50 条视频自动统一重命名 + 540p 压缩归档
  - `export_view.py`：生成格式化 Excel
  - `rebuild_dashboard.py`：从 `workflow.db` 自动重建 `index.html`
- `dabao-quan-standards.md`：大爆 × 泉 全局协作与脚本创作标准备份
