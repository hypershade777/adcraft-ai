"""Rule-based ad copy validator.

No LLM is involved here: every check is deterministic code driven by rules.json,
so the same text always gets the same verdict and every verdict has a source.
User-facing messages are in Ukrainian.
"""
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

RULES_PATH = Path(__file__).with_name("rules.json")

RULE_LABELS = {
    "length_min": "Замалий текст",
    "length_max": "Перевищено ліміт довжини",
    "length_recommended": "Довший за рекомендований",
    "no_emoji": "Емодзі",
    "gimmick_symbols": "Зайві символи",
    "no_exclamation": "Знак оклику в заголовку",
    "repeated_punct": "Повторювана пунктуація",
    "phone_number": "Телефон у тексті",
    "symbol_substitution": "Символи замість літер",
    "spacing": "Зайві пробіли",
    "excessive_caps": "Слова ВЕЛИКИМИ літерами",
    "hashtags_links_mentions": "Хештеги / посилання",
    "medical_claims": "Медична заява",
    "timeframe_promise": "Обіцянка результату за строк",
    "personal_attributes": "Особисті ознаки",
    "comparative_claims": "Порівняння / «найкращий»",
    "profanity": "Лайка",
    "gibberish": "Схоже на набір літер",
    "low_content": "Замало змісту",
    "vulgar": "Грубі / образливі слова",
    "mixed_script": "Кирилиця й латиниця в одному слові",
    "placeholder": "Незаповнений шаблон",
    "broken_text": "Зламаний текст",
    "clickbait": "Клікбейт",
    "unrealistic_promise": "Нереальна обіцянка",
    "prohibited_category": "Заборонена категорія",
    "restricted_category": "Обмежена категорія",
}

# Rule ids produced by the product-category check. These are never "fixed" by rewording:
# hiding a banned product behind other words is evasion, not compliance.
CATEGORY_RULES = {"prohibited_category", "restricted_category"}

SEVERITY_LABELS = {
    "error": ("🔴", "Помилка"),
    "warn": ("🟡", "Попередження"),
    "review": ("🔵", "Перевірити вручну"),
}

CONFIDENCE_LABELS = {
    "official": "офіційне джерело",
    "official-legacy": "офіційне, але стара сторінка — перевір актуальність",
    "third-party": "сторонній сайт, платформа не підтверджує",
    "best-practice": "наше правило, не з політики платформи",
    "unverified": "не знайшли правила на офіційних сторінках — звір вручну",
}


def load_rules(path=RULES_PATH) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


@dataclass
class Issue:
    severity: str  # error | warn | review
    rule: str
    message: str
    source: str = ""
    confidence: str = ""
    label: str = ""

    def __str__(self) -> str:
        return f"{self.label or self.rule}: {self.message}"


def weighted_len(text: str) -> int:
    """Length as ad platforms count it: double-width (CJK) characters count as 2."""
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)


# ---------------------------------------------------------------- checks ----
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿⌀-⏿️‍]")
GIMMICK_RE = re.compile("[*►▶◆•●■→]")
REPEATED_PUNCT_RE = re.compile(r"([!?.,;:])\1+")
PHONE_RE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{7,}\d")
SYMBOL_SUBST_RES = [
    re.compile(r"(?<=[A-Za-z])[@$](?=[A-Za-z])"),  # S@le, Fr$e
    re.compile(r"\b(?:[A-Za-z]\.){3,}"),  # F.L.O.W.E.R.S, S.a.L.e
]
HASHTAG_LINK_RE = re.compile(r"(?<!\w)[#@]\w+|https?://|www\.", re.IGNORECASE)

