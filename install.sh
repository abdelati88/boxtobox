#!/bin/bash
# Installs the Box to Box factory on a Mac. Safe to run again at any time.
#   bash install.sh https://<n8n address>/webhook/<secret word>
set -euo pipefail
cd "$(dirname "$0")"
HERE="$(pwd)"; NAME=com.boxtobox.factory; PLIST="$HOME/Library/LaunchAgents/$NAME.plist"; LOG="$HOME/Library/Logs/box-to-box.log"
say() { printf '\n\033[1m%s\033[0m\n' "$1"; }
export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"

[ "$(uname)" = Darwin ] || { echo "This installer is for macOS."; exit 1; }
case "$HERE" in "$HOME/Desktop"*|"$HOME/Documents"*|"$HOME/Downloads"*) echo "الماك بيقفل الفولدر ده على البرامج اللي في الخلفية. انقل المشروع لـ $HOME/box-to-box وشغّل الأمر من هناك."; exit 1;; esac

say "1/6 بشوف البرامج اللي محتاجها"
MISSING=""; for p in git node ffmpeg uv; do command -v $p >/dev/null || MISSING="$MISSING $p"; done
if [ -n "$MISSING" ]; then
  command -v brew >/dev/null || { echo "ناقص Homebrew. نزّله من https://brew.sh وبعدين شغّل نفس الأمر تاني."; exit 1; }
  echo "هنزّل:$MISSING"; brew install $MISSING
fi
[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 20 ] || { echo "محتاج Node 20 أو أحدث: brew upgrade node"; exit 1; }

say "2/6 بنزّل أدوات الصوت والصورة (أول مرة بتاخد كام دقيقة)"
[ -x .venv/bin/python ] || uv venv -q --python 3.12 .venv
uv pip install -q --python .venv/bin/python -r requirements-mac.txt
npm ci --no-audit --no-fund --loglevel=error
npx remotion browser ensure >/dev/null

say "3/6 بنزّل ملفات السمع والصوت ومتابعة الشفايف (حوالي 590 ميجا، مرة واحدة)"
.venv/bin/python -c "import sys; sys.path.insert(0, 'tools'); import common; [common.model(m) for m in common.MODEL_FILES]"

say "4/6 بجرّب المصنع على الماك"
TESTS="$(mktemp)"
.venv/bin/python tests/test_factory.py >"$TESTS" 2>&1 && .venv/bin/python tests/test_render.py >>"$TESTS" 2>&1 || { tail -25 "$TESTS"; echo "الفحص معداش. ابعت الكلام اللي فوق ده لـ Claude."; exit 1; }
echo "الفحص عدّى ✓"

say "5/6 بربط الماك بالبوت"
.venv/bin/python tools/pair.py "${1:-}"
.venv/bin/python tools/youtube_auth.py --pick || true     # if macOS asks about the Downloads folder: OK

say "6/6 بشغّل المصنع في الخلفية"
mkdir -p "$HOME/Library/LaunchAgents" "$HOME/Library/Logs"
cat > "$PLIST" <<P
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>$NAME</string>
  <key>ProgramArguments</key><array><string>$HERE/.venv/bin/python</string><string>-u</string><string>$HERE/tools/worker.py</string></array>
  <key>WorkingDirectory</key><string>$HERE</string>
  <key>EnvironmentVariables</key><dict><key>PATH</key><string>$PATH</string><key>LANG</key><string>en_US.UTF-8</string></dict>
  <key>RunAtLoad</key><true/><key>KeepAlive</key><true/><key>ThrottleInterval</key><integer>30</integer>
  <key>StandardOutPath</key><string>$LOG</string><key>StandardErrorPath</key><string>$LOG</string>
</dict></plist>
P
launchctl bootout "gui/$(id -u)/$NAME" 2>/dev/null || true
for i in 1 2 3 4 5; do launchctl bootstrap "gui/$(id -u)" "$PLIST" 2>/dev/null && break; sleep 2; done
sleep 4
curl -s -o /dev/null http://localhost:8799/ || { echo "المصنع مشتغلش. ابعت لـ Claude آخر سطور من: $LOG"; tail -5 "$LOG"; exit 1; }
say "خلصنا ✓  افتح البوت على تليجرام واكتب: جديد"
