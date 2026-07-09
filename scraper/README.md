# B Wiki 防具爬虫（独立模块）

与项目根目录的 `armor_db.csv` / `solver.py` / `app.py` **完全分离**。

## 输出文件

| 文件 | 说明 |
|------|------|
| `wiki_armor_db.csv` | 爬取结果（含 `wiki_url` 列） |
| `scrape_progress.json` | 成功/失败统计 |

## 运行

```powershell
cd scraper
conda activate er_env
python scrape_armor.py
```

或双击 `run_scrape.bat`。

## 测试（只爬 10 条）

```powershell
python scrape_armor.py --limit 10
```

## 参数

- `--limit N`：只爬前 N 条
- `--workers 2`：并发数（默认 2，勿过大）
- `--delay 0.4`：请求间隔秒数

## 数据来源说明

防具一览页只有**名称链接**，详细属性在子页面 `#bwiki_er_protector_values` 面板中。
Wiki 列名映射：`火→fire`，`雷→lightning`，`圣→holy`，`抗打击/抗斩击/抗突刺→strike/slash/thrust`。

输出含 **16 个数值字段 + wiki_url**，四部位全量约 558 条。

## 后续替换主数据（手动）

确认 CSV 质量后，可自行复制：

```powershell
copy wiki_armor_db.csv ..\armor_db_new.csv
```

再改 `solver.py` 的 `csv_path` 或替换原文件（本爬虫不会自动改）。