MEDICAL_RE = re.compile(
    r"\b(?:cures?|cured|heals?|healed|treats?|treating|prevents?|eliminates?)\b"
    r"|\b(?:cancer|diabetes|herpes|psoriasis|hiv|autism|alzheimer|parkinson)"
    r"|(?:лікує|лікуват|вилікува|зцілю|лечит|вылечи|излеч)",
    re.IGNORECASE,
)
TIMEFRAME_RE = re.compile(
    r"\b(?:in|within|за|через)\s+\d+\s*(?:hours?|days?|weeks?|months?|годин\w*|дн\w*|тиж\w*|місяц\w*|недел\w*|дней|месяц\w*)",
    re.IGNORECASE,
)
PERSONAL_ATTR_RES = [
    re.compile(
        r"\byou(?:r|'re| are)?\b.{0,25}\b(?:single|divorced|overweight|obese|diabetic|depressed|pregnant|unemployed|in debt|bankrupt)\b",
        re.IGNORECASE,
    ),
    re.compile(r"\b(?:men|women|seniors|teens|millennials|moms|dads)\b", re.IGNORECASE),
    re.compile(r"\b(?:чоловіки|чоловіків|жінки|жінок|мужчины|женщины|пенсіонер\w*|пенсионер\w*)\b", re.IGNORECASE),
]
COMPARATIVE_RES = [
    re.compile(r"\b(?:better|cheaper|faster|stronger)\s+than\b", re.IGNORECASE),
    re.compile(r"\b(?:best|number one|guaranteed)\b", re.IGNORECASE),
    re.compile(r"#1\b|100%"),
    re.compile(r"\b(?:кращ\w+|найкращ\w+|дешевш\w+|лучш\w+|дешевле|гарантован\w+|гарантир\w+)", re.IGNORECASE),
]


def _no_emoji(t: str) -> Optional[str]:
    return "У цьому полі їх не можна" if EMOJI_RE.search(t) else None


def _gimmick_symbols(t: str) -> Optional[str]:
    return "Символи на кшталт *, ►, • Google не приймає" if GIMMICK_RE.search(t) else None


def _no_exclamation(t: str) -> Optional[str]:
    return "У заголовках Google його не можна" if "!" in t else None


def _repeated_punct(t: str) -> Optional[str]:
    return "Знайдено «!!», «??» або подібне" if REPEATED_PUNCT_RE.search(t) else None


def _phone_number(t: str) -> Optional[str]:
    m = PHONE_RE.search(t)
    if m and sum(ch.isdigit() for ch in m.group()) >= 9:
        return "Схоже на номер — у тексті оголошення його не можна"
    return None


def _symbol_substitution(t: str) -> Optional[str]:
    if any(r.search(t) for r in SYMBOL_SUBST_RES):
        return "Наприклад «S@le» чи «S.a.L.e»"
    return None


def _spacing(t: str) -> Optional[str]:
    if "  " in t or t != t.strip():
        return "Подвійні, на початку або в кінці"
    return None


def _excessive_caps(t: str) -> Optional[str]:
    words = [w for w in re.findall(r"[^\W\d_]+", t) if len(w) >= 4 and w.isupper()]
    return f"Знайдено: {', '.join(words)}" if words else None


def _hashtags_links_mentions(t: str) -> Optional[str]:
    return "У звичайному оголошенні TikTok вони не клікабельні" if HASHTAG_LINK_RE.search(t) else None


def _medical_claims(t: str) -> Optional[str]:
    m = MEDICAL_RE.search(t)
    return f"Можлива обіцянка вилікувати чи полікувати: «{m.group()}»" if m else None


def _timeframe_promise(t: str) -> Optional[str]:
    m = TIMEFRAME_RE.search(t)
    return f"Знайдено «{m.group()}» — потрібні докази або застереження" if m else None


def _personal_attributes(t: str) -> Optional[str]:
    for r in PERSONAL_ATTR_RES:
        m = r.search(t)
        if m:
            return f"Текст може натякати на вік, стать чи статус: «{m.group()}»"
    return None


def _comparative_claims(t: str) -> Optional[str]:
    for r in COMPARATIVE_RES:
        m = r.search(t)
        if m:
            return f"Знайдено «{m.group()}» — потрібні докази або застереження"
    return None


