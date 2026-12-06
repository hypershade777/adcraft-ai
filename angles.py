"""Creative pack: 5 ad angles + a brief for the video/banner designer.

The model (or demo templates) only WRITES: texts per angle, 3 on-screen overlays and a visual hint.
Everything that judges is plain code, as in the rest of the project:
  * the CTA comes from a fixed table by campaign type, not from the model;
  * every ad text goes through validator.validate_field (limits, spam triggers, banned categories);
  * overlays are checked for length here.
Missing facts (reviews, offer terms) are never invented: the text gets a [placeholder] instead.
"""
import json
import re
from typing import Dict, List, Optional

from generator import DemoProvider, _clean, _context
from validator import load_rules

ANGLES = {
    "pain": {"uk": "Біль (проблема)", "en": "Pain"},
    "benefit": {"uk": "Вигода", "en": "Benefit"},
    "social_proof": {"uk": "Соціальний доказ", "en": "Social proof"},
    "fomo": {"uk": "FOMO (обмежена пропозиція)", "en": "FOMO"},
    "curiosity": {"uk": "Цікавість", "en": "Curiosity"},
}

# What each angle means, for the model. The pain angle describes a situation, not the reader:
# "Are you tired of...?" / "Struggling with your weight?" is exactly what Meta rejects as personal attributes.
ANGLE_BRIEF = {
    "pain": "the everyday problem the product removes; describe the SITUATION, never the reader "
            "(no 'are you tired of...?', no questions about the reader's body, money, health or status)",
    "benefit": "the concrete gain the buyer gets",
    "social_proof": "trust from other buyers; use ONLY the proof given, otherwise the placeholder",
    "fomo": "a real time- or stock-limited offer; use ONLY the offer given, otherwise the placeholder",
    "curiosity": "an intriguing hook that makes people want to see more, without clickbait or false claims",
}

CAMPAIGNS = {
    "ecommerce": {"uk": "Інтернет-магазин (продажі)", "en": "E-commerce (sales)"},
    "lead_form": {"uk": "Лід-форма (заявки)", "en": "Lead form"},
    "website": {"uk": "Трафік на сайт", "en": "Website traffic"},
    "install": {"uk": "Встановлення застосунку", "en": "App install"},
}
CTA_BY_CAMPAIGN = {
    "ecommerce": {"uk": ("Купити зараз", ["Замовити", "Перейти до каталогу"]), "en": ("Shop now", ["Order today", "See the range"])},
    "lead_form": {"uk": ("Залишити заявку", ["Отримати консультацію", "Дізнатися ціну"]), "en": ("Get a quote", ["Request a call", "Sign up"])},
    "website": {"uk": ("Дізнатися більше", ["Перейти на сайт", "Подивитися деталі"]), "en": ("Learn more", ["Visit the site", "See details"])},
    "install": {"uk": ("Встановити", ["Завантажити застосунок", "Спробувати застосунок"]), "en": ("Install now", ["Download the app", "Try the app"])},
}
CTA_BUTTON_NOTE = {
    "google_ads": {"uk": "У Google Ads заклик пишеться прямо в тексті заголовка чи опису.",
                   "en": "On Google Ads the call to action goes into the headline or description text."},
    "meta": {"uk": "У Meta кнопку заклику обирають у кабінеті; у тексті достатньо м'якого заклику.",
             "en": "On Meta the CTA button is picked in Ads Manager; the text only needs a soft call to action."},
    "tiktok": {"uk": "У TikTok кнопку заклику обирають у кабінеті; текст оголошення її доповнює.",
               "en": "On TikTok the CTA button is picked in Ads Manager; the ad text supports it."},
}

PLACEHOLDER = {
    "proof": {"uk": "[кількість відгуків або оцінка]", "en": "[number of reviews or rating]"},
    "offer": {"uk": "[умова акції та дата]", "en": "[offer terms and end date]"},
}
PLACEHOLDER_RE = re.compile(r"\[[^\]]{2,60}\]")
OVERLAY_MAX_WORDS = 6

