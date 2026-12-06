import rules_monitor as rm
from validator import load_rules

RULES = load_rules()
LONG = "Ліміт заголовка становить 30 символів. " * 20  # > MIN_TEXT_CHARS


def html(body):
    return f"<html><head><title>x</title><style>.a{{color:red}}</style></head><body><script>var t=1;</script>{body}</body></html>"


def test_collect_sources_dedups_and_skips_empty_urls():
    sources = rm.collect_sources(RULES)
    assert all(url for url in sources)
    assert "https://support.google.com/google-ads/answer/7684791" in sources
    used = sources["https://support.google.com/google-ads/answer/7684791"]["used_by"]
    assert len(used) >= 2 and len(used) == len(set(used))  # headline + description limits share one source
    danger = "https://ads.tiktok.com/resources/help/article/tiktok-ads-policy-dangerous-products-or-services"
    assert "tiktok: категорія weapons" in sources[danger]["used_by"]  # category policy pages are watched too


def test_page_text_drops_scripts_and_styles_and_keeps_blocks():
    text = rm.page_text(html("<h1>Політика</h1><p>Перший   абзац</p><ul><li>Пункт A</li><li>Пункт B</li></ul>"))
    assert text.split("\n") == ["Політика", "Перший абзац", "Пункт A", "Пункт B"]


def test_first_check_has_no_baseline_then_unchanged_after_saving(tmp_path):
    fetcher = lambda url: html(f"<p>{LONG}</p>")
    first = rm.check(RULES, fetcher, tmp_path)
    assert {r["status"] for r in first} == {"no_baseline"}
    assert rm.save_baseline(first, tmp_path) == len(first)
    second = rm.check(RULES, fetcher, tmp_path)
    assert {r["status"] for r in second} == {"unchanged"}


def test_changed_page_is_flagged_with_a_diff(tmp_path):
    rm.save_baseline(rm.check(RULES, lambda u: html(f"<p>{LONG}</p>"), tmp_path), tmp_path)
    changed = rm.check(RULES, lambda u: html(f"<p>{LONG}</p><p>Новий ліміт: 35 символів.</p>"), tmp_path)
    assert {r["status"] for r in changed} == {"changed"}
    assert any(line == "+Новий ліміт: 35 символів." for line in changed[0]["diff"])


def test_js_shell_is_unreadable_not_unchanged(tmp_path):
    results = rm.check(RULES, lambda u: html("<div id='root'></div>"), tmp_path)
    assert {r["status"] for r in results} == {"unreadable"}
    assert rm.save_baseline(results, tmp_path) == 0  # never remember an empty shell as the baseline


def test_network_errors_are_reported_per_page(tmp_path):
    def flaky(url):
        if "tiktok" in url:
            raise ConnectionError("no route")
        return html(f"<p>{LONG}</p>")

    results = rm.check(RULES, flaky, tmp_path)
    errors = [r for r in results if r["status"] == "error"]
    assert errors and all("tiktok" in r["url"] and "ConnectionError" in r["message"] for r in errors)
    assert any(r["status"] == "no_baseline" for r in results)  # one failure does not stop the others
    assert results[0]["status"] == "error"  # problems are listed first
