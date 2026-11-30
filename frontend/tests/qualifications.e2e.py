"""Exercise the production My Profile qualification flow in Chromium and WebKit.

Local fixtures receive the actual multipart bytes. No employee data is read or
changed on a site; permission and verification checks live in the v16 suite.
"""

import argparse
from email import message_from_bytes
from functools import partial
from http.server import ThreadingHTTPServer
import importlib.util
import json
import os
from pathlib import Path
import re
from threading import Thread
from urllib.parse import urlparse

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "profile_layout_fixture", Path(__file__).with_name("mobile-shell-layout.e2e.py")
)
layout = importlib.util.module_from_spec(spec)
spec.loader.exec_module(layout)
RESULTS = ROOT / "frontend/test-results"
ENDPOINT = "/api/method/verto.api.mobile.qualifications."
EVIDENCE = b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\nqualification upload fixture\n%%EOF\n"


def fixture():
    return {
        "employee": {"name": "EMP-FIXTURE", "employee_name": "Taylor Worker", "status": "Active"},
        "can_submit": True,
        "max_file_size": 1024 * 1024,
        "allowed_extensions": ["pdf", "png", "jpg", "jpeg", "webp"],
        "options": [
            {"name": "Working at heights", "label": "Working at heights", "qualification_category": "Certification",
             "requires_evidence": 1, "has_expiry": 1, "default_validity_months": 24, "expiry_warning_days": 60},
            {"name": "Confined space competency", "label": "Confined space competency", "qualification_category": "Competency",
             "requires_evidence": 1, "has_expiry": 0, "default_validity_months": 0, "expiry_warning_days": 60},
        ],
        "records": [
            {"name": "Q-CURRENT", "qualification": "Working at heights", "qualification_category": "Certification",
             "certificate_number": "CERT-123", "issuing_authority": "Training provider",
             "issue_date": "2024-12-15", "expiry_date": "2026-12-15", "does_not_expire": 0,
             "evidence": "/private/files/original.pdf", "evidence_url": ENDPOINT + "download_my_qualification_evidence?row_name=Q-CURRENT",
             "verification_status": "Verified", "validity_status": "Expiring Soon", "is_current": 1,
             "days_until_expiry": 15, "pending_renewal": False},
            {"name": "Q-EXPIRED", "qualification": "Site induction", "qualification_category": "Site Induction",
             "expiry_date": "2026-11-20", "does_not_expire": 0, "verification_status": "Verified",
             "validity_status": "Expired", "is_current": 1, "days_until_expiry": -10},
        ],
    }


class Handler(layout.Handler):
    def do_POST(self):
        path = urlparse(self.path).path
        if path not in (ENDPOINT + "upload_qualification_evidence", ENDPOINT + "submit_qualification"):
            self.send_error(404)
            return
        body = self.rfile.read(int(self.headers["Content-Length"]))
        multipart = message_from_bytes(
            b"MIME-Version: 1.0\r\nContent-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + body
        )
        fields, files = {}, {}
        for part in multipart.get_payload():
            name = part.get_param("name", header="content-disposition")
            content = part.get_payload(decode=True)
            if part.get_filename():
                files[name] = (part.get_filename(), content)
            else:
                fields[name] = content.decode()
        state = self.server.qualification_state
        status = 200
        if path.endswith("upload_qualification_evidence"):
            state["uploads"].append((fields, files))
            message = {"name": "FILE-NEW", "file_name": "renewal.pdf", "file_url": "/private/files/renewal.pdf"}
        else:
            values = json.loads(fields["data"])
            state["submissions"].append((fields["request_id"], values))
            if not state["saved"]:
                state["saved"] = {
                    **values, "name": "Q-RENEWAL", "qualification_category": "Certification",
                    "verification_status": "Pending Verification", "validity_status": "Superseded",
                    "is_current": 0, "renewal_of": "Q-CURRENT", "pending_renewal": True,
                    "evidence_url": ENDPOINT + "download_my_qualification_evidence?row_name=Q-RENEWAL",
                }
                # Model a committed write whose acknowledgement was lost.
                status, message = 503, "Connection lost after save"
            else:
                message = {"record": state["saved"], "created": False}
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"message": message}).encode())


