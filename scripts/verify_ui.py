from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

URL = "https://omnilutioncorp.clodhost.com/sportsprd/"
OUT = Path("/opt/sports-prediction/reports")
OUT.mkdir(parents=True, exist_ok=True)

FORBIDDEN = ["fair odds", "expected value", "value bet", "moneyline odds", "payout", "wager now"]


def record_result(status: str, failures: list[str]) -> None:
    from app import db
    from app.services import game

    conn = db.connect()
    try:
        game.set_fact(conn, "ui_check", {"status": status, "failures": failures[:10], "checked_at": db.utcnow(), "url": URL})
    finally:
        conn.close()


def run(record: bool = False) -> int:
    failures: list[str] = []
    console_errors: list[str] = []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(ignore_https_errors=True, viewport={"width": 1440, "height": 1000})
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("pageerror", lambda err: console_errors.append(str(err)))

        resp = page.goto(URL, wait_until="networkidle")
        if not resp or resp.status != 200:
            failures.append(f"index status {resp.status if resp else 'none'}")

        gate = page.locator("#gate")
        if gate.is_hidden():
            failures.append("age gate not shown on first visit")
        gate_text = page.locator(".gate-card").inner_text()
        if "18" not in gate_text or "statistical estimates" not in gate_text:
            failures.append("age gate copy missing age or disclaimer")
        page.screenshot(path=str(OUT / "ui-gate.png"))
        page.keyboard.press("Tab")
        focused = page.locator(":focus").inner_text().strip()
        if "leave" not in focused.lower():
            failures.append("age gate keyboard focus cannot reach Leave")
        page.click("#gate-enter")
        page.wait_for_timeout(600)
        if gate.is_visible():
            failures.append("age gate did not dismiss")

        page.wait_for_selector(".game-card, .empty, .error", timeout=15000)
        cards = page.locator(".game-card").count()
        if cards == 0:
            failures.append("no game cards rendered")
        boards = page.locator("section[data-board]")
        if boards.count() == 0:
            failures.append("no sport boards are marked with data-board")
        for index in range(boards.count()):
            board = boards.nth(index)
            name = board.get_attribute("data-board")
            grid = board.locator("[id$='-grid']").first
            if grid.count() == 0:
                failures.append(f"{name} board grid missing")
            elif grid.locator("> *").count() == 0:
                failures.append(f"{name} board did not render")
        more = page.locator("#board-grid .board-more")
        if page.locator("#board-grid .game-card").count() >= 24:
            if more.count() == 0:
                failures.append("board pagination button missing")
            else:
                before = page.locator("#board-grid .game-card").count()
                more.click()
                page.wait_for_timeout(300)
                after = page.locator("#board-grid .game-card").count()
                if after <= before:
                    failures.append("board pagination did not add cards")

        all_cards = page.locator(".game-card")
        for card_index in range(all_cards.count()):
            card = all_cards.nth(card_index)
            names = card.locator(".team .name")
            for name_index in range(names.count()):
                name = names.nth(name_index)
                if name.evaluate("el => el.scrollWidth > el.clientWidth + 1"):
                    failures.append(f"team/player name is truncated: {name.inner_text().strip()}")
            for value in card.locator(".market .pair b").all_inner_texts():
                if "%" not in value.strip():
                    failures.append(f"market percentage missing: {value!r}")

        body_text = page.locator("body").inner_text().lower()
        for term in FORBIDDEN:
            if term in body_text:
                failures.append(f"forbidden term present: {term}")
        if "statistical estimates only" not in body_text:
            failures.append("disclaimer missing from page")
        if "18+" not in body_text:
            failures.append("age statement missing from footer")

        status_text = page.locator("#status-text").inner_text()
        if "unreachable" in status_text.lower():
            failures.append("status strip reports API unreachable")

        if page.locator('#settled-filters [data-day="today"]').get_attribute("aria-pressed") != "true":
            failures.append("Today filter is not active by default")
        page.click('#settled-filters [data-day="all"]')
        page.wait_for_timeout(400)
        if page.locator("#settled-table table, #settled-table .empty").count() == 0:
            failures.append("settled events table missing")
        if page.locator("#settled-table table").count():
            if page.locator("#settled-table .derived-detail").count() == 0:
                failures.append("settled model-derived detail missing")
            else:
                first = page.locator("#settled-table .derived-detail").first
                first.locator("summary").click()
                if first.locator(".derived-item").count() == 0:
                    failures.append("settled model-derived detail did not expand")
                if "confidence" not in first.locator(".derived-meta").inner_text().lower():
                    failures.append("model-derived detail confidence missing")
                first.locator("summary").click()
        if page.locator("#settled-filters").count() == 0:
            failures.append("settled filters missing")
        for day in ("1", "2", "3"):
            if page.locator(f'#settled-filters [data-day="{day}"]').count() == 0:
                failures.append(f"settled day filter missing: {day}D")
        if page.locator("#settled-sport option").count() < 5:
            failures.append("settled sport filter options missing")
        page.click('#settled-filters [data-day="1"]')
        page.wait_for_timeout(400)
        if page.locator('#settled-filters [data-day="1"]').get_attribute("aria-pressed") != "true":
            failures.append("settled 1D filter did not activate")
        if page.locator("#settled-table table, #settled-table .empty").count() == 0:
            failures.append("settled 1D filter rendered nothing")
        if not page.locator("#settled-count").inner_text().strip():
            failures.append("settled filter count missing")
        page.click('#settled-filters [data-day="all"]')
        page.wait_for_timeout(400)
        if page.locator("#backtest-panels .panel").count() < 4:
            failures.append("backtest panels missing")
        backtest_titles = " ".join(page.locator("#backtest-panels h2").all_inner_texts()).lower()
        for sport, label in (
            ("hockey", "hockey"),
            ("tennis", "tennis"),
            ("volleyball", "volleyball"),
            ("esports", "dota 2"),
        ):
            if label not in backtest_titles:
                failures.append(f"backtest panel missing for {sport}")
        if page.locator("#quality-panel table tr").count() < 3:
            failures.append("data-quality table missing")
        elif "_" in page.locator("#quality-panel tbody td").first.inner_text():
            failures.append("data-quality check names are still raw machine keys")
        if page.locator("#evidence-list li").count() == 0:
            failures.append("evidence citations missing")
        technical = page.locator("details.technical")
        if technical.count() == 0:
            failures.append("technical details disclosure missing")
        elif technical.first.get_attribute("open") is not None:
            failures.append("technical details should start collapsed")
        elif page.locator("#ops-panel .ops-sub").count() < 3:
            failures.append("operations panel missing")
        if "confidence" not in page.locator("#board-grid .card-meta").first.inner_text().lower():
            failures.append("card confidence label missing")
        if page.locator("#tennis-grid > *").count() == 0:
            failures.append("tennis board did not render")
        page.locator("#tennis").screenshot(path=str(OUT / "ui-tennis.png"))
        for sport in ("volleyball", "esports"):
            if page.locator(f"#{sport}-grid > *").count() == 0:
                failures.append(f"{sport} board did not render")
            page.locator(f"#{sport}").screenshot(path=str(OUT / f"ui-{sport}.png"))

        card = page.locator("#volleyball-grid .game-card").first
        card.locator(".details-btn").nth(0).click()
        page.wait_for_selector("#volleyball-grid .tab", timeout=10000)
        if card.locator(".tab").count() < 3:
            failures.append("details tabs missing")
        card.locator(".tab").nth(1).click()
        if card.locator('.tab[aria-selected="true"]').count() != 1:
            failures.append("details tab selection did not update")

        card.locator(".details-btn").nth(2).click()
        page.wait_for_selector("#volleyball-grid .reasoning-panel:not([hidden]) .check", timeout=10000)
        if card.locator(".reasoning-panel .check").count() < 5:
            failures.append("reasoning checklist missing")
        if "not performed" not in card.locator(".reasoning-panel").inner_text().lower():
            failures.append("reasoning note missing")
        page.locator("#volleyball").screenshot(path=str(OUT / "ui-reasoning.png"))

        hockey_card = page.locator("#board-grid .game-card").first
        button_labels = [label.strip().lower() for label in hockey_card.locator(".card-foot .details-btn").all_inner_texts()]
        if button_labels[:3] != ["details", "factors", "reasoning"]:
            failures.append(f"card buttons out of order: {button_labels}")
        boxes = [hockey_card.locator(".card-foot .details-btn").nth(i).bounding_box() for i in range(3)]
        if any(box is None for box in boxes) or max(box["y"] for box in boxes) - min(box["y"] for box in boxes) > 2:
            failures.append("card actions are not on one line")
        hockey_card.locator(".details-btn").nth(0).click()
        page.wait_for_selector("#board-grid .details-panel:not([hidden])", timeout=10000)
        if hockey_card.locator(".details-btn").nth(0).inner_text().strip().lower() != "hide details":
            failures.append("details button does not show Hide details when open")
        hockey_card.locator(".details-panel .tab").first.click()
        page.wait_for_selector("#board-grid .likelihood-item", timeout=10000)
        likelihood_probs = [
            float(text.strip().rstrip("%"))
            for text in hockey_card.locator(".likelihood-item b").all_inner_texts()
            if text.strip().endswith("%")
        ]
        if likelihood_probs != sorted(likelihood_probs, reverse=True):
            failures.append(f"likelihood items are not sorted high to low: {likelihood_probs}")
        lean_chip_text = hockey_card.locator(".card-meta .chip").nth(1).inner_text()
        if "lean:" in lean_chip_text.lower() and not hockey_card.locator(".likelihood-item.lean-aligned").count():
            failures.append("lean-aligned likelihood items are not colour coded")

        hockey_card.locator(".details-btn").nth(1).click()
        page.wait_for_selector("#board-grid .factors-panel:not([hidden])", timeout=10000)
        if not hockey_card.locator(".details-panel").is_hidden():
            failures.append("opening factors did not hide details")
        if hockey_card.locator(".details-btn").nth(0).inner_text().strip().lower() != "details":
            failures.append("details button did not reset after factors opened")
        if hockey_card.locator(".details-btn").nth(1).inner_text().strip().lower() != "hide factors":
            failures.append("factors button does not show Hide factors when open")
        if "factor" not in hockey_card.locator(".factor-summary").inner_text().lower():
            failures.append("factor lean summary missing")
        page.locator("#board").screenshot(path=str(OUT / "ui-factors.png"))

        hockey_card.locator(".details-btn").nth(2).click()
        page.wait_for_selector("#board-grid .reasoning-panel:not([hidden]) .check", timeout=10000)
        if not hockey_card.locator(".factors-panel").is_hidden():
            failures.append("opening reasoning did not hide factors")
        if hockey_card.locator(".details-btn").nth(1).inner_text().strip().lower() != "factors":
            failures.append("factors button did not reset after reasoning opened")
        if hockey_card.locator(".details-btn").nth(2).inner_text().strip().lower() != "hide reasoning":
            failures.append("reasoning button does not show Hide reasoning when open")
        lean_chip = hockey_card.locator(".card-meta .chip").nth(1)
        if "lean:" in lean_chip.inner_text().lower() and "%" not in lean_chip.inner_text():
            failures.append("lean chip does not show a percentage")
        page.wait_for_timeout(400)
        page.locator("#board").screenshot(path=str(OUT / "ui-hockey-reasoning.png"))

        total_cards = page.locator("#board-grid .game-card").count()
        page.click('#board-filters [data-min="0.3"]')
        page.wait_for_timeout(200)
        filtered = page.locator("#board-grid .game-card").count()
        if filtered > total_cards or filtered == 0:
            failures.append(f"confidence filter did not narrow the board ({total_cards} -> {filtered})")
        page.click('#board-filters [data-min="0"]')

        page.wait_for_selector("#tennis-competition option:nth-child(2)", state="attached", timeout=10000)
        hockey_regions = [
            option.get_attribute("value")
            for option in page.locator("#board-region option").all()
            if option.get_attribute("value")
        ]
        if not hockey_regions:
            failures.append("hockey region filter has no available options")
        for region in hockey_regions:
            page.select_option("#board-region", region)
            page.wait_for_timeout(300)
            if page.locator("#board-grid .game-card").count() == 0:
                failures.append(f"hockey region option has no cards: {region}")
        page.select_option("#board-region", "")
        page.wait_for_timeout(300)
        if page.locator("#board-grid .game-card").count() != min(24, total_cards):
            failures.append("clearing the location filter did not restore the board")

        esports_values = [
            option.get_attribute("value")
            for option in page.locator("#esports-region option").all()
            if option.get_attribute("value")
        ]
        if not esports_values:
            failures.append("esports region filter has no available options")
        for region in esports_values:
            page.select_option("#esports-region", region)
            page.wait_for_timeout(300)
            if page.locator("#esports-grid .game-card").count() == 0:
                failures.append(f"esports region option has no cards: {region}")
        page.select_option("#esports-region", "")
        page.wait_for_timeout(300)

        tennis_total = page.locator("#tennis-grid .game-card").count()
        tennis_regions = {}
        tennis_values = [
            option.get_attribute("value")
            for option in page.locator("#tennis-region option").all()
            if option.get_attribute("value")
        ]
        for region in tennis_values:
            page.select_option("#tennis-region", region)
            page.wait_for_timeout(300)
            tennis_regions[region] = page.locator("#tennis-grid .game-card").count()
            if tennis_total and tennis_regions[region] == 0:
                failures.append(f"tennis region option has no cards: {region}")
        page.select_option("#tennis-region", "")
        page.wait_for_timeout(300)

        page.select_option("#tennis-competition", "atp")
        page.wait_for_timeout(300)
        tennis_atp = page.locator("#tennis-grid .game-card").count()
        if tennis_atp == 0 or tennis_atp > tennis_total:
            failures.append(f"tennis competition filter did not narrow the board ({tennis_total} -> {tennis_atp})")
        page.select_option("#tennis-competition", "")
        page.wait_for_timeout(300)

        tennis_cards = page.locator("#tennis-grid .game-card")
        for index in range(tennis_cards.count()):
            card = tennis_cards.nth(index)
            chip = card.locator(".card-meta .chip").nth(1)
            if "lean:" not in chip.inner_text().lower():
                continue
            if "%" not in chip.inner_text():
                failures.append("tennis lean chip does not show a percentage")
            if chip.evaluate("el => el.scrollWidth > el.clientWidth + 1"):
                failures.append(f"tennis lean chip is clipped: {chip.inner_text().strip()}")
            if card.locator(".chip .lean-pct").count() == 0:
                failures.append("tennis lean chip percentage is not a separate element")

        esports_card = page.locator("#esports-grid .game-card").first
        if esports_card.count():
            meta = esports_card.locator(".game-meta").inner_text().lower()
            if not any(name in meta for name in ("dota 2", "cs2", "league of legends")):
                failures.append("esports card does not name a supported title")
        if "esports" not in page.locator("#esports-note").inner_text().lower():
            failures.append("esports board note does not name Esports")

        title_filter = page.locator("#record-title-filter")
        if title_filter.count() == 0:
            failures.append("track record title filter is missing")
        else:
            title_filter.select_option("CS2")
            page.wait_for_timeout(600)
            if page.locator("#record-tiles .tile").count() == 0:
                failures.append("track record title filter returned no tiles")
            title_filter.select_option("")

        page.locator("#board-grid .game-card .details-btn").first.click()
        page.wait_for_selector("#board-grid .card-details:not([hidden]) .insight-row", timeout=10000)
        rows = page.locator("#board-grid .card-details:not([hidden]) .insight-row").count()
        if rows == 0:
            failures.append("game details did not render insights")
        page.locator("#board").screenshot(path=str(OUT / "ui-board-details.png"))
        page.locator("#record").screenshot(path=str(OUT / "ui-record.png"))
        page.locator("#data").screenshot(path=str(OUT / "ui-data.png"))

        page.screenshot(path=str(OUT / "ui-desktop.png"), full_page=True)

        mobile = browser.new_context(ignore_https_errors=True, viewport={"width": 320, "height": 844})
        mpage = mobile.new_page()
        mpage.goto(URL, wait_until="networkidle")
        if mpage.locator("#gate").is_visible():
            mpage.click("#gate-enter")
        mpage.wait_for_selector(".game-card, .empty, .error", timeout=15000)
        toggle = mpage.locator("#nav-toggle")
        if not toggle.is_visible():
            failures.append("hamburger menu not visible on mobile")
        elif mpage.locator("#head-nav").is_visible():
            failures.append("mobile nav should start collapsed")
        else:
            toggle.click()
            mpage.wait_for_timeout(200)
            if not mpage.locator("#head-nav").is_visible():
                failures.append("hamburger did not open the nav")
            else:
                mpage.screenshot(path=str(OUT / "ui-mobile-nav.png"))
                mpage.keyboard.press("Escape")
                mpage.wait_for_timeout(200)
                if mpage.locator("#head-nav").is_visible():
                    failures.append("Escape did not close the nav")
        mpage.screenshot(path=str(OUT / "ui-mobile.png"), full_page=True)
        if mpage.evaluate("document.documentElement.scrollWidth > document.documentElement.clientWidth + 2"):
            failures.append("horizontal overflow on mobile")
        for selector in (".card-actions .details-btn", "#board-filters .filter-btn"):
            for index in range(min(3, mpage.locator(selector).count())):
                box = mpage.locator(selector).nth(index).bounding_box()
                if box and box["height"] < 44:
                    failures.append(f"tap target too short: {selector} {round(box['height'])}px")
        if page.locator("#nav-toggle").is_visible():
            failures.append("hamburger menu should be hidden on desktop")

        if console_errors:
            failures.append(f"console errors: {console_errors[:3]}")

        browser.close()

    print(f"cards={cards} status='{status_text}'")
    if record:
        record_result("fail" if failures else "pass", failures)
    if failures:
        print("FAIL")
        for failure in failures:
            print(" -", failure)
        return 1
    print("PASS")
    return 0


if __name__ == "__main__":
    sys.exit(run(record="--record" in sys.argv))
