"""Exercise the browser against a fresh, running Compose development stack."""
import os

from playwright.sync_api import expect, sync_playwright


def main():
    base_url = os.getenv("VEYRA_BROWSER_URL", "http://127.0.0.1:8787")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 390, "height": 844}, base_url=base_url)
        page.goto("/")
        expect(page.get_by_role("heading", name="Filamentbestand")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_label("Filament suchen").fill("Jade White")
        page.get_by_role("button", name="Suchen", exact=True).click()
        item = page.locator("#catalog article").filter(
            has=page.get_by_role("button", name="Bambu Lab · PLA Basic erfassen", exact=True)
        ).filter(has_text="Jade White")
        item.get_by_role("button", name="Erfassen").click()
        dialog = page.get_by_role("dialog")
        dialog.get_by_label("Anzahl").fill("2")
        dialog.get_by_label("Lagerort").fill("Browserregal")
        dialog.get_by_role("button", name="Speichern").click()
        expect(dialog.get_by_role("status")).to_have_text("2 Spulen erfasst.")
        dialog.get_by_role("button", name="Schließen").click()
        items = page.locator("#stock article").filter(has_text="Browserregal")
        expect(items).to_have_count(2)
        items.first.get_by_role("button", name="Bearbeiten").click()
        dialog.get_by_label("Gemessene Restmenge (g)", exact=True).fill("650")
        dialog.get_by_role("button", name="Speichern", exact=True).click()
        expect(dialog.get_by_text("Spule gespeichert.")).to_be_visible()
        dialog.get_by_label("NFC-UID").fill("04:BE:EF:22")
        dialog.get_by_role("button", name="Tag zuordnen").click()
        expect(dialog.get_by_text("Tag gespeichert.")).to_be_visible()
        dialog.get_by_role("button", name="Schließen").click()
        page.reload()
        expect(items.filter(has_text="650 g übrig")).to_have_count(1)
        page.set_viewport_size({"width": 1440, "height": 900})
        expect(page.get_by_role("heading", name="Katalog", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        browser.close()


if __name__ == "__main__":
    main()