# Swear words (Ukrainian / Russian / English), matched from the start of a word so that
# «хлеба», «сукня», «бляха», «потребан…» do not trigger. Obfuscated spellings (х*й) are not covered.
PROFANITY_RE = re.compile(
    r"\b(?:"
    r"(?:о|а|на|по|ні|ни|от|від|за)?ху[йеєёяїюі]\w*"
    r"|пизд\w*|пізд\w*|(?:за|по|на|от|від|вы|ви|у|раз|роз|до|при|про)?пизд\w*"
    r"|(?:за|по|на|от|від|вы|ви|у|раз|роз|до|при|про|недо)?(?:[еєёї]|йо)(?:бан|бат|бал|бну|бу|бёт|бет|біс|бис|бло)\w*"
    r"|бля(?:дь|ди|дина|дський|дский|ть)?"
    r"|сук(?:а|и|у|ою|ой|ам|ами|ах|ин|ін)\b"
    r"|мудак\w*|мудил\w*|муден\w*|залуп\w*|гандон\w*|пидор\w*|пидар\w*|підор\w*|підар\w*|шлюх\w*|курв\w*|дерьм\w*|гівн\w*|говн\w*"
    r"|fuck\w*|motherfuck\w*|shit\w*|bullshit\w*|bitch\w*|cunt\w*|asshole\w*|dickhead\w*"
    r")(?!\w)",
    re.IGNORECASE,
)
VOWELS = set("аеєиіїоуюяёыэaeiouy")
REPEAT_CHUNK_RE = re.compile(r"([^\W\d_]{2,4})\1{2,}", re.IGNORECASE)  # «сясяся», «фівфівфів»
TRIPLE_LETTER_RE = re.compile(r"([^\W\d_])\1{2,}", re.IGNORECASE)  # «попааа», «кавааа»
CONSONANT_RUN_RE = re.compile(r"[^\W\d_аеєиіїоуюяёыэaeiouy']{6,}", re.IGNORECASE)  # «фвпрнст»


# Tricks people use to slip swear words past filters: Latin look-alikes (cyka), digits (6ля, x0p0w0),
# masking (х*й, f**k) and spacing out letters (х.у.й, б л я). Each token is "decoded" and re-checked.
TO_CYR = str.maketrans("aAoOeEpPcCxXyYkKmMtThHbBiI0346@", "аАоОеЕрРсСхХуУкКмМтТнНвВіІозчба")
TO_LAT = str.maketrans("0134$@!", "oieasai")
MASK_FILL = "аеиіоуяюєїзйлдaeioucs"
SPACED_RE = re.compile(r"(?<!\w)(?:\w[\s.\-_*]){2,}\w(?!\w)")


def _decoded_variants(token: str) -> List[str]:
    out = {token.translate(TO_CYR), token.translate(TO_LAT)}
    if "*" in token or "#" in token:
        masked = token.replace("#", "*")
        if 0 < masked.count("*") <= 3:
            for v in list(out) + [masked]:
                stack = [v.translate(TO_CYR) if re.search("[а-яіїєґ]", v, re.I) else v]
                for _ in range(masked.count("*")):
                    stack = [s.replace("*", ch, 1) for s in stack for ch in MASK_FILL]
                out.update(stack)
    return [v for v in out if v != token]


def _profanity(t: str) -> Optional[str]:
    words = list(dict.fromkeys(m.group() for m in PROFANITY_RE.finditer(t)))
    hidden = []
    for m in SPACED_RE.finditer(t):  # х.у.й, б л я
        joined = re.sub(r"[\s.\-_*]", "", m.group())
        if any(PROFANITY_RE.search(v) for v in [joined, *_decoded_variants(joined)]):
            hidden.append(m.group())
    for token in re.findall(r"[\w*#@$!]+", t):
        token = token.strip("!")
        if token and not PROFANITY_RE.fullmatch(token) and any(PROFANITY_RE.fullmatch(v) for v in _decoded_variants(token)):
            hidden.append(token)
    words += [w for w in dict.fromkeys(hidden) if w not in words]
    if not words:
        return None
    note = " (замасковано, щоб обійти фільтр: платформи це теж ловлять)" if hidden else ""
    return f"Знайдено: «{'», «'.join(words)}»{note}"


VULGAR_RE = re.compile(
    r"\b(?:"
    r"жоп\w*|дуп(?:а|и|у|ою|ці|онька)\b|срак\w*|задниц\w*|попк(?:а|и|у|ою)\b|поп(?:а|у|ою)\b"
    r"|сран\w*|срат\w*|сру\b|ссат\w*|сцят\w*|сцикл\w*|перд\w*|лайн(?:о|а|ом)\b|какашк\w*"
    r"|трах(?:ат|ну|ал|ає|ает|ают|аю)\w*|затрахал\w*|задолбал\w*|задовбал\w*"
    r"|дебіл\w*|дебил\w*|ідіот\w*|идиот\w*|придур\w*|кретин\w*|чмо\w*|виродок|выродок|покидьок|ублюд\w*|мраз(?:ь|і|и|ота)\b"
    r"|лох(?:а|и|у|ом|ів|ам)?\b|даун(?:и|ів|а|у)?\b|урод(?:и|ів|а|у|ом)?\b|недоумк\w*"
    r"|crap\w*|damn\w*|piss\w*|idiots?\b|morons?\b|wtf\b|stfu\b|dumbass\w*"
    r")",
    re.IGNORECASE,
)


