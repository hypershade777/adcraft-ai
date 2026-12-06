"""Copy generation + the generate -> validate -> fix -> re-validate pipeline.

Two providers share one interface:
  * DemoProvider      - templates, no API key needed. It deliberately mixes in a few
                        "sloppy" variants (emoji, caps, phone numbers...) that mimic
                        typical LLM mistakes, so you can see the validator catch them.
  * AnthropicProvider - real model via the Anthropic API (needs a key).
"""
import csv
import io
import json
import os
import random
import re
from dataclasses import asdict
from typing import Dict, List, Optional

from validator import CATEGORY_RULES, Issue, autofix, has_errors, load_rules, validate_field, weighted_len

DEFAULT_CTA = {"en": "Order now", "uk": "Замовте зараз"}

TEMPLATES = {
    "en": {
        "headline": ["{product}", "{usp}", "Try {product} Today", "{product} – {cta}", "Meet {product}", "{cta} Today", "Why {product}?", "Discover {product}"],
        "description": [
            "{product}: {usp}. {cta} today.",
            "{usp}. Discover {product} and see the difference.",
            "Meet {product}. {usp}. {cta}.",
            "{product} makes it simple: {usp}.",
        ],
        "primary_text": [
            "Meet {product}. {usp}. {cta} and see how it fits into your day.",
            "{usp} – that's the idea behind {product}. {cta}.",
            "Looking for something better? {product} is built around one idea: {usp}.",
        ],
        "ad_text": [
            "{product}: {usp}. {cta}.",
            "{usp}. Meet {product}.",
            "Say hello to {product}. {cta}.",
        ],
    },
    "uk": {
        "headline": ["{product}", "{usp}", "Спробуйте {product}", "{product} – {cta}", "Знайомтесь: {product}", "{cta}", "Чому {product}?", "Відкрийте {product}"],
        "description": [
            "{product}: {usp}. {cta}.",
            "{usp}. Відкрийте для себе {product}.",
            "Знайомтесь: {product}. {usp}. {cta}.",
            "{product} робить усе простіше: {usp}.",
        ],
        "primary_text": [
            "Знайомтесь: {product}. {usp}. {cta} і відчуйте різницю.",
            "{usp} – ось ідея, на якій побудовано {product}. {cta}.",
            "Шукаєте щось інше? {product} створено навколо однієї ідеї: {usp}.",
        ],
        "ad_text": [
            "{product}: {usp}. {cta}.",
            "{usp}. Знайомтесь: {product}.",
            "Привіт від {product}. {cta}.",
        ],
    },
}

SLOPPY = {
    "en": {
        "headline": ["🔥 {product}!!", "{product} - {cta} NOW!", "S@le on {product}"],
        "description": [
            "{usp}!! {product} is the BEST – call 555 123 4567",
            "Get {product} FREE today!!! {usp}",
            "{product}: results in 7 days, guaranteed",
        ],
        "primary_text": [
            "🔥🔥 {product} is the BEST!!! {usp}. {cta} NOW",
            "{usp}. Perfect for women over 40 – visible results in 14 days.",
        ],
        "ad_text": ["{product}  #ad #fyp www.example.com", "BEST {product} EVER!!! {cta}"],
    },
    "uk": {
        "headline": ["🔥 {product}!!", "{product} — {cta} ЗАРАЗ!", "Найкращий {product}!!!"],
        "description": [
            "{usp}!! Дзвоніть 050 123 45 67",
            "{product} — найкращий вибір, результат за 7 днів гарантовано",
        ],
        "primary_text": ["🔥🔥 {product} — НАЙКРАЩИЙ!!! {usp}. {cta}", "{usp}. Ідеально для жінок — результат за 14 днів."],
        "ad_text": ["{product}  #реклама www.example.com", "НАЙКРАЩИЙ {product}!!! {cta}"],
    },
}


def _clean(value: str) -> str:
    return (value or "").strip().rstrip(".!?;:, ")


LANG_ALIASES = {
    "uk": "uk", "ua": "uk", "ukr": "uk", "ukrainian": "uk", "укр": "uk", "українська": "uk", "українська мова": "uk",
    "en": "en", "eng": "en", "english": "en", "англ": "en", "англійська": "en",
}


