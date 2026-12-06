"""AdCraft AI - Streamlit UI (українською).  Запуск: streamlit run app.py

Бічна панель: логотип, розділи, вибір ШІ та ключ. У головній частині показується лише обраний розділ,
тож сторінку не треба гортати. Деталі перевірки відкриваються в модальному вікні.
"""
import inspect
import json
import os
import re
import uuid
from typing import Optional
from collections import OrderedDict
from dataclasses import asdict
from html import escape
from pathlib import Path

import streamlit as st

import rules_monitor
from angles import CAMPAIGNS, generate_angles, has_placeholders, overlay_problem
from generator import AnthropicProvider, DemoProvider, OpenAICompatProvider, generate_variants, read_products, run_batch, to_csv
from validator import (
    CATEGORY_NAMES,
    CATEGORY_RULES,
    CONFIDENCE_LABELS,
    RULE_LABELS,
    SEVERITY_LABELS,
    autofix,
    load_rules,
    suggest_fixes,
    validate_field,
    weighted_len,
)

HERE = Path(__file__).parent
LOGO = HERE / "assets" / "logo.png"
FAVICON = HERE / "assets" / "favicon.png"

st.set_page_config(
    page_title="AdCraft AI",
    page_icon=str(FAVICON) if FAVICON.exists() else "🧪",
    layout="wide",
    initial_sidebar_state="expanded",
)
rules = load_rules()
platforms = rules["platforms"]

# ----------------------------------------------------- survive a page reload --
# Streamlit starts a fresh session on every page load, so leaving the page (a source link opened in the
# same tab, the Back button, F5) used to wipe everything generated. We keep a copy on the server under a
# random id stored in the URL (?s=...) and put it back on the next load. API keys are never stored.
DATA_KEYS = ("variants", "angles", "results")
WIDGET_KEYS = (
    "nav", "mode", "gen_kind", "gen_topic", "gen_brand", "gen_usp", "gen_cta", "gen_lang", "gen_platform",
    "gen_campaign", "gen_proof", "gen_offer", "chk_platform", "chk_text",
)
PERSISTED_KEYS = DATA_KEYS + WIDGET_KEYS
STORE_LIMIT = 200


@st.cache_resource
def _saved_sessions() -> "OrderedDict[str, dict]":
    return OrderedDict()


def _persisted(key: str) -> bool:
    return key in PERSISTED_KEYS or key.startswith("chk_field_")


def restore_session() -> None:
    if st.session_state.get("_restored"):
        return
    st.session_state["_restored"] = True  # only once per browser tab, so later runs never overwrite fresh input
    sid = st.query_params.get("s")
    if not sid or not re.fullmatch(r"[0-9a-f]{32}", sid):
        st.query_params["s"] = uuid.uuid4().hex
        return
    for k, v in _saved_sessions().get(sid, {}).items():
        st.session_state.setdefault(k, v)


def save_session() -> None:
    sid = st.query_params.get("s")
    if not sid:
        return
    store = _saved_sessions()
    store[sid] = {k: v for k, v in st.session_state.items() if _persisted(k)}
    store.move_to_end(sid)
    while len(store) > STORE_LIMIT:
        store.popitem(last=False)


def keep_widget_values() -> None:
    """Streamlit forgets the value of a widget that is not drawn in a run. Only one section is drawn at a
    time, so without this the form would be empty after visiting another section."""
    for k in list(st.session_state.keys()):
        if _persisted(k) and k not in DATA_KEYS:
            st.session_state[k] = st.session_state[k]


restore_session()
keep_widget_values()

# -------------------------------------------------------------- constants --
PLATFORM_UA = {"google_ads": "Google Ads", "meta": "Meta (Facebook / Instagram)", "tiktok": "TikTok"}
FIELD_UA = {
    "headline": "Заголовок",
    "description": "Опис",
    "primary_text": "Основний текст",
    "ad_text": "Текст оголошення",
    "brand_name": "Назва бренду",
}
STATUS_UA = {
    "pass": ("🟢", "Все добре", "#22a06b"),
    "fixed": ("🛠️", "Виправлено автоматично", "#3b82f6"),
    "needs review": ("🔵", "Перевірити вручну", "#8b5cf6"),
    "rejected": ("🔴", "Відхилено", "#e5484d"),
}
PRODUCT_COLS = {"product": "Товар", "brand": "Бренд", "usp": "Чим хороший", "cta": "Заклик", "language": "Мова"}
LANGS = {"Українська": "uk", "English": "en"}

NAV = {
    "gen": "Генерація",
    "check": "Перевірка тексту",
    "batch": "Пакет із CSV",
    "rules": "Правила та джерела",
    "monitor": "Монітор політик",
}
NAV_INTRO = {
    "gen": "Опиши товар — ШІ напише варіанти, а код одразу їх перевірить.",
    "check": "Встав будь-який рекламний текст і отримай вердикт із поясненнями та джерелами правил.",
    "batch": "Багато товарів за раз: завантаж CSV, отримай перевірені тексти для всіх платформ.",
    "rules": "Кожне правило перевірки з посиланням на сторінку платформи і рівнем довіри до джерела.",
    "monitor": "Програма запам'ятовує текст сторінок-джерел і показує, коли платформа щось змінила.",
}

