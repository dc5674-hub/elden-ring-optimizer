import time
from io import StringIO
from pathlib import Path
from typing import Optional

import pandas as pd

# 项目根目录（solver.py 所在目录），云端/本地均不依赖 cwd 或本机绝对路径
_PROJECT_ROOT = Path(__file__).resolve().parent
# 相对项目根的可移植路径（正斜杠，跨平台）
DEFAULT_CSV_RELATIVE = "scraper/wiki_armor_db.csv"
DEFAULT_CSV_PATH = str(_PROJECT_ROOT / "scraper" / "wiki_armor_db.csv")

PARTS = ("头部", "躯干", "臂部", "腿部")
LOOP_ORDER = ("躯干", "腿部", "头部", "臂部")  # 方差驱动循环顺序
NUMERIC_COLUMNS = (
    "weight", "physics", "strike", "slash", "thrust",
    "magic", "fire", "lightning", "holy",
    "immunity", "robustness", "focus", "death", "poise",
)
ELEMENT_COLUMNS = ("magic", "fire", "lightning", "holy")
ELEMENT_DEFENSE_COLUMN = "element_defense"
PARETO_MAXIMIZE_COLUMNS = (
    "physics", "magic", "fire", "lightning", "holy",
    "immunity", "robustness", "focus", "death", "poise",
)
CEILING_STATS = PARETO_MAXIMIZE_COLUMNS + (ELEMENT_DEFENSE_COLUMN,)

# 脱水上限 / 阶梯跳跃打分常量
ARM_ELITE_LIMIT = 9
CHEST_ELITE_LIMIT = 70
LEG_ELITE_LIMIT = 50
HEAD_ELITE_LIMIT = 45
POISE_BREAKPOINT_51_BONUS = 5000.0
POISE_BREAKPOINT_101_BONUS = 8000.0
SOFT_PENALTY_WEIGHT = 12.0
PRIMARY_SCORE_WEIGHT = 100.0
ELEMENT_SCORE_WEIGHT = 0.35

# 负重四档（翻滚同档等价）：轻 <30% / 中 <70% / 重 <100% / 超重 ≥100%
# 玩家选定的 roll_ratio 即当前档位红线；同档内越轻不会更快，应贴边堆防。
WEIGHT_BAND_MIN_RATIO = 0.85  # 低于红线 85% 视为过轻，剪除（负重边界高密截断）
WEIGHT_REDLINE_BONUS = 120.0  # 贴边填满奖励上限

DEFAULT_ARMOR_DATA = """name,part,weight,physics,magic,fire,lightning,holy,immunity,robustness,focus,death,poise
小草帽,头部,1.7,1.2,3.5,4.1,3.2,3.8,20,9,31,27,0
白面具,头部,3.2,2.1,1.8,2.1,2.1,1.8,22,12,10,14,2
流浪魔术师长袍,躯干,7.3,5.3,10.9,9.5,10.2,10.9,35,15,43,33,11
占星术士手套,臂部,1.8,0.8,3.1,2.5,2.7,3.1,12,5,15,12,1
贵族裤子,腿部,4.4,2.3,5.4,4.6,5.0,5.4,20,9,31,27,5"""


def target_stats_for_df(df: pd.DataFrame) -> frozenset[str]:
    return frozenset(c for c in NUMERIC_COLUMNS if c in df.columns and c != "weight")


def resolve_csv_path(csv_path: Optional[str] = None) -> Optional[Path]:
    """
    解析防具 CSV 路径（无本机硬编码）。
    查找顺序：传入路径 -> 相对项目根 -> 根目录 wiki_armor_db.csv 兜底。
    """
    candidates: list[Path] = []
    raw = csv_path or DEFAULT_CSV_RELATIVE

    p = Path(raw)
    if p.is_absolute():
        candidates.append(p)
    else:
        candidates.append(Path.cwd() / p)
        candidates.append(_PROJECT_ROOT / p)
        # 兼容正斜杠相对片段
        candidates.append(_PROJECT_ROOT.joinpath(*Path(raw).parts))

    # 根目录同名副本兜底（部分部署可能只提交根目录 CSV）
    candidates.append(_PROJECT_ROOT / "wiki_armor_db.csv")
    candidates.append(_PROJECT_ROOT / "scraper" / "wiki_armor_db.csv")

    seen: set[str] = set()
    for candidate in candidates:
        key = str(candidate)
        if key in seen:
            continue
        seen.add(key)
        if candidate.is_file():
            return candidate
    return None


