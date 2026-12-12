"""Anonymous smoke test for the actual Pages bundle, locally or at its HTTPS URL."""

import argparse
import hashlib
import json
import mimetypes
import threading
import time
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError, URLError
from urllib.parse import unquote, urlsplit
from urllib.request import Request, urlopen

from chromium_probe import browser, check_theme


@contextmanager
def preview(site, repo="ai-geo-journal-atlas"):
    site = Path(site).resolve()
    prefix = "/" + repo + "/"

    class Static(BaseHTTPRequestHandler):
        def do_GET(self):
            path = unquote(urlsplit(self.path).path)
            if not path.startswith(prefix):
                self.send_error(404)
                return
            target = (site / (path[len(prefix):] or "index.html")).resolve()
            if not target.is_relative_to(site) or not target.is_file():
                self.send_error(404)
                return
            content = target.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", (mimetypes.guess_type(str(target))[0] or "application/octet-stream"))
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, *_):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Static) as httpd:
        worker = threading.Thread(target=httpd.serve_forever, daemon=True)
        worker.start()
        try:
            yield "http://127.0.0.1:" + str(httpd.server_port) + prefix
        finally:
            httpd.shutdown()
            worker.join()


def fetch(url):
    req = Request(url, headers={"Cache-Control": "no-cache", "User-Agent": "journal-pages-acceptance"})
    with urlopen(req, timeout=25) as r:
        return r.read()


def verify_http(site, base, live):
    expected = json.loads((site / "release.json").read_text(encoding="utf-8"))
    suffix = "?verify=" + expected["release"]
    deadline = time.monotonic() + (120 if live else 3)
    while True:
        try:
            actual = json.loads(fetch(base + "release.json" + suffix))
            assert actual["release"] == expected["release"] and actual["files"] == expected["files"]
            if live:
                assert actual["published_at"], "线上清单缺少发布时刻"
            break
        except (AssertionError, HTTPError, URLError, TimeoutError, ValueError):
            if time.monotonic() >= deadline:
                raise
            time.sleep(3)
    for path, digest in expected["files"].items():
        assert hashlib.sha256(fetch(base + path + suffix)).hexdigest() == digest, path
    return actual


