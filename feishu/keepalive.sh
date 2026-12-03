#!/usr/bin/env bash
# chatbot-muse-bridge/feishu keepalive：daemon 死了就拉起来，活着就不动。
# 由 hook 每 5 秒调一次，也可手动跑。只管本桥。
# 没有凭证文件时直接退出、不启动——凭证到位前 daemon 只会干净退出，
# 反复拉只会刷日志。
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE="$ROOT/state"
LOCK="$STATE/keepalive.lock"
mkdir -p "$STATE" "$ROOT/logs"

if [ ! -f "$STATE/credentials.json" ]; then
  exit 0
fi

exec 9>"$LOCK"
if ! flock -n 9; then
  exit 0
fi

# 30 秒内刚拉过一次就别重复拉（防 hook 高频调用时连环启动）
LAST_START="$STATE/last-start.txt"
if [ -f "$LAST_START" ]; then
  NOW=$(date +%s)
  LAST=$(cat "$LAST_START" 2>/dev/null || echo 0)
  if [ $((NOW - LAST)) -lt 30 ]; then
    exit 0
  fi
fi

# 心跳新鲜（90 秒内）且 pid 还活着 -> 不用管
# v1.3：只 kill -0 判活不够，pid 可能被无关进程复用（钉钉桥 2026-11-30
# 实测教训），须再核对 /proc/<pid>/cmdline 里同时有 feishu 和 daemon.py。
HB="$STATE/heartbeat.json"
if [ -f "$HB" ]; then
  HB_AGE=$(python3 -c "import time,os; print(int(time.time()-os.path.getmtime('$HB')))" 2>/dev/null || echo 9999)
  PID=$(python3 -c "import json; print(json.load(open('$HB')).get('pid',''))" 2>/dev/null || echo "")
  if [ "$HB_AGE" -lt 90 ] && [ -n "$PID" ] && kill -0 "$PID" 2>/dev/null; then
    CMDLINE=$(tr '\0' ' ' < "/proc/$PID/cmdline" 2>/dev/null || echo "")
    case "$CMDLINE" in
      *feishu*daemon.py*) exit 0 ;;
    esac
  fi
fi

# 拉起来（用自带 venv，里面装了 lark-oapi；setsid 做会话分离，
# 免得 hook/worker 会话结束把 daemon 带走）
date +%s > "$LAST_START"
cd "$ROOT"
setsid nohup "$ROOT/.venv/bin/python" daemon.py >> "$ROOT/logs/daemon.log" 2>&1 &
disown || true
echo "feishu-muse daemon (re)started pid $!"
