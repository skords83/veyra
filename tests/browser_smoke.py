"""Exercise the browser against a fresh, running Compose development stack."""
import os

from playwright.sync_api import expect, sync_playwright


def check_local_color(browser, base_url, width):
    page = browser.new_page(viewport={"width": width, "height": 844}, base_url=base_url,
                            is_mobile=width < 500, has_touch=width < 500)
    page.goto("/")
    search = page.get_by_label("Filament suchen")
    search.fill("Bambu Lab PLA Basic Jade White")
    find = page.get_by_role("button", name="Suchen", exact=True)
    find.click()
    page.locator("#catalog article").filter(has_text="Jade White").get_by_role(
        "button", name="Farbe hinzufügen",
    ).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("Bambu Lab · PLA Basic · PLA", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    assert dialog.evaluate("node => node.scrollWidth <= node.clientWidth")
    save = dialog.get_by_role("button", name="Speichern")
    color = dialog.get_by_label("Farbname")
    color.fill(" jade white ")
    save.click()
    expect(dialog.get_by_role("status")).to_have_text("Diese Farbe ist in der Produktlinie bereits vorhanden.")
    name = f"Browser-Testfarbe {width}"
    color.fill(name)
    expect(dialog.get_by_role("img", name="Farbcode unbekannt")).to_be_visible()
    save.click()
    expect(dialog.get_by_role("heading", name="Spulen erfassen")).to_be_visible()
    expect(dialog.get_by_text(f"Bambu Lab · PLA Basic · {name}", exact=True)).to_be_visible()
    save.click()
    expect(dialog.get_by_role("status")).to_have_text("Eine Spule erfasst.")
    dialog.get_by_role("button", name="Schließen").click()
    expect(page.locator("#stock article").filter(has_text=name)).to_have_count(1)

    search.fill(name)
    page.get_by_label("Quelle").select_option("local")
    find.click()
    item = page.locator("#catalog article").filter(has_text=name)
    expect(item.get_by_text("Lokale Ergänzung", exact=False)).to_be_visible()
    item.get_by_role("button", name="Farbcode ändern").click()
    code = dialog.get_by_label("Farbcode", exact=True)
    expect(code).to_have_value("")
    code.fill("#123456")
    expect(dialog.get_by_role("img", name="Farbvorschau #123456")).to_have_css(
        "background-color", "rgb(18, 52, 86)",
    )
    save.click()
    expect(dialog).not_to_be_visible()
    page.reload()
    search.fill(name)
    find.click()
    expect(item.locator(".swatch")).to_have_css("background-color", "rgb(18, 52, 86)")
    page.close()


def main():
    base_url = os.getenv("VEYRA_BROWSER_URL", "http://127.0.0.1:8787")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("VEYRA_CHROMIUM_PATH"))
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
        for width in (390, 1440):
            check_local_color(browser, base_url, width)
        browser.close()


if __name__ == "__main__":
    main()