def _detect_lang(row: dict) -> str:
    """Use the 'language' column (with common aliases); if empty/unknown, guess from Cyrillic letters."""
    given = LANG_ALIASES.get((row.get("language") or "").strip().lower())
    if given:
        return given
    sample = f"{row.get('product', '')} {row.get('usp', '')}"
    return "uk" if re.search("[а-яіїєґ]", sample, re.IGNORECASE) else "en"


def _context(row: dict) -> dict:
    lang = _detect_lang(row)
    return {
        "lang": lang,
        "product": _clean(row["product"]),
        "brand": _clean(row.get("brand", "")),
        "usp": _clean(row.get("usp", "")),
        "cta": _clean(row.get("cta", "")) or DEFAULT_CTA[lang],
    }


class DemoProvider:
    name = "demo"

    def __init__(self, include_sloppy: bool = True):
        self.include_sloppy = include_sloppy

    def generate(self, row: dict, platform: str, fields: List[str], n: int, rules: dict) -> Dict[str, List[str]]:
        ctx = _context(row)
        out: Dict[str, List[str]] = {}
        for field in fields:
            rng = random.Random(f"{ctx['product']}|{platform}|{field}")
            good = list(TEMPLATES[ctx["lang"]][field])
            rng.shuffle(good)
            picks = good[: max(1, n - 1)] if self.include_sloppy else good[:n]
            if self.include_sloppy:
                picks.append(rng.choice(SLOPPY[ctx["lang"]][field]))
            out[field] = [p.format(product=ctx["product"], usp=ctx["usp"], cta=ctx["cta"]) for p in picks]
        return out

    def repair(self, platform: str, field: str, text: str, issues: List[Issue], rules: dict,
               notes: Optional[List[str]] = None) -> Optional[str]:
        return None  # templates cannot be rewritten; the pipeline will reject the text

    def review(self, platform: str, field: str, text: str, issues: List[Issue], rules: dict) -> dict:
        return {"level": "ok", "notes": []}  # no model in demo mode

    def similar(self, platform: str, field: str, text: str, rules: dict, n: int = 3) -> List[str]:
        return []  # no model in demo mode


def _parse_variants(text: str, fields: List[str]) -> Dict[str, List[str]]:
    """Parse the model's JSON reply.

    Tolerates code fences, chatter around the JSON and a reply that was cut off mid-way:
    every complete string is kept, the unfinished one is dropped.
    """
    cleaned = text.strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(cleaned[start: end + 1])
            return {f: [str(x).strip() for x in data.get(f, []) if str(x).strip()] for f in fields}
        except (ValueError, AttributeError):
            pass
    item = re.compile(r'\s*"((?:[^"\\]|\\.)*)"\s*([,\]])')
    out: Dict[str, List[str]] = {}
    for f in fields:
        found: List[str] = []
        m = re.search(r'"%s"\s*:\s*\[' % re.escape(f), cleaned)
        if m:
            pos = m.end()
            while True:
                mm = item.match(cleaned, pos)
                if not mm:
                    break
                raw = mm.group(1)
                try:
                    raw = json.loads('"' + raw + '"')
                except ValueError:
                    pass
                if raw.strip():
                    found.append(raw.strip())
                pos = mm.end()
                if mm.group(2) == "]":
                    break
        out[f] = found
    if not any(out.values()):
        raise ValueError(f"Модель не повернула жодного варіанта. Початок відповіді: {cleaned[:400]!r}")
    return out


