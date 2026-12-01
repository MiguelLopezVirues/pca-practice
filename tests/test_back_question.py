"""Collapsible question on the flashcard answer side.

Contract:
- Before revealing a flashcard, `#card-back-question` is hidden.
- After revealing, `#card-back-question` is visible and collapsed by default so the answer and
  key-point checklist stay above the fold.
- Tapping `#card-back-question summary` expands it to show the exact question from the front face,
  and tapping again collapses it.
- Moving to the next card resets `#card-back-question` to hidden/collapsed and updates its text to
  the next card's prompt.
"""
from __future__ import annotations

from conftest import T0, desktop_queue, items_by_id, open_page, plain
from test_page import fronts_of


def test_flashcard_back_has_collapsible_question_that_resets_between_cards(
    context, page_origin, repo, tmp_path
):
    seed = repo.files()
    items = items_by_id(seed)
    flashcards = [i for i in desktop_queue(seed, T0, tmp_path) if items[i]["channel"] == "flashcard"]
    assert len(flashcards) >= 2
    first, second = flashcards[0], flashcards[1]

    page = open_page(context, page_origin, repo)
    back_q = page.locator("#card-back-question")
    back_q_body = page.locator("#card-back-q")

    # Hidden before reveal
    assert not back_q.is_visible()

    # Visible and collapsed by default after reveal
    page.click("#reveal")
    back_q.wait_for(state="visible")
    assert back_q.get_attribute("open") is None
    assert not back_q_body.is_visible()

    # Expands on tap and matches the front question
    page.click("#card-back-question summary")
    back_q_body.wait_for(state="visible")
    assert back_q.get_attribute("open") is not None
    assert plain(back_q_body.inner_text()) == plain(fronts_of(items[first])[0])

    # Collapses on second tap
    page.click("#card-back-question summary")
    back_q_body.wait_for(state="hidden")
    assert back_q.get_attribute("open") is None

    # Expand again, then advance to the next card: must reset closed and update text
    page.click("#card-back-question summary")
    back_q_body.wait_for(state="visible")
    page.click("#know-yes")
    page.click("#came-instantly")

    # Advance past any choice cards if one sits between the two flashcards
    queue = desktop_queue(seed, T0, tmp_path)
    for item_id in queue[1:]:
        if item_id == second:
            break
        if items[item_id]["channel"] == "choice":
            page.locator("#choice-options .opt[data-right='true']").click()
            if page.locator("#choice-reason").is_visible():
                page.fill("#reason-text", "because")
                page.click("#reason-save")
            else:
                page.click("#came-instantly")

    page.wait_for_selector("#reveal", state="visible")
    assert not back_q.is_visible()

    page.click("#reveal")
    back_q.wait_for(state="visible")
    assert back_q.get_attribute("open") is None
    assert not back_q_body.is_visible()

    page.click("#card-back-question summary")
    back_q_body.wait_for(state="visible")
    assert plain(back_q_body.inner_text()) == plain(fronts_of(items[second])[0])
