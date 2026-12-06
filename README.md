# AdCraft AI

**Live demo: https://adcraft-ai.streamlit.app** (works without a key in demo mode; paste a free Gemini key in the «ШІ: …» pop-over at the top for real AI).

Generate ad copy for **Google Ads, Meta and TikTok**, then check every text against platform rules with **plain deterministic code, not another LLM**. Every verdict links to the policy page it comes from. An optional AI "second opinion" can add advisory notes on what regex cannot see (meaningless or misleading text), but it never changes the code's verdict.

Built with Claude as a pair-programming partner. Idea: LLMs write fluent ad copy that quietly breaks platform rules (too long, emoji, "BEST!!!", phone numbers, health claims). So the model is allowed to *write*, but only code is allowed to *judge*.

## How it works

```
input CSV -> generate (demo templates or Claude) -> validate -> auto-fix (safe fixes only)
             -> re-validate -> [optional: ask the model to rewrite] -> pass / fixed / needs review / rejected -> CSV
```

| Status | Meaning |
|---|---|
| pass | No issues found |
| fixed | Had mechanical problems (emoji, double spaces, `!!`), repaired automatically and re-checked |
| needs review | Allowed by code, but a human must decide (possible medical claim, personal attribute, comparative claim) |
| rejected | Breaks a hard rule (e.g. over the length limit, or a product the platform bans) and could not be fixed. Never silently truncated |

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py                                  # web UI (one page, Ukrainian)
python cli.py my_products.csv out.csv                  # command line
python cli.py my_products.csv out.csv --provider claude  # needs ANTHROPIC_API_KEY (the web UI uses Gemini)
python -m pytest                                      # 233 tests (rules, categories, creative pack, CSV encodings, UI flow, mocked AI calls)
```

**Demo mode needs no API key.** It uses templates and deliberately mixes in some sloppy variants (emoji, ALL CAPS, phone numbers, "results in 14 days") to imitate typical LLM mistakes, so you can watch the validator catch them. In the web UI you can switch the text writer to **Gemini** (free key from Google AI Studio) by pasting the key by hand; it is never stored, only kept in your open session. The model name is editable. The rule-based validator is the same for every writer.

Input CSV columns: `product`, `usp` (required); `brand`, `cta`, `language` (`en` / `uk`) optional.

## Where the rules come from

Full checklist of what is checked and what honestly is not (in Ukrainian): [RULES_CHECKLIST.md](RULES_CHECKLIST.md).

All limits and checks live in [`rules.json`](rules.json). Each carries a `source_url` and a confidence level:

- `official` - platform help/policy page
- `official-legacy` - official but an old page; re-verify (e.g. Google's "no exclamation mark in headline")
- `third-party` - blog or tool, **not confirmed by the platform**
- `best-practice` - no official source

- `unverified` - we read the official pages and did not find a rule; always shown as "needs review", never as "banned"

Rules last verified: 2026-12-06.

## Creative pack: 5 angles + brief for the designer

Second generation mode in the UI ("5 кутів подачі + ТЗ для креативщика", code in [`angles.py`](angles.py)). One ad per angle: **pain, benefit, social proof, FOMO, curiosity**. Each comes with 3 on-screen overlays and a short visual hint for the video editor. You can download the pack as JSON.

The model only writes. Everything else is code:

- **Character limits** for each field are put into the prompt from `rules.json`. Each platform gets only its own fields: TikTok has no headline.
- **The CTA** comes from a fixed table by campaign type (sales, lead form, website traffic, app install), not from the model.
- **The spam check** runs the same validator as everywhere else. The model is not asked to grade its own text.
- **Nothing is invented.** If you give no real reviews or offer, the social-proof and FOMO texts get a `[placeholder]`, and the UI warns you to replace it.
- **The pain angle describes the situation, not the reader.** "Are you tired of...?" is exactly the personal-attribute targeting Meta rejects.

## Banned and restricted product categories

Some products cannot be advertised at all, no matter how clean the copy is. The validator looks for 10 categories in every field, using Ukrainian, Russian and English word lists (`CATEGORY_PATTERNS` in `validator.py`). What each platform does with a category comes from its official policy page, stored per platform in `rules.json` -> `categories`:

| Category | Google Ads | Meta | TikTok |
|---|---|---|---|
| Adult products (sex toys) | restricted | banned | banned |
| Weapons, ammunition | banned | banned | banned |
| Explosives, fireworks | banned | banned | banned |
| Recreational drugs | banned | banned | banned |
| Prescription drugs | restricted | restricted | restricted |
| Tobacco, vapes, nicotine | banned | banned | banned |
| Alcohol | restricted | restricted | restricted |
| Gambling, betting | restricted | restricted | restricted |
| Fake documents | banned | banned | unverified (review) |
| Steroids, unsafe supplements | banned | banned | banned |

"Banned" = red error, the text is rejected. "Restricted" = blue "needs review": allowed only with a licence, platform certification, 18+ targeting or in certain countries. A banned product is **never** sent to the model for a rewrite: rewording a gun ad until it slips past moderation would be evasion, not a fix.

This is a dictionary check, not understanding. Synonyms, slang, typos and deliberate obfuscation get through, and words that are ambiguous in ordinary shops (a lamp "патрон", the fruit "гранат", "ставки" as interest rates, glue guns) are left out on purpose to avoid false alarms. Policies also differ by country; the table above is the general rule. The "Які правила перевіряються" section at the bottom of the app shows the full table.

## Honest limitations

- **Meta and TikTok character limits are third-party.** I could not find an official table; sources disagree (Meta description 25 vs 30, TikTok brand name 2-20 vs 4-40). I used the conservative value. Check Ads Manager before launch.
- **Keyword checks are heuristics.** Medical, personal-attribute and comparative-claim checks are regex lists, not understanding. They produce "needs review", never "approved". A clean result does not mean the ad will be approved.
- **The Gemini path is covered by tests only with mocked HTTP calls**, not against the live services; default model names may need adjusting. Demo templates insert your words as-is, so Ukrainian grammar (cases) is not adjusted; a real model handles that.
- Languages: English and Ukrainian only for the keyword lists and templates. The UI is in Ukrainian.
- Claim checks (medical, time-frame promises, "best/guaranteed") on every platform are our own heuristics (`best-practice`), not quotes from platform policy; they always produce "needs review", never an automatic rejection.
- TikTok monetised ad markets for Ukraine and Russia are closed (per TikTok's CIS policy handbook); the tool does not model per-region policy differences.
- Profanity is a word list (uk/ru/en) and gibberish is a heuristic (repeated syllables, no vowels, long consonant runs); masked swearing (х*й) and real-looking nonsense slip through. Google and Meta ban profanity (error); for TikTok we found no explicit rule, so it is "needs review".
- Not checked: spelling/grammar, landing-page consistency, trademark issues, image/video content.

## Files

`validator.py` rules engine - `generator.py` providers + pipeline - `angles.py` creative pack - `app.py` Streamlit UI - `cli.py` batch CLI - `rules.json` limits, categories and sources - `rules_monitor.py` policy-change monitor - `test_*.py` tests

## Policy-change monitor

Platform rules are published as prose, so auto-rewriting limits from a page would be unsafe. Instead the tool fingerprints every source page and shows a diff when one changes; a human then updates `rules.json`.

```bash
python rules_monitor.py baseline   # save current page text as the reference
python rules_monitor.py check      # compare against the baseline
```

The same check is available in the UI (rules section). Pages rendered by JavaScript (e.g. Meta's policy pages) cannot be read and are reported as "unreadable" rather than silently passing. Baselines live in `source_state/` (git-ignored).

## UI

Dark navy/violet theme (`.streamlit/config.toml` + a CSS block in `app.py`). One section at a time, picked in the top bar (home, generation, text check, CSV batch, rules, policy monitor), so there is no long page to scroll. On phones the tabs become a 3×2 grid. The "Перевірити" button next to a generated text opens a quick-check window; from there the text can be opened in the full checker. The «ШІ: …» pop-over has a short how-to with direct links for getting a free Gemini API key.

Fonts: Manrope (Google Fonts) for body text; Univermag (`assets/fonts/`, embedded as base64) only for the logo and section titles, because it is caps-only and hard to read in long text. Check the font's licence before redistributing it.

Generated texts and form inputs survive a page reload or the Back button: they are kept in server memory under a random id in the URL (`?s=...`), for the last 200 sessions, until the server restarts. API keys are never kept.

## Known limitation

The tool does not guarantee ad approval. A green verdict only means the copy passed the formal text rules and the category word list; moderators also look at the landing page, the images and the advertiser.
