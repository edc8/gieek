#!/usr/bin/env python3
import json, os, re, shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
CONFIG, MANIFEST, JS_DIR = ROOT/"YK.txt", ROOT/"manifest.json", ROOT/"js"
BACKUP_DIR = ROOT/"backup"

def slug(value):
    value = re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip()).strip("_")
    return value or "unnamed"

def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("sites"), list):
        raise SystemExit("YK.txt 必须是包含 sites 数组的 JSON 对象")
    sites = config["sites"]
    by_key = {str(s.get("key")): s for s in sites if isinstance(s, dict) and s.get("key")}
    mapped_files = set()
    repo, branch = os.environ["GITHUB_REPOSITORY"], os.environ.get("GITHUB_REF_NAME", "main")

    for site_key, rule in manifest.get("site_mappings", {}).items():
        js_file = (rule or {}).get("js_file")
        if not js_file:
            continue
        rel = Path(js_file)
        if rel.is_absolute() or ".." in rel.parts:
            raise SystemExit("manifest 中存在不安全路径: " + js_file)
        source = JS_DIR / rel
        if not source.is_file():
            print("[保留旧源] " + site_key + "：缺少 js/" + rel.as_posix())
            continue
        site = by_key.get(site_key)
        if site is None:
            print("[跳过映射] 不存在的站点 key: " + site_key)
            continue
        site["api"] = "https://raw.githubusercontent.com/" + repo + "/" + branch + "/js/" + quote(rel.as_posix(), safe="/")
        mapped_files.add(rel.as_posix())
        print("[替换] " + site_key + " <= js/" + rel.as_posix())

    defaults = manifest.get("new_site_defaults", {})
    uploaded = sorted(p for p in JS_DIR.rglob("*.js") if p.is_file()) if JS_DIR.exists() else []
    for source in uploaded:
        rel = source.relative_to(JS_DIR).as_posix()
        if rel in mapped_files:
            continue
        # Exact filename-to-site-key match is safe and requires no manual manifest edit.
        matched_key = next((k for k in mappings if str(k).casefold() == source.stem.casefold()), None)
        if matched_key and matched_key in by_key:
            raw_url = "https://raw.githubusercontent.com/" + repo + "/" + branch + "/js/" + quote(rel, safe="/")
            by_key[matched_key]["api"] = raw_url
            mapped_files.add(rel)
            print("[按文件名精确替换] " + matched_key + " <= js/" + rel)
            continue
        raw_url = "https://raw.githubusercontent.com/" + repo + "/" + branch + "/js/" + quote(rel, safe="/")
        if any(isinstance(s, dict) and s.get("api") == raw_url for s in sites):
            continue
        base_key = "js_" + slug(source.stem)
        key, suffix = base_key, 2
        while key in by_key:
            key = base_key + "_" + str(suffix)
            suffix += 1
        site = {
            "key": key, "name": source.stem,
            "type": int(defaults.get("type", 3)), "api": raw_url,
            "searchable": int(defaults.get("searchable", 1)),
            "quickSearch": int(defaults.get("quickSearch", 1)),
            "filterable": int(defaults.get("filterable", 1))
        }
        sites.append(site)
        by_key[key] = site
        print("[新增] " + key + " <= js/" + rel)

    output = json.dumps(config, ensure_ascii=False, indent=2) + "\n"
    json.loads(output)
    old = CONFIG.read_text(encoding="utf-8-sig")
    if output.strip() == old.strip():
        print("配置无变化。")
        return
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    shutil.copy2(CONFIG, BACKUP_DIR / ("YK-" + stamp + ".txt"))
    CONFIG.write_text(output, encoding="utf-8")
    print("YK.txt 已更新，站点数：" + str(len(sites)))

if __name__ == "__main__":
    main()
