#!/usr/bin/env python3
"""Maintain TVBox YK.txt from Python spider files uploaded to py/."""
import json, os, re, shutil
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "YK.txt"
MANIFEST = ROOT / "manifest.json"
PY_DIR = ROOT / "py"
BACKUP_DIR = ROOT / "backup"
PROXY_PREFIX = "https://v4.gh-proxy.org/"

def normalize_stem(filename_stem):
    return filename_stem.strip()

def slug(value):
    return re.sub(r"[^A-Za-z0-9_-]+", "_", value.strip()).strip("_") or "unnamed"

def display_name(filename_stem):
    # 文件名作为 key；展示名统一为 ✈️YK┃名称┃资源。
    filename_stem = filename_stem.strip()
    label = filename_stem[:-2] if filename_stem.endswith("资源") else filename_stem
    return "✈️YK┃" + (label or filename_stem) + "┃资源"

def main():
    config = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if not isinstance(config, dict) or not isinstance(config.get("sites"), list):
        raise SystemExit("YK.txt 必须是包含 sites 数组的 JSON 对象")

    sites = config["sites"]
    by_key = {str(s.get("key")): s for s in sites if isinstance(s, dict) and s.get("key")}
    mappings = manifest.get("site_mappings", {})
    mapped_files = set()
    repo = os.environ["GITHUB_REPOSITORY"]
    branch = os.environ.get("GITHUB_REF_NAME", "main")

    def raw_url(rel):
        # All generated Python source links use the same acceleration prefix.
        return PROXY_PREFIX + "https://raw.githubusercontent.com/" + repo + "/" + branch + "/py/" + quote(rel, safe="/")

    # Apply explicit mappings. Missing mapped files remove their generated site entries.
    # Keep the manifest mapping as a tombstone so re-uploading the same filename restores the site.
    defaults = manifest.get("new_site_defaults", {})
    for site_key, rule in mappings.items():
        py_file = (rule or {}).get("py_file")
        if not py_file:
            continue
        rel = Path(py_file)
        if rel.is_absolute() or ".." in rel.parts:
            raise SystemExit("manifest 中存在不安全路径: " + py_file)
        source = PY_DIR / rel
        site = by_key.get(site_key)
        if not source.is_file():
            if site is not None:
                sites.remove(site)
                by_key.pop(site_key, None)
                print("[删除已失效站点] " + site_key + "：py/" + rel.as_posix() + " 不存在")
            continue
        if site is None:
            site = {
                "key": site_key,
                "name": display_name(Path(py_file).stem),
                "type": int(defaults.get("type", 3)),
                "api": raw_url(rel.as_posix()),
                "searchable": int(defaults.get("searchable", 1)),
                "quickSearch": int(defaults.get("quickSearch", 1)),
                "filterable": int(defaults.get("filterable", 1))
            }
            sites.append(site)
            by_key[site_key] = site
            print("[恢复映射站点] " + site_key + " <= py/" + rel.as_posix())
        else:
            site["api"] = raw_url(rel.as_posix())
            print("[映射替换] " + site_key + " <= py/" + rel.as_posix())
        mapped_files.add(rel.as_posix())


    defaults = manifest.get("new_site_defaults", {})
    uploaded = sorted(p for p in PY_DIR.rglob("*.py") if p.is_file()) if PY_DIR.exists() else []
    for source in uploaded:
        rel = source.relative_to(PY_DIR).as_posix()
        if rel in mapped_files:
            continue
        url = raw_url(rel)

        # Match an existing site by key first; never create py_<name> beside it.
        matched_key = next((k for k in by_key if str(k).casefold() == normalize_stem(source.stem).casefold()), None)
        if matched_key:
            by_key[matched_key]["api"] = url
            mappings[matched_key] = {"py_file": rel}
            mapped_files.add(rel)
            print("[文件名匹配替换并登记映射] " + matched_key + " <= py/" + rel)
            continue

        if any(isinstance(s, dict) and s.get("api") == url for s in sites):
            continue
        key = normalize_stem(source.stem)
        if key in by_key:
            raise SystemExit("新 Python 文件名与现有站点 key 冲突，请先建立 manifest 映射: " + key)
        site = {
            "key": key,
            "name": display_name(source.stem),
            "type": int(defaults.get("type", 3)),
            "api": url,
            "searchable": int(defaults.get("searchable", 1)),
            "quickSearch": int(defaults.get("quickSearch", 1)),
            "filterable": int(defaults.get("filterable", 1))
        }
        sites.append(site)
        by_key[key] = site
        mappings[key] = {"py_file": rel}
        print("[新增 Python 源并登记映射] " + key + " <= py/" + rel)


    # Remove stale entries pointing into py/ if their source file was deleted.
    # Accept both accelerated and legacy unaccelerated Raw URLs for cleanup.
    raw_prefixes = [
        PROXY_PREFIX + "https://raw.githubusercontent.com/" + repo + "/" + branch + "/py/",
        "https://raw.githubusercontent.com/" + repo + "/" + branch + "/py/",
    ]
    kept_sites = []
    for item in sites:
        api = item.get("api", "") if isinstance(item, dict) else ""
        matched_prefix = next((prefix for prefix in raw_prefixes if isinstance(api, str) and api.startswith(prefix)), None)
        if matched_prefix:
            encoded_rel = api[len(matched_prefix):]
            from urllib.parse import unquote
            rel_path = unquote(encoded_rel)
            if not (PY_DIR / rel_path).is_file():
                print("[清理已删除文件对应配置] " + str(item.get("key", "")) + " -> " + rel_path)
                by_key.pop(str(item.get("key", "")), None)
                continue
        kept_sites.append(item)
    sites[:] = kept_sites

    # Persist automatic mappings so later deletions can be reflected in YK.txt.
    manifest["site_mappings"] = mappings
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # Remove legacy duplicates created by older versions (for example py_zuiying)
    # only when the canonical site exists and points to this exact uploaded file.
    for rel in sorted(mapped_files):
        stem = normalize_stem(Path(rel).stem)
        canonical_key = next((k for k in by_key if str(k).casefold() == stem.casefold()), None)
        if not canonical_key:
            continue
        canonical_url = raw_url(rel)
        kept = []
        for item in sites:
            if item is by_key[canonical_key]:
                kept.append(item)
                continue
            item_key = str(item.get("key", "")) if isinstance(item, dict) else ""
            if isinstance(item, dict) and item_key.casefold() == ("py_" + slug(stem)).casefold() and item.get("api") == canonical_url:
                print("[清理历史重复站点] " + item_key + "（归并到 " + canonical_key + "）")
                by_key.pop(item_key, None)
                continue
            kept.append(item)
        sites[:] = kept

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