class AnthropicProvider:
    name = "claude"

    def __init__(self, api_key: Optional[str] = None, model: Optional[str] = None):
        import anthropic  # imported lazily so demo mode works without the package

        key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not key:
            raise ValueError("No Anthropic API key provided")
        self.client = anthropic.Anthropic(api_key=key)
        self.model = model or os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")

    def _ask(self, prompt: str, max_tokens: int = 1200) -> str:
        resp = self.client.messages.create(
            model=self.model, max_tokens=max_tokens, messages=[{"role": "user", "content": prompt}]
        )
        return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")

    @staticmethod
    def _limit_line(rules: dict, platform: str, field: str) -> str:
        f = rules["platforms"][platform]["fields"][field]
        limit = f.get("recommended", f.get("max"))
        return f"- {field}: at most {limit} characters"

    def generate(self, row: dict, platform: str, fields: List[str], n: int, rules: dict) -> Dict[str, List[str]]:
        ctx = _context(row)
        limits = "\n".join(self._limit_line(rules, platform, f) for f in fields)
        prompt = (
            f"You write ad copy for {rules['platforms'][platform]['label']}.\n"
            f"Product: {ctx['product']}\nBrand: {ctx['brand'] or '-'}\nKey benefit: {ctx['usp']}\nCall to action: {ctx['cta']}\n"
            f"Language code: {ctx['lang']} (write in that language)\n\n"
            f"Return ONLY a JSON object with the keys {fields}, each an array of {n} distinct strings.\n"
            f"Character limits:\n{limits}\n"
            "Rules: no emoji, no exclamation marks in headlines, no ALL-CAPS words, no phone numbers or links, "
            "no superlatives like 'best' or 'guaranteed', no medical claims, no promises of results within a set time, "
            "no references to the reader's age, gender or personal situation."
        )
        text = self._ask(prompt, max_tokens=4000)
        return _parse_variants(text, fields)

    def repair(self, platform: str, field: str, text: str, issues: List[Issue], rules: dict,
               notes: Optional[List[str]] = None) -> Optional[str]:
        problems = "; ".join([str(i) for i in issues] + list(notes or [])) or "unclear or weak wording"
        fcfg = rules["platforms"][platform]["fields"].get(field, {})
        limit = f" Stay within {fcfg['max']} characters." if "max" in fcfg else ""
        prompt = (
            f"Rewrite this {field} for {rules['platforms'][platform]['label']} so it fixes these problems: {problems}.\n"
            f"Keep the meaning and language.{limit} Remove profanity completely (no asterisks or masked spelling). "
            f"If parts of the text are meaningless letters, drop them and keep only what makes sense; "
            f"if nothing makes sense, write a short neutral ad line in the same language.\n"
            f"Return ONLY the new text, no quotes.\n\nText: {text}"
        )
        new = self._ask(prompt, max_tokens=300).strip().strip('"')
        return new or None

    def review(self, platform: str, field: str, text: str, issues: List[Issue], rules: dict) -> dict:
        """Advisory second opinion on top of the code checks. It never overrides the rules:
        the code has already listed its findings, the model only adds what regex cannot see
        (meaningless or incoherent text, unclear offer, misleading wording).
        Returns {"level": "ok" | "warn" | "bad", "notes": [...]}."""
        found = "; ".join(str(i) for i in issues) or "none"
        prompt = (
            f"You review a {field} for {rules['platforms'][platform]['label']} ads.\n"
            f"Automated rule checks already found: {found}. Do NOT repeat those.\n"
            "Point out only other real problems an ad reviewer would flag: text that makes no sense or is "
            "incoherent, nothing is actually offered, misleading or exaggerated claims, wrong language mix, "
            "broken grammar.\n"
            "level: \"bad\" if the text is meaningless, incoherent or cannot work as an ad at all; "
            "\"warn\" if it works but should be improved; \"ok\" if it is fine (then notes is empty).\n"
            "Write notes in Ukrainian, short, max 3.\n"
            'Return ONLY JSON: {"level": "ok|warn|bad", "notes": ["..."]}\n\n'
            f"Text: {text}"
        )
        return _parse_review(self._ask(prompt, max_tokens=400))

    def similar(self, platform: str, field: str, text: str, rules: dict, n: int = 3) -> List[str]:
        """A few new variants in the same spirit as one the user liked. The code checks them afterwards."""
        prompt = (
            f"Here is a {field} for {rules['platforms'][platform]['label']} ads that the user liked:\n{text}\n\n"
            f"Write {n} new variants with the same idea, tone and language, worded differently.\n"
            f"{self._limit_line(rules, platform, field)}\n"
            "No emoji, no ALL-CAPS words, no phone numbers or links, no superlatives like 'best' or 'guaranteed'.\n"
            f"Return ONLY a JSON array of {n} strings."
        )
        return [v for v in _parse_list(self._ask(prompt, max_tokens=600)) if v != text][:n]


def _parse_review(reply: str) -> dict:
    """Parse {"level", "notes"}; a reply without a usable level is judged by whether it has notes."""
    s = reply.strip()
    start, end = s.find("{"), s.rfind("}")
    if start != -1 and end > start:
        try:
            data = json.loads(s[start: end + 1])
            notes = [str(x).strip() for x in data.get("notes", []) if str(x).strip()][:3]
            level = str(data.get("level", "")).lower()
            if level not in ("ok", "warn", "bad"):
                level = "warn" if notes else "ok"
            if level != "ok" and not notes:
                notes = ["ШІ має сумнів щодо тексту, але не пояснив чому."]
            return {"level": level, "notes": notes if level != "ok" else []}
        except (ValueError, AttributeError):
            pass
    notes = _parse_list(s)
    return {"level": "warn" if notes else "ok", "notes": notes}