DEMO = "Демо (без ключа)"
AI_MODES = {
    "Gemini (є безкоштовний рівень)": {
        "kind": "openai", "env": "GEMINI_API_KEY", "model": "gemini-flash-lite-latest",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "placeholder": "AIza…",
        "guide": [
            "Відкрий [Google AI Studio → API keys](https://aistudio.google.com/app/apikey) і увійди через Google-акаунт.",
            "Натисни **Create API key**, обери або створи проєкт.",
            "Скопіюй ключ (починається з `AIza`) і встав у поле вище.",
            "Безкоштовний рівень має ліміти запитів на хвилину й добу: [ліміти](https://ai.google.dev/gemini-api/docs/rate-limits).",
            "Порада: у [Google Cloud → Credentials](https://console.cloud.google.com/apis/credentials) обмеж ключ лише "
            "до *Generative Language API*, щоб його не можна було використати деінде.",
        ],
        "models": "https://ai.google.dev/gemini-api/docs/models",
        "note": "На безкоштовному рівні Google може використовувати запити для покращення моделей — не надсилай даних клієнтів.",
    },
    "DeepSeek (дуже дешево)": {
        "kind": "openai", "env": "DEEPSEEK_API_KEY", "model": "deepseek-flash",
        "base_url": "https://api.deepseek.com",
        "placeholder": "sk-…",
        "guide": [
            "Зареєструйся на [platform.deepseek.com](https://platform.deepseek.com/).",
            "Поповни баланс на кілька доларів: [Top up](https://platform.deepseek.com/top_up). Без балансу API не відповідає.",
            "Створи ключ на сторінці [API keys](https://platform.deepseek.com/api_keys) → **Create new API key**.",
            "Скопіюй його одразу (починається з `sk-`): повторно сервіс ключ не покаже.",
            "Ціни за токени: [pricing](https://api-docs.deepseek.com/quick_start/pricing). Сотня оголошень коштує центи.",
        ],
        "models": "https://api-docs.deepseek.com/",
        "note": "Оплата лише за використання; щомісячної підписки немає.",
    },
    "Claude API": {
        "kind": "anthropic", "env": "ANTHROPIC_API_KEY", "model": "claude-sonnet-5-5",
        "placeholder": "sk-ant-…",
        "guide": [
            "Увійди в [Claude Console](https://console.anthropic.com/). Це окремий від claude.ai кабінет.",
            "Поповни баланс у [Billing](https://console.anthropic.com/settings/billing): підписка Claude Pro/Max "
            "**не** включає API.",
            "Створи ключ у [API keys](https://console.anthropic.com/settings/keys) → **Create Key**.",
            "Скопіюй ключ (починається з `sk-ant-`): повторно його не покажуть.",
        ],
        "models": "https://docs.anthropic.com/en/docs/about-claude/models",
        "note": "Найякісніші тексти, але платно з першого запиту.",
    },
}

# Newer Streamlit uses width="stretch"; older versions only know use_container_width=True.
BTN_STRETCH = {"width": "stretch"} if "width" in inspect.signature(st.button).parameters else {"use_container_width": True}
DF_STRETCH = {"width": "stretch"} if "width" in inspect.signature(st.dataframe).parameters else {"use_container_width": True}

# ------------------------------------------------------------------ style --
FONT = HERE / "assets" / "fonts" / "Univermag-Regular.otf"
if FONT.exists():  # display font for the logo and headings only: caps-only, so body text stays in Manrope
    import base64 as _b64

    st.markdown(
        "<style>@font-face {font-family:'Univermag'; src:url(data:font/otf;base64,"
        + _b64.b64encode(FONT.read_bytes()).decode()
        + ") format('opentype'); font-display:swap;}</style>",
        unsafe_allow_html=True,
    )

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Manrope:wght@400;500;600;700;800&display=swap');