DEMO = {
    "uk": {
        "pain": {
            "headline": "{product} без зайвого клопоту",
            "description": "Менше клопоту з {product}: {usp}. {cta}.",
            "primary_text": "Знайома ситуація: хочеться простіше, а виходить як завжди. {product} вирішує це так: {usp}. {cta}.",
            "ad_text": "Коли хочеться простіше: {product}. {usp}. {cta}.",
            "overlays": ["Знову все складно?", "Є простіше рішення", "{cta}"],
            "visual": "Перші 2 с: ситуація без товару. Далі з'являється {product} і проблема зникає. Швидкий темп, 1–2 с на кадр.",
        },
        "benefit": {
            "headline": "{usp}",
            "description": "{product}: {usp}. {cta} і переконайтеся самі.",
            "primary_text": "Що дає {product}: {usp}. Без зайвих складнощів. {cta}.",
            "ad_text": "{usp}. Це {product}. {cta}.",
            "overlays": ["{usp}", "Це {product}", "{cta}"],
            "visual": "Товар крупним планом у справжньому використанні, результат видно в кадрі. Спокійний темп, 2–3 с на кадр.",
        },
        "social_proof": {
            "headline": "{product} обирають щодня",
            "description": "{proof}. {product}: {usp}. {cta}.",
            "primary_text": "{proof}. Ось за що обирають {product}: {usp}. {cta}.",
            "ad_text": "{proof}. {product}: {usp}.",
            "overlays": ["{proof}", "Обирають {product}", "{cta}"],
            "visual": "Скріни справжніх відгуків або відео від покупців (UGC). Лише реальні відгуки з дозволу авторів.",
        },
        "fomo": {
            "headline": "Встигніть: {product}",
            "description": "{offer}. {product}: {usp}. {cta}.",
            "primary_text": "{offer}. {product}: {usp}. {cta}, поки пропозиція діє.",
            "ad_text": "{offer}. {product}. {cta}.",
            "overlays": ["{offer}", "{product}", "{cta}"],
            "visual": "Умова акції великим текстом у перші 2 с, далі товар і заклик. Динамічний монтаж.",
        },
        "curiosity": {
            "headline": "Як влаштований {product}?",
            "description": "Що відрізняє {product}? {usp}. {cta}.",
            "primary_text": "Що в {product} головне? Відповідь проста: {usp}. {cta}.",
            "ad_text": "Секрет {product}? {usp}. {cta}.",
            "overlays": ["Що тут незвичного?", "Дивись до кінця", "{cta}"],
            "visual": "Почни з незвичного кадру чи деталі без пояснень, товар повністю покажи на 3–5 с.",
        },
    },
    "en": {
        "pain": {
            "headline": "{product}, minus the hassle",
            "description": "Less hassle with {product}: {usp}. {cta}.",
            "primary_text": "Familiar story: you want it simple, and it never is. {product} fixes that: {usp}. {cta}.",
            "ad_text": "Simpler, at last: {product}. {usp}. {cta}.",
            "overlays": ["Still too complicated?", "There is a simpler way", "{cta}"],
            "visual": "First 2 s: the situation without the product. Then {product} appears and the problem goes away. Fast cuts, 1-2 s per shot.",
        },
        "benefit": {
            "headline": "{usp}",
            "description": "{product}: {usp}. {cta} and see for yourself.",
            "primary_text": "What {product} gives you: {usp}. No extra fuss. {cta}.",
            "ad_text": "{usp}. That's {product}. {cta}.",
            "overlays": ["{usp}", "This is {product}", "{cta}"],
            "visual": "Close-up of the product in real use, the result visible on screen. Calm pace, 2-3 s per shot.",
        },
        "social_proof": {
            "headline": "People choose {product}",
            "description": "{proof}. {product}: {usp}. {cta}.",
            "primary_text": "{proof}. Here is why people choose {product}: {usp}. {cta}.",
            "ad_text": "{proof}. {product}: {usp}.",
            "overlays": ["{proof}", "People choose {product}", "{cta}"],
            "visual": "Screenshots of real reviews or customer videos (UGC). Real reviews only, with the authors' consent.",
        },
        "fomo": {
            "headline": "Don't miss {product}",
            "description": "{offer}. {product}: {usp}. {cta}.",
            "primary_text": "{offer}. {product}: {usp}. {cta} while the offer lasts.",
            "ad_text": "{offer}. {product}. {cta}.",
            "overlays": ["{offer}", "{product}", "{cta}"],
            "visual": "Offer terms in large text in the first 2 s, then the product and the call to action. Dynamic edit.",
        },
        "curiosity": {
            "headline": "How {product} works",
            "description": "What sets {product} apart? {usp}. {cta}.",
            "primary_text": "What matters most in {product}? Simple: {usp}. {cta}.",
            "ad_text": "The secret of {product}? {usp}. {cta}.",
            "overlays": ["What's unusual here?", "Watch till the end", "{cta}"],
            "visual": "Open on an unusual shot or detail with no explanation, reveal the full product at 3-5 s.",
        },
    },
}


def campaign_cta(campaign: str, lang: str, platform: str, own_cta: str = "") -> dict:
    primary, alternatives = CTA_BY_CAMPAIGN[campaign][lang]
    own = _clean(own_cta)
    if own and own.lower() != primary.lower():
        alternatives = [primary] + alternatives[:1]
        primary = own
    return {"primary": primary, "alternatives": alternatives, "note": CTA_BUTTON_NOTE[platform][lang]}


def overlay_problem(text: str) -> Optional[str]:
    words = len(text.split())
    if words > OVERLAY_MAX_WORDS:
        return f"{words} слів, на екрані краще до {OVERLAY_MAX_WORDS}"
    return None


def has_placeholders(pack: dict) -> bool:
    texts = [t for a in pack["angles"] for t in list(a["fields"].values()) + a["overlays"]]
    return any(PLACEHOLDER_RE.search(t) for t in texts)


