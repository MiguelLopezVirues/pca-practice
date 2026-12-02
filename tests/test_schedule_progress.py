"""Today next-card countdown tiers, Progress maturity breakdown, 30d recall, and upcoming forecast chart."""
from __future__ import annotations

import json
from datetime import timedelta

from conftest import FIRST_TOPIC, STATE, T0, desktop_apply, items_by_id, open_page, seed_files, settle, topics_with_concern
from fake_github import FakeRepo, serve


def _phone_items(files, topics_set):
    items = items_by_id(files)
    return [iid for iid, it in items.items()
            if it["channel"] in ("flashcard", "choice")
            and (it["unit"] if it.get("facet") == "T" else it["unit"].rsplit(".", 1)[0]) in topics_set
            and (it.get("turn") or (2 if it.get("depth", 1) >= 2 else 1)) == 1]


def _make_repo(tmp_path, card_specs, reviews=()):
    """Create a FakeRepo where open phone cards have explicit FSRS card_specs:
    list of (due_offset, state, stability) applied to the first N phone cards; remaining open phone cards are muted."""
    files = seed_files(tmp_path)
    ts = [t["topic"] for t in topics_with_concern(files)[:3]]
    extra_reads = [("read", t, T0) for t in ts if t != FIRST_TOPIC]
    if extra_reads:
        files.update(desktop_apply(files, extra_reads, tmp_path))
    phone = _phone_items(files, set(ts))
    assert len(phone) >= len(card_specs), f"Need {len(card_specs)} phone cards, only have {len(phone)}"
    state = json.loads(files[STATE + "state.json"])
    state["cards"] = {}
    selected = set(phone[:len(card_specs)])
    for idx, iid in enumerate(phone[:len(card_specs)]):
        offset, fsrs_state, stability = card_specs[idx]
        due = (T0 + offset).isoformat()
        last = (T0 - timedelta(days=1)).isoformat()
        state["cards"][iid] = {
            "card_id": 1000 + idx,
            "state": fsrs_state,
            "step": 0 if fsrs_state in (1, 3) else None,
            "stability": stability,
            "difficulty": 5.0,
            "due": due,
            "last_review": last,
        }
        ist = state.setdefault("items", {}).setdefault(iid, {
            "passed": fsrs_state == 2,
            "success_days": [],
            "spaced": [],
            "credits_since_direct": 0,
            "forced": [],
            "fail_streak": 0,
            "muted": False,
            "first_review": None,
        })
        ist["muted"] = False
        ist["first_review"] = T0.date().isoformat()
    for iid, it in items_by_id(files).items():
        if iid not in selected and it["channel"] in ("flashcard", "choice"):
            state.setdefault("items", {}).setdefault(iid, {
                "passed": False,
                "success_days": [],
                "spaced": [],
                "credits_since_direct": 0,
                "forced": [],
                "fail_streak": 0,
                "muted": True,
                "first_review": None,
            })["muted"] = True
    files[STATE + "state.json"] = json.dumps(state, indent=1).encode()

    if reviews:
        header = "review_id\ttime\titem\tchannel\tprompt_id\tfacet\tdepth\trating\tstate_before\tsheet_seen\tminutes\ttriage\tregraded_to\tfault"
        lines = [header]
        for rid, (days_ago, iid, rating, state_before) in enumerate(reviews, 1):
            t = (T0 - timedelta(days=days_ago)).isoformat()
            lines.append(f"{rid}\t{t}\t{iid}\tflashcard\tcard:1\tF1\t1\t{rating}\t{state_before}\tFalse\t0.5\t\t\t")
        files[STATE + "reviews.tsv"] = ("\n".join(lines) + "\n").encode()

    r = FakeRepo()
    r.seed(files)
    server = serve(r)
    r.api = f"http://127.0.0.1:{server.server_address[1]}"
    return r, server, phone