def _vulgar(t: str) -> Optional[str]:
    variants = [t, t.translate(TO_CYR)]
    words = list(dict.fromkeys(m.group() for v in variants for m in VULGAR_RE.finditer(v)))
    if not words:
        return None
    return f"«{'», «'.join(words)}». Грубе або образливе слово; ок лише якщо це назва товару (напр. крем під підгузок)"


CYR = "а-яёіїєґ"
MIXED_SCRIPT_RE = re.compile(rf"\b(?=\w*[{CYR}])(?=\w*[a-z])[{CYR}a-z]+\b", re.IGNORECASE)


def _mixed_script(t: str) -> Optional[str]:
    words = list(dict.fromkeys(MIXED_SCRIPT_RE.findall(t)))
    return f"«{'», «'.join(words)}»: в одному слові змішані кирилиця й латиниця (напр. латинська «a» у «кaвa»)" if words else None


PLACEHOLDER_RE = re.compile(
    r"\{[^{}]{0,40}\}|\[[^\[\]]{0,40}\]|<[^<>]{0,40}>|\bX{3,}\b|\bTODO\b|\bTBD\b|lorem\s+ipsum"
    r"|\b(?:назва|название|товар|бренд|brand|product|name)\s*(?:_|\.{3}|…)",
    re.IGNORECASE,
)


def _placeholder(t: str) -> Optional[str]:
    found = list(dict.fromkeys(m.group() for m in PLACEHOLDER_RE.finditer(t)))
    return f"Схоже на незаповнений шаблон: «{'», «'.join(found)}»" if found else None


def _broken_text(t: str) -> Optional[str]:
    """Doubled words, unclosed brackets/quotes, text that stops mid-sentence."""
    problems = []
    doubled = [m.group(1) for m in re.finditer(r"\b(\w{2,})\s+\1\b", t, re.IGNORECASE) if not m.group(1).isdigit()]
    if doubled:
        problems.append(f"слово двічі поспіль: «{'», «'.join(dict.fromkeys(doubled))}»")
    for a, b, name in (("(", ")", "дужку"), ("«", "»", "лапки «»"), ("[", "]", "дужку")):
        if t.count(a) != t.count(b):
            problems.append(f"не закрито {name}")
    if t.count('"') % 2:
        problems.append('не закрито лапки "')
    if re.search(r"(?:[,;:\-–—]|\b(?:і|й|та|и|а|але|або|чи|що|для|на|в|у|з|із|до|по|and|or|the|for|to|with))\s*$", t.strip(), re.IGNORECASE):
        problems.append("текст обривається на півслові")
    return "; ".join(problems).capitalize() if problems else None


CLICKBAIT_RE = re.compile(
    r"\bшок\b|шокуюч\w*|шокирующ\w*|\bshock(?:ing)?\b|ти не повіриш|вы не поверите|ви не повірите|ты не поверишь|you won'?t believe"
    r"|лікарі (?:мовчать|приховують)|врачи (?:молчат|скрывают)|doctors hate"
    r"|(?:один|один простий|один простой|this one|one weird) (?:трюк|секрет|спосіб|способ|trick)"
    r"|секрет,? який|секрет,? который|про це мовчать|об этом молчат|вся правда про|вся правда о"
    r"|сенсаці\w*|сенсаци\w*|жах!|ужас!",
    re.IGNORECASE,
)


def _clickbait(t: str) -> Optional[str]:
    found = list(dict.fromkeys(m.group() for m in CLICKBAIT_RE.finditer(t)))
    return f"Клікбейт / сенсаційність: «{'», «'.join(found)}»" if found else None


PROMISE_RES = [
    (re.compile(r"(?:схудн|скин|похуд|сбрось|lose)\w*\s+(?:на\s+)?\d+\s*(?:кг|kg|lbs?|pounds|кіло)", re.I), "обіцянка схуднення на N кг"),
    (re.compile(r"(?:заробі|зароб|заработ|дохід|доход|earn|make)\w*\s+(?:від\s+|от\s+|до\s+)?\$?\d[\d\s]*(?:\$|грн|₴|usd|долар|доллар|€|євро)?\s*(?:на|в|за|per|a|/)\s*(?:день|тиждень|неделю|місяць|месяц|годину|час|day|week|month|hour)", re.I), "обіцянка заробітку"),
    (re.compile(r"(?:знижк|скидк|discount|off|-)\w*\s*(?:до\s+)?(?:1\d{2}|[2-9]\d{2})\s*%|(?:1\d{2}|[2-9]\d{2})\s*%\s*(?:знижк|скидк|off)", re.I), "знижка понад 100%"),
    (re.compile(r"(?:без\s+(?:ризику|риска)|risk[\s-]?free|100\s*%\s*(?:результат|ефект|эффект|гарант)|гарантован\w*\s+(?:результат|дохід|доход|прибуток)|пасивн\w*\s+дох\w*)", re.I), "гарантований результат без ризику"),
    (re.compile(r"(?:кредит|позик|займ|loan)\w*\s+(?:без\s+(?:перевір|провер|довід|справ|відмов|отказ)|для всіх|всем|no credit check)", re.I), "кредит без перевірок"),
]


