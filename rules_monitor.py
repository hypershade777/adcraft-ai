"""Watch the policy pages that rules.json cites and tell a human when one of them changes.

Platform policies are prose on web pages, not an API, so the rules cannot be updated automatically
with confidence (software cannot reliably tell that "limit 30" became "limit 35").
What can be done reliably:
  1. remember what each source page said the last time a human read it,
  2. re-download the page later and flag it when its text changed, showing what changed.
A flagged page only means "re-read this rule". A page that cannot be read as text (for example one that
is drawn by JavaScript) is reported as unreadable instead of being silently treated as unchanged.

CLI:  python rules_monitor.py baseline   # remember the current text of every source page
      python rules_monitor.py check      # compare with what was remembered
"""
import difflib
import hashlib
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Dict, List, Optional

from validator import load_rules

STATE_DIR = Path(__file__).with_name("source_state")
MIN_TEXT_CHARS = 400  # shorter than this means we got an empty shell, not the policy text
MAX_DIFF_LINES = 40


# ------------------------------------------------------------ extraction ----
class _TextExtractor(HTMLParser):
    BLOCK = {"p", "div", "li", "ul", "ol", "br", "tr", "table", "section", "article", "header", "footer",
             "h1", "h2", "h3", "h4", "h5", "h6"}
    SKIP = {"script", "style", "noscript", "svg", "head"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts: List[str] = []
        self._skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._skip += 1
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self._skip = max(0, self._skip - 1)
        elif tag in self.BLOCK:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self._skip:
            self.parts.append(data)


def page_text(html: str) -> str:
    """Visible text of an HTML page, one block per line, whitespace normalised."""
    parser = _TextExtractor()
    parser.feed(html)
    lines = (re.sub(r"\s+", " ", line).strip() for line in "".join(parser.parts).split("\n"))
    return "\n".join(line for line in lines if line)


def fetch(url: str, timeout: int = 20) -> str:
    import requests

    resp = requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0 (compatible; AdCopyLab-RulesMonitor/1.0)"})
    resp.raise_for_status()
    return resp.text


# --------------------------------------------------------------- sources ----
def collect_sources(rules: dict) -> Dict[str, dict]:
    """Unique non-empty source URLs with the confidence label and the rules that cite them."""
    found: Dict[str, dict] = {}

    def add(src: dict, used_by: str):
        url = (src or {}).get("url", "")
        if url:
            entry = found.setdefault(url, {"confidence": src.get("confidence", ""), "used_by": []})
            if used_by not in entry["used_by"]:
                entry["used_by"].append(used_by)

    for pid, p in rules["platforms"].items():
        for check_id, src in p.get("check_sources", {}).items():
            add(src, f"{pid}: {check_id}")
        for fname, f in p["fields"].items():
            add(f.get("limit_source", {}), f"{pid}: ліміт {fname}")
    for cid, per_platform in rules.get("categories", {}).items():
        for pid, src in per_platform.items():
            add(src, f"{pid}: категорія {cid}")
    return found


# ----------------------------------------------------------------- state ----
def _slug(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16]


def load_state(state_dir: Optional[Path] = None) -> dict:
    path = (state_dir or STATE_DIR) / "index.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return {}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def save_baseline(results: List[dict], state_dir: Optional[Path] = None) -> int:
    """Remember the current text of every readable page. Returns how many pages were saved."""
    directory = state_dir or STATE_DIR
    directory.mkdir(parents=True, exist_ok=True)
    state = load_state(directory)
    saved = 0
    for r in results:
        text = r.get("_text")
        if not text:  # unreadable or failed pages are never saved as a baseline
            continue
        (directory / f"{_slug(r['url'])}.txt").write_text(text, encoding="utf-8")
        state[r["url"]] = {"checked_at": _now(), "chars": len(text), "hash": hashlib.sha256(text.encode("utf-8")).hexdigest()}
        saved += 1
    (directory / "index.json").write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
    return saved


def diff_lines(old: str, new: str) -> List[str]:
    out = []
    for line in difflib.unified_diff(old.splitlines(), new.splitlines(), n=0, lineterm=""):
        if line.startswith(("+++", "---", "@@")):
            continue
        out.append(line[:300])
    return out[:MAX_DIFF_LINES]


# ----------------------------------------------------------------- check ----
def _check_one(url: str, meta: dict, fetcher: Callable[[str], str], state: dict, directory: Path) -> dict:
    result = {"url": url, "confidence": meta["confidence"], "used_by": meta["used_by"], "diff": [], "message": "", "_text": ""}
    try:
        text = page_text(fetcher(url))
    except Exception as exc:  # network, HTTP error, bad HTML
        result.update(status="error", message=f"{type(exc).__name__}: {str(exc)[:160]}")
        return result
    if len(text) < MIN_TEXT_CHARS:
        result.update(status="unreadable", message=f"Прочитано лише {len(text)} символів: схоже, сторінку малює JavaScript")
        return result
    result["_text"] = text
    known = state.get(url)
    if not known:
        result.update(status="no_baseline", message="Бази для порівняння ще немає")
        return result
    old_path = directory / f"{_slug(url)}.txt"
    old = old_path.read_text(encoding="utf-8") if old_path.exists() else ""
    if hashlib.sha256(text.encode("utf-8")).hexdigest() == known.get("hash"):
        result.update(status="unchanged", message=f"Без змін з {known['checked_at'][:10]}")
    else:
        result.update(status="changed", message=f"Текст змінився з {known['checked_at'][:10]}", diff=diff_lines(old, text))
    return result


def check(rules: Optional[dict] = None, fetcher: Optional[Callable[[str], str]] = None, state_dir: Optional[Path] = None,
          workers: int = 6) -> List[dict]:
    """Download every source page and compare with the remembered text."""
    rules = rules or load_rules()
    fetcher = fetcher or fetch
    directory = state_dir or STATE_DIR
    state = load_state(directory)
    sources = collect_sources(rules)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_check_one, url, meta, fetcher, state, directory) for url, meta in sources.items()]
        results = [f.result() for f in futures]
    order = {"changed": 0, "error": 1, "unreadable": 2, "no_baseline": 3, "unchanged": 4}
    return sorted(results, key=lambda r: order[r["status"]])


def main(argv: List[str]) -> int:
    action = argv[1] if len(argv) > 1 else "check"
    if action not in ("check", "baseline"):
        print(__doc__)
        return 2
    results = check()
    if action == "baseline":
        print(f"Збережено сторінок: {save_baseline(results)} з {len(results)}")
    for r in results:
        print(f"[{r['status']:<11}] {r['url']}\n              {r['message']}")
        for line in r["diff"][:10]:
            print(f"                {line}")
    return 1 if any(r["status"] == "changed" for r in results) and action == "check" else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