def test_today_shows_tiered_countdown_and_auto_unlocks(context, page_origin, tmp_path):
    # 1 card in 15 min, 4 more in 3 hours (5th at +3h), 5 more tomorrow (10th at +25h)
    specs = (
        [(timedelta(minutes=15), 1, 1.0)]
        + [(timedelta(hours=3), 2, 5.0)] * 4
        + [(timedelta(hours=25), 2, 25.0)] * 5
    )
    repo, server, _ = _make_repo(tmp_path, specs)
    page = None
    try:
        page = open_page(context, page_origin, repo, practice=False)
        page.wait_for_function("() => ['ready', 'done'].includes(document.querySelector('#status')?.dataset.state)")
        page.wait_for_selector("#view-today", state="visible")
        assert page.locator("#start").is_disabled()
        sub = page.locator("#hero-sub").inner_text()
        assert "15 min" in sub, f"Expected 15 min in hero-sub, got: {sub!r}"
        tiers = page.locator("#hero-tiers")
        assert tiers.is_visible()
        tiers_text = tiers.inner_text()
        assert "5 cards" in tiers_text and "3 h" in tiers_text, f"Expected 5 cards in 3 h, got: {tiers_text!r}"
        assert "10 cards" in tiers_text and "tomorrow" in tiers_text, f"Expected 10 cards tomorrow, got: {tiers_text!r}"

        # Advance clock 16 minutes and return to the tab: first card becomes due, Start unlocks
        context.clock.set_fixed_time(T0 + timedelta(minutes=16))
        page.evaluate("() => window.dispatchEvent(new Event('focus'))")
        page.wait_for_function("() => !document.querySelector('#start').disabled", timeout=10_000)
        assert page.locator("#count-due").inner_text().strip() == "1"
        assert not page.locator("#hero-tiers").is_visible()
    finally:
        if page:
            page.close()
        server.shutdown()


def test_progress_shows_maturity_recall_and_forecast(context, page_origin, tmp_path):
    # 2 mature (>=21d), 3 young (<21d), 1 learning (+10m), 1 due now (-5m)
    specs = [
        (timedelta(days=2), 2, 30.0),   # mature, due in 2 days
        (timedelta(days=5), 2, 21.0),   # mature (boundary = 21d), due in 5 days
        (timedelta(days=2), 2, 10.0),   # young, due in 2 days
        (timedelta(days=1), 2, 4.0),    # young, due tomorrow
        (timedelta(days=10), 2, 15.0),  # young, due in 10 days
        (timedelta(minutes=10), 1, 1.0),  # learning, due today
        (timedelta(minutes=-5), 2, 6.0),  # due now (today)
    ]
    # 5 Review-state reviews in last 30d: 4 passed (rating >= 2), 1 failed (rating == 1) -> 80%
    # plus 1 Learning-state failure (ignored by review recall) and 1 old review (>30d, ignored)
    files_probe = seed_files(tmp_path)
    ts = [t["topic"] for t in topics_with_concern(files_probe)[:3]]
    phone = _phone_items(files_probe, set(ts))
    reviews = [
        (1, phone[0], 3, "Review"),
        (2, phone[1], 4, "Review"),
        (3, phone[2], 2, "Review"),
        (4, phone[3], 3, "Review"),
        (5, phone[4], 1, "Review"),
        (1, phone[5], 1, "Learning"),
        (45, phone[0], 1, "Review"),
    ]
    repo, server, _ = _make_repo(tmp_path, specs, reviews=reviews)
    page = None
    try:
        page = open_page(context, page_origin, repo, practice=False)
        page.wait_for_function("() => ['ready', 'done'].includes(document.querySelector('#status')?.dataset.state)")
        page.wait_for_selector("#view-today", state="visible")
        page.click("#tabs [data-tab='progress']")
        page.wait_for_selector("#view-progress", state="visible")

        # Top summary: mature count & 30d review recall
        assert page.locator("#mature-total").inner_text().strip() == "2"
        assert page.locator("#recall-rate").inner_text().strip() == "80%"

        # Maturity breakdown
        assert page.locator("#maturity [data-bucket='mature']").get_attribute("data-count") == "2"
        assert page.locator("#maturity [data-bucket='young']").get_attribute("data-count") == "3"
        assert page.locator("#maturity [data-bucket='learning']").get_attribute("data-count") == "2"

        # Forecast chart defaults to 14 days
        assert page.locator("#forecast-range button.on").get_attribute("data-range") == "14"
        bars = page.locator("#forecast-bars .fbar")
        assert bars.count() == 14

        # Day 0 (today): 1 due now + 1 learning in 10 min = 2 young/learning, 0 mature
        day0 = bars.nth(0)
        assert day0.get_attribute("data-total") == "2"
        assert day0.get_attribute("data-mature") == "0"
        assert day0.get_attribute("data-young") == "2"

        # Day 2 (+2d): 1 mature + 1 young = 2 total
        day2 = bars.nth(2)
        assert day2.get_attribute("data-total") == "2"
        assert day2.get_attribute("data-mature") == "1"
        assert day2.get_attribute("data-young") == "1"

        # Tap day 2 bar -> detail line updates
        day2.click()
        detail = page.locator("#forecast-detail").inner_text()
        assert "2" in detail and "1 mature" in detail and "1 young/learning" in detail

        # Range toggle: 7d and 30d
        page.click("#forecast-range button[data-range='7']")
        assert page.locator("#forecast-bars .fbar").count() == 7
        page.click("#forecast-range button[data-range='30']")
        assert page.locator("#forecast-bars .fbar").count() == 30
    finally:
        if page:
            page.close()
        server.shutdown()


