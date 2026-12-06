"""Smoke tests for the Ukrainian UI (sidebar sections + quick-check window)."""
from pathlib import Path

from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).with_name("app.py"))


def new_app(timeout=60, section="gen"):
    """The app opens on «Головна»; most tests start from the generator."""
    at = AppTest.from_file(APP, default_timeout=timeout).run()
    return go(at, section) if section != "home" else at


def button(at, label):
    return next(b for b in at.button if b.label == label)


def go(at, section):
    at.radio(key="nav").set_value(section).run()
    return at


def open_and_edit_first(at, prefix):
    """Click a «Перевірити» button (opens the quick-check window), then «Редагувати в перевірці»."""
    next(b for b in at.button if b.key and b.key.startswith(prefix)).click().run()
    assert not at.exception
    button(at, "Редагувати в перевірці").click().run()
    assert not at.exception


def fill_and_generate(at):
    at.text_input(key="gen_topic").set_value("Кава в зернах")
    at.text_input(key="gen_usp").set_value("Свіжообсмажені зерна щотижня")
    button(at, "Згенерувати варіанти").click().run()


def test_app_renders_without_errors():
    assert not new_app().exception


def test_home_is_first_and_try_button_opens_generator():
    at = new_app(section="home")
    assert not at.exception
    assert at.session_state["nav"] == "home"
    assert any("pet-проєкт" in m.value.lower() for m in at.markdown)
    button(at, "Спробувати генерацію").click().run()
    assert not at.exception
    assert at.session_state["nav"] == "gen"


def test_empty_form_shows_a_hint_instead_of_generating():
    at = new_app()
    button(at, "Згенерувати варіанти").click().run()
    assert not at.exception
    assert at.error and "Товар" in at.error[0].value


def test_generate_variants_then_pick_one_for_checking():
    at = new_app()
    fill_and_generate(at)
    assert not at.exception
    fields = at.session_state["variants"]["fields"]
    assert sum(len(v) for v in fields.values()) >= 3
    next(b for b in at.button if b.key and b.key.startswith("pick_")).click().run()
    assert any("Довжина" in m.value for m in at.markdown)  # verdict shown in the window, no page switch yet
    button(at, "Редагувати в перевірці").click().run()
    assert not at.exception
    assert at.session_state["chk_text"]  # variant text landed in the checker
    assert at.session_state["nav"] == "check"


def test_checker_shows_recommendations_for_a_bad_text():
    at = go(new_app(), "check")
    button(at, "Результат за 7 днів гарантовано").click().run()
    assert not at.exception
    page = " ".join(m.value for m in at.markdown)
    assert "Як виправити" in page and "Обіцянка результату" in page


def test_creative_pack_mode_shows_five_angles_and_brief():
    at = new_app()
    at.radio(key="gen_kind").set_value("5 кутів подачі + ТЗ для креативщика").run()
    at.selectbox(key="gen_campaign").set_value("lead_form")
    fill_and_generate(at)
    assert not at.exception
    pack = at.session_state["angles"]
    assert len(pack["angles"]) == 5 and pack["cta"]["primary"] == "Залишити заявку"
    page = " ".join(m.value for m in at.markdown)
    assert "Плашки на екран" in page and "Монтажеру" in page
    assert any("заготовки" in w.value for w in at.warning)  # no proof given -> placeholder warning
    open_and_edit_first(at, "pick_angle_")
    assert at.session_state["chk_text"]


def test_generated_work_survives_a_page_reload():
    """Regression: opening a source link and coming back wiped everything that was generated."""
    at = new_app()
    at.radio(key="gen_kind").set_value("5 кутів подачі + ТЗ для креативщика").run()
    fill_and_generate(at)
    sid = at.query_params["s"]
    sid = sid[0] if isinstance(sid, list) else sid
    assert sid

    reloaded = AppTest.from_file(APP, default_timeout=60)
    reloaded.query_params["s"] = sid
    reloaded.run()
    assert not reloaded.exception
    assert len(reloaded.session_state["angles"]["angles"]) == 5
    assert reloaded.text_input(key="gen_topic").value == "Кава в зернах"

    stranger = AppTest.from_file(APP, default_timeout=60).run()  # another visitor gets a clean page
    assert "angles" not in stranger.session_state


def test_every_ai_provider_has_a_key_guide_with_direct_links():
    expected = {
        "Gemini (є безкоштовний рівень)": "https://aistudio.google.com/app/apikey",
    }
    for mode, link in expected.items():
        at = new_app()
        at.selectbox(key="mode").set_value(mode).run()
        assert not at.exception
        assert any(link in m.value for m in at.markdown), mode