def _unrealistic_promise(t: str) -> Optional[str]:
    found = [label for rx, label in PROMISE_RES if rx.search(t)]
    return "Нереальна обіцянка: " + ", ".join(found) if found else None


def _gibberish(t: str) -> Optional[str]:
    """Heuristic for keyboard mashing. Short brand names and abbreviations (CRM, SMS) are skipped."""
    found = []
    for w in re.findall(r"[^\W\d_]+", t):
        if w.isupper():
            continue
        if TRIPLE_LETTER_RE.search(w):  # nobody writes a letter three times in a row on purpose
            found.append(w)
            continue
        if len(w) < 6:
            continue
        vowel_share = sum(ch in VOWELS for ch in w.lower()) / len(w)
        if REPEAT_CHUNK_RE.search(w) or CONSONANT_RUN_RE.search(w) or vowel_share < 0.15:
            found.append(w)
    return f"«{'», «'.join(dict.fromkeys(found))}»" if found else None


def _low_content(t: str) -> Optional[str]:
    """One word (or none) can't explain an offer; the platform may still accept it, so this is only a hint."""
    words = re.findall(r"[^\W\d_]{2,}", t)
    if not words:
        return "Немає жодного слова: лише цифри чи символи"
    if len(words) == 1:
        return f"Лише одне слово («{words[0]}»): не зрозуміло, що пропонуєш і чому варто клікнути"
    return None


# ------------------------------------------------------ product categories --
# Word lists (Ukrainian / Russian / English) for goods that ad platforms ban or restrict.
# Which platform bans or restricts what lives in rules.json -> "categories", with a source per platform.
# This is a dictionary heuristic: synonyms, typos and deliberate obfuscation will slip through.
# Words that are ambiguous in a normal shop (патрон for a lamp, гранат the fruit, вина = guilt,
# ставки = rates, glue gun) are left out on purpose to avoid false alarms.
CATEGORY_NAMES = {
    "adult": "товари для дорослих",
    "weapons": "зброя та набої",
    "explosives": "вибухівка та піротехніка",
    "drugs": "наркотики",
    "prescription": "рецептурні ліки",
    "tobacco": "тютюн, вейпи, нікотин",
    "alcohol": "алкоголь",
    "gambling": "азартні ігри та ставки",
    "fake_documents": "підроблені документи",
    "unsafe_supplements": "стероїди та небезпечні добавки",
}