def load_armor_data(csv_path: str = DEFAULT_CSV_PATH) -> pd.DataFrame:
    """优先读取 CSV，失败时使用内置兜底数据。所有数值列强制转为 float。"""
    resolved = resolve_csv_path(csv_path)
    if resolved is not None:
        try:
            df = pd.read_csv(resolved, encoding="utf-8-sig")
        except Exception as exc:
            print(f"[警告] 读取 CSV 失败（{resolved}），启动内置数据兜底。错误信息: {exc}")
            df = pd.read_csv(StringIO(DEFAULT_ARMOR_DATA))
    else:
        print("[警告] 未找到 wiki_armor_db.csv，启动内置数据兜底。")
        df = pd.read_csv(StringIO(DEFAULT_ARMOR_DATA))

    if "physical" in df.columns and "physics" not in df.columns:
        df = df.rename(columns={"physical": "physics"})

    for col in NUMERIC_COLUMNS:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce").astype(float)

    return df


def add_element_defense(df: pd.DataFrame) -> pd.DataFrame:
    """整体法防同盟减维：将四种元素抗性打包为单一维度 element_defense。"""
    result = df.copy()
    for col in ELEMENT_COLUMNS:
        if col not in result.columns:
            result[col] = 0.0
        else:
            result[col] = pd.to_numeric(result[col], errors="coerce").astype(float)

    result[ELEMENT_DEFENSE_COLUMN] = (
        result["magic"] + result["fire"] + result["lightning"] + result["holy"]
    ).astype(float)
    return result


def _is_pareto_dominated(
    row_a: pd.Series,
    row_b: pd.Series,
    maximize_cols: tuple[str, ...],
) -> bool:
    """若 row_b 在重量与全属性上全线压制 row_a，则 row_a 为等效废件。"""
    weight_a = float(row_a["weight"])
    weight_b = float(row_b["weight"])
    if weight_b > weight_a:
        return False

    strictly_better = weight_b < weight_a
    for col in maximize_cols:
        val_a = float(row_a[col])
        val_b = float(row_b[col])
        if val_b < val_a:
            return False
        if val_b > val_a:
            strictly_better = True
    return strictly_better


def pareto_filter_part(part_df: pd.DataFrame) -> pd.DataFrame:
    """帕累托非劣过滤 (Pareto Filtering)：剔除单部位内被全线碾压的等效废件。"""
    if part_df.empty:
        return part_df.copy()

    working = part_df.reset_index(drop=True)
    maximize_cols = tuple(
        col for col in PARETO_MAXIMIZE_COLUMNS if col in working.columns
    )
    keep_mask = [True] * len(working)

    for i in range(len(working)):
        if not keep_mask[i]:
            continue
        row_a = working.iloc[i]
        for j in range(len(working)):
            if i == j:
                continue
            if _is_pareto_dominated(row_a, working.iloc[j], maximize_cols):
                keep_mask[i] = False
                break

    return working.loc[keep_mask].reset_index(drop=True)


def pareto_filter_by_part(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, pd.DataFrame]]:
    """对各部位独立执行帕累托清洗，返回合并表与各部位精炼池。"""
    by_part: dict[str, pd.DataFrame] = {}
    filtered_parts: list[pd.DataFrame] = []

    for part in PARTS:
        part_df = df[df["part"] == part].copy()
        filtered = pareto_filter_part(part_df)
        by_part[part] = filtered
        filtered_parts.append(filtered)

    if filtered_parts:
        filtered_df = pd.concat(filtered_parts, ignore_index=True)
    else:
        filtered_df = df.iloc[0:0].copy()

    return filtered_df, by_part