def test_form_survives_switching_sections():
    at = new_app()
    fill_and_generate(at)
    go(at, "rules")
    go(at, "gen")
    assert at.text_input(key="gen_topic").value == "Кава в зернах"
    assert at.session_state["variants"]  # results are still there too


def test_buttons_and_menu_have_no_emoji():
    import re

    emoji = re.compile("[\U0001F000-\U0001FAFF☀-➿⬀-⯿️]")
    at = new_app()
    assert not [b.label for b in at.button if emoji.search(b.label)]
    assert not [o for o in at.radio(key="nav").options if emoji.search(o)]


def test_api_key_is_never_kept_for_reload():
    from_app = Path(APP).read_text(encoding="utf-8")
    for name in ("DATA_KEYS = (", "WIDGET_KEYS = ("):
        assert "api_key" not in from_app.split(name)[1].split(")")[0]


def test_checker_flags_a_banned_product_category():
    at = go(new_app(), "check")
    at.text_area(key="chk_text").set_value("Травматичний пістолет з доставкою").run()
    assert not at.exception
    assert at.error  # red verdict
    page = " ".join(m.value for m in at.markdown)
    assert "Заборонена категорія: зброя та набої" in page
    assert "переписування тексту тут не допоможе" in page


def test_rules_section_lists_category_policies():
    page = " ".join(m.value for m in go(new_app(), "rules").markdown)
    assert "Наркотики: заборонено" in page and "Алкоголь: обмежено" in page


def test_example_button_fills_checker():
    at = go(new_app(), "check")
    button(at, "🔥 Sale!!").click().run()
    assert at.session_state["chk_text"] == "🔥 Sale!!"


def test_autofix_button_cleans_the_text():
    at = go(new_app(), "check")
    button(at, "🔥 Sale!!").click().run()
    button(at, "Застосувати автовиправлення").click().run()
    assert not at.exception
    assert "🔥" not in at.session_state["chk_text"]


def test_batch_mode_still_works():
    at = go(new_app(), "batch")
    button(at, "Згенерувати та перевірити").click().run()
    assert not at.exception
    assert len(at.session_state["results"]) > 50


def test_openai_compatible_provider_generates_variants(monkeypatch):
    """Gemini path with a mocked HTTP call (no real key needed)."""
    import json

    import requests

    calls = []

    class FakeResp:
        status_code = 200

        def json(self):
            body = {"headline": ["Кава Арома", "Свіжа кава щотижня", "Замовте каву"], "description": ["Свіжообсмажені зерна щотижня. Замовте зараз."]}
            return {"choices": [{"message": {"content": "Ось варіанти: " + json.dumps(body, ensure_ascii=False)}}]}

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, headers["Authorization"], json["model"]))
        return FakeResp()

    monkeypatch.setattr(requests, "post", fake_post)
    at = new_app()
    at.selectbox(key="mode").set_value("Gemini (є безкоштовний рівень)").run()
    at.text_input(key="api_key_Gemini (є безкоштовний рівень)").set_value("sk-test")
    at.text_input(key="gen_topic").set_value("Кава в зернах")
    at.text_input(key="gen_usp").set_value("Свіжообсмажені зерна щотижня")
    at.selectbox(key="gen_platform").set_value("google_ads")
    button(at, "Згенерувати варіанти").click().run()
    assert not at.exception
    assert calls and calls[0][0] == "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions"
    assert calls[0][1] == "Bearer sk-test" and calls[0][2] == "gemini-flash-lite-latest"
    assert at.session_state["variants"]["fields"]["headline"][0] == "Кава Арома"


def test_ai_fix_button_is_visible_but_disabled_in_demo_mode():
    at = go(new_app(), "check")
    at.text_area(key="chk_text").set_value("пісясясяфівфівфів сука").run()
    btn = at.button(key="ai_suggest")
    assert btn.disabled


def test_ai_fix_suggests_rechecks_and_applies(monkeypatch):
    import requests

    class Resp:
        status_code = 200

        def json(self):
            return {"choices": [{"message": {"content": "Свіжа кава щодня"}}]}

    monkeypatch.setattr(requests, "post", lambda *a, **k: Resp())
    mode = "Gemini (є безкоштовний рівень)"
    at = new_app()
    at.selectbox(key="mode").set_value(mode).run()
    at.text_input(key=f"api_key_{mode}").set_value("sk-test").run()
    go(at, "check")
    at.text_area(key="chk_text").set_value("пісясясяфівфівфів сука").run()
    at.button(key="ai_suggest").click().run()
    assert not at.exception
    assert at.session_state["chk_text"] == "пісясясяфівфівфів сука"  # nothing replaced until the user accepts
    assert any("Пропозиція ШІ" in m.value for m in at.markdown)
    assert any("порушень не знайшов" in s.value for s in at.success)
    at.button(key="ai_accept").click().run()
    assert at.session_state["chk_text"] == "Свіжа кава щодня"


