"""Exercise the browser against a fresh, running Compose development stack."""
import os

from playwright.sync_api import expect, sync_playwright


def check_local_color(browser, base_url, width):
    page = browser.new_page(viewport={"width": width, "height": 844}, base_url=base_url,
                            is_mobile=width < 500, has_touch=width < 500)
    page.goto("/#katalog")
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
    expect(dialog).not_to_be_visible()
    expect(page.locator("#stock-notice")).to_have_text("Eine Spule erfasst.")
    expect(page.locator("#stock article").filter(has_text=name)).to_have_count(1)

    page.get_by_role("link", name="Filamentkatalog").click()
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
    expect(page.get_by_role("heading", name="Filamentkatalog")).to_be_visible()
    search.fill(name)
    find.click()
    expect(item.locator(".swatch")).to_have_css("background-color", "rgb(18, 52, 86)")
    page.close()



def check_navigation(browser, base_url, width):
    page = browser.new_page(viewport={"width": width, "height": 844}, base_url=base_url)
    page.goto("/#katalog")
    catalog = page.get_by_role("link", name="Filamentkatalog")
    stock = page.get_by_role("link", name="Meine Spulen")
    expect(catalog).to_have_attribute("aria-current", "page")
    search = page.get_by_label("Filament suchen")
    search.fill("Jade White")
    page.get_by_label("Quelle").select_option("ofd")
    page.get_by_role("button", name="Suchen", exact=True).click()
    expect(page.locator("#catalog article").filter(has_text="Jade White").first).to_be_visible()
    stock.click()
    expect(stock).to_have_attribute("aria-current", "page")
    expect(page.locator("#catalog-view")).to_be_hidden()
    page.get_by_label("Bestand durchsuchen").fill("Bambu")
    page.locator("#stock-controls summary").click()
    condition = page.locator("#stock-controls select[name=condition]")
    condition.select_option("value:unbekannt")
    page.go_back()
    expect(catalog).to_have_attribute("aria-current", "page")
    expect(page.locator("#stock-view")).to_be_hidden()
    expect(search).to_have_value("Jade White")
    expect(page.get_by_label("Quelle")).to_have_value("ofd")
    page.go_forward()
    expect(stock).to_have_attribute("aria-current", "page")
    expect(page.get_by_label("Bestand durchsuchen")).to_have_value("Bambu")
    expect(condition).to_have_value("value:unbekannt")
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
    page.close()