def compute_feasibility_ceiling(by_part: dict[str, pd.DataFrame]) -> dict[str, float]:
    """汇总四部位各属性的理论 Max 天花板，供 O(1) 前置熔断使用。"""
    ceiling: dict[str, float] = {}
    for stat in CEILING_STATS:
        ceiling[stat] = sum(float(part_df[stat].max()) for part_df in by_part.values())
    return ceiling


def check_feasibility_melt(
    requirements: dict[str, float],
    ceiling: dict[str, float],
) -> Optional[dict]:
    """O(1) 可行性前置熔断 (Feasibility Melt)：需求超出天花板则立即返回 fail。"""
    if not requirements:
        return None

    violations: list[str] = []
    for stat, min_val in requirements.items():
        req = float(min_val)
        cap = ceiling.get(stat)
        if cap is None:
            continue
        if req > cap:
            violations.append(f"{stat} 需求 {req:.1f} > 理论天花板 {cap:.1f}")

    if not violations:
        return None

    return {
        "status": "fail",
        "message": (
            "O(1) 前置熔断：弹性主需求超出四部位理论天花板，拒绝空转算力。"
            f" 详情：{'；'.join(violations)}"
        ),
    }


def preprocess_armor_data(
    df: pd.DataFrame,
) -> tuple[pd.DataFrame, dict[str, pd.DataFrame], dict[str, float]]:
    """数据预处理管线：整体法防打包 -> 帕累托清洗 -> 天花板汇总。"""
    enriched = add_element_defense(df)
    filtered_df, by_part = pareto_filter_by_part(enriched)
    ceiling = compute_feasibility_ceiling(by_part)
    return filtered_df, by_part, ceiling


def _merge_soft_targets(
    phys_constraint: Optional[tuple[str, float]],
    elem_constraints: Optional[list[tuple[str, float]]],
    status_constraints: Optional[list[tuple[str, float]]],
) -> dict[str, float]:
    """将 UI 副属性偏好转为弹性目标字典（Soft Constraint 输入）。"""
    soft_targets: dict[str, float] = {}
    for item in (
        ([phys_constraint] if phys_constraint else [])
        + list(elem_constraints or [])
        + list(status_constraints or [])
    ):
        if item is None:
            continue
        stat, value = item
        soft_targets[stat] = max(soft_targets.get(stat, 0.0), float(value))
    return soft_targets


def dehydrate_pool(
    part_df: pd.DataFrame,
    target_stat: str,
    soft_targets: dict[str, float],
    limit: int,
) -> pd.DataFrame:
    """按主目标/物理/法防/韧性综合评分脱水提纯候选池。"""
    if part_df.empty or len(part_df) <= limit:
        return part_df.reset_index(drop=True)

    working = part_df.copy()
    score = working[target_stat].astype(float) * 10.0
    score = score + working["physics"].astype(float) * 3.0
    score = score + working[ELEMENT_DEFENSE_COLUMN].astype(float) * 0.5
    score = score + working["poise"].astype(float) * 2.0
    for soft_stat in soft_targets:
        if soft_stat in working.columns:
            score = score + working[soft_stat].astype(float) * 1.5

    density = score / working["weight"].astype(float).clip(lower=0.1)
    working = working.assign(_elite_score=score, _density=density)
    working = working.sort_values(
        by=["_elite_score", "_density", "physics"],
        ascending=[False, False, False],
    )
    return working.head(limit).drop(columns=["_elite_score", "_density"]).reset_index(drop=True)


def dehydrate_arm_pool(
    arm_df: pd.DataFrame,
    target_stat: str,
    soft_targets: dict[str, float],
    limit: int = ARM_ELITE_LIMIT,
) -> pd.DataFrame:
    """手部脱水提纯：方差极小的手套池硬性压缩至精锐上限。"""
    return dehydrate_pool(arm_df, target_stat, soft_targets, limit)


def poise_step_reward(poise: float) -> float:
    """
    强韧度刚性阶梯打分 (Step Reward Function)。
    49→50 无质变；50→51 / 100→101 触发断层暴涨；中间区间收益平缓。
    """
    p = float(poise)
    if p < 51.0:
        return p * 0.05
    if p < 101.0:
        return POISE_BREAKPOINT_51_BONUS + (p - 51.0) * 0.5
    return (
        POISE_BREAKPOINT_51_BONUS
        + POISE_BREAKPOINT_101_BONUS
        + (p - 101.0) * 0.5
    )