def test_progress_shows_exam_goal_and_settings_updates_it(context, page_origin, tmp_path):
    # 7 cards started today (first_review == T0.date()) -> actual 7d pace = 1.0/day
    specs = [(timedelta(days=2), 2, 10.0)] * 7
    repo, server, _ = _make_repo(tmp_path, specs)
    page = None
    try:
        page = open_page(context, page_origin, repo, practice=False)
        page.wait_for_function("() => !['loading', 'no-token'].includes(document.querySelector('#status')?.dataset.state)")
        st = page.locator("#status").get_attribute("data-state")
        assert st in ("ready", "done"), f"Unexpected status {st!r}: {page.locator('#status').inner_text()!r}"
        page.wait_for_selector("#view-today", state="visible")
        page.click("#tabs [data-tab='progress']")
        page.wait_for_selector("#view-progress", state="visible")

        goal = page.locator("#exam-goal")
        assert goal.is_visible()
        # T0 is 2026-11-13; default exam date is 2027-01-20 (68 days), cutoff 2027-01-10 (58 days)
        assert goal.get_attribute("data-exam") == "2027-01-20"
        assert "68 d" in goal.inner_text()
        assert "58 d" in goal.inner_text()
        assert goal.get_attribute("data-status") in ("on-track", "close", "behind")
        assert "1.0/day" in goal.inner_text()

        # Change exam date in Settings to 2026-12-03 (20 d from T0, cutoff 2026-11-23 = 10 d)
        page.click("#tabs [data-tab='settings']")
        page.wait_for_selector("#view-settings", state="visible")
        assert page.locator("#exam-date").input_value() == "2027-01-20"
        page.fill("#exam-date", "2026-12-03")
        page.dispatch_event("#exam-date", "change")

        page.click("#tabs [data-tab='progress']")
        assert goal.get_attribute("data-exam") == "2026-12-03"
        assert "20 d" in goal.inner_text()
        assert "10 d" in goal.inner_text()

        # Persists across reload
        page.reload()
        settle(page)
        page.click("#tabs [data-tab='progress']")
        assert page.locator("#exam-goal").get_attribute("data-exam") == "2026-12-03"
    finally:
        if page:
            page.close()
        server.shutdown()