# ----------------------------------------------------------------- model ----
def build_prompt(row: dict, platform: str, campaign: str, cta: dict, rules: dict) -> str:
    ctx = _context(row)
    fields = rules["platforms"][platform]["generated_fields"]
    limits = []
    for f in fields:
        cfg = rules["platforms"][platform]["fields"][f]
        limits.append(f'- "{f}": at most {cfg.get("recommended", cfg.get("max"))} characters')
    proof = _clean(row.get("proof", "")) or f"none given: write the placeholder {PLACEHOLDER['proof'][ctx['lang']]}"
    offer = _clean(row.get("offer", "")) or f"none given: write the placeholder {PLACEHOLDER['offer'][ctx['lang']]}"
    angle_lines = "\n".join(f'- "{a}": {d}' for a, d in ANGLE_BRIEF.items())
    example = {"angle": "pain", **{f: "..." for f in fields}, "overlays": ["...", "...", "..."], "visual_brief": "..."}
    return (
        f"You are a senior performance copywriter for {rules['platforms'][platform]['label']}.\n"
        f"Campaign type: {CAMPAIGNS[campaign]['en']}. Call to action to use: {cta['primary']}.\n"
        f"Product: {ctx['product']}\nBrand: {ctx['brand'] or '-'}\nKey benefit: {ctx['usp']}\n"
        f"Customer proof: {proof}\nOffer: {offer}\n"
        f"Language code: {ctx['lang']} (write everything in that language).\n\n"
        f"Write exactly one ad per angle:\n{angle_lines}\n\n"
        f"Text fields and character limits:\n" + "\n".join(limits) + "\n"
        f"For each angle also give 3 on-screen overlays (at most {OVERLAY_MAX_WORDS} words each) "
        "and a visual_brief for the video editor (at most 30 words: what to show, pace).\n\n"
        "Rules: no emoji, no exclamation marks, no ALL-CAPS words, no phone numbers or links, "
        "no 'best' or 'guaranteed', no medical claims, no promises of results within a set time, "
        "no references to the reader's age, gender, body, money or personal situation. "
        "Never invent numbers, reviews, discounts or deadlines: if they are not given, keep the placeholder in square brackets.\n\n"
        'Return ONLY JSON, no markdown: {"angles": [' + json.dumps(example, ensure_ascii=False) + ", ...]}"
    )


def _json_objects(text: str):
    """Every complete {...} object in text (string-aware), innermost first. Survives a cut-off reply."""
    stack, in_str, esc = [], False, False
    for i, ch in enumerate(text):
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
        elif ch == '"':
            in_str = True
        elif ch == "{":
            stack.append(i)
        elif ch == "}" and stack:
            start = stack.pop()
            try:
                yield json.loads(text[start: i + 1])
            except ValueError:
                pass


def parse_angles(text: str, fields: List[str]) -> List[dict]:
    found: Dict[str, dict] = {}
    for obj in _json_objects(text):
        if not isinstance(obj, dict):
            continue
        aid = str(obj.get("angle", "")).strip().lower().replace(" ", "_").replace("-", "_")
        if aid not in ANGLES or aid in found:
            continue
        overlays = [str(o).strip() for o in obj.get("overlays", []) if str(o).strip()][:3]
        found[aid] = {
            "angle": aid,
            "fields": {f: str(obj.get(f, "")).strip() for f in fields},
            "overlays": overlays,
            "visual_brief": str(obj.get("visual_brief", "")).strip(),
        }
    if not found:
        raise ValueError(f"Модель не повернула жодного кута подачі. Початок відповіді: {text.strip()[:400]!r}")
    return [found[a] for a in ANGLES if a in found]


# ------------------------------------------------------------------ main ----
def _demo_angles(row: dict, platform: str, cta: dict, rules: dict) -> List[dict]:
    ctx = _context(row)
    lang = ctx["lang"]
    values = {
        "product": ctx["product"],
        "usp": ctx["usp"],
        "cta": cta["primary"],
        "proof": _clean(row.get("proof", "")) or PLACEHOLDER["proof"][lang],
        "offer": _clean(row.get("offer", "")) or PLACEHOLDER["offer"][lang],
    }
    fields = rules["platforms"][platform]["generated_fields"]
    out = []
    for aid, tpl in DEMO[lang].items():
        out.append({
            "angle": aid,
            "fields": {f: tpl[f].format(**values) for f in fields},
            "overlays": [o.format(**values) for o in tpl["overlays"]],
            "visual_brief": tpl["visual"].format(**values),
        })
    return out


def generate_angles(row: dict, platform: str, provider, campaign: str = "ecommerce", rules: Optional[dict] = None) -> dict:
    """One creative pack: CTA block + 5 angles, each with ad texts, overlays and a visual brief."""
    rules = rules or load_rules()
    lang = _context(row)["lang"]
    cta = campaign_cta(campaign, lang, platform, row.get("cta", ""))
    if isinstance(provider, DemoProvider):
        angles = _demo_angles(row, platform, cta, rules)
    else:
        reply = provider._ask(build_prompt(row, platform, campaign, cta, rules), max_tokens=4000)
        angles = parse_angles(reply, rules["platforms"][platform]["generated_fields"])
    for a in angles:
        a["name"] = ANGLES[a["angle"]][lang]
    return {"platform": platform, "campaign": campaign, "lang": lang, "cta": cta, "angles": angles}
