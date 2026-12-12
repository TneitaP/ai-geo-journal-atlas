"""Check the public JSON schema and static file manifest, without a private database."""

import argparse
import hashlib
import json
import re
from pathlib import Path


def fields(record, keys):
    if set(record) != set(keys.split()):
        raise ValueError("公开字段与约定不符：" + str(sorted(set(record).symmetric_difference(keys.split()))))


def audit(site):
    manifest = json.loads((site / "release.json").read_text(encoding="utf-8"))
    fields(manifest, "schema release files published_at")
    paths = {"index.html", "assets/catalog-shared.js", "assets/public.js", "assets/workbench.css",
             "assets/public.css", "assets/ai-geo.png", "data/catalog.json"}
    if set(manifest["files"]) != paths or {p.relative_to(site).as_posix() for p in site.rglob("*") if p.is_file()} != paths | {"release.json"}:
        raise ValueError("静态包包含未声明的文件或文件缺失")
    hashes = {p: hashlib.sha256((site / p).read_bytes()).hexdigest() for p in paths}
    version = hashlib.sha256(json.dumps(hashes, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    if hashes != manifest["files"] or version != manifest["release"]:
        raise ValueError("公开文件摘要不匹配")
    text = (site / "data/catalog.json").read_text(encoding="utf-8")
    d = json.loads(text)
    fields(d, "schema journals tags groups publishers statistics_date")
    if d["schema"] != 1 or re.search(r'(?i)(file://|zotero://|[A-Z]:\\\\|user-[A-Z0-9]{8}\b|PRIVATE_TEST_SENTINEL)', text):
        raise ValueError("数据含有本机标识或私有字段内容")
    ids = {j["id"] for j in d["journals"]}
    if not ids or len(ids) != len(d["journals"]):
        raise ValueError("期刊身份为空或重复")
    for j in d["journals"]:
        fields(j, "id title short title_en title_zh display_alias scope tags topics publisher_group brand nature_index inactive times issns evidence submission article_count metrics ranks")
        if not set(j["tags"]).issubset(d["tags"]):
            raise ValueError("期刊标注使用未知标签")
        if (d["statistics_date"] is None) != (j["article_count"] is None) or (j["article_count"] is not None and not isinstance(j["article_count"], int)):
            raise ValueError("存档数与统计日期不一致")
        if not set(j["times"]).issubset({"first_reviewed","acceptance"}):
            raise ValueError("未知时长列")
        for t in j["times"].values():
            fields(t, "days kind period statistic url" + (" n" if t["kind"] == "sample" else ""))
        for m in j["metrics"]:
            fields(m,"year released jif source")
        for r in j["ranks"]:
            fields(r,"year subject quartile released source")
    for g in d["groups"] + d["publishers"]:
        fields(g,"id label members")
        if not set(g["members"]).issubset(ids) or len(set(g["members"])) != len(g["members"]):
            raise ValueError("分组含有重复或未知期刊")
    return d


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("site",type=Path)
    d=audit(p.parse_args().site)
    print("Validated",len(d["journals"]),"journals")