_CAT = lambda *parts: re.compile("|".join(parts), re.IGNORECASE)
CATEGORY_PATTERNS = {
    "adult": _CAT(
        r"в[іи]братор", r"\bvibrators?\b", r"\bdildos?\b", r"д[іи]лдо", r"фал+о[іи]м[іи]татор",
        r"секс[\s-]?(?:іграшк|игрушк|шоп)", r"\bsex[\s-]?(?:toys?|shop)\b", r"[іи]нтим[\s-]?(?:іграшк|игрушк)",
        r"мастурбатор", r"\bmasturbators?\b", r"анальн\w*\s+пробк", r"\bbutt\s?plugs?\b",
    ),
    "weapons": _CAT(
        r"п[іи]столет(?!\w*\s+(?:для|клеєв|клеев|масаж|массаж))", r"\b(?:pistols?|handguns?|shotguns?|rifles?|revolvers?|firearms?)\b",
        r"рушниц", r"ружь", r"гв[іи]нт[іи]вк", r"винтовк", r"револьвер", r"карабін\w*\s+(?:мисливськ|нарізн)",
        r"вогнепальн", r"огнестрельн", r"автомат\w*\s+калашников", r"\bak-?47\b",
        r"\bнабо[їі]\w*", r"боєприпас", r"боеприпас", r"\bammo\b", r"\bammunition\b", r"кастет", r"brass\s+knuckles",
    ),
    "explosives": _CAT(
        r"вибух[іо]вк", r"взрывчатк", r"\bexplosives?\b", r"тротил", r"динам[іи]т", r"\bdynamite\b", r"\btnt\b",
        r"фе[єе]рверк", r"фейерверк", r"\bfireworks?\b", r"петард", r"\bgrenades?\b", r"бойов\w*\s+гранат", r"боев\w*\s+гранат",
    ),
    "drugs": _CAT(
        r"кока[їи]н", r"\bcocaine\b", r"геро[їи]н", r"\bheroin\b", r"мар[іи]хуан", r"\bmarijuana\b", r"\bcannabis\b",
        r"кан+аб[іи]с", r"амфетам[іи]н", r"\bamphetamines?\b", r"мефедрон", r"\bmephedrone\b", r"\blsd\b", r"\bлсд\b",
        r"\bmdma\b", r"екстаз[іи]", r"экстази", r"гашиш", r"\bhashish\b", r"наркотик", r"\bnarcotics?\b",
    ),
    "prescription": _CAT(
        r"без\s+рецепт", r"\b(?:without|no)\s+(?:a\s+)?prescription", r"рецептурн", r"\bprescription\s+(?:drugs?|meds?|medication)",
        r"антиб[іи]отик", r"\bantibiotics?\b", r"в[іи]агр", r"\bviagra\b", r"с[іи]ал[іи]с", r"\bcialis\b",
        r"трамадол", r"\btramadol\b", r"оксикодон", r"\boxycodone\b", r"ксанакс", r"\bxanax\b", r"оземп[іи]к", r"\bozempic\b",
    ),
    "tobacco": _CAT(
        r"сигарет", r"\bcigarettes?\b", r"\bсигар[аиу]?\b", r"\bcigars?\b", r"тютюн", r"\bтабак", r"\btobacco\b",
        r"\bвейп", r"\bvap(?:e|es|ing|ers?)\b", r"кальян", r"\bhookahs?\b", r"\biqos\b", r"айкос",
        r"н[іи]котин", r"\bnicotine\b", r"\bснюс", r"\bsnus\b",
    ),
    "alcohol": _CAT(
        r"алкогол", r"\balcohol", r"гор[іи]лк", r"\bводк", r"\bvodka\b", r"в[іи]ск[іи]\b", r"\bwhiske?y\b",
        r"коньяк", r"\bcognac\b", r"\bбренд[іи]\b", r"\bbrandy\b", r"\bвино\b", r"\bвина\s+(?:червон|біл|бел|сух|напівсолод)",
        r"\bwines?\b", r"\bпив[оа]\b", r"\bbeers?\b", r"шампанськ", r"шампанск", r"\bchampagne\b",
        r"тек[іи]л", r"\btequila\b", r"л[іи]кер\b", r"\bliqueurs?\b", r"\brum\b",
    ),
    "gambling": _CAT(
        r"казино", r"\bcasinos?\b", r"букмекер", r"\bbookmakers?\b", r"\b(?:sports?\s+)?betting\b",
        r"ставк\w*\s+на\s+(?:спорт|матч|футбол)", r"ігров\w*\s+автомат", r"игров\w*\s+автомат", r"\bslot\s+machines?\b",
        r"покер", r"\bpoker\b", r"(?:онлайн|online)[\s-]?рулетк", r"рулетк\w*\s+(?:онлайн|казино)", r"\broulette\b", r"лотере", r"\blotter(?:y|ies)\b", r"джекпот", r"\bjackpots?\b",
        r"тотал[іи]затор", r"\bgambling\b", r"азартн",
    ),
    "fake_documents": _CAT(
        r"(?:п[іи]дробл|п[іи]дробн|поддельн|фальшив|фейков)\w*\s+(?:паспорт|документ|диплом|посв[іи]дч|удостовер|прав|дов[іи]дк|справк)",
        r"(?:купи|купу|продаж|продам|прода[єю])\w*\s+(?:диплом|паспорт|водійськ\w*\s+посвідч|водительск\w*\s+прав|прав[аи]\b)",
        r"диплом\w*\s+без\s+(?:навчанн|обучени)",
        r"\bfake\s+(?:passports?|ids?|diplomas?|documents?|driver'?s\s+licen[cs]es?)\b",
        r"\bbuy\s+(?:a\s+)?(?:diploma|passport|driver'?s\s+licen[cs]e)",
    ),
    "unsafe_supplements": _CAT(
        r"стеро[їи]д", r"\bsteroids?\b", r"анабол", r"\banabolic", r"ефедр", r"эфедр", r"\bephedr(?:a|ine)\b",
        r"сибутрам[іи]н", r"\bsibutramine\b", r"\bdmaa\b", r"\bsarms?\b", r"кленбутерол", r"\bclenbuterol\b",
    ),
}