def check_profile(browser, server, origin, engine, width):
    context = browser.new_context(
        viewport={"width": width, "height": 900}, is_mobile=width < 1024,
        has_touch=width < 1024, service_workers="block", locale="en-AU",
    )
    page = context.new_page()
    state = {"uploads": [], "submissions": [], "saved": None}
    server.qualification_state = state
    data = fixture()
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))

    def api(route):
        path = urlparse(route.request.url).path
        if path in (ENDPOINT + "upload_qualification_evidence", ENDPOINT + "submit_qualification"):
            route.continue_()
            return
        if path.endswith("get_my_profile"):
            message = {"user": {"full_name": "Taylor Worker", "email": "worker@example.test"}, "employee": data["employee"]}
        elif path.endswith("get_my_qualifications"):
            message = data
        elif path.endswith("get_offline_bootstrap"):
            message = {"user": "layout@example.test", "schemas": {}}
        elif path.endswith("get_logged_user"):
            message = "layout@example.test"
        elif path.endswith("frappe.ping"):
            message = "pong"
        else:
            layout.mock_api(route)
            return
        route.fulfill(content_type="application/json", body=json.dumps({"message": message}))

    page.route("**/api/method/**", api)
    page.route("**/socket.io/**", lambda route: route.abort())
    page.route("**/verto-mobile.webmanifest", lambda route: route.fulfill(content_type="application/manifest+json", body="{}"))
    try:
        page.goto(f"{origin}/verto-mobile/my-profile")
        expect(page.get_by_role("heading", name="Account details")).to_be_visible()
        page.get_by_role("tab", name="Qualifications & competencies").click()
        current = page.locator('[data-qualification="Q-CURRENT"]')
        expect(current).to_contain_text("Expires in 15 days")
        expect(current).to_contain_text("Verified")
        expect(page.locator('[data-qualification="Q-EXPIRED"]')).to_contain_text("Expired 10 days ago")
        assert page.get_by_role("button", name="Verify", exact=True).count() == 0
        assert current.get_by_role("link").get_attribute("href") == data["records"][0]["evidence_url"]
        dimensions = page.evaluate("({width:innerWidth,content:document.documentElement.scrollWidth})")
        assert dimensions["content"] <= dimensions["width"], dimensions
        page.screenshot(path=str(RESULTS / f"{engine}-qualifications-{width}.png"), full_page=True)
        # Status text must stay legible in both themes, including coloured badges.
        for theme in ("dark", "light"):
            page.evaluate("theme => document.documentElement.dataset.theme = theme", theme)
            for badge in (current.get_by_text("Verified", exact=True), current.get_by_text("Expiring Soon", exact=True),
                          page.locator('[data-qualification="Q-EXPIRED"]').get_by_text("Expired", exact=True)):
                contrast = badge.evaluate("""element => {
                    const style = getComputedStyle(element);
                    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 1;
                    const context = canvas.getContext('2d', {willReadFrequently:true});
                    const luminance = colour => {
                        context.fillStyle = colour; context.fillRect(0,0,1,1);
                        const rgb = [...context.getImageData(0,0,1,1).data].slice(0,3).map(value => {
                            const channel = value/255;
                            return channel <= .04045 ? channel/12.92 : ((channel+.055)/1.055)**2.4;
                        });
                        return rgb[0]*.2126 + rgb[1]*.7152 + rgb[2]*.0722;
                    };
                    const foreground = luminance(style.color), background = luminance(style.backgroundColor);
                    return (Math.max(foreground,background)+.05)/(Math.min(foreground,background)+.05);
                }""")
                assert contrast >= 4.5, (theme, badge.inner_text(), contrast)
            if theme == "dark":
                page.screenshot(path=str(RESULTS / f"{engine}-qualifications-{width}-dark.png"), full_page=True)

        current.get_by_role("button", name=re.compile("Add renewal")).click()
        form = page.locator("form").filter(has=page.get_by_role("heading", name="Submit a renewal"))
        form.get_by_label("Certificate / licence number").fill("RENEWED-456")
        for field in ("Issue date", "Expiry date"):
            form.get_by_label(field, exact=False).click()
            page.get_by_role("button", name="Today", exact=True).click()
        form.locator('input[type="file"]').set_input_files({"name": "renewal.pdf", "mimeType": "application/pdf", "buffer": EVIDENCE})
        page.get_by_role("tab", name="Profile", exact=True).click()
        page.get_by_role("tab", name="Qualifications & competencies").click()
        expect(form.get_by_label("Certificate / licence number")).to_have_value("RENEWED-456")
        expect(form).to_contain_text("renewal.pdf")
        form.get_by_role("button", name="Submit for verification", exact=True).click()
        expect(form.get_by_role("alert")).to_contain_text("Your entries and selected file are kept here")
        expect(form.get_by_label("Certificate / licence number")).to_have_value("RENEWED-456")
        expect(form.get_by_label("Certificate / licence number")).to_be_disabled()
        form.get_by_role("button", name="Retry same submission", exact=True).click()
        renewal = page.locator('[data-qualification="Q-RENEWAL"]')
        expect(renewal).to_contain_text("Pending Verification")
        expect(renewal).to_contain_text("Renewal awaiting review")
        expect(current).to_contain_text("Verified")
        assert len(state["uploads"]) == 1, state["uploads"]
        assert state["uploads"][0][1]["file"] == ("renewal.pdf", EVIDENCE)
        assert len(state["submissions"]) == 2
        assert state["submissions"][0] == state["submissions"][1]
        assert state["uploads"][0][0]["request_id"] == state["submissions"][0][0]
        assert "verification_status" not in state["submissions"][0][1]
        assert not errors, errors
        print(f"{engine} {width}px: private multipart bytes, draft retention and one pending renewal after retry", flush=True)
    finally:
        page.screenshot(path=str(RESULTS / f"{engine}-qualifications-{width}-last.png"), full_page=True)
        context.close()


def main(engines):
    RESULTS.mkdir(exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=str(layout.PUBLIC)))
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as playwright:
            for engine in engines:
                options = {"headless": True}
                if engine == "chromium":
                    options["args"] = ["--no-sandbox"]
                    if os.environ.get("CHROMIUM_BINARY"):
                        options["executable_path"] = os.environ["CHROMIUM_BINARY"]
                browser = getattr(playwright, engine).launch(**options)
                try:
                    for width in (360, 1280):
                        check_profile(browser, server, f"http://127.0.0.1:{server.server_port}", engine, width)
                finally:
                    browser.close()
    finally:
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", action="append", choices=("chromium", "webkit"))
    args = parser.parse_args()
    main(args.browser or ("chromium", "webkit"))
