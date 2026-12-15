#!/usr/bin/env python3
"""Extract base64-embedded videos/posters from archive HTML files into separate media files.

For every archives/*.html in the repo:
  - <video src="data:video/...;base64,..."> or data:application/octet-stream -> media/<slug>/<sha256[:16]>.<ext>
    and the src is rewritten to /media/<slug>/<file>; preload="none" is ensured.
  - <source src="data:..."> : same, and type="application/octet-stream" -> the real video type.
  - poster="data:image/...;base64,..." -> media/<slug>/<sha256[:16]>.<ext>, poster rewritten.
  - The HTML as published before extraction is backed up to /workspace/warp-nine/originals/<file> (outside the repo).
Already-extracted files are left unchanged. Nothing else in the HTML changes.
"""
import base64, hashlib, os, re, sys

REPO = sys.argv[1] if len(sys.argv) > 1 else "/workspace/warp-nine/repo"
ARCH = os.path.join(REPO, "archives")
MEDIA = os.path.join(REPO, "media")
ORIG = os.environ.get("WARP_ORIGINALS", "/workspace/warp-nine/originals")  # 备份放在仓库外，不公开

IMG_MIME = {"image/jpeg", "image/jpg", "image/png", "image/webp", "image/gif"}


def sniff_video(b):
    if len(b) > 12 and b[4:8] == b"ftyp":
        return "video/mp4", "mp4"
    if b[:4] == b"\x1aE\xdf\xa3":
        return "video/webm", "webm"
    return None, None


def sniff_image(b):
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    if b[:4] == b"GIF8":
        return "gif"
    return None


def save(slug, data, ext):
    h = hashlib.sha256(data).hexdigest()[:16]
    d = os.path.join(MEDIA, slug)
    os.makedirs(d, exist_ok=True)
    name = h + "." + ext
    p = os.path.join(d, name)
    if not os.path.exists(p):
        with open(p, "wb") as f:
            f.write(data)
    return "/media/" + slug + "/" + name


VID_RE = re.compile(
    r'<(?P<head>(?P<tag>video|source)\b[^>]*?\s)src="data:(?P<mime>[a-zA-Z0-9.+/-]+);base64,(?P<b64>[A-Za-z0-9+/=]+)"(?P<tail>[^>]*>)',
    re.S)
POSTER_RE = re.compile(r'poster="data:(image/[a-zA-Z0-9.+-]+);base64,([A-Za-z0-9+/=]+)"')
OCTET_TYPE = re.compile(r'type\s*=\s*(["\'])application/octet-stream\1', re.I)


def process(path):
    raw = open(path, "rb").read()
    s = raw.decode("utf-8")
    slug = os.path.splitext(os.path.basename(path))[0]
    stats = {"video": 0, "poster": 0, "skipped": 0}

    def vid_repl(m):
        try:
            data = base64.b64decode(m.group("b64"))
        except Exception:
            stats["skipped"] += 1
            return m.group(0)
        real, ext = sniff_video(data)
        if not real:
            stats["skipped"] += 1
            return m.group(0)
        url = save(slug, data, ext)
        stats["video"] += 1
        head, tail = m.group("head"), m.group("tail")
        if m.group("tag").lower() == "video" and not re.search(r"\bpreload\s*=", head + tail, re.I):
            head = head + 'preload="none" '
        if m.group("tag").lower() == "source":
            head = OCTET_TYPE.sub('type="' + real + '"', head)
            tail = OCTET_TYPE.sub('type="' + real + '"', tail)
        return "<" + head + 'src="' + url + '"' + tail

    s = VID_RE.sub(vid_repl, s)

    def poster_repl(m):
        mime = m.group(1).lower()
        try:
            data = base64.b64decode(m.group(2))
        except Exception:
            stats["skipped"] += 1
            return m.group(0)
        ext = sniff_image(data)
        if not ext or mime not in IMG_MIME:
            stats["skipped"] += 1
            return m.group(0)
        stats["poster"] += 1
        return 'poster="' + save(slug, data, ext) + '"'

    s = POSTER_RE.sub(poster_repl, s)

    if stats["video"] or stats["poster"]:
        os.makedirs(ORIG, exist_ok=True)
        op = os.path.join(ORIG, os.path.basename(path))
        if not os.path.exists(op):
            with open(op, "wb") as f:
                f.write(raw)
        with open(path, "w", encoding="utf-8") as f:
            f.write(s)
    return stats


def main():
    if not os.path.isdir(ARCH):
        return
    for f in sorted(os.listdir(ARCH)):
        if f.lower().endswith((".html", ".htm")) and not f.startswith("."):
            st = process(os.path.join(ARCH, f))
            if st["video"] or st["poster"] or st["skipped"]:
                msg = "提取媒体 %s: 视频 %d，封面 %d" % (f, st["video"], st["poster"])
                if st["skipped"]:
                    msg += "，跳过 %d" % st["skipped"]
                print(msg)


if __name__ == "__main__":
    main()