def _parse_list(reply: str) -> List[str]:
    """Parse a JSON array of strings from a model reply; fall back to one remark per line."""
    s = reply.strip()
    start, end = s.find("["), s.rfind("]")
    if start != -1 and end > start:
        try:
            return [str(x).strip() for x in json.loads(s[start: end + 1]) if str(x).strip()][:3]
        except ValueError:
            pass
    lines = [ln.strip(" -*\t\"") for ln in s.splitlines()]
    return [ln for ln in lines if ln and ln not in ("[]", "[", "]")][:3]


class OpenAICompatProvider(AnthropicProvider):
    """Any OpenAI-compatible chat API (Google Gemini, DeepSeek, ...).

    Reuses the prompts and JSON parsing of AnthropicProvider; only the transport differs.
    """

    def __init__(self, api_key: str, base_url: str, model: str, name: str = "openai-compatible"):
        if not (api_key or "").strip():
            raise ValueError("Вкажи ключ API")
        self.key = api_key.strip()
        self.base_url = base_url.rstrip("/")
        self.model = model.strip()
        self.name = name

    RETRY_STATUSES = (429, 500, 502, 503, 504)  # temporary overload / rate limit on the provider side
    RETRY_WAITS = (3, 8, 15)  # seconds before attempts 2, 3, 4

    def _ask(self, prompt: str, max_tokens: int = 1200) -> str:
        import time

        import requests

        url = f"{self.base_url}/chat/completions"
        body = {"model": self.model, "messages": [{"role": "user", "content": prompt}], "max_tokens": max(max_tokens, 8000)}
        headers = {"Authorization": f"Bearer {self.key}", "Content-Type": "application/json"}
        started = time.time()
        resp = None
        for attempt in range(len(self.RETRY_WAITS) + 1):
            print(f"[ad-copy-lab] -> {self.name}: POST {url} model={self.model} (спроба {attempt + 1})", flush=True)
            try:
                resp = requests.post(url, headers=headers, json=body, timeout=(10, 90))  # connect, read
            except requests.exceptions.Timeout as exc:
                print(f"[ad-copy-lab] x timeout after {time.time() - started:.0f}s: {exc}", flush=True)
                raise ValueError(
                    f"{self.name}: немає відповіді за {time.time() - started:.0f} с (або немає зв'язку з сервісом). "
                    "Спробуй ще раз або вибери іншого провайдера."
                ) from exc
            except requests.exceptions.RequestException as exc:
                print(f"[ad-copy-lab] x network error: {exc}", flush=True)
                raise ValueError(f"{self.name}: немає з'єднання ({type(exc).__name__}). Перевір інтернет або VPN.") from exc
            print(f"[ad-copy-lab] <- {resp.status_code} in {time.time() - started:.1f}s", flush=True)
            if resp.status_code not in self.RETRY_STATUSES or attempt == len(self.RETRY_WAITS):
                break
            wait = self.RETRY_WAITS[attempt]
            print(f"[ad-copy-lab] сервіс тимчасово недоступний, чекаю {wait} с і пробую ще раз", flush=True)
            time.sleep(wait)
        if resp.status_code != 200:
            print(f"[ad-copy-lab] response body: {resp.text[:500]}", flush=True)
            hint = ""
            if resp.status_code in self.RETRY_STATUSES:
                hint = " Сервіс перевантажений або вичерпано ліміт: спробуй за хвилину, або впиши іншу модель (наприклад, gemini-flash-latest або gemini-flash-lite-latest), або обери іншого провайдера."
            raise ValueError(f"{self.name}: помилка {resp.status_code}: {resp.text[:300]}{hint}")
        data = resp.json()
        choice = data["choices"][0]
        content = choice["message"].get("content") or ""
        if choice.get("finish_reason") == "length":
            print("[ad-copy-lab] ! reply was cut off by the token limit", flush=True)
        print(f"[ad-copy-lab] reply: {content[:300]!r}", flush=True)
        return content


