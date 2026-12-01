"""Going back to recent reviews during practice and browsing review history in Progress.

Contract:
- `#practice-prev` in `#view-practice .top` is hidden when no answers exist and visible once at least one answer is
  recorded. Tapping it opens `#preview` on the most recent review, read-only ("Reviewed · nothing changes"), with the
  answer already revealed, `#preview-rating` showing the rating label, and `#preview-older` / `#preview-newer` stepping
  through recent reviews without undoing any FSRS state or leaving the current card.
- Progress shows `#recent-reviews .review-row[data-item][data-rating]` newest first (from `answers.jsonl` + unsaved
  answers); tapping any row opens the same read-only review preview at that entry.
- Normal card preview from Cards still starts with the answer hidden (`#preview-reveal` visible) and `#preview-nav` /
  `#preview-rating` hidden.
"""
from __future__ import annotations

from conftest import click_row, next_card, open_page, plain, rate, save_now
from test_page import answers


def test_practice_prev_opens_last_reviewed_card_without_undoing_state(context, page_origin, repo):
    page = open_page(context, page_origin, repo)
    assert not page.locator("#practice-prev").is_visible()

    first_front = page.locator("#card-front").inner_text()
    rate(page, 3)
    next_card(page, first_front)
    assert page.locator("#practice-prev").is_visible()

    second_front = page.locator("#card-front").inner_text()
    rate(page, 4)
    next_card(page, second_front)
    third_front = page.locator("#card-front").inner_text()

    page.click("#practice-prev")
    page.wait_for_selector("#preview", state="visible")
    assert "nothing changes" in page.locator("#preview-banner").inner_text().lower()
    assert plain(page.locator("#preview-front").inner_text()) == plain(second_front)
    assert page.locator("#preview-back-box").is_visible()
    assert not page.locator("#preview-reveal").is_visible()
    assert "Instantly" in page.locator("#preview-rating").inner_text()
    assert page.locator("#preview-newer").is_disabled()
    assert not page.locator("#preview-older").is_disabled()

    page.click("#preview-older")
    assert plain(page.locator("#preview-front").inner_text()) == plain(first_front)
    assert "A moment" in page.locator("#preview-rating").inner_text()
    assert page.locator("#preview-older").is_disabled()
    assert not page.locator("#preview-newer").is_disabled()

    page.click("#preview-newer")
    assert plain(page.locator("#preview-front").inner_text()) == plain(second_front)

    page.click("#preview-close")
    assert not page.locator("#preview").is_visible()
    assert plain(page.locator("#card-front").inner_text()) == plain(third_front)

    save_now(page)
    assert [a["rating"] for a in answers(repo)] == [3, 4]


def test_progress_recent_reviews_lists_answers_newest_first_and_persists_after_reload(context, page_origin, repo):
    page = open_page(context, page_origin, repo)
    first_front = page.locator("#card-front").inner_text()
    rate(page, 1)
    if page.locator("#explain-view").is_visible():
        page.click("#explain-next")
    next_card(page, first_front)

    second_front = page.locator("#card-front").inner_text()
    rate(page, 3)
    next_card(page, second_front)
    save_now(page)

    page.click("#practice-close")
    page.click("#tabs [data-tab='progress']")
    rows = page.locator("#recent-reviews .review-row")
    assert rows.count() == 2
    assert rows.nth(0).get_attribute("data-rating") == "3"
    assert rows.nth(1).get_attribute("data-rating") == "1"
    assert "A moment" in rows.nth(0).inner_text()
    assert "No" in rows.nth(1).inner_text()

    rows.nth(1).click()
    page.wait_for_selector("#preview", state="visible")
    assert plain(page.locator("#preview-front").inner_text()) == plain(first_front)
    assert "No" in page.locator("#preview-rating").inner_text()
    assert page.locator("#preview-back-box").is_visible()
    assert page.locator("#preview-older").is_disabled()
    assert not page.locator("#preview-newer").is_disabled()
    page.click("#preview-close")

    # Normal card preview from Cards still hides the answer and history controls.
    item = rows.nth(0).get_attribute("data-item")
    page.click("#tabs [data-tab='cards']")
    click_row(page, item)
    assert page.locator("#preview-reveal").is_visible()
    assert not page.locator("#preview-back-box").is_visible()
    assert not page.locator("#preview-nav").is_visible()
    assert not page.locator("#preview-rating").is_visible()
    page.click("#preview-close")

    # Reload from GitHub: recent reviews come from answers.jsonl.
    page.reload()
    page.wait_for_selector("#status[data-state='ready']")
    page.click("#tabs [data-tab='progress']")
    assert page.locator("#recent-reviews .review-row").count() == 2
    assert page.locator("#recent-reviews .review-row").nth(0).get_attribute("data-rating") == "3"
