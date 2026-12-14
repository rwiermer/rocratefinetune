"""Optional Chromium end-to-end test in a disposable workspace."""

import os
import tempfile
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

from crateprep.web import STATIC, Studio, server


def check(b, http):
    p = b.new_page(viewport={"width": 1440, "height": 940})
    p.set_default_timeout(12000)
    p.on("pageerror", lambda e: print(e))
    p.goto(f"http://127.0.0.1:{http.server_port}/")
    p.wait_for_selector("#name")
    assert "88.7%" in p.locator(".score").first.inner_text()
    act = lambda k: p.locator('[data-act="' + k + '"]').first.click()
    p.fill("#name", "Coastal station temperatures · reviewed")
    p.fill("#datePublished", "2026-03-08")
    p.fill("#license", "CC-BY-4.0")
    act("tab:1")
    p.locator('[data-accept="1"]').check()
    p.locator('[data-edit="10"][data-attr="name"]').fill("New Author")
    act("tab:3")
    p.get_by_text("Draft preview").wait_for()
    act("jump:14")
    p.locator('[data-accept="14"]').check()
    act("tab:4")
    p.get_by_text("12 °C", exact=True).first.wait_for()
    p.get_by_text("Unweighted mean of 2 input rows", exact=False).first.wait_for()
    p.locator("#chain-0").get_by_text("Recorded action", exact=False).wait_for()
    p.locator('[data-keyname="status"]').first.select_option("finding")
    p.locator('[data-keyname="note"]').first.fill("Compared both annual means.")
    p.locator('[data-keyname="output"]').first.fill("results/means.csv")
    act("trace")
    p.locator("#chain-0").get_by_text("Supporting file selected by reviewer").wait_for()
    import json

    with p.expect_download() as grab:
        act("claimreport")
    downloaded = json.loads(grab.value.path().read_bytes())
    assert downloaded["claims"][0]["trace"]["selection"] == "reviewer"
    assert downloaded["verification"]["counts"]["recorded"] == 1
    assert downloaded["review"][downloaded["claims"][0]["id"]]["status"] == "finding"
    if os.getenv("CLAIM_SCREENSHOT"):
        p.screenshot(path=os.environ["CLAIM_SCREENSHOT"])
    act("save")
    p.wait_for_selector("#toast")
    p.reload()
    assert p.input_value("#name") == "Coastal station temperatures · reviewed"
    act("export")
    p.check("#consent")
    act("approve")
    p.locator("dialog a").first.wait_for()
    print(p.locator("dialog").inner_text())
    with p.expect_download() as grab:
        p.locator("dialog a").first.click()
    import zipfile

    with zipfile.ZipFile(grab.value.path()) as z:
        text = z.read("ro-crate-metadata.json").decode()
        for v in [
            "Coastal station temperatures · reviewed",
            "New Author",
            "earth science",
        ]:
            assert v in text, v
    print("export OK")
    act("quality")
    p.get_by_text("Export · v2").wait_for()
    if os.getenv("SCREENSHOT"):
        p.locator(".criterion").nth(2).locator("summary").click()
        p.screenshot(path=os.environ["SCREENSHOT"])
    with p.expect_download() as grab:
        act("report")
    report = json.loads(grab.value.path().read_text())
    assert report["counts"] == {"met": 5, "review": 2, "gap": 2}, report
    assert (
        list(report["science"]["review"].values())[0]["note"]
        == "Compared both annual means."
    )
    assert report["stage"] == "crate"
    act("new")
    p.set_input_files("#folder", str(STATIC / "sample"))
    act("run")
    p.get_by_text("Rules only").first.wait_for()
    p.set_viewport_size({"width": 390, "height": 844})
    print("mobile width", p.evaluate("document.documentElement.scrollWidth"))
    act("tab:2")
    print("files", p.locator(".file").count())

    assert p.locator(".file").count() == 9
    assert p.evaluate("document.documentElement.scrollWidth") <= 390


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as root, sync_playwright() as s:
        app = Studio(Path(root))
        with server(app, 0) as http:
            app.start("sample", "Coastal station temperatures")
            threading.Thread(target=http.serve_forever, daemon=True).start()
            try:
                b = s.chromium.launch(executable_path=os.getenv("CHROMIUM"))
                check(b, http)
                b.close()
            finally:
                http.shutdown()
                app.pool.shutdown()