def soft_constraint_penalty(
    soft_values: dict[str, float],
    soft_targets: dict[str, float],
) -> float:
    """弹性松弛约束：未达标按缺口平方惩罚，已达标给予轻微奖励。"""
    penalty = 0.0
    for stat, target in soft_targets.items():
        actual = float(soft_values.get(stat, 0.0))
        gap = float(target) - actual
        if gap > 0.0:
            penalty += SOFT_PENALTY_WEIGHT * (gap ** 2)
        else:
            penalty -= min(abs(gap), float(target) * 0.25) * 0.15
    return penalty


def weight_redline_bonus(weight: float, w_max: float) -> float:
    """
    负重边界高密截断奖励：同档翻滚完全等价，越轻不会更快。
    奖励逼近档位红线 (w_max) 的组合，惩罚远离红线的过轻套装。
    """
    if w_max <= 0.0:
        return 0.0
    fill = float(weight) / float(w_max)
    if fill < WEIGHT_BAND_MIN_RATIO:
        # 过轻：同档内白白浪费减伤空间
        return -WEIGHT_REDLINE_BONUS * (WEIGHT_BAND_MIN_RATIO - fill) * 4.0
    # 高密度贴边区：越接近红线奖励越高（二次曲线）
    band = (fill - WEIGHT_BAND_MIN_RATIO) / (1.0 - WEIGHT_BAND_MIN_RATIO)
    return WEIGHT_REDLINE_BONUS * (band ** 2)


def score_values(
    primary: float,
    physics: float,
    element: float,
    poise: float,
    weight: float,
    soft_values: dict[str, float],
    soft_targets: dict[str, float],
    target_stat: str,
    w_max: float,
) -> float:
    """综合评分：主目标 + 阶梯韧性 + 整体法防 + 弹性惩罚 + 负重贴边。"""
    score = primary * PRIMARY_SCORE_WEIGHT
    if target_stat != "physics":
        score += physics * 8.0
    if target_stat != ELEMENT_DEFENSE_COLUMN:
        score += element * ELEMENT_SCORE_WEIGHT
    score += poise_step_reward(poise)
    score -= soft_constraint_penalty(soft_values, soft_targets)
    # 同档翻滚等价 → 贴档位红线堆防，而非越轻越好
    score += weight_redline_bonus(weight, w_max)
    return score


def _part_records(df: pd.DataFrame) -> list[dict]:
    return df.to_dict("records")


def _to_fast_item(
    item: dict,
    target_stat: str,
    soft_keys: tuple[str, ...],
) -> tuple:
    """热循环专用轻量元组: (item, w, primary, phys, elem, poise, soft_tuple)。"""
    soft_tuple = tuple(float(item.get(k, 0.0)) for k in soft_keys)
    return (
        item,
        float(item["weight"]),
        float(item.get(target_stat, 0.0)),
        float(item.get("physics", 0.0)),
        float(item.get(ELEMENT_DEFENSE_COLUMN, 0.0)),
        float(item.get("poise", 0.0)),
        soft_tuple,
    )


def _build_head_arm_ceiling_fast(
    head_pool: list[tuple],
    arm_pool: list[tuple],
    soft_len: int,
) -> tuple[float, float, float, float, tuple[float, ...]]:
    """头+手理论天花板: primary/phys/elem/poise/soft。"""
    max_primary = max(h[2] for h in head_pool) + max(a[2] for a in arm_pool)
    max_phys = max(h[3] for h in head_pool) + max(a[3] for a in arm_pool)
    max_elem = max(h[4] for h in head_pool) + max(a[4] for a in arm_pool)
    max_poise = max(h[5] for h in head_pool) + max(a[5] for a in arm_pool)
    max_soft = tuple(
        max(h[6][i] for h in head_pool) + max(a[6][i] for a in arm_pool)
        for i in range(soft_len)
    )
    return max_primary, max_phys, max_elem, max_poise, max_soft


