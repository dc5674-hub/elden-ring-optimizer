"""
Bilibili 艾尔登法环 Wiki 防具爬虫（独立模块，不修改项目根目录已有文件）

数据源: https://wiki.biligame.com/eldenring/防具一览
输出: scraper/wiki_armor_db.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import time
import urllib.request
from dataclasses import dataclass, asdict
from pathlib import Path

BASE_URL = "https://wiki.biligame.com"
OVERVIEW_PATH = "/eldenring/%E9%98%B2%E5%85%B7%E4%B8%80%E8%A7%88"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
DEFAULT_HEADERS = {
    "User-Agent": USER_AGENT,
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    "Referer": f"{BASE_URL}{OVERVIEW_PATH}",
}

PART_SECTIONS = {
    "头盔": "头部",
    "铠甲": "躯干",
    "臂甲": "臂部",
    "腿甲": "腿部",
}

WIKI_STAT_TO_KEY = {
    "重量": "weight",
    "物理": "physics",
    "抗打击": "strike",
    "抗斩击": "slash",
    "抗突刺": "thrust",
    "魔力": "magic",
    "火": "fire",
    "雷": "lightning",
    "圣": "holy",
    "免疫力": "immunity",
    "健壮度": "robustness",
    "理智度": "focus",
    "抗死度": "death",
    "强韧度": "poise",
}

CSV_COLUMNS = [
    "name", "part", "weight",
    "physics", "strike", "slash", "thrust",
    "magic", "fire", "lightning", "holy",
    "immunity", "robustness", "focus", "death", "poise",
    "wiki_url",
]


@dataclass
class ArmorItem:
    name: str
    part: str
    weight: float
    physics: float
    strike: float
    slash: float
    thrust: float
    magic: float
    fire: float
    lightning: float
    holy: float
    immunity: float
    robustness: float
    focus: float
    death: float
    poise: float
    wiki_url: str


def fetch_html(url: str, timeout: int = 45, retries: int = 4) -> str:
    last_error: Exception | None = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=DEFAULT_HEADERS)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            last_error = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"请求失败 {url}: {last_error}") from last_error


def parse_overview_links(html: str) -> list[tuple[str, str, str]]:
    """从防具一览页解析 (path, name, part)。"""
    current_part: str | None = None
    items: list[tuple[str, str, str]] = []

    for line in html.splitlines():
        section = re.search(r'mw-headline" id="(头盔|铠甲|臂甲|腿甲)"', line)
        if section:
            current_part = PART_SECTIONS[section.group(1)]
            continue
        if not current_part:
            continue
        for path, name in re.findall(
            r'href="(/eldenring/[^"]+)" title="([^"]+)"',
            line,
        ):
            if "BOX-AN" in line or "BOX-AN2" in line:
                items.append((path, name, current_part))

    seen: set[str] = set()
    unique: list[tuple[str, str, str]] = []
    for path, name, part in items:
        if path in seen:
            continue
        seen.add(path)
        unique.append((path, name, part))
    return unique


def parse_armor_detail(html: str, fallback_name: str, part: str, wiki_url: str) -> ArmorItem | None:
    if "bwiki_er_protector_values" not in html:
        return None

    stats: dict[str, float] = {}
    for wiki_label, key in WIKI_STAT_TO_KEY.items():
        match = re.search(
            rf"{re.escape(wiki_label)}<div class=\"protector-value\">([^<]+)</div>",
            html,
        )
        if match:
            stats[key] = float(match.group(1).strip())

    if "weight" not in stats:
        return None

    name_match = re.search(
        r'bwiki_er_protector_name.*?<big><b>([^<]+)</b></big>',
        html,
        re.DOTALL,
    )
    name = name_match.group(1).strip() if name_match else fallback_name

    return ArmorItem(
        name=name,
        part=part,
        weight=stats.get("weight", 0.0),
        physics=stats.get("physics", 0.0),
        strike=stats.get("strike", 0.0),
        slash=stats.get("slash", 0.0),
        thrust=stats.get("thrust", 0.0),
        magic=stats.get("magic", 0.0),
        fire=stats.get("fire", 0.0),
        lightning=stats.get("lightning", 0.0),
        holy=stats.get("holy", 0.0),
        immunity=stats.get("immunity", 0.0),
        robustness=stats.get("robustness", 0.0),
        focus=stats.get("focus", 0.0),
        death=stats.get("death", 0.0),
        poise=stats.get("poise", 0.0),
        wiki_url=wiki_url,
    )


def scrape_one(path: str, name: str, part: str, delay: float) -> tuple[str, ArmorItem | None, str | None]:
    wiki_url = f"{BASE_URL}{path}"
    try:
        if delay > 0:
            time.sleep(delay)
        html = fetch_html(wiki_url)
        item = parse_armor_detail(html, name, part, wiki_url)
        if item is None:
            return path, None, "页面无防具属性面板"
        return path, item, None
    except Exception as exc:  # noqa: BLE001 - 爬虫需汇总单条错误
        return path, None, str(exc)


def write_csv(path: Path, items: list[ArmorItem]) -> Path:
    """写入 CSV；若目标被占用则改写 .partial.csv。"""
    target = path
    try:
        with target.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            for item in sorted(items, key=lambda x: (x.part, x.name)):
                writer.writerow(asdict(item))
        return target
    except PermissionError:
        target = path.with_name(f"{path.stem}.partial{path.suffix}")
        with target.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            for item in sorted(items, key=lambda x: (x.part, x.name)):
                writer.writerow(asdict(item))
        print(f"      [警告] {path.name} 被占用，已改写入 {target.name}")
        return target


def save_checkpoint(path: Path, items: list[ArmorItem], done_paths: set[str]) -> None:
    payload = {
        "done_paths": sorted(done_paths),
        "items": [asdict(x) for x in items],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def load_checkpoint(path: Path) -> tuple[set[str], list[ArmorItem]]:
    if not path.exists():
        return set(), []
    data = json.loads(path.read_text(encoding="utf-8"))
    done = set(data.get("done_paths", []))
    items = [ArmorItem(**row) for row in data.get("items", [])]
    return done, items


def main() -> None:
    parser = argparse.ArgumentParser(description="爬取 B Wiki 防具数据")
    parser.add_argument("--limit", type=int, default=0, help="仅爬前 N 条（0=全部）")
    parser.add_argument("--workers", type=int, default=1, help="并发线程数（建议 1）")
    parser.add_argument("--delay", type=float, default=1.0, help="每条请求间隔秒数")
    parser.add_argument(
        "--overview-cache",
        type=Path,
        default=None,
        help="防具一览页本地 HTML 缓存（可选，网络失败时使用）",
    )
    parser.add_argument("--resume", action="store_true", help="从 checkpoint 断点续爬")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).resolve().parent / "wiki_armor_db.csv",
    )
    args = parser.parse_args()

    scraper_dir = Path(__file__).resolve().parent
    progress_path = scraper_dir / "scrape_progress.json"
    checkpoint_path = scraper_dir / "scrape_checkpoint.json"

    print("[1/3] 获取防具一览页...")
    try:
        overview_html = fetch_html(f"{BASE_URL}{OVERVIEW_PATH}")
    except Exception:
        if args.overview_cache and args.overview_cache.exists():
            print(f"      在线获取失败，使用缓存 {args.overview_cache.name}")
            overview_html = args.overview_cache.read_text(encoding="utf-8")
        else:
            raise
    links = parse_overview_links(overview_html)
    if args.limit > 0:
        links = links[: args.limit]
    print(f"      共 {len(links)} 条待爬取")

    items: list[ArmorItem] = []
    errors: dict[str, str] = {}
    done_paths: set[str] = set()
    if args.resume:
        done_paths, items = load_checkpoint(checkpoint_path)
        if done_paths:
            print(f"      续爬：已完成 {len(done_paths)} 条，跳过")

    print(f"[2/3] 爬取详情页 (workers={args.workers}, delay={args.delay}s)...")
    part_counts: dict[str, int] = {"头部": 0, "躯干": 0, "臂部": 0, "腿部": 0}
    for it in items:
        part_counts[it.part] = part_counts.get(it.part, 0) + 1

    actual_output = args.output
    for idx, (path, name, part) in enumerate(links, start=1):
        if path in done_paths:
            continue
        _, item, err = scrape_one(path, name, part, args.delay if done_paths else 0)
        done_paths.add(path)
        if item:
            items.append(item)
            part_counts[item.part] = part_counts.get(item.part, 0) + 1
        elif err:
            errors[path] = err
        crawled = len(done_paths)
        if crawled % 20 == 0 or crawled == len(links):
            print(f"      进度 {crawled}/{len(links)} | 成功 {len(items)} | 失败 {len(errors)}")
        if crawled % 50 == 0:
            actual_output = write_csv(args.output, items)
            save_checkpoint(checkpoint_path, items, done_paths)

    print("[3/3] 写入 CSV...")
    actual_output = write_csv(args.output, items)
    save_checkpoint(checkpoint_path, items, done_paths)

    progress = {
        "total": len(links),
        "success": len(items),
        "failed": len(errors),
        "by_part": part_counts,
        "output": str(actual_output),
        "errors": errors,
    }
    progress_path.write_text(json.dumps(progress, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"完成: {actual_output}")
    print(f"成功 {len(items)} 条, 失败 {len(errors)} 条")
    print(f"部位分布: {part_counts}")
    print(f"详情见 {progress_path}")


if __name__ == "__main__":
    main()