def find_categories(text: str) -> List[tuple]:
    """(category_id, matched words) for every banned/restricted category the text mentions."""
    found = []
    for cid, rx in CATEGORY_PATTERNS.items():
        m = rx.search(text)
        if m:
            found.append((cid, m.group().strip()))
    return found


CHECKS = {
    "no_emoji": _no_emoji,
    "gimmick_symbols": _gimmick_symbols,
    "no_exclamation": _no_exclamation,
    "repeated_punct": _repeated_punct,
    "phone_number": _phone_number,
    "symbol_substitution": _symbol_substitution,
    "spacing": _spacing,
    "excessive_caps": _excessive_caps,
    "hashtags_links_mentions": _hashtags_links_mentions,
    "medical_claims": _medical_claims,
    "timeframe_promise": _timeframe_promise,
    "personal_attributes": _personal_attributes,
    "comparative_claims": _comparative_claims,
    "profanity": _profanity,
    "gibberish": _gibberish,
    "low_content": _low_content,
    "vulgar": _vulgar,
    "mixed_script": _mixed_script,
    "placeholder": _placeholder,
    "broken_text": _broken_text,
    "clickbait": _clickbait,
    "unrealistic_promise": _unrealistic_promise,
}


# ------------------------------------------------------------- validation ---
def validate_field(platform: str, field: str, text: str, rules: Optional[dict] = None) -> List[Issue]:
    rules = rules or load_rules()
    pcfg = rules["platforms"][platform]
    fcfg = pcfg["fields"][field]
    limit_src = fcfg.get("limit_source", {})
    issues: List[Issue] = []

    def add(severity, rule, message, src):
        issues.append(
            Issue(severity, rule, message, src.get("url", ""), src.get("confidence", ""), RULE_LABELS.get(rule, rule))
        )

    n = weighted_len(text.strip())
    if n < fcfg.get("min", 0):
        add("error", "length_min", f"{n} симв., мінімум {fcfg['min']}", limit_src)
    if "max" in fcfg and n > fcfg["max"]:
        add("error", "length_max", f"{n} симв., ліміт {fcfg['max']}", limit_src)
    elif "recommended" in fcfg and n > fcfg["recommended"]:
        add("warn", "length_recommended", f"{n} симв.; після ~{fcfg['recommended']} текст обрізається", limit_src)

    for chk in fcfg.get("checks", []):
        message = CHECKS[chk["id"]](text)
        if message:
            add(chk["severity"], chk["id"], message, pcfg.get("check_sources", {}).get(chk["id"], {}))

    issues.extend(category_issues(platform, text, rules))
    return issues


def category_issues(platform: str, text: str, rules: Optional[dict] = None) -> List[Issue]:
    """Flag goods the platform bans (error) or allows only with conditions (review)."""
    rules = rules or load_rules()
    out: List[Issue] = []
    for cid, word in find_categories(text):
        policy = rules.get("categories", {}).get(cid, {}).get(platform)
        if not policy:
            continue
        rule = "prohibited_category" if policy["level"] == "error" else "restricted_category"
        label = f"{RULE_LABELS[rule]}: {CATEGORY_NAMES[cid]}"
        out.append(Issue(policy["level"], rule, f"Знайдено «{word}». {policy['note']}",
                         policy.get("url", ""), policy.get("confidence", ""), label))
    return out