def _combo_to_plan(
    combo: dict[str, dict],
    totals: dict[str, float],
    target_stat: str,
    w_max: float,
    score: float,
) -> dict:
    return {
        "combination": {
            "头部": combo["头部"],
            "躯干": combo["躯干"],
            "臂部": combo["臂部"],
            "腿部": combo["腿部"],
        },
        "total_weight": round(float(totals["weight"]), 2),
        "total_stat": round(float(totals.get(target_stat, 0.0)), 2),
        "element_total": round(float(totals.get(ELEMENT_DEFENSE_COLUMN, 0.0)), 2),
        "total_poise": round(float(totals.get("poise", 0.0)), 2),
        "total_physics": round(float(totals.get("physics", 0.0)), 2),
        "score": round(float(score), 2),
        "remaining_weight": round(w_max - float(totals["weight"]), 2),
    }


def search_best_combinations(
    by_part: dict[str, pd.DataFrame],
    w_max: float,
    target_stat: str,
    soft_targets: dict[str, float],
) -> dict:
    """
    方差驱动嵌套循环 (Variance-Driven Loop)：
    躯干 -> 腿部 -> 头部 -> 臂部；胸腿外层重量/分数上界熔断；手部脱水至 9 件。
    """
    soft_keys = tuple(soft_targets.keys())
    soft_len = len(soft_keys)

    chest_df = dehydrate_pool(by_part["躯干"], target_stat, soft_targets, CHEST_ELITE_LIMIT)
    leg_df = dehydrate_pool(by_part["腿部"], target_stat, soft_targets, LEG_ELITE_LIMIT)
    head_df = dehydrate_pool(by_part["头部"], target_stat, soft_targets, HEAD_ELITE_LIMIT)
    arm_df = dehydrate_arm_pool(by_part["臂部"], target_stat, soft_targets)

    chest_pool = sorted(
        (_to_fast_item(r, target_stat, soft_keys) for r in _part_records(chest_df)),
        key=lambda x: x[1],
    )
    leg_pool = sorted(
        (_to_fast_item(r, target_stat, soft_keys) for r in _part_records(leg_df)),
        key=lambda x: x[1],
    )
    head_pool = sorted(
        (_to_fast_item(r, target_stat, soft_keys) for r in _part_records(head_df)),
        key=lambda x: x[1],
    )
    arm_pool = sorted(
        (_to_fast_item(r, target_stat, soft_keys) for r in _part_records(arm_df)),
        key=lambda x: x[1],
    )

    if not chest_pool or not leg_pool or not head_pool or not arm_pool:
        return {
            "status": "fail",
            "message": "防具数据不完整，某个部位没有可选装备。",
        }

    min_leg_w = leg_pool[0][1]
    min_head_w = head_pool[0][1]
    min_arm_w = arm_pool[0][1]
    min_head_arm_w = min_head_w + min_arm_w
    ceil_primary, ceil_phys, ceil_elem, ceil_poise, ceil_soft = _build_head_arm_ceiling_fast(
        head_pool, arm_pool, soft_len
    )

    best_score = float("-inf")
    best_weight = float("-inf")  # 同分时取更重（更贴红线）
    best_combo: Optional[dict[str, dict]] = None
    best_totals: Optional[dict[str, float]] = None

    # plan_2：贴边堆料 — 主目标近峰值时，优先吃满档位红线（绝非越轻越好）
    best_pack_score = float("-inf")
    best_pack_weight = float("-inf")
    best_pack_combo: Optional[dict[str, dict]] = None
    best_pack_totals: Optional[dict[str, float]] = None
    best_pack_primary = float("-inf")

    best_elem_score = float("-inf")
    best_elem_val = float("-inf")
    best_elem_combo: Optional[dict[str, dict]] = None
    best_elem_totals: Optional[dict[str, float]] = None
    best_elem_primary = float("-inf")

    peak_primary = float("-inf")
    visited = 0

    # 若理论最重都够不到红线 85%，放宽截断，避免误杀无解
    max_possible_w = (
        max(c[1] for c in chest_pool)
        + max(l[1] for l in leg_pool)
        + max(h[1] for h in head_pool)
        + max(a[1] for a in arm_pool)
    )
    band_floor = w_max * WEIGHT_BAND_MIN_RATIO
    if max_possible_w < band_floor:
        band_floor = 0.0

    for chest in chest_pool:
        chest_item, chest_w, c_pri, c_phys, c_elem, c_poise, c_soft = chest
        if chest_w + min_leg_w + min_head_arm_w > w_max:
            break

        for legs in leg_pool:
            leg_item, leg_w, l_pri, l_phys, l_elem, l_poise, l_soft = legs
            core_w = chest_w + leg_w
            if core_w + min_head_arm_w > w_max:
                break

            core_pri = c_pri + l_pri
            core_phys = c_phys + l_phys
            core_elem = c_elem + l_elem
            core_poise = c_poise + l_poise
            core_soft = tuple(c_soft[i] + l_soft[i] for i in range(soft_len))

            # 外层分数上界熔断：头手吃满天花板仍打不过当前最优 → 剪枝
            if best_score > float("-inf"):
                opt_soft = {
                    soft_keys[i]: core_soft[i] + ceil_soft[i]
                    for i in range(soft_len)
                }
                opt_score = score_values(
                    primary=core_pri + ceil_primary,
                    physics=core_phys + ceil_phys,
                    element=core_elem + ceil_elem,
                    poise=core_poise + ceil_poise,
                    weight=w_max,
                    soft_values=opt_soft,
                    soft_targets=soft_targets,
                    target_stat=target_stat,
                    w_max=w_max,
                )
                if opt_score < best_score:
                    continue

            for head in head_pool:
                head_item, head_w, h_pri, h_phys, h_elem, h_poise, h_soft = head
                three_w = core_w + head_w
                if three_w + min_arm_w > w_max:
                    break

                for arms in arm_pool:
                    arm_item, arm_w, a_pri, a_phys, a_elem, a_poise, a_soft = arms
                    total_w = three_w + arm_w
                    if total_w > w_max:
                        break

                    # 负重边界高密截断：同档内过轻组合无法吃满减伤，直接跳过
                    if total_w < band_floor:
                        continue

                    visited += 1
                    primary = core_pri + h_pri + a_pri
                    physics = core_phys + h_phys + a_phys
                    element = core_elem + h_elem + a_elem
                    poise = core_poise + h_poise + a_poise
                    soft_vals = {
                        soft_keys[i]: core_soft[i] + h_soft[i] + a_soft[i]
                        for i in range(soft_len)
                    }
                    score = score_values(
                        primary=primary,
                        physics=physics,
                        element=element,
                        poise=poise,
                        weight=total_w,
                        soft_values=soft_vals,
                        soft_targets=soft_targets,
                        target_stat=target_stat,
                        w_max=w_max,
                    )

                    combo = {
                        "躯干": chest_item,
                        "腿部": leg_item,
                        "头部": head_item,
                        "臂部": arm_item,
                    }
                    totals = {
                        "weight": total_w,
                        target_stat: primary,
                        "physics": physics,
                        ELEMENT_DEFENSE_COLUMN: element,
                        "poise": poise,
                        **soft_vals,
                    }

                    if primary > peak_primary:
                        peak_primary = primary

                    # 同分取更重：同档翻滚等价，贴红线更能堆防
                    if score > best_score or (
                        score == best_score and total_w > best_weight
                    ):
                        best_score = score
                        best_weight = total_w
                        best_combo = combo
                        best_totals = totals

                    # plan_2：主目标近峰值时，优先贴满档位红线
                    if primary >= peak_primary * 0.9:
                        if total_w > best_pack_weight or (
                            total_w == best_pack_weight and score > best_pack_score
                        ):
                            best_pack_score = score
                            best_pack_weight = total_w
                            best_pack_combo = combo
                            best_pack_totals = totals
                            best_pack_primary = primary

                    if primary >= peak_primary * 0.8:
                        if element > best_elem_val or (
                            element == best_elem_val and score > best_elem_score
                        ):
                            best_elem_score = score
                            best_elem_val = element
                            best_elem_combo = combo
                            best_elem_totals = totals
                            best_elem_primary = primary

    if best_combo is None or best_totals is None:
        return {
            "status": "fail",
            "message": (
                f"负重预算过低（当前: {w_max:.2f}），无法凑齐任意一套防具。"
                "建议提高耐力负重，或选择部分裸奔！"
            ),
        }

    if best_pack_combo is None or best_pack_primary < peak_primary * 0.9:
        best_pack_combo = best_combo
        best_pack_totals = best_totals
        best_pack_score = best_score
    if best_elem_combo is None or best_elem_primary < peak_primary * 0.8:
        best_elem_combo = best_combo
        best_elem_totals = best_totals
        best_elem_score = best_score

    soft_gap_ratio = 0.0
    if soft_targets:
        gaps = [
            max(0.0, float(target) - float(best_totals.get(stat, 0.0)))
            / max(float(target), 1.0)
            for stat, target in soft_targets.items()
        ]
        soft_gap_ratio = sum(gaps) / len(gaps)

    return {
        "status": "success",
        "visited": visited,
        "arm_pool_size": len(arm_pool),
        "fallback_triggered": soft_gap_ratio > 0.35,
        "plan_1": _combo_to_plan(best_combo, best_totals, target_stat, w_max, best_score),
        "plan_2": _combo_to_plan(
            best_pack_combo, best_pack_totals, target_stat, w_max, best_pack_score
        ),
        "plan_3": _combo_to_plan(
            best_elem_combo, best_elem_totals, target_stat, w_max, best_elem_score
        ),
    }


