#!/usr/bin/env bash
# 发布 Warp Nine 档案。
#   /workspace/sites/warp-nine/scripts/publish.sh 新档案.html [更多.html ...]
# 也可以不带参数：只把 inbox/ 里的 .html 收进去并重新生成目录。
# 做的事：检查文件 -> 复制到仓库 /workspace/warp-nine/repo/archives/ -> 自动生成 archives.json 和卡片封面
#        -> 拆出内嵌视频/封面到 media/ -> 以 jz-xbian 提交并推送。Worker 直接从仓库读取，不用重新部署。
set -euo pipefail

SITE=/workspace/sites/warp-nine
REPO=/workspace/warp-nine/repo
INBOX=$SITE/inbox
REMOTE=https://github.com/jz-xbian/warp-nine-archive.git
LIMIT=$((100 * 1024 * 1024))

if [ ! -d "$REPO/.git" ]; then
  git clone -q "$REMOTE" "$REPO"
fi
cd "$REPO"
git checkout -q main
git pull -q --ff-only origin main
mkdir -p archives "$INBOX"

shopt -s nullglob
inputs=("$@")
for f in "$INBOX"/*.html "$INBOX"/*.htm; do inputs+=("$f"); done

if [ ${#inputs[@]} -gt 0 ]; then
  # 先全部检查，再复制，避免只进去一半
  for f in "${inputs[@]}"; do
    [ -f "$f" ] || { echo "找不到文件: $f"; exit 1; }
    base=$(basename "$f")
    case "$base" in
      *.html|*.htm) ;;
      *) echo "不是 HTML 文件: $base"; exit 1 ;;
    esac
    if ! [[ "$base" =~ ^[A-Za-z0-9._-]+$ ]]; then
      echo "文件名只能用英文字母、数字、点、下划线、连字符（会用作网址）: $base"; exit 1
    fi
    size=$(stat -c %s "$f")
    if [ "$size" -ge "$LIMIT" ]; then
      echo "文件超过 GitHub 单文件 100 MB 上限: $base ($size 字节)"; exit 1
    fi
    if [ -f "archives/$base" ] && ! cmp -s "$f" "archives/$base"; then
      echo "已有同名档案且内容不同: $base"
      echo "要替换旧档案，请先确认；脚本不会自动覆盖。新档案请换一个文件名。"
      exit 1
    fi
  done
  for f in "${inputs[@]}"; do
    base=$(basename "$f")
    cp -p "$f" "archives/$base"
    case "$f" in
      "$INBOX"/*) mkdir -p "$INBOX/published"; mv "$f" "$INBOX/published/$base" ;;
    esac
    echo "已放入: $base"
  done
fi

python3 "$SITE/scripts/build-index.py" "$REPO"

# 把档案里 base64 内嵌的视频和封面拆成单独文件 media/<档案>/…，HTML 里改成 /media/… 引用，
# 这样档案页面只有几十 KB，视频按需加载（支持拖动）。拆之前的 HTML 备份在 /workspace/warp-nine/originals/。
python3 "$SITE/scripts/extract-media.py" "$REPO"

git add -A
if git diff --cached --quiet; then
  echo "没有变化，不用提交。"
  exit 0
fi
git commit -q -m "Update Warp Nine archives"
git push -q origin main
git log -1 --format='提交 %h %an <%ae> %s'
echo "已推送。大约 1 分钟后 https://warp.jzxnet.top/ 会显示新目录。"