# --------------------------------------------------------------- pipeline ---
def _evaluate(row: dict, platform: str, field: str, original: str, provider, rules: dict) -> dict:
    text = original
    notes: List[str] = []
    issues = validate_field(platform, field, text, rules)

    if has_errors(issues):
        fixed = autofix(platform, field, text, rules)
        if fixed != text:
            text, notes = fixed, notes + ["auto-fixed"]
            issues = validate_field(platform, field, text, rules)

    # Never ask the model to reword a banned product: that would be hiding it from moderation.
    errors = [i for i in issues if i.severity == "error" and i.rule not in CATEGORY_RULES]
    if errors:
        repaired = provider.repair(platform, field, text, errors, rules)
        if repaired and repaired != text:
            text, notes = repaired, notes + ["rewritten by model"]
            issues = validate_field(platform, field, text, rules)

    if has_errors(issues):
        status = "rejected"
    elif any(i.severity == "review" for i in issues):
        status = "needs review"
    elif notes:
        status = "fixed"
    else:
        status = "pass"

    return {
        "product": row["product"],
        "platform": platform,
        "field": field,
        "original": original,
        "final": "" if status == "rejected" else text,
        "chars": weighted_len(text.strip()),
        "status": status,
        "notes": ", ".join(notes),
        "issues": "; ".join(f"[{i.severity}] {i}" for i in issues),
        "issue_list": [asdict(i) for i in issues],
    }


def run_batch(rows: List[dict], platforms: List[str], provider, rules: Optional[dict] = None, n: int = 5) -> List[dict]:
    rules = rules or load_rules()
    results: List[dict] = []
    for row in rows:
        for platform in platforms:
            pcfg = rules["platforms"][platform]
            candidates = provider.generate(row, platform, pcfg["generated_fields"], n, rules)
            for extra in pcfg.get("copied_fields", []):
                candidates[extra] = [(row.get("brand") or row["product"]).strip()]
            for field, texts in candidates.items():
                seen = set()
                for text in texts:
                    key = " ".join(text.lower().split())
                    if not key or key in seen:
                        continue
                    seen.add(key)
                    results.append(_evaluate(row, platform, field, text, provider, rules))
    return results


def _decode(raw: bytes) -> str:
    """Excel on Ukrainian Windows saves plain 'CSV' as Windows-1251, 'CSV UTF-8' as UTF-8 with BOM."""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    for enc in ("utf-8-sig", "cp1251"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("cp1252", errors="replace")


# Example input shown in the CSV batch section when no file is uploaded (kept in code, no sample file in the repo).
EXAMPLE_CSV = """product,brand,usp,cta,language
Lumen Desk Lamp,Lumen,Eye-friendly light that adapts to your day,Shop now,en
BrewBox Coffee Subscription,BrewBox,Freshly roasted beans delivered monthly,Start today,en
Зелена Лавка,Зелена Лавка,Свіжі овочі з ферми щотижня,Замовте зараз,uk
"""


def read_products(source) -> List[dict]:
    """Read products from a path or file-like object. Required columns: product, usp.

    Accepts UTF-8 (with/without BOM), Windows-1251 and UTF-16, and comma, semicolon or tab separators,
    so files saved by Excel in any regional setting just work.
    """
    if hasattr(source, "read"):
        raw = source.read()
        raw = raw if isinstance(raw, bytes) else raw.encode("utf-8")
    else:
        with open(source, "rb") as f:
            raw = f.read()
    content = _decode(raw)
    first = content.lstrip().splitlines()[0] if content.strip() else ""
    delim = max([",", ";", "\t"], key=first.count) if first else ","
    reader = csv.DictReader(io.StringIO(content), delimiter=delim)
    rows = [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in reader]
    rows = [r for r in rows if r.get("product")]
    if not rows:
        raise ValueError("У CSV має бути хоча б один рядок і колонка 'product'")
    return rows


def to_csv(results: List[dict]) -> str:
    buf = io.StringIO()
    cols = ["product", "platform", "field", "status", "final", "original", "chars", "notes", "issues"]
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    writer.writerows(results)
    return buf.getvalue()


def generate_variants(row: dict, platform: str, provider, rules: Optional[dict] = None, n: int = 5) -> Dict[str, List[str]]:
    """Generate n text variants per field for ONE platform; drops empty and duplicate texts."""
    rules = rules or load_rules()
    raw = provider.generate(row, platform, rules["platforms"][platform]["generated_fields"], n, rules)
    out: Dict[str, List[str]] = {}
    for field, texts in raw.items():
        seen, keep = set(), []
        for t in texts:
            t = t.strip()
            key = " ".join(t.lower().split())
            if key and key not in seen:
                seen.add(key)
                keep.append(t)
        out[field] = keep
    return out