def calculate_best_combination(
    player_max: float,
    weapon_weight: float,
    roll_ratio: float,
    target_stat: str,
    phys_constraint: Optional[tuple[str, float]] = None,
    elem_constraints: Optional[list[tuple[str, float]]] = None,
    status_constraints: Optional[list[tuple[str, float]]] = None,
    csv_path: str = DEFAULT_CSV_PATH,
) -> dict:
    """
    启发式剪枝寻优入口。
    可用负重 w_max = (player_max * roll_ratio) - weapon_weight。
    """
    try:
        player_max = float(player_max)
        weapon_weight = float(weapon_weight)
        roll_ratio = float(roll_ratio)
        w_max = (player_max * roll_ratio) - weapon_weight

        if w_max <= 0:
            return {
                "status": "fail",
                "message": (
                    f"可用防具负重不足（当前: {w_max:.2f}）。"
                    "请降低武器重量或提高面板负重/翻滚档位。"
                ),
            }

        df = load_armor_data(csv_path)
        target_stats = target_stats_for_df(df)
        if target_stat not in target_stats:
            return {
                "status": "fail",
                "message": (
                    f"未知优化目标 '{target_stat}'。"
                    f"可选: {', '.join(sorted(target_stats))}"
                ),
            }

        soft_targets = _merge_soft_targets(
            phys_constraint,
            elem_constraints,
            status_constraints,
        )

        _, by_part, ceiling = preprocess_armor_data(df)
        if any(part_df.empty for part_df in by_part.values()):
            return {"status": "fail", "message": "防具数据不完整，某个部位没有可选装备。"}

        melt = check_feasibility_melt(soft_targets, ceiling)
        if melt is not None:
            return melt

        result = search_best_combinations(by_part, w_max, target_stat, soft_targets)
        if result["status"] != "success":
            return result

        return {
            "status": "success",
            "w_max": round(w_max, 2),
            "fallback_triggered": bool(result.get("fallback_triggered", False)),
            "visited": int(result.get("visited", 0)),
            "arm_pool_size": int(result.get("arm_pool_size", 0)),
            "plan_1": result["plan_1"],
            "plan_2": result["plan_2"],
            "plan_3": result["plan_3"],
        }
    except Exception as exc:
        return {
            "status": "fail",
            "message": f"寻优过程异常中断：{exc}",
        }