def run(site, base, output=None, live=False, executable=None):
    base = base.rstrip("/") + "/"
    manifest = verify_http(site, base, live)
    data = json.loads((site / "data/catalog.json").read_text(encoding="utf-8"))
    rows = data["journals"]
    by_alias = {j["display_alias"]: j for j in rows}
    by_id = {j["id"]: j for j in rows}
    assert len(by_id) == len(rows) and rows
    tested = []
    if output:
        output.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(prefix="journal-public-browser-") as tmp, browser(Path(tmp) / "profile", executable) as tab:
        tab.command("Network.enable")
        if live:
            tab.command("Network.setBlockedURLs", urls=["http://127.0.0.1:*/*", "http://localhost:*/*"])
        def navigate(url):
            tab.go(url)
            tab.wait("document.documentElement.dataset.release===" + json.dumps(manifest["release"]))
        navigate(base)
        check_theme(tab, base, output)
        assert tab.js("document.querySelector('header #published') === null")
        assert tab.js("document.querySelector('footer #published').textContent.length > 0")
        tested.append("圆形明暗切换按钮、刷新后保留偏好和页脚发布日期")
        assert tab.js("document.querySelectorAll('#results tr [data-id]').length") == len(rows)
        tab.click('[data-sort="archive"]')
        order = tab.js("Array.from(document.querySelectorAll('#results [data-id]'), b=>b.dataset.id)")
        counts = [by_id[j]["article_count"] for j in order]
        assert counts == sorted(counts, key=lambda n: (n is None, -(n or 0)))
        tab.value("#query", "NMI", "input")
        assert tab.js("document.querySelector('#results [data-id]').textContent") == by_alias["NMI"]["title_en"]
        assert tab.js("document.querySelectorAll('#results [data-id]').length") == 1
        assert (data["statistics_date"] or "未提供") in tab.js("document.getElementById('stamp').textContent")
        if output:
            tab.screenshot(output / "map.png")
        tested.append("期刊总数、存档数排序、NMI 检索及统计日期")

        years = sorted({m["year"] for j in rows for m in j["metrics"] + j["ranks"]}, reverse=True)
        assert tab.js("Array.from(document.querySelector('#year').options, o=>+o.value)") == years
        tab.click("#clear")
        topics = {t for j in rows for t in j["topics"]}
        if topics:
            choice = sorted(topics)[0]
            tab.value("#topic", choice)
            assert tab.js("document.querySelectorAll('#results [data-id]').length") == sum(choice in j["topics"] for j in rows)
            tab.click("#clear")
        for year in years:
            tab.value("#year", str(year))
            allowed = {j["id"]: m["jif"] for j in rows for m in j["metrics"] if m["year"] == year}
            assert bool(tab.js("document.querySelector('[data-sort=jif]')!==null")) == bool(allowed)
            if allowed:
                tab.click('[data-sort="jif"]')
                visible = tab.js("Array.from(document.querySelectorAll('#results [data-id]'), b=>b.dataset.id)")
                assert [allowed.get(i) for i in visible] == sorted([allowed.get(i) for i in visible], key=lambda n:(n is None,-(n or 0)))
                tab.value("#jif-min", str(max(allowed.values())), "input")
                assert tab.js("document.querySelectorAll('#results [data-id]').length") == sum(x == max(allowed.values()) for x in allowed.values())
                tab.value("#jif-min", "", "input")
            subjects = sorted({r["subject"] for j in rows for r in j["ranks"] if r["year"] == year})
            assert sorted(tab.js("Array.from(document.querySelector('#subject').options, o=>o.value).filter(Boolean)")) == subjects
            if subjects:
                tab.value("#subject", subjects[0])
                assert tab.js("document.querySelectorAll('#results [data-id]').length") == sum(any(r["year"]==year and r["subject"]==subjects[0] for r in j["ranks"]) for j in rows)
        tested.append("按公开指标控制年份、排序和筛选")

        for mode, key in (("tags", "groups"), ("publishers", "publishers")):
            navigate(base + "?tab=clusters")
            tab.click('[data-mode="' + mode + '"]')
            assert tab.js("document.getElementById('group-card').hidden")
            tiles = tab.js("Array.from(document.querySelectorAll('[data-group]'),b=>[b.dataset.group,+b.querySelector('b').textContent])")
            expected = {g["id"]: sorted(g["members"]) for g in data[key]}
            assert {k:n for k,n in tiles} == {k:len(set(m)) for k,m in expected.items()}
            tab.click("#group-buttons button")
            group = tiles[0][0]
            assert sorted(tab.js("Array.from(document.querySelectorAll('[data-member]'),b=>b.dataset.member)")) == expected[group]
            if output and mode == "publishers":
                tab.screenshot(output / "clusters.png")
        tested.append("两种聚类、折叠默认状态与各组去重名单")

        navigate(base + "?tab=compare")
        assert tab.js("getComputedStyle(document.documentElement).colorScheme") == "dark"
        for alias in ("NC", "SA"):
            tab.value("#compare-add", by_alias[alias]["id"])
            tab.click("#add-peer")
        table = tab.js("document.getElementById('comparison').innerText")
        assert all(s in table for s in (by_alias["NC"]["title_en"], by_alias["SA"]["title_en"], "外审后首决", "投稿至录用", "Zotero存档"))
        if output:
            tab.screenshot(output / "compare.png")
        for index, alias in enumerate(("NC", "SA")):
            columns = tab.js("Array.from(document.querySelectorAll('#comparison tbody tr'), row=>row.cells[1+"+str(index)+"].innerText)")
            j = by_alias[alias]
            assert str(j["article_count"] if j["article_count"] is not None else "—") in columns
            for k in ("first_reviewed", "acceptance"):
                v = j["times"].get(k)
                if v:
                    assert any(str(v["days"]).removesuffix(".0") in col and v["period"] in col for col in columns)
        tested.append("匿名比较 NC、SA 的时长、数据时期及存档数")
        unexpected = [url for url in tab.requests if not url.startswith(base)]
        assert not unexpected and not tab.bad_responses and not tab.errors, (unexpected, tab.bad_responses, tab.errors)
    result = dict(url=base, release=manifest["release"], published_at=manifest["published_at"], journals=len(rows),
                  statistics_date=data["statistics_date"], tests=tested)
    if output:
        (output / "browser.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf-8")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", type=Path, required=True)
    parser.add_argument("--url")
    parser.add_argument("--output-dir", type=Path)
    parser.add_argument("--browser")
    args = parser.parse_args()
    if args.url:
        result = run(args.site, args.url, args.output_dir, True, args.browser)
    else:
        with preview(args.site) as url:
            result = run(args.site, url, args.output_dir, executable=args.browser)
    print(json.dumps(result, ensure_ascii=False))