def test_ai_fix_is_not_offered_for_a_banned_product():
    at = go(new_app(), "check")
    at.text_area(key="chk_text").set_value("Травматичний пістолет з доставкою").run()
    assert not [b for b in at.button if b.key == "ai_suggest"]
    assert any("проблема в самому товарі" in c.value for c in at.caption)


def test_ai_mode_without_key_shows_error_not_crash():
    at = new_app()
    at.selectbox(key="mode").set_value("Gemini (є безкоштовний рівень)").run()
    at.text_input(key="gen_topic").set_value("Кава")
    at.text_input(key="gen_usp").set_value("Свіжа")
    button(at, "Згенерувати варіанти").click().run()
    assert not at.exception
    assert any("ключ" in e.value.lower() for e in at.error)


def test_connection_check_button_reports_success_and_errors(monkeypatch):
    import requests

    class Resp:
        def __init__(self, code, body):
            self.status_code, self._body, self.text = code, body, str(body)

        def json(self):
            return self._body

    state = {"code": 200}

    def fake_post(url, headers=None, json=None, timeout=None):
        if state["code"] == 200:
            return Resp(200, {"choices": [{"message": {"content": "ок"}}]})
        return Resp(state["code"], {"error": "API key not valid"})

    monkeypatch.setattr(requests, "post", fake_post)
    mode = "Gemini (є безкоштовний рівень)"
    at = new_app()
    at.selectbox(key="mode").set_value(mode).run()
    assert any("Встав ключ" in w.value for w in at.warning)  # no key yet -> hint
    at.text_input(key=f"api_key_{mode}").set_value("AIza-test").run()
    button(at, "Перевірити підключення").click().run()
    assert any("Працює" in s.value for s in at.success)
    state["code"] = 400
    button(at, "Перевірити підключення").click().run()
    assert any("Не вдалося підключитись" in e.value for e in at.error)


def test_network_timeout_becomes_a_readable_error(monkeypatch):
    import requests

    def slow_post(*args, **kwargs):
        raise requests.exceptions.ConnectTimeout("timed out")

    monkeypatch.setattr(requests, "post", slow_post)
    mode = "Gemini (є безкоштовний рівень)"
    at = new_app()
    at.selectbox(key="mode").set_value(mode).run()
    at.text_input(key=f"api_key_{mode}").set_value("AIza-test").run()
    button(at, "Перевірити підключення").click().run()
    assert not at.exception
    assert any("немає відповіді" in e.value for e in at.error)


def test_policy_monitor_button_flags_changed_pages(monkeypatch, tmp_path):
    import rules_monitor

    monkeypatch.setattr(rules_monitor, "STATE_DIR", tmp_path)
    body = "<p>" + "Ліміт заголовка становить 30 символів. " * 20 + "</p>"
    pages = {"text": body}
    monkeypatch.setattr(rules_monitor, "fetch", lambda url: f"<html><body>{pages['text']}</body></html>")

    at = go(new_app(), "monitor")
    button(at, "Перевірити, чи змінились сторінки-джерела").click().run()
    assert not at.exception
    assert all(r["status"] == "no_baseline" for r in at.session_state["monitor_results"])
    button(at, "Я перечитав: зберегти поточний стан як базу").click().run()
    assert at.session_state["monitor_saved"] > 5

    pages["text"] = body + "<p>Новий ліміт: 35 символів.</p>"
    button(at, "Перевірити, чи змінились сторінки-джерела").click().run()
    assert not at.exception
    assert all(r["status"] == "changed" for r in at.session_state["monitor_results"])


def test_link_only_access_hides_the_app_without_the_key():
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["ACCESS_KEY"] = "secret-123"
    at.run()
    assert not at.radio and "запрошенням" in at.markdown[0].value
    at.query_params["k"] = "wrong"
    at.run()
    assert not at.radio


def test_link_with_the_key_opens_the_app():
    at = AppTest.from_file(APP, default_timeout=60)
    at.secrets["ACCESS_KEY"] = "secret-123"
    at.query_params["k"] = "secret-123"
    at.run()
    assert at.radio and not at.exception