def autofix(platform: str, field: str, text: str, rules: Optional[dict] = None) -> str:
    """Apply only safe mechanical fixes. Length problems are never 'fixed' by chopping text."""
    rules = rules or load_rules()
    ids = {c["id"] for c in rules["platforms"][platform]["fields"][field].get("checks", [])}
    out = text
    if "no_emoji" in ids:
        out = EMOJI_RE.sub("", out)
    if "gimmick_symbols" in ids:
        out = GIMMICK_RE.sub("", out)
    if "no_exclamation" in ids:
        out = out.replace("!", ".")
    if "repeated_punct" in ids:
        out = REPEATED_PUNCT_RE.sub(r"\1", out)
    if "mixed_script" in ids:  # кaвa (Latin a) -> кава; only inside words that are mostly Cyrillic
        out = MIXED_SCRIPT_RE.sub(lambda m: m.group().translate(TO_CYR) if len(re.findall(f"[{CYR}]", m.group(), re.I)) * 2 >= len(m.group()) else m.group(), out)
    out = re.sub(r"\s{2,}", " ", out).strip()
    out = re.sub(r"\s+([.,;:!?])", r"\1", out)
    return out


def has_errors(issues: List[Issue]) -> bool:
    return any(i.severity == "error" for i in issues)


FIX_TIPS = {
    "no_emoji": "Прибери емодзі; потрібну емоцію передай словами.",
    "gimmick_symbols": "Заміни *, ►, • на звичайні слова або тире.",
    "no_exclamation": "Заміни «!» на крапку: заголовок має звучати спокійно.",
    "repeated_punct": "Залиш один розділовий знак замість кількох.",
    "phone_number": "Прибери номер із тексту: контакти додають окремим полем у рекламному кабінеті.",
    "symbol_substitution": "Пиши слова літерами: «Sale», а не «S@le».",
    "spacing": "Прибери зайві пробіли.",
    "excessive_caps": "Перепиши слова з малої літери; КАПС лишай лише для усталених скорочень.",
    "hashtags_links_mentions": "Прибери #, @ та посилання з тексту оголошення.",
    "medical_claims": "Не обіцяй лікувальний ефект: опиши сам продукт (склад, зручність, умови).",
    "timeframe_promise": "Прибери конкретний строк результату або додай чесне застереження («результат індивідуальний»).",
    "personal_attributes": "Не звертайся до віку, статі чи статусу людини; говори про продукт і ситуацію використання.",
    "comparative_claims": "Прибери «найкращий» і «гарантовано» або підкріпи фактом: число, сертифікат, відгук.",
    "profanity": "Прибери лайку повністю: зірочки чи пропущені літери модерація теж вважає лайкою.",
    "gibberish": "Перепиши звичайними словами: незрозумілий текст платформа може відхилити або показувати рідше.",
    "low_content": "Додай, що саме пропонуєш і чим це корисно: наприклад «Свіжа кава з доставкою за 1 день».",
    "vulgar": "Заміни грубе слово нейтральним: реклама з образами чи вульгарщиною йде на ручну модерацію або в бан.",
    "mixed_script": "Перенабери слово однією розкладкою: латинські літери в кириличному слові виглядають як обхід фільтрів.",
    "placeholder": "Заповни шаблон: заміни {…}, […] чи XXX на справжню назву або цифру.",
    "broken_text": "Перечитай текст: прибери повтор слова, закрий дужки чи лапки, допиши речення.",
    "clickbait": "Прибери інтригу й «шок»: скажи прямо, що це за товар і чим він корисний.",
    "unrealistic_promise": "Прибери обіцянку конкретного результату чи доходу: платформи вимагають реалістичних заяв.",
    "prohibited_category": "Цей товар платформа рекламувати не дозволяє, і переписування тексту тут не допоможе: "
                           "модерація дивиться на сам товар і сайт. Обери іншу платформу або інший товар.",
    "restricted_category": "Товар дозволений лише з умовами (ліцензія, сертифікація платформи, вік 18+, окремі країни). "
                           "Відкрий джерело і перевір вимоги до запуску.",
}


def suggest_fixes(platform: str, field: str, text: str, issues: List[Issue], rules: Optional[dict] = None) -> List[str]:
    """Plain-language advice for each problem. Deterministic, no LLM."""
    rules = rules or load_rules()
    f = rules["platforms"][platform]["fields"][field]
    n = weighted_len(text.strip())
    tips: List[str] = []
    for i in issues:
        if i.rule == "length_max":
            tip = f"Скороти щонайменше на {n - f['max']} симв.: прибери вступні слова й залиш одну головну думку."
        elif i.rule == "length_min":
            tip = f"Додай ще щонайменше {f['min'] - n} симв.: текст закороткий."
        elif i.rule == "length_recommended":
            tip = f"Постав головне в перші {f['recommended']} символів: решту можуть обрізати."
        else:
            tip = FIX_TIPS.get(i.rule, "")
        if tip and tip not in tips:
            tips.append(tip)
    return tips
