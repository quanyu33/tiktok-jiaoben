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
  - `batch_archive.py`：手动采集时检查登记满 72 小时的素材，复用已验证的播放版
  - `export_view.py`：生成格式化 Excel
  - `rebuild_dashboard.py`：从 `workflow.db` 自动重建 `index.html`
- `dabao-quan-standards.md`：大爆 × 泉 全局协作与脚本创作标准备份

## Windows 手动采集

使用 Python 3.12、uv 和 FFmpeg（加入 PATH）。在仓库目录运行以下 PowerShell 命令。首次准备 Whisper small 模型需要联网，采集脚本仅加载本地缓存。

```powershell
uv venv --python 3.12 .venv
uv pip install --python .venv/Scripts/python.exe -r requirements-windows.txt
.venv/Scripts/python.exe -c "from faster_whisper import WhisperModel; WhisperModel('small',device='cpu',compute_type='int8')"
```

将 FastMoss OpenAPI 密钥保存在 Windows 用户环境变量 `FASTMOSS_OPENAPI_SECRET` 中。手动调用 `.\collect.ps1 -RankDate yyyy-MM-dd`，将日期替换为实际美区榜单日期。此命令会使用接口额度，不会设置定时任务。

- 默认 7 个启用类目，各取 10 款商品、每款最多 5 条视频，同一商品同步后冷却 3 天。
- 下载前要求关联销量超过 500、播放量超过 10 万。口播不限字数，同款最多 5 条。相似口播会比较开头画面。可按批次在 `scripts/picks.json` 中写入复核说明，用 null 排除指定视频。
- 精选视频生成 H.264 播放副本，竖屏通常为 540 × 960。到期后的下一次采集会清理已登记素材。精选及已分析视频在验证播放版后移除原片，其他已登记视频删除本地副本。需要永久保留的原片请提前在项目外备份。数据库、文字和原帖链接保留。

## HTML 看板与发布

本机执行 `.venv/Scripts/python.exe scripts/rebuild_dashboard.py` 更新看板。浏览器打开 `index.html` 查看。没有本地精选时显示仓库的公开精选快照，使用 FastMoss 封面链接，点击卡片在弹窗中加载 TikTok 嵌入播放器。播放受限时可打开原帖。

### 脚本入库与核验

采集后若缺少拆解，程序会写入本地待办 `data/analysis/日期.pending.json` 并报告未完成。复核精选后，逐条填写中文译文、归因和依据、开头类型及原句、痛点、卖点、节奏、画面、收尾引导和可复刻结构。无口播时如实写明，用动作顺序描述画面。将确认稿另存为 `data/analysis/日期.json`，运行 `python scripts/script_batch.py yyyy-MM-dd` 导入。此步骤不调用采集接口。多天可一次传入多个日期。

看板按美区榜单日期筛选，详情另列实际入库日。网址追加 `#scripts` 直达脚本库，追加 `#scripts/yyyy-MM-dd` 打开指定榜单。生成时校验最新采集与脚本库逐条对应。

在干净的发布副本中更新已获准的精选清单、封面和复核记录，执行 `python scripts/rebuild_dashboard.py --public --details-from 本地看板路径`。发布数据来自仓库原有示例、精选快照 `scripts/featured.json` 和公开脚本 `scripts/library.json`。仅导出 picks.json 中复核通过的 ID 和指定字段。仅重建公开页面使用 `--public`。不得提交本地数据库、待办、Excel、未授权的转写、密钥或媒体文件。
