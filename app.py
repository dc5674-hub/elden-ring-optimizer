import importlib
import inspect
from typing import Iterable

import streamlit as st

import solver as _solver_module
importlib.reload(_solver_module)
from solver import DEFAULT_CSV_PATH, calculate_best_combination, load_armor_data

STAT_OPTIONS = {
    "focus": "理智度（防发狂/睡眠）",
    "immunity": "免疫力（防毒/腐败）",
    "robustness": "健壮度（防出血/冻伤）",
    "poise": "强韧度（硬直/削韧）",
    "fire": "火击",
    "physics": "物理（总减伤）",
    "strike": "抗打击",
    "slash": "抗斩击",
    "thrust": "抗突刺",
    "magic": "魔力",
    "lightning": "雷击",
    "holy": "圣击",
    "death": "抗死度",
}

STAT_LABELS = {
    "weight": "重量",
    "physics": "物理",
    "strike": "抗打击",
    "slash": "抗斩击",
    "thrust": "抗突刺",
    "magic": "魔力",
    "fire": "火击",
    "lightning": "雷击",
    "holy": "圣击",
    "immunity": "免疫力",
    "robustness": "健壮度",
    "focus": "理智度",
    "death": "抗死度",
    "poise": "强韧度",
}

PARTS = ("头部", "躯干", "臂部", "腿部")
PART_ICONS = {"头部": "🪖", "躯干": "🦺", "臂部": "🧤", "腿部": "👢"}

ROLL_OPTIONS = {
    "轻负重 (<30%)": 0.299,
    "中负重 (<70%)": 0.699,
    "重负重 (<100%)": 1.0,
}

# 弹性松弛约束：滑块=期望参考值（非硬及格线），0=不启用
PHYS_SOFT_OPTIONS = {
    "physics": ("普通物理", 0.0, 50.0, 0.0, 1.0),
    "strike": ("抗打击", 0.0, 50.0, 0.0, 1.0),
    "slash": ("抗斩击", 0.0, 50.0, 0.0, 1.0),
    "thrust": ("抗突刺", 0.0, 50.0, 0.0, 1.0),
}

ELEM_SOFT_OPTIONS = {
    "magic": ("魔力", 0.0, 50.0, 0.0, 1.0),
    "fire": ("火击", 0.0, 50.0, 0.0, 1.0),
    "lightning": ("雷击", 0.0, 50.0, 0.0, 1.0),
    "holy": ("圣击", 0.0, 50.0, 0.0, 1.0),
}

STATUS_SOFT_OPTIONS = {
    "immunity": ("免疫力", 0.0, 150.0, 0.0, 5.0),
    "robustness": ("健壮度", 0.0, 150.0, 0.0, 5.0),
    "focus": ("理智度", 0.0, 150.0, 0.0, 5.0),
    "death": ("抗死度", 0.0, 150.0, 0.0, 5.0),
}

PLAN_TABS = [
    ("plan_1", "🥇 极致堆料流 (综合评分最优)"),
    ("plan_2", "🥈 贴边堆料流 (吃满档位红线)"),
    ("plan_3", "🥉 全能水桶流 (整体法防)"),
]

DARK_CSS = """
<style>
    .stApp {
        background: linear-gradient(160deg, #0d0d0f 0%, #1a1a22 45%, #12121a 100%);
        color: #e8e6e3;
    }
    [data-testid="stSidebar"] {
        background-color: #14141c;
        border-right: 1px solid #2a2a35;
    }
    h1, h2, h3, p, label, span {
        color: #e8e6e3 !important;
    }
    div[data-testid="stMetric"] {
        background: #1c1c26;
        border: 1px solid #3d3520;
        border-radius: 10px;
        padding: 0.6rem 0.8rem;
    }
    div[data-testid="stMetricValue"] {
        color: #d4af37 !important;
    }
    .armor-card {
        background: #181820;
        border: 1px solid #2f2f3a;
        border-radius: 12px;
        padding: 1rem 1.1rem;
        min-height: 220px;
        box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
    }
    .armor-card h4 {
        color: #d4af37 !important;
        margin-bottom: 0.4rem;
    }
    .armor-name {
        font-size: 1.05rem;
        font-weight: 700;
        color: #f5f0e6 !important;
        margin-bottom: 0.8rem;
    }
    .stat-line {
        font-size: 0.88rem;
        line-height: 1.55;
        color: #b8b4aa !important;
    }
    .stat-highlight {
        color: #ff6b4a !important;
        font-weight: 700;
    }
    .hero-tag {
        display: inline-block;
        padding: 0.2rem 0.65rem;
        border-radius: 999px;
        border: 1px solid #4a4030;
        color: #d4af37;
        font-size: 0.78rem;
        letter-spacing: 0.04em;
        margin-bottom: 0.8rem;
    }
    .soft-hint {
        font-size: 0.82rem;
        color: #9a958a !important;
        margin-bottom: 0.6rem;
    }
</style>
"""


