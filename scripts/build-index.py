#!/usr/bin/env python3
"""Rebuild archives.json (and card covers) in the archive repo from the HTML files in archives/.

Keeps existing entries' card text (title/meta/desc/tags/date/no). New files get:
  title = <title> of the file (fallback: file name)
  date  = YYYY-MM-DD in the file name, else the date the file was added (git / today)
  desc  = <meta name="description"> if present, else the first headings
  cover = first embedded JPEG poster, if the file has one
  no    = next number after the current highest
Files missing from archives/ are dropped from the list (the file itself is not deleted by this script).
"""
import base64, datetime, hashlib, html, io, json, os, re, subprocess, sys

REPO = sys.argv[1] if len(sys.argv) > 1 else "/workspace/warp-nine/repo"
ARCH = os.path.join(REPO, "archives")
MAN = os.path.join(REPO, "archives.json")
LIMIT = 100 * 1024 * 1024  # GitHub hard limit per file

def text_only(s):
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()

def head_part(raw):
    # Strip base64 payloads so regexes stay fast on big files.
    return re.sub(r"base64,[A-Za-z0-9+/=\s]+", "base64,", raw)

def git_added_date(rel):
    try:
        out = subprocess.run(["git", "-C", REPO, "log", "--diff-filter=A", "--format=%ad", "--date=format:%Y-%m-%d", "--", rel],
                             capture_output=True, text=True, timeout=30).stdout.strip().splitlines()
        if out:
            return out[-1]
    except Exception:
        pass
    return None

def first_poster(raw):
    m = re.search(r"data:image/jpeg;base64,([A-Za-z0-9+/=]+)", raw)
    if not m:
        return None
    try:
        from PIL import Image
        im = Image.open(io.BytesIO(base64.b64decode(m.group(1)))).convert("RGB")
        im.thumbnail((960, 960))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=82, optimize=True, progressive=True)
        return buf.getvalue()
    except Exception as e:
        print("cover skipped:", e)
        return None

def main():
    old = {}
    if os.path.exists(MAN):
        try:
            for a in json.load(open(MAN, encoding="utf-8")).get("archives", []):
                old[a.get("file")] = a
        except Exception as e:
            sys.exit(f"archives.json 读不出来: {e}")
    files = sorted(f for f in os.listdir(ARCH) if f.lower().endswith((".html", ".htm")) and not f.startswith("."))
    entries, problems = [], []
    today = datetime.datetime.now().strftime("%Y-%m-%d")
    for f in files:
        p = os.path.join(ARCH, f)
        size = os.path.getsize(p)
        if size >= LIMIT:
            problems.append(f"{f}: {size} 字节，超过 GitHub 单文件 100 MB 上限")
            continue
        raw_bytes = open(p, "rb").read()
        raw = raw_bytes.decode("utf-8", errors="replace")
        if "<html" not in raw[:5000].lower() and "<!doctype" not in raw[:5000].lower():
            problems.append(f"{f}: 看起来不是 HTML 文件")
            continue
        slug = os.path.splitext(f)[0]
        if not re.fullmatch(r"[A-Za-z0-9._\-]+", slug):
            problems.append(f"{f}: 文件名只能用英文字母、数字、点、下划线、连字符（会用作网址）")
            continue
        e = dict(old.get(f) or {})
        e["slug"] = slug
        e["file"] = f
        hp = head_part(raw)
        if not e.get("title"):
            m = re.search(r"<title[^>]*>(.*?)</title>", hp, flags=re.S | re.I)
            e["title"] = text_only(m.group(1)) if m and text_only(m.group(1)) else slug
        if not e.get("date"):
            m = re.search(r"(20\d\d-\d\d-\d\d)", f)
            e["date"] = m.group(1) if m else (git_added_date("archives/" + f) or today)
        if "desc" not in e:
            m = re.search(r'<meta\s+name=["\']description["\']\s+content=["\']([^"\']*)', hp, flags=re.I)
            if m and m.group(1).strip():
                e["desc"] = html.unescape(m.group(1).strip())
            else:
                hs = [text_only(x) for x in re.findall(r"<h[23][^>]*>(.*?)</h[23]>", hp, flags=re.S | re.I)]
                hs = [h for h in hs if h][:4]
                e["desc"] = "、".join(hs)
        e.setdefault("tags", [])
        if "cover" not in e and not e.get("_keep"):
            cov = first_poster(raw)
            if cov and f != "xiao-jiu-shi-pin-yu-zong-jie.html":
                os.makedirs(os.path.join(REPO, "covers"), exist_ok=True)
                open(os.path.join(REPO, "covers", slug + ".jpg"), "wb").write(cov)
                e["cover"] = True
            else:
                e["cover"] = False
        e["size"] = size
        e["sha256"] = hashlib.sha256(raw_bytes).hexdigest()
        for k in ("storage", "asset"):
            e.pop(k, None)
        entries.append(e)
    if problems:
        print("发现问题，没有写入 archives.json：")
        for x in problems:
            print("  - " + x)
        sys.exit(1)
    # numbering: keep existing numbers; new ones continue after the max
    used = [e["no"] for e in entries if isinstance(e.get("no"), int)]
    nxt = max(used) + 1 if used else 1
    for e in entries:
        if not isinstance(e.get("no"), int):
            e["no"] = nxt
            nxt += 1
    entries.sort(key=lambda e: e["no"])
    order = ["no", "slug", "file", "title", "date", "meta", "desc", "tags", "cover", "size", "sha256"]
    entries = [{k: e[k] for k in order if k in e} for e in entries]
    out = {
        "site": "warp.jzxnet.top",
        "note": "由 scripts/publish.sh 自动生成，不要手改。每份档案一条；cover=true 表示 covers/<slug>.jpg 存在。",
        "archives": entries,
    }
    json.dump(out, open(MAN, "w", encoding="utf-8"), ensure_ascii=False, indent=2)
    open(MAN, "a").write("\n")
    print(f"archives.json: {len(entries)} 份")
    for e in entries:
        print(f"  {e['no']:02d} {e['slug']}  {e['title']}  {e['size']} B")

if __name__ == "__main__":
    main()