def _print_plan(title: str, plan: dict, target_stat: str) -> None:
    print(f"\n{title}  score={plan.get('score', 0)}")
    for part in PARTS:
        item = plan["combination"][part]
        print(
            f"  - {part}: {item['name']} "
            f"(重 {item['weight']}, {target_stat}={item.get(target_stat, 0)}, "
            f"phys={item.get('physics', 0)}, poise={item.get('poise', 0)})"
        )
    print(
        f">> 总重 {plan['total_weight']} | 剩余 {plan['remaining_weight']} | "
        f"{target_stat}={plan['total_stat']} | 法防={plan['element_total']} | "
        f"韧性={plan.get('total_poise', 0)}"
    )


if __name__ == "__main__":
    import sys

    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    csv_path = DEFAULT_CSV_PATH
    print("=" * 60)
    print("[交界地万事通] 算法重构冒烟测试")
    print("=" * 60)

    raw_df = load_armor_data(csv_path)
    raw_count = len(raw_df)
    filtered_df, by_part, ceiling = preprocess_armor_data(raw_df)
    filtered_count = len(filtered_df)

    print(f"\n原始数据 {raw_count} 条 -> 帕累托清洗后剩余 {filtered_count} 条")
    for part in PARTS:
        before = len(raw_df[raw_df["part"] == part])
        after = len(by_part[part])
        print(f"  {part}: {before} -> {after}")

    arm_elite = dehydrate_arm_pool(by_part["臂部"], "physics", {})
    print(f"\n[手部脱水] 臂部 {len(by_part['臂部'])} -> {len(arm_elite)} 件精锐")

    print("\n[阶梯跳跃打分抽样]")
    for p in (49.0, 50.0, 51.0, 52.0, 100.0, 101.0):
        print(f"  poise={p:.0f} -> reward={poise_step_reward(p):.1f}")

    print("\n[负重档位贴边抽样] w_max=26.94（中负重红线）")
    for w in (18.0, 22.9, 24.0, 26.0, 26.9):
        print(f"  weight={w:.1f} -> redline_bonus={weight_redline_bonus(w, 26.94):.1f}")

    cases = [
        {
            "name": "中负重 poise 最大化",
            "kwargs": {
                "player_max": 60.0,
                "weapon_weight": 15.0,
                "roll_ratio": 0.699,
                "target_stat": "poise",
            },
        },
        {
            "name": "物理主堆 + 弹性火抗/免疫",
            "kwargs": {
                "player_max": 60.0,
                "weapon_weight": 15.0,
                "roll_ratio": 0.699,
                "target_stat": "physics",
                "elem_constraints": [("fire", 40.0)],
                "status_constraints": [("immunity", 80.0)],
            },
        },
        {
            "name": "极端低负重 — 应优雅失败",
            "kwargs": {
                "player_max": 20.0,
                "weapon_weight": 18.0,
                "roll_ratio": 0.299,
                "target_stat": "focus",
            },
        },
        {
            "name": "O(1) 熔断 — 不可能需求",
            "kwargs": {
                "player_max": 80.0,
                "weapon_weight": 10.0,
                "roll_ratio": 0.699,
                "target_stat": "physics",
                "phys_constraint": ("physics", 999.0),
            },
        },
    ]

    for case in cases:
        print("\n" + "-" * 60)
        print(f"[测试] {case['name']}")
        t0 = time.perf_counter()
        result = calculate_best_combination(csv_path=csv_path, **case["kwargs"])
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        print(f"  耗时: {elapsed_ms:.1f} ms")

        if result["status"] != "success":
            print(f"  [FAIL] {result['message']}")
            continue

        print(
            f"  w_max={result['w_max']} | visited={result.get('visited')} | "
            f"arm_pool={result.get('arm_pool_size')} | "
            f"fallback={result.get('fallback_triggered')}"
        )
        _print_plan("  plan_1 极致堆料", result["plan_1"], case["kwargs"]["target_stat"])
        _print_plan("  plan_2 贴边堆料", result["plan_2"], case["kwargs"]["target_stat"])
        _print_plan("  plan_3 全能法防", result["plan_3"], case["kwargs"]["target_stat"])

    print("\n" + "=" * 60)
    print("[OK] 算法重构测试完毕")
    print("=" * 60)