@st.cache_data(show_spinner=False)
def get_available_target_stats(csv_path: str = DEFAULT_CSV_PATH) -> tuple[str, ...]:
    df = load_armor_data(csv_path)
    return tuple(k for k in STAT_OPTIONS if k in df.columns)


def _collect_soft_sliders(
    title: str,
    options: dict,
    available: Iterable[str],
    max_active: int = 2,
) -> list:
    """自由裁量弹性滑块：0=关闭；>0 作为 Soft Constraint 期望参考值。"""
    st.markdown(f"**{title}**")
    st.markdown(
        '<div class="soft-hint">拖动滑块设定弹性期望（非硬门槛）。0 = 不启用。</div>',
        unsafe_allow_html=True,
    )
    collected: list[tuple[str, float]] = []
    for key, (label, lo, hi, default, step) in options.items():
        if key not in available:
            continue
        value = st.slider(
            label,
            min_value=float(lo),
            max_value=float(hi),
            value=float(default),
            step=float(step),
            key=f"soft_{key}",
            help="弹性松弛约束：未达标会扣分，但不会直接判死刑。",
        )
        if value > 0.0:
            collected.append((key, float(value)))

    if len(collected) > max_active:
        st.caption(f"已启用 {len(collected)} 项，建议不超过 {max_active} 项以免拉扯过散。")
    return collected


def render_armor_card(part: str, item: dict, target_stat: str) -> None:
    target_val = float(item[target_stat])
    target_label = STAT_LABELS[target_stat]
    rows = []
    for key, label in STAT_LABELS.items():
        if key == "weight" or key not in item:
            continue
        css = "stat-highlight" if key == target_stat else ""
        rows.append(
            f'<div class="stat-line"><span class="{css}">{label}: {float(item[key]):.1f}</span></div>'
        )

    icon = PART_ICONS.get(part, "")
    st.markdown(
        f"""
        <div class="armor-card">
            <h4>{icon} {part}</h4>
            <div class="armor-name">{item["name"]}</div>
            <div class="stat-line">重量: {float(item["weight"]):.1f} | 优化项 {target_label}: {target_val:.1f}</div>
            {''.join(rows)}
        </div>
        """,
        unsafe_allow_html=True,
    )


def render_plan_tab(plan: dict, target_stat: str, w_max: float) -> None:
    total_weight = float(plan["total_weight"])
    usage_ratio = total_weight / w_max if w_max > 0 else 0.0

    # 负重过载红牌：≥ 95% 档位预算
    if usage_ratio >= 0.95:
        st.error("负重已接近临界值！即将进入「翻滚困难」状态！")

    c1, c2, c3, c4 = st.columns(4)
    with c1:
        st.metric("总负重", f"{total_weight:.1f}")
    with c2:
        st.metric("剩余负重", f"{float(plan['remaining_weight']):.1f}")
    with c3:
        st.metric(f"累计{STAT_LABELS[target_stat]}", f"{float(plan['total_stat']):.1f}")
    with c4:
        st.metric("预算占用", f"{usage_ratio * 100:.0f}%")

    if "score" in plan:
        st.caption(f"综合评分: {float(plan['score']):.1f} · 整体法防: {float(plan.get('element_total', 0)):.1f}")

    st.subheader("推荐四件套")
    cols = st.columns(4)
    for col, part in zip(cols, PARTS):
        with col:
            render_armor_card(part, plan["combination"][part], target_stat)


st.set_page_config(
    page_title="交界地万事通",
    page_icon="🛡️",
    layout="wide",
    initial_sidebar_state="expanded",
)

_sig = inspect.signature(calculate_best_combination).parameters
if "player_max" not in _sig:
    st.error("solver.py 版本不匹配，请关闭所有 Streamlit 窗口后重新双击 run.bat 启动。")
    st.stop()

st.markdown(DARK_CSS, unsafe_allow_html=True)

st.markdown('<div class="hero-tag">ELDEN RING ARMOR OPTIMIZER</div>', unsafe_allow_html=True)
st.title("交界地万事通")
st.caption("智能散搭防具助手 · 弹性松弛约束 · Wiki 全量 558 件寻优")