def main():
    base_url = os.getenv("VEYRA_BROWSER_URL", "http://127.0.0.1:8787")
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.getenv("VEYRA_CHROMIUM_PATH"))
        page = browser.new_page(viewport={"width": 390, "height": 844}, base_url=base_url)
        page.goto("/")
        expect(page.get_by_role("heading", name="Meine Spulen")).to_be_visible()
        expect(page.locator("#catalog-view")).to_be_hidden()
        page.get_by_role("link", name="Spulen erfassen").click()
        expect(page.get_by_role("heading", name="Filamentkatalog")).to_be_visible()
        expect(page.locator("#stock-view")).to_be_hidden()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_label("Filament suchen").fill("Jade White")
        page.get_by_role("button", name="Suchen", exact=True).click()
        item = page.locator("#catalog article").filter(
            has=page.get_by_role("button", name="Bambu Lab · PLA Basic erfassen", exact=True)
        ).filter(has_text="Jade White")
        item.get_by_role("button", name="Erfassen").click()
        dialog = page.get_by_role("dialog")
        expect(dialog.get_by_label("Zustand")).to_have_value("unbekannt")
        dialog.get_by_label("Anzahl").fill("2")
        dialog.get_by_label("Lagerort").fill("Browserregal")
        page.evaluate("""() => {
            const original = window.fetch;
            window.batchRequests = 0;
            window.batchGate = new Promise(resolve => { window.releaseBatch = resolve; });
            window.fetch = async (path, options) => {
                if (path === '/spools/batch' && options?.method === 'POST') {
                    window.batchRequests++;
                    await window.batchGate;
                }
                return original(path, options);
            };
        }""")
        save = dialog.get_by_role("button", name="Speichern", exact=True)
        save.click()
        expect(save).to_be_disabled()
        page.locator("#spool-form").evaluate("form => form.requestSubmit()")
        page.keyboard.press("Escape")
        expect(dialog).to_be_visible()
        assert page.evaluate("window.batchRequests") == 1
        page.evaluate("window.releaseBatch()")
        expect(dialog).not_to_be_visible()
        notice = page.locator("#stock-notice")
        expect(notice).to_have_text("2 Spulen erfasst.")
        items = page.locator("#stock article").filter(has_text="Browserregal")
        expect(items).to_have_count(2)
        expect(items.filter(has_text="Restmenge unbekannt")).to_have_count(2)
        expect(items.get_by_role("progressbar")).to_have_count(0)
        items.first.get_by_role("button", name="Bearbeiten").click()
        dialog.get_by_label("NFC-UID").fill("04:BE:EF:22")
        dialog.get_by_role("button", name="Tag zuordnen").click()
        expect(dialog.get_by_text("Tag gespeichert.")).to_be_visible()
        dialog.get_by_label("Zustand").select_option(label="Angebrochen")
        save.click()
        expect(dialog).not_to_be_visible()
        expect(notice).to_have_text("Spule gespeichert.")

        edited = items.filter(has_text="Angebrochen")
        edited.get_by_role("button", name="Restmenge ändern").click()
        expect(dialog.get_by_label("Lagerort")).not_to_be_visible()
        expect(dialog.get_by_label("Zustand")).not_to_be_visible()
        remaining = dialog.get_by_label("Gemessene Restmenge (g)")
        remaining.fill("1001")
        save.click()
        expect(dialog.get_by_text("Restmenge darf die Nennfüllmenge nicht überschreiten")).to_be_visible()
        expect(remaining).to_have_value("1001")
        remaining.fill("650")
        save.click()
        expect(dialog).not_to_be_visible()
        expect(notice).to_have_text("Restmenge gespeichert.")
        expect(edited.get_by_role("progressbar")).to_have_attribute("value", "650")

        controls = page.locator("#stock-controls")
        controls.get_by_text("Filter", exact=True).click()
        for field, value in (("brand", "Bambu Lab"), ("material", "PLA"), ("color", "Jade White"),
                             ("location", "Browserregal"), ("condition", "Angebrochen")):
            controls.locator(f"select[name={field}]").select_option(label=value)
        expect(page.locator("#stock article")).to_have_count(1)
        stock_search = controls.get_by_label("Bestand durchsuchen")
        stock_search.fill("nicht vorhanden")
        expect(page.locator("#stock article")).to_have_count(0)
        stock_search.fill("bambu angebrochen")
        expect(page.locator("#stock article")).to_have_count(1)
        stock_search.clear()
        controls.locator("select[name=condition]").select_option("")
        controls.get_by_label("Sortieren nach").select_option("remaining_weight_g")
        expect(items.first).to_contain_text("650 g übrig")
        expect(items.last).to_contain_text("Restmenge unbekannt")

        edited.get_by_role("button", name="Bearbeiten").click()
        expect(dialog.get_by_label("NFC-UID")).to_have_value("04BEEF22")
        page.once("dialog", lambda confirmation: confirmation.accept())
        dialog.get_by_role("button", name="Spule archivieren").click()
        expect(dialog).not_to_be_visible()
        expect(notice).to_have_text("Spule archiviert.")
        expect(items).to_have_count(1)
        controls.get_by_label("Ansicht").select_option("archive")
        expect(items).to_have_count(1)
        expect(items.first).to_contain_text("650 g übrig")
        expect(items.first).to_contain_text("Archiviert am")
        expect(items.first).to_contain_text("NFC")
        expect(items.get_by_role("button", name="Bearbeiten")).to_have_count(0)
        page.reload()
        expect(items).to_have_count(1)
        expect(items.first).to_contain_text("Restmenge unbekannt")
        page.set_viewport_size({"width": 1440, "height": 900})
        expect(page.get_by_role("heading", name="Meine Spulen")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        for width in (390, 800, 1440):
            check_navigation(browser, base_url, width)
        for width in (390, 1440):
            check_local_color(browser, base_url, width)
        browser.close()


if __name__ == "__main__":
    main()