:root {
  --bg:#0a0b17; --panel:#11132a; --panel2:#161936; --line:rgba(139,92,246,.18);
  --text:#e8e9f7; --muted:#9a9cc0; --violet:#8b5cf6; --blue:#3b82f6; --cyan:#22d3ee;
  --grad:linear-gradient(135deg,#3b82f6 0%,#8b5cf6 55%,#c084fc 100%);
}
html, body, [class*="st-"]:not([data-testid="stIconMaterial"]), .stMarkdown, .stTextInput, .stSelectbox, button, input, textarea {
  font-family:'Manrope', system-ui, sans-serif !important;
}
[data-testid="stSidebarContent"] {overflow-x:hidden;}
[data-testid="stSidebarContent"] a, [data-testid="stSidebarContent"] code {overflow-wrap:anywhere;}
h1, h2, h3, h4 {font-family:'Manrope', sans-serif !important; font-weight:800 !important; letter-spacing:-.02em;}
.stApp {
  background:
    radial-gradient(1100px 500px at 85% -10%, rgba(139,92,246,.16), transparent 60%),
    radial-gradient(800px 400px at -10% 110%, rgba(59,130,246,.10), transparent 60%),
    var(--bg);
}
.block-container {padding-top:2.2rem; max-width:1180px;}
header[data-testid="stHeader"] {background:transparent;}

/* sidebar */
section[data-testid="stSidebar"] {background:linear-gradient(180deg,#0e1024 0%,#0a0b17 100%); border-right:1px solid var(--line);}
.brand {display:flex; align-items:center; gap:.7rem; margin:.2rem 0 1.1rem;}
.brand img {width:46px; height:46px; border-radius:12px; box-shadow:0 0 22px rgba(139,92,246,.45);}
.brand .name {font-family:'Univermag', 'Manrope', sans-serif; font-weight:400; font-size:1.05rem; line-height:1.15; letter-spacing:.04em;
  background:linear-gradient(90deg,#fff 0%,#c4b5fd 60%,#60a5fa 100%); -webkit-background-clip:text;
  background-clip:text; -webkit-text-fill-color:transparent;}
.brand .tag {font-size:.74rem; color:var(--muted); margin-top:.15rem;}
.side-label {font-size:.72rem; text-transform:uppercase; letter-spacing:.09em; color:var(--muted); margin:.9rem 0 .35rem;}
section[data-testid="stSidebar"] div[role="radiogroup"] label {
  padding:.48rem .65rem; border-radius:10px; margin-bottom:2px; width:100%; transition:background .15s ease;
}
section[data-testid="stSidebar"] div[role="radiogroup"] label:hover {background:rgba(139,92,246,.10);}
section[data-testid="stSidebar"] div[role="radiogroup"] label:has(input:checked) {
  background:linear-gradient(90deg,rgba(59,130,246,.18),rgba(139,92,246,.22)); box-shadow:inset 0 0 0 1px var(--line);
}
section[data-testid="stSidebar"] div[role="radiogroup"] label > div:first-child {display:none;}

/* page head */
.page-head h1 span {font-family:inherit !important;}
.page-head h1 {margin:0; font-size:1.9rem; font-family:'Univermag', 'Manrope', sans-serif !important; font-weight:400 !important; letter-spacing:.05em;}
.mode-cmp {width:100%; border-collapse:collapse; font-size:.85rem; margin:-.2rem 0 1rem;}
.mode-cmp th, .mode-cmp td {border:none !important; padding:.35rem .7rem; text-align:left; vertical-align:top; color:var(--muted);}
.mode-cmp tr + tr th, .mode-cmp tr + tr td {border-top:1px solid rgba(139,92,246,.15) !important;}
.mode-cmp th:first-child {width:16%; font-weight:600; white-space:nowrap;}
.mode-cmp td {color:var(--text);}
.angle-title {font-family:'Univermag', 'Manrope', sans-serif; font-size:1.05rem; letter-spacing:.05em; margin:.1rem 0 .5rem;}
.page-head p {color:var(--muted); margin:.3rem 0 1.2rem; font-size:1rem;}
.grad-text {background:var(--grad); -webkit-background-clip:text; background-clip:text; -webkit-text-fill-color:transparent;}

/* cards & containers */
div[data-testid="stVerticalBlockBorderWrapper"]:has(> div > div > div.card-marker),
div[data-testid="stForm"], div[data-testid="stExpander"] details {
  background:rgba(17,19,42,.72) !important; border:1px solid var(--line) !important; border-radius:16px !important;
}
div[data-testid="stVerticalBlockBorderWrapper"] {border-color:var(--line) !important; border-radius:16px !important;}
.step {display:flex; gap:.8rem; padding:.8rem 0; border-bottom:1px solid var(--line);}
.step:last-child {border-bottom:none;}
.step .n {flex:0 0 32px; height:32px; border-radius:10px; background:var(--grad); display:flex; align-items:center;
  justify-content:center; font-weight:800; color:#fff;}
.step b {display:block; margin-bottom:.15rem;}
.step span {color:var(--muted); font-size:.93rem;}

/* buttons & inputs */
button[data-testid^="stBaseButton"], .stButton > button, .stDownloadButton > button {
  border-radius:11px !important; font-weight:600 !important;
  transition:transform .15s ease, box-shadow .15s ease, background .15s ease, border-color .15s ease, filter .15s ease;
}
button[data-testid*="secondary"], .stDownloadButton > button {
  background:rgba(139,92,246,.08) !important; border:1px solid var(--line) !important;
}
button[data-testid*="secondary"]:hover, .stDownloadButton > button:hover {
  transform:translateY(-1px); border-color:var(--violet) !important; box-shadow:0 6px 18px rgba(139,92,246,.25);
}
button[data-testid*="primary"], button[kind="primary"], button[kind="primaryFormSubmit"] {
  background:var(--grad) !important; border:none !important; color:#fff !important;
  box-shadow:0 6px 20px rgba(99,102,241,.35);
}
button[data-testid*="primary"]:hover, button[kind="primaryFormSubmit"]:hover {
  transform:translateY(-1px); filter:brightness(1.08); box-shadow:0 10px 26px rgba(139,92,246,.45);
}
button[data-testid^="stBaseButton"]:active {transform:scale(.97) !important;}
div[data-baseweb="select"] > div, div[data-baseweb="input"], div[data-baseweb="textarea"], textarea {
  border-radius:11px !important; background:#0f1126 !important;
}

/* result rows */
.vrow {padding:.15rem 0;}
.vrow .fld {font-size:.75rem; color:var(--muted); text-transform:uppercase; letter-spacing:.06em;}
.dot {display:inline-block; width:11px; height:11px; border-radius:50%; margin-top:.45rem;}
.dot.error {background:#e5484d; box-shadow:0 0 10px rgba(229,72,77,.7);}
.dot.review {background:#8b5cf6; box-shadow:0 0 10px rgba(139,92,246,.7);}
.dot.warn {background:#f5b041; box-shadow:0 0 10px rgba(245,176,65,.6);}
.dot.ok {background:#22a06b; box-shadow:0 0 10px rgba(34,160,107,.6);}
.chip {display:inline-block; padding:3px 10px; margin:2px 4px 2px 0; border-radius:999px; font-size:.82rem;
  background:rgba(59,130,246,.12); border:1px solid rgba(59,130,246,.28);}
.legend {color:var(--muted); font-size:.82rem; margin:.2rem 0 .8rem;}

/* tables */
.res {width:100%; border-collapse:collapse; table-layout:fixed; font-size:0.9rem;}
.res th {text-align:left; padding:9px 8px; border-bottom:1px solid rgba(139,92,246,.35); font-weight:700; color:var(--muted);}
.res td {vertical-align:top; padding:9px 8px; border-bottom:1px solid rgba(139,92,246,.12); overflow-wrap:anywhere; word-break:break-word;}
.res a, .iss a {color:#a5b4fc;}
.badge {display:inline-block; padding:2px 10px; border-radius:999px; color:#fff; font-size:.78rem; white-space:nowrap;}
.muted {color:var(--muted); font-size:.85rem;}
.strike {text-decoration:line-through; opacity:.75;}
.iss {margin-bottom:6px; line-height:1.4;}
</style>
""",
    unsafe_allow_html=True,
)


# ---------------------------------------------------------------- helpers --
def esc(x) -> str:
    return escape(str(x), quote=True)


def issues_html(issue_list) -> str:
    if not issue_list:
        return "<span class='muted'>—</span>"
    parts = []
    for i in issue_list:
        icon = SEVERITY_LABELS[i["severity"]][0]
        src = f" <a href='{esc(i['source'])}' target='_blank'>джерело</a>" if i.get("source") else ""
        parts.append(f"<div class='iss'>{icon} <b>{esc(i.get('label') or i['rule'])}:</b> {esc(i['message'])}{src}</div>")
    return "".join(parts)


def results_table(rows) -> str:
    head = (
        "<table class='res'><colgroup><col style='width:15%'><col style='width:14%'><col style='width:27%'>"
        "<col style='width:6%'><col style='width:38%'></colgroup>"
        "<tr><th>Товар · де</th><th>Вердикт</th><th>Текст</th><th>Симв.</th><th>Що не так</th></tr>"
    )
    body = []
    for r in rows:
        icon, label, color = STATUS_UA[r["status"]]
        where = f"{PLATFORM_UA[r['platform']]} · {FIELD_UA.get(r['field'], r['field'])}"
        if r["status"] == "rejected":
            text = f"<span class='strike'>{esc(r['original'])}</span><div class='muted'>не можна використовувати</div>"
        elif r["status"] == "fixed":
            text = f"{esc(r['final'])}<div class='muted'>було: {esc(r['original'])}</div>"
        else:
            text = esc(r["final"])
        body.append(
            f"<tr><td><b>{esc(r['product'])}</b><div class='muted'>{esc(where)}</div></td>"
            f"<td><span class='badge' style='background:{color}'>{icon} {label}</span></td>"
            f"<td>{text}</td><td>{r['chars']}</td><td>{issues_html(r['issue_list'])}</td></tr>"
        )
    return head + "".join(body) + "</table>"


def severity_of(issues) -> str:
    sev = {i.severity for i in issues}
    return "error" if "error" in sev else "review" if "review" in sev else "warn" if "warn" in sev else "ok"


def dot(issues) -> str:
    return f"<span class='dot {severity_of(issues)}'></span>"


LEGEND = (
    "<div class='legend'><span class='dot ok'></span> чисто &nbsp; <span class='dot review'></span> перевір вручну "
    "&nbsp; <span class='dot warn'></span> попередження &nbsp; <span class='dot error'></span> порушення</div>"
)


def page_head(nav_id: str) -> None:
    title = NAV[nav_id]
    st.markdown(f"<div class='page-head'><h1>{esc(title)}</h1><p>{esc(NAV_INTRO[nav_id])}</p></div>", unsafe_allow_html=True)


def verdict(platform: str, field: str, text: str, ai: Optional[dict] = None) -> list:
    """Verdict, problems and tips for one text. Shared by the checker page and the quick-check window.

    The code's findings set the colour first; the AI review (if any) can only make a clean verdict
    stricter (yellow for remarks, red for meaningless text), never soften a rule violation."""
    issues = validate_field(platform, field, text, rules)
    st.markdown(f"**Довжина: {weighted_len(text.strip())} симв.**")
    notes = (ai or {}).get("notes") or []
    ai_md = ("\n\n**ШІ помітив** (порада, не правило платформи):\n" + "\n".join(f"- {n}" for n in notes)) if notes else ""
    if not issues:
        level = (ai or {}).get("level", "ok")
        if ai is None:
            st.success("Автоперевірка нічого не знайшла. Це не гарантія схвалення: перевірки не знають усіх правил.")
        elif level == "bad":
            st.error("Правила платформи дотримано, але ШІ вважає, що як реклама цей текст не спрацює." + ai_md)
        elif level == "warn":
            st.warning("Правила платформи дотримано, але ШІ радить доопрацювати текст." + ai_md)
        else:
            st.success("Автоперевірка й ШІ нічого не знайшли. Це не гарантія схвалення: перевірки не знають усіх правил.")
        return issues
    if any(i.severity == "error" for i in issues):
        st.error("🔴 Автоперевірка знайшла порушення правил платформи." + ai_md)
    else:
        st.warning("🔵 Жорстких порушень немає, але є що перевірити людині." + ai_md)
    st.markdown("**Що не так**")
    st.markdown(issues_html([asdict(i) for i in issues]), unsafe_allow_html=True)
    tips = suggest_fixes(platform, field, text, issues, rules)
    if tips:
        st.markdown("**Як виправити**")
        st.markdown("\n".join(f"- {t}" for t in tips))
    return issues


def pick_variant(text, platform, field):
    st.session_state["chk_platform"] = platform
    st.session_state[f"chk_field_{platform}"] = field
    st.session_state["chk_text"] = text
    st.session_state["nav"] = "check"


@st.dialog("Перевірка тексту", width="large")
def quick_check(text: str, platform: str, field: str) -> None:
    st.caption(f"{PLATFORM_UA[platform]} · {FIELD_UA.get(field, field)}")
    st.markdown(f"> {esc(text)}")
    verdict(platform, field, text)
    # A callback runs before the next run draws the widgets, so it may switch the section; the window closes.
    st.button("Редагувати в перевірці", type="primary", on_click=pick_variant, args=(text, platform, field), **BTN_STRETCH)


@st.dialog("Як це працює", width="large")
def how_it_works() -> None:
    steps = [
        ("Опиши товар", "Демо-шаблони або справжній ШІ (Gemini, DeepSeek, Claude) пишуть кілька варіантів."),
        ("Код перевіряє кожен текст", "Ліміти символів, емодзі, КАПС, телефони, медичні обіцянки, заборонені товари. "
                                       "Перевіряє не інша нейромережа, а звичайний код: щоразу однаково."),
        ("Вердикт із джерелом", "🟢 чисто · 🔵 перевір вручну · 🔴 порушення. До кожного правила є посилання на сторінку платформи."),
        ("Виправ і забирай", "Безпечне автовиправлення, переписування з ШІ, експорт у CSV або JSON."),
    ]
    st.markdown(
        "".join(f"<div class='step'><div class='n'>{n}</div><div><b>{esc(t)}</b><span>{esc(d)}</span></div></div>"
                for n, (t, d) in enumerate(steps, 1)),
        unsafe_allow_html=True,
    )
    st.caption("Зелений вердикт означає лише, що текст пройшов формальні правила. Схвалення реклами гарантує тільки платформа.")


# ---------------------------------------------------------------- sidebar --
def make_provider():
    if mode == DEMO:
        return DemoProvider()
    cfg = AI_MODES[mode]
    if cfg["kind"] == "anthropic":
        return AnthropicProvider(api_key=api_key, model=model_name)
    return OpenAICompatProvider(api_key=api_key, base_url=cfg["base_url"], model=model_name, name=mode.split(" (")[0])


def connection_check() -> None:
    """Right under the model field: a hint while there is no key, otherwise a one-click test call."""
    # Always visible, so it never jumps around; the click also applies a key that was just typed.
    clicked = st.button("Перевірити підключення", key="conn_check", **BTN_STRETCH)
    if not api_key.strip():
        st.warning("Встав ключ і натисни Enter або «Перевірити підключення».")
        return
    if clicked:
        try:
            with st.spinner("Перевіряємо…"):
                reply = make_provider()._ask("Відповідай одним словом: ок", 50)
            st.success(f"Працює. Відповідь моделі: «{reply.strip()[:80]}»")
        except Exception as exc:
            st.error(f"Не вдалося підключитись: {exc}")


with st.sidebar:
    if LOGO.exists():
        import base64

        logo_b64 = base64.b64encode(LOGO.read_bytes()).decode()
        logo_html = f"<img src='data:image/png;base64,{logo_b64}' alt=''>"
    else:
        logo_html = ""
    st.markdown(
        f"<div class='brand'>{logo_html}<div><div class='name'>AdCraft AI</div>"
        "<div class='tag'>ШІ пише · код перевіряє</div></div></div>",
        unsafe_allow_html=True,
    )
    nav = st.radio("Розділ", list(NAV), format_func=NAV.get, key="nav", label_visibility="collapsed")

    st.markdown("<div class='side-label'>Хто пише тексти</div>", unsafe_allow_html=True)
    mode = st.selectbox("Хто пише тексти", [DEMO, *AI_MODES], key="mode", label_visibility="collapsed")
    api_key = model_name = ""
    if mode == DEMO:
        st.caption("Шаблони з твоїх слів, без ключа. Кілька «поганих» варіантів підмішано навмисно, щоб було видно, що ловить перевірка.")
    else:
        cfg = AI_MODES[mode]
        api_key = st.text_input(
            f"Ключ {mode.split(' (')[0]}",
            type="password",
            value=os.environ.get(cfg["env"], ""),
            placeholder=cfg["placeholder"],
            key=f"api_key_{mode}",
        )
        model_name = st.text_input("Модель", value=cfg["model"], key=f"model_{mode}")
        connection_check()
        with st.expander("Як отримати ключ", expanded=not api_key.strip()):
            st.markdown("\n".join(f"{n}. {s}" for n, s in enumerate(cfg["guide"], 1)))
            st.caption(f"{cfg['note']} Назви моделей: [документація]({cfg['models']}).")

    st.markdown("<div class='side-label'>Довідка</div>", unsafe_allow_html=True)
    if st.button("Як це працює", **BTN_STRETCH):
        how_it_works()


# ============================================================== sections ===
MODE_ROWS = (
    ("Що отримаєш", "Багато коротких заголовків і описів у межах лімітів",
     "5 різних ідей подачі: текст, написи на екран і ТЗ дизайнеру"),
    ("Найкраще для", "Google Ads (пошук): система сама комбінує тексти",
     "Meta і TikTok: продає картинка або відео, а не сам текст"),
    ("Що робиш далі", "Копіюєш тексти в рекламний кабінет",
     "Віддаєш ТЗ креативщику, тестуєш ідеї між собою"),
)


def mode_table(active: int) -> None:
    """Short explanation of the chosen mode under the switch: label column + info column."""
    body = "".join(f"<tr><th>{esc(r[0])}</th><td>{esc(r[1 + active])}</td></tr>" for r in MODE_ROWS)
    st.markdown(f"<table class='mode-cmp'>{body}</table>", unsafe_allow_html=True)


def section_generate() -> None:
    page_head("gen")
    GEN_LISTS = "Списки варіантів"
    GEN_ANGLES = "5 кутів подачі + ТЗ для креативщика"
    def mode_for_platform():
        # Search ads mix short lines on their own; social ads sell with the visual, so ideas + brief fit better.
        st.session_state["gen_kind"] = GEN_LISTS if st.session_state["gen_platform"] == "google_ads" else GEN_ANGLES

    pc, kc = st.columns([1, 2.4], vertical_alignment="bottom")
    gen_platform = pc.selectbox("Платформа", list(platforms), format_func=lambda p: PLATFORM_UA[p],
                                key="gen_platform", on_change=mode_for_platform)
    if "gen_kind" not in st.session_state:
        mode_for_platform()
    gen_kind = kc.radio("Що згенерувати", [GEN_LISTS, GEN_ANGLES], horizontal=True, key="gen_kind", label_visibility="collapsed")
    mode_table(0 if gen_kind == GEN_LISTS else 1)

    with st.form("gen_form", border=True):
        f1, f2, f3 = st.columns(3)
        topic = f1.text_input("Товар або тема", placeholder="Кава в зернах", key="gen_topic")
        brand = f2.text_input("Бренд", placeholder="Арома", key="gen_brand")
        usp = f3.text_input("Чим хороший (3–6 слів)", placeholder="Свіжообсмажені зерна щотижня", key="gen_usp")
        g1, g2, g4 = st.columns(3)
        cta = g1.text_input("Заклик (необов'язково)", placeholder="Замовити", key="gen_cta")
        lang_label = g2.selectbox("Мова текстів", list(LANGS), key="gen_lang")
        proof = offer = ""
        campaign = "ecommerce"
        if gen_kind == GEN_ANGLES:
            campaign = g4.selectbox("Тип кампанії", list(CAMPAIGNS), format_func=lambda c: CAMPAIGNS[c]["uk"], key="gen_campaign")
            h1, h2 = st.columns(2)
            proof = h1.text_input("Докази (необов'язково)", placeholder="4,8 ★ на Rozetka, 1200 відгуків", key="gen_proof")
            offer = h2.text_input("Акція (необов'язково)", placeholder="−20% до 31 грудня", key="gen_offer")
            st.caption("Немає справжніх відгуків чи акції — залиш порожнім: у тексті буде [заготовка], а не вигадані цифри.")
            n = 5
        else:
            n = g4.slider("Варіантів на поле", 3, 8, 5, key="gen_n")
        submitted = st.form_submit_button("Згенерувати варіанти", type="primary")

    if submitted:
        if not topic.strip() or not usp.strip():
            st.error("Заповни хоча б «Товар або тема» і «Чим хороший».")
        else:
            row = {"product": topic, "brand": brand, "usp": usp, "cta": cta, "language": LANGS[lang_label],
                   "proof": proof, "offer": offer}
            try:
                with st.spinner("Пишемо варіанти…"):
                    if gen_kind == GEN_ANGLES:
                        st.session_state["angles"] = generate_angles(row, gen_platform, make_provider(), campaign, rules)
                        st.session_state.pop("variants", None)
                    else:
                        fields = generate_variants(row, gen_platform, make_provider(), rules, n)
                        st.session_state["variants"] = {"platform": gen_platform, "fields": fields}
                        st.session_state.pop("angles", None)
                        st.session_state.pop("similar", None)
            except Exception as exc:  # show API/network problems instead of a stack trace
                st.error(f"Не вдалося згенерувати: {exc}")

    variants = st.session_state.get("variants")
    if variants:
        vp = variants["platform"]
        st.subheader(f"Варіанти для {PLATFORM_UA[vp]}")
        st.markdown(LEGEND, unsafe_allow_html=True)
        for field, texts in variants["fields"].items():
            with st.container(border=True):
                st.markdown(f"**{FIELD_UA.get(field, field)}**")
                for i, t in enumerate(texts):
                    text_row(t, vp, field, f"pick_{field}_{i}")

    pack = st.session_state.get("angles")
    if pack:
        ap = pack["platform"]
        st.subheader(f"Креативний пакет · {PLATFORM_UA[ap]} · {CAMPAIGNS[pack['campaign']]['uk']}")
        c = pack["cta"]
        st.markdown(f"**Заклик:** {esc(c['primary'])} &nbsp;·&nbsp; <span class='muted'>запасні: {esc(', '.join(c['alternatives']))}</span>",
                    unsafe_allow_html=True)
        st.caption(c["note"])
        if has_placeholders(pack):
            st.warning("У текстах є [заготовки]. Заміни їх справжніми цифрами чи умовами акції або прибери: "
                       "вигадані відгуки й знижки порушують правила платформ.")
        st.markdown(LEGEND, unsafe_allow_html=True)
        for a in pack["angles"]:
            with st.container(border=True):
                st.markdown(f"<div class='angle-title'>{esc(a['name'])}</div>", unsafe_allow_html=True)
                for field, t in a["fields"].items():
                    if t:
                        text_row(t, ap, field, f"pick_angle_{a['angle']}_{field}", show_field=True)
                if a["overlays"]:
                    chips = []
                    for o in a["overlays"]:
                        prob = overlay_problem(o)
                        chips.append(f"<span class='chip'>{esc(o)}</span>" + (f"<span class='muted'>🟡 {esc(prob)}</span>" if prob else ""))
                    st.markdown("**Плашки на екран** &nbsp;" + "".join(chips), unsafe_allow_html=True)
                if a["visual_brief"]:
                    st.markdown(f"**Монтажеру:** {esc(a['visual_brief'])}")
        st.download_button("Завантажити пакет (JSON)", json.dumps(pack, ensure_ascii=False, indent=2),
                           file_name="creative_pack.json", mime="application/json")


def load_similar(key: str, t: str, platform: str, field: str) -> None:
    store = st.session_state.setdefault("similar", {})
    try:
        items = make_provider().similar(platform, field, t, rules)
        store[key] = {"src": t, "items": items, "error": None if items else "модель не повернула варіантів"}
    except Exception as exc:
        store[key] = {"src": t, "items": [], "error": str(exc)}


def text_row(t: str, platform: str, field: str, key: str, show_field: bool = False, nested: bool = False) -> None:
    issues = validate_field(platform, field, t, rules)
    a, b, c, d, e = st.columns([0.35, 6.2, 1, 1.5, 1.5], vertical_alignment="center")
    a.markdown(dot(issues), unsafe_allow_html=True)
    label = f"<div class='fld'>{esc(FIELD_UA.get(field, field))}</div>" if show_field else ""
    b.markdown(f"<div class='vrow'>{label}{esc(t)}</div>", unsafe_allow_html=True)
    c.caption(f"{weighted_len(t.strip())} симв.")
    if d.button("Перевірити", key=key, **BTN_STRETCH):
        quick_check(t, platform, field)
    if nested:
        return  # one level of "similar" is enough; deeper nesting gets unreadable
    no_ai = mode == DEMO or not api_key.strip()
    e.button("Ще схожі", key=f"sim_{key}", on_click=load_similar, args=(key, t, platform, field), disabled=no_ai,
             help="Потрібен ключ ШІ: обери модель у панелі зліва." if no_ai else "ШІ напише 3 варіанти в тому ж дусі, код їх перевірить.",
             **BTN_STRETCH)
    box = st.session_state.get("similar", {}).get(key)
    if box and box["src"] == t:
        with st.container(border=True):
            h1, h2 = st.columns([8, 1.5], vertical_alignment="center")
            h1.caption("Схожі варіанти")
            h2.button("Сховати", key=f"simx_{key}", on_click=lambda: st.session_state["similar"].pop(key, None), **BTN_STRETCH)
            if box["error"]:
                st.error(f"ШІ не відповів: {box['error']}")
            for j, s in enumerate(box["items"]):
                text_row(s, platform, field, f"{key}_s{j}", show_field=show_field, nested=True)


def section_check() -> None:
    page_head("check")
    examples = [
        ("🔥 Sale!!", "google_ads", "headline"),
        ("Результат за 7 днів гарантовано", "google_ads", "description"),
        ("Ідеально для жінок після 40", "meta", "primary_text"),
        ("Дзвоніть 050 123 45 67 і купуйте ЗАРАЗ!!!", "google_ads", "description"),
    ]
    st.caption("Приклади для спроби:")
    for col, (t, p, f) in zip(st.columns(len(examples)), examples):
        col.button(t, key=f"ex_{t}", on_click=pick_variant, args=(t, p, f), **BTN_STRETCH)

    with st.container(border=True):
        a, b = st.columns(2)
        platform = a.selectbox("Платформа", list(platforms), format_func=lambda p: PLATFORM_UA[p], key="chk_platform")
        field = b.selectbox("Де буде текст", list(platforms[platform]["fields"]), format_func=lambda f: FIELD_UA.get(f, f),
                            key=f"chk_field_{platform}")
        fcfg = platforms[platform]["fields"][field]
        limit_bits = []
        if "recommended" in fcfg:
            limit_bits.append(f"рекомендовано до {fcfg['recommended']}")
        if "max" in fcfg:
            limit_bits.append(f"максимум {fcfg['max']}")
        text = st.text_area("Рекламний текст", key="chk_text", height=100, placeholder="Встав або напиши текст оголошення…")
        cap, btn = st.columns([4, 1], vertical_alignment="center")
        cap.caption(f"Довжина для «{FIELD_UA.get(field, field)}»: " + ", ".join(limit_bits) + " символів. "
                    "Перевірка запускається сама, щойно текст змінився.")
        btn.button("Перевірити", key="chk_run", type="primary", **BTN_STRETCH)  # a rerun applies the typed text

    def apply_autofix():
        p = st.session_state["chk_platform"]
        f = st.session_state[f"chk_field_{p}"]
        st.session_state["chk_text"] = autofix(p, f, st.session_state["chk_text"], rules)

    def fixable(p, f, t):
        # A banned product is never reworded: hiding it behind other words is evasion, not a fix.
        return [i for i in validate_field(p, f, t, rules) if i.rule not in CATEGORY_RULES]

    def ai_suggest():
        p = st.session_state["chk_platform"]
        f = st.session_state[f"chk_field_{p}"]
        t = st.session_state["chk_text"]
        st.session_state.pop("ai_suggestion", None)
        st.session_state.pop("rewrite_error", None)
        notes = (st.session_state.get("ai_reviews", {}).get((p, f, t)) or {}).get("notes")
        try:
            new = make_provider().repair(p, f, t, fixable(p, f, t), rules, notes=notes)
        except Exception as exc:
            st.session_state["rewrite_error"] = str(exc)
            return
        if not new:
            st.session_state["rewrite_error"] = "модель повернула порожню відповідь"
            return
        st.session_state["ai_suggestion"] = {"for": t, "platform": p, "field": f, "text": new}

    def ai_review(p, f, t) -> Optional[dict]:
        """Runs together with the code check; cached per text so reruns don't call the model again."""
        cache = st.session_state.setdefault("ai_reviews", {})
        if (p, f, t) not in cache:
            try:
                with st.spinner("ШІ теж читає текст…"):
                    cache[(p, f, t)] = make_provider().review(p, f, t, validate_field(p, f, t, rules), rules)
            except Exception as exc:
                st.caption(f"ШІ не відповів, тому показую лише перевірку правилами: {exc}")
                return None
        return cache[(p, f, t)]

    def accept_suggestion():
        st.session_state["chk_text"] = st.session_state.pop("ai_suggestion")["text"]

    def reject_suggestion():
        st.session_state.pop("ai_suggestion", None)

    if text.strip():
        has_ai = not (mode == DEMO or not api_key.strip())
        rev = ai_review(platform, field, text) if has_ai else None
        issues = verdict(platform, field, text, ai=rev)
        if not has_ai:
            st.caption("З ключем ШІ (панель зліва) текст разом із правилами перевірятиме ще й ШІ: "
                       "безглуздий зміст, неясна пропозиція, оманливі формулювання.")
        if not issues and rev and rev["notes"]:
            st.button("Переписати з урахуванням порад ШІ", key="ai_rewrite_notes", type="primary",
                      on_click=ai_suggest, help="ШІ перепише текст, а код перевірить результат правилами.")
            if st.session_state.get("rewrite_error"):
                st.error(f"ШІ не відповів: {st.session_state['rewrite_error']}")
        if issues:
            fixed = autofix(platform, field, text, rules)
            bcols = st.columns(2)
            if fixed != text:
                bcols[0].markdown(f"Безпечне автовиправлення дасть: «{esc(fixed)}»", unsafe_allow_html=True)
                bcols[0].button("Застосувати автовиправлення", on_click=apply_autofix, **BTN_STRETCH)
            if any(i.rule == "prohibited_category" for i in issues) or not fixable(platform, field, text):
                bcols[1].caption("ШІ тут не допоможе: проблема в самому товарі, а не у формулюванні.")
            else:
                no_ai = mode == DEMO or not api_key.strip()
                bcols[1].markdown("ШІ перепише текст під ці правила, а код перевірить результат.")
                bcols[1].button(
                    "Запропонувати виправлення (ШІ)", key="ai_suggest", on_click=ai_suggest, disabled=no_ai,
                    help="Обери Gemini, DeepSeek або Claude у панелі зліва та встав ключ." if no_ai else None,
                    **BTN_STRETCH,
                )
                if no_ai:
                    bcols[1].caption("Доступно з ключем ШІ: обери модель у панелі зліва.")
            if st.session_state.get("rewrite_error"):
                st.error(f"ШІ не відповів: {st.session_state['rewrite_error']}")

        sug = st.session_state.get("ai_suggestion")
        if sug and sug["for"] == text and sug["platform"] == platform and sug["field"] == field:
            with st.container(border=True):
                st.markdown(f"**Пропозиція ШІ:** «{esc(sug['text'])}»", unsafe_allow_html=True)
                after = validate_field(platform, field, sug["text"], rules)
                if not after:
                    st.success("Код перевірив пропозицію: порушень не знайшов.")
                else:
                    st.markdown(
                        f"{dot(after)} Після перевірки кодом лишилось: " + "; ".join(esc(str(i)) for i in after),
                        unsafe_allow_html=True,
                    )
                    if severity_of(after) == "error":
                        st.caption("ШІ не впорався повністю: можна застосувати й допрацювати вручну або спробувати ще раз.")
                c1, c2, c3 = st.columns(3)
                c1.button("Застосувати", key="ai_accept", type="primary", on_click=accept_suggestion, **BTN_STRETCH)
                c2.button("Інший варіант", key="ai_retry", on_click=ai_suggest, **BTN_STRETCH)
                c3.button("Відхилити", key="ai_reject", on_click=reject_suggestion, **BTN_STRETCH)


def section_batch() -> None:
    page_head("batch")
    with st.container(border=True):
        upload = st.file_uploader(
            "CSV (колонки: product, usp; за бажанням brand, cta, language = uk/en). Без файлу береться приклад.",
            type="csv",
        )
        try:
            rows = read_products(upload) if upload else read_products(HERE / "products.csv")
        except ValueError as exc:
            st.error(str(exc))
            rows = []
        if rows:
            st.dataframe([{PRODUCT_COLS.get(k, k): v for k, v in r.items()} for r in rows], hide_index=True, **DF_STRETCH)
        c1, c2 = st.columns([2, 1])
        batch_platforms = c1.multiselect("Платформи", list(platforms), default=list(platforms), format_func=lambda p: PLATFORM_UA[p])
        batch_n = c2.slider("Варіантів на поле", 2, 8, 5, key="batch_n")
        if st.button("Згенерувати та перевірити", type="primary", disabled=not (rows and batch_platforms)):
            try:
                with st.spinner("Генеруємо та перевіряємо…"):
                    st.session_state["results"] = run_batch(rows, batch_platforms, make_provider(), rules, n=batch_n)
            except Exception as exc:
                st.error(f"Не вдалося згенерувати: {exc}")

    results = st.session_state.get("results")
    if results:
        st.subheader("Результат")
        counts = {s: sum(r["status"] == s for r in results) for s in STATUS_UA}
        for col, (status, count) in zip(st.columns(4), counts.items()):
            icon, label, _ = STATUS_UA[status]
            col.metric(f"{icon} {label}", count)
        view_mode = st.radio("Показати", ["Лише з проблемами", "Усі", "Лише без зауважень"], horizontal=True)
        if view_mode == "Лише з проблемами":
            view = [r for r in results if r["status"] != "pass"]
        elif view_mode == "Лише без зауважень":
            view = [r for r in results if r["status"] == "pass"]
        else:
            view = results
        st.caption(f"Показано {len(view)} з {len(results)} варіантів.")
        if view:
            st.markdown(results_table(view), unsafe_allow_html=True)
        else:
            st.success("У цьому фільтрі нічого немає.")
        st.download_button("Завантажити все в CSV", to_csv(results), file_name="ad_copy_results.csv", mime="text/csv")


def section_rules() -> None:
    page_head("rules")
    st.caption(
        f"Правила перевірено: {rules['meta']['last_verified']}. 🔴 помилка блокує текст · 🟡 попередження · 🔵 вирішує людина. "
        "Лише «офіційне джерело» підтверджене платформою; решту варто звіряти в рекламному кабінеті. "
        "Заборонені й обмежені категорії товарів (зброя, наркотики, алкоголь, казино…) шукаються за словником слів: "
        "це підказка, а не гарантія — синоніми й навмисні обходи словник не впізнає."
    )
    pid_filter = st.segmented_control("Платформа", list(platforms), format_func=lambda p: PLATFORM_UA[p],
                                      selection_mode="multi", default=list(platforms), label_visibility="collapsed")
    shown = set(pid_filter or platforms)
    body = []
    for pid, p in platforms.items():
        if pid not in shown:
            continue
        for fname, f in p["fields"].items():
            src = f.get("limit_source", {})
            limit = f"мін. {f.get('min', 0)}" + (f", рекомендовано {f['recommended']}" if "recommended" in f else "")
            limit += f", макс. {f['max']}" if "max" in f else ""
            entries = [("📏", "Довжина", limit, src)]
            for c in f.get("checks", []):
                entries.append((SEVERITY_LABELS[c["severity"]][0], RULE_LABELS.get(c["id"], c["id"]), "", p.get("check_sources", {}).get(c["id"], {})))
            for icon, name, extra, s in entries:
                link = f"<a href='{esc(s['url'])}' target='_blank'>відкрити</a>" if s.get("url") else "—"
                body.append(
                    f"<tr><td>{esc(PLATFORM_UA[pid])} · {esc(FIELD_UA.get(fname, fname))}</td>"
                    f"<td>{icon} {esc(name)} {esc(extra)}</td>"
                    f"<td>{esc(CONFIDENCE_LABELS.get(s.get('confidence', ''), '—'))}</td><td>{link}</td></tr>"
                )
    for cid, per_platform in rules.get("categories", {}).items():
        for pid, s in per_platform.items():
            if pid not in shown:
                continue
            word = "заборонено" if s["level"] == "error" else "обмежено"
            link = f"<a href='{esc(s['url'])}' target='_blank'>відкрити</a>" if s.get("url") else "—"
            body.append(
                f"<tr><td>{esc(PLATFORM_UA[pid])} · усі поля</td>"
                f"<td>{SEVERITY_LABELS[s['level']][0]} {esc(CATEGORY_NAMES[cid].capitalize())}: {word}</td>"
                f"<td>{esc(CONFIDENCE_LABELS.get(s.get('confidence', ''), '—'))}</td><td>{link}</td></tr>"
            )
    with st.container(border=True):
        st.markdown(
            "<table class='res'><colgroup><col style='width:24%'><col style='width:32%'><col style='width:32%'><col style='width:12%'></colgroup>"
            "<tr><th>Де</th><th>Правило</th><th>Достовірність</th><th>Джерело</th></tr>" + "".join(body) + "</table>",
            unsafe_allow_html=True,
        )


def section_monitor() -> None:
    page_head("monitor")
    st.caption(
        "Правила платформ публікуються текстом на сайтах, а не API, тому автоматично переписувати ліміти небезпечно. "
        "Якщо сторінка змінилась, перечитай її та поправ rules.json. Деякі сайти малюються скриптом, "
        "і їхній текст прочитати не вдасться: це буде видно в статусі."
    )
    state = rules_monitor.load_state()
    if state:
        st.caption(f"Остання збережена база: {max(v['checked_at'] for v in state.values())[:10]}.")
    else:
        st.caption("Бази ще немає: спочатку перевір сторінки й збережи поточний стан.")

    if st.button("Перевірити, чи змінились сторінки-джерела", type="primary"):
        with st.spinner("Завантажуємо сторінки-джерела (до хвилини)…"):
            st.session_state["monitor_results"] = rules_monitor.check(rules)
        st.session_state.pop("monitor_saved", None)

    mon = st.session_state.get("monitor_results")
    if mon:
        MON_UA = {
            "changed": ("🟠", "Змінилась: перечитай правило"),
            "error": ("🔴", "Помилка завантаження"),
            "unreadable": ("🟡", "Не вдалось прочитати текст"),
            "no_baseline": ("⚪", "Бази ще немає"),
            "unchanged": ("🟢", "Без змін"),
        }
        counts = {k: sum(r["status"] == k for r in mon) for k in MON_UA}
        st.caption(" · ".join(f"{MON_UA[k][0]} {MON_UA[k][1]}: {v}" for k, v in counts.items() if v))
        rows_html = []
        for r in mon:
            icon, label = MON_UA[r["status"]]
            used = "; ".join(r["used_by"][:3]) + ("…" if len(r["used_by"]) > 3 else "")
            conf = CONFIDENCE_LABELS.get(r["confidence"], "—")
            rows_html.append(
                f"<tr><td>{icon} <b>{esc(label)}</b><div class='muted'>{esc(r['message'])}</div></td>"
                f"<td><a href='{esc(r['url'])}' target='_blank'>{esc(r['url'][:70])}</a>"
                f"<div class='muted'>{esc(conf)}</div></td><td class='muted'>{esc(used)}</td></tr>"
            )
        with st.container(border=True):
            st.markdown(
                "<table class='res'><colgroup><col style='width:32%'><col style='width:40%'><col style='width:28%'></colgroup>"
                "<tr><th>Статус</th><th>Сторінка</th><th>Де використовується</th></tr>" + "".join(rows_html) + "</table>",
                unsafe_allow_html=True,
            )
        for r in mon:
            if r["status"] == "changed" and r["diff"]:
                with st.expander(f"Що змінилось: {r['url'][:80]}"):
                    st.code("\n".join(r["diff"]), language="diff")
        if any(r["_text"] for r in mon):
            if st.button("Я перечитав: зберегти поточний стан як базу"):
                st.session_state["monitor_saved"] = rules_monitor.save_baseline(mon)
        if st.session_state.get("monitor_saved") is not None:
            st.success(f"Збережено сторінок: {st.session_state['monitor_saved']}. Наступна перевірка порівнюватиме з ними.")


{
    "gen": section_generate,
    "check": section_check,
    "batch": section_batch,
    "rules": section_rules,
    "monitor": section_monitor,
}[nav]()

save_session()  # last line: keep what was generated if the page is reloaded