with st.sidebar:
    st.header("配装参数")
    player_max = st.number_input(
        "👤 面板最大负重", min_value=1.0, max_value=200.0, value=60.0, step=0.1
    )
    weapon_weight = st.number_input(
        "⚔️ 武器+护符总重", min_value=0.0, max_value=100.0, value=15.0, step=0.1
    )

    roll_label = st.selectbox(
        "🏃 期望翻滚档位",
        options=list(ROLL_OPTIONS.keys()),
        index=1,
        help="同档翻滚完全等价；算法会贴着档位红线堆防，而非越轻越好。",
    )
    roll_ratio = ROLL_OPTIONS[roll_label]

    available_stats = get_available_target_stats()
    available_set = frozenset(available_stats)
    default_idx = available_stats.index("poise") if "poise" in available_stats else 0
    target_stat = st.selectbox(
        "🎯 核心目标 (必选)",
        options=available_stats,
        format_func=lambda k: STAT_OPTIONS[k],
        index=default_idx,
    )

    st.divider()
    st.subheader("弹性副属性（自由裁量）")
    st.caption("滑块是 Soft Constraint：拉高会引导散搭，但不会一票否决。")

    # 物理：单选一条主物理偏好（与旧 phys_constraint 签名对齐）
    phys_enabled = st.selectbox(
        "⚔️ 兼顾物理维度",
        options=["不启用"] + [k for k in PHYS_SOFT_OPTIONS if k in available_set],
        format_func=lambda k: "不启用" if k == "不启用" else PHYS_SOFT_OPTIONS[k][0],
    )
    phys_constraint = None
    if phys_enabled != "不启用":
        label, lo, hi, default, step = PHYS_SOFT_OPTIONS[phys_enabled]
        phys_val = st.slider(
            f"{label} 弹性期望",
            min_value=float(lo) if lo > 0 else 1.0,
            max_value=float(hi),
            value=20.0,
            step=float(step),
            key="soft_phys_value",
            help="弹性期望参考值，未达标仅扣分。",
        )
        phys_constraint = (phys_enabled, float(phys_val))

    with st.expander("🔥 元素抗性弹性滑块", expanded=False):
        elem_constraints = _collect_soft_sliders(
            "元素（建议最多 2 项）",
            ELEM_SOFT_OPTIONS,
            available_set,
            max_active=2,
        )

    with st.expander("🧪 异常抗性弹性滑块", expanded=False):
        status_constraints = _collect_soft_sliders(
            "异常（建议最多 2 项）",
            STATUS_SOFT_OPTIONS,
            available_set,
            max_active=2,
        )

    st.divider()
    w_max_preview = (player_max * roll_ratio) - weapon_weight
    st.markdown(f"**预估可用防具负重:** `{w_max_preview:.1f}`")
    st.markdown(f"**档位红线占用建议:** `≥ {w_max_preview * 0.85:.1f}`（同档贴边堆防）")
    st.markdown("**场景提示**")
    st.markdown("- 癫火/发狂 → 理智度")
    st.markdown("- 腐败湖 → 免疫力")
    st.markdown("- 出血 PVP → 健壮度")
    st.markdown("- 火龙 → 火击")
    st.markdown("- 硬直/削韧 → 强韧度")

with st.spinner("交界地寻优中…"):
    result = calculate_best_combination(
        player_max=player_max,
        weapon_weight=weapon_weight,
        roll_ratio=roll_ratio,
        target_stat=target_stat,
        phys_constraint=phys_constraint,
        elem_constraints=elem_constraints,
        status_constraints=status_constraints,
        csv_path=DEFAULT_CSV_PATH,
    )

if result["status"] == "fail":
    # 无解温柔提示
    st.info(f"寻优未果：{result['message']}")
    st.caption("可尝试：提高耐力负重、放宽翻滚档位、降低弹性副属性期望，或更换核心目标。")
else:
    w_max = float(result["w_max"])

    if result.get("fallback_triggered"):
        st.info(
            "弹性副属性拉扯过猛，交界地已为您温柔降级："
            "在保障核心目标的前提下展示最接近的散搭方案。"
        )

    if result.get("visited") is not None:
        st.caption(
            f"热循环访问 {result.get('visited')} 组 · "
            f"手部精锐池 {result.get('arm_pool_size', '-')} 件 · "
            f"档位预算 {w_max:.2f}"
        )

    tab_labels = [label for _, label in PLAN_TABS]
    tabs = st.tabs(tab_labels)

    for tab, (plan_key, _) in zip(tabs, PLAN_TABS):
        with tab:
            render_plan_tab(result[plan_key], target_stat, w_max)

    with st.expander("查看原始 JSON"):
        st.json(result)
