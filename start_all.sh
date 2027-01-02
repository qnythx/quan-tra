#!/data/data/com.termux/files/usr/bin/bash
if pgrep -f "python.*main\.py" >/dev/null; then echo "[!] Bot dang chay roi, bo qua de khong bi trung!"; exit 0; fi
cd /storage/emulated/0/quantra || exit 1
termux-wake-lock 2>/dev/null || true
echo -e "nameserver 1.1.1.1\nnameserver 8.8.8.8" > "$PREFIX/etc/resolv.conf"

pgrep -x sshd >/dev/null || sshd

if [ -f bot_watchdog.sh ] && ! pgrep -f "bot_watchdog.sh" >/dev/null; then
  nohup bash bot_watchdog.sh >/dev/null 2>&1 &
elif [ -f main.py ] && ! pgrep -f "python.*main.py" >/dev/null; then
  nohup python -u main.py > bot.log 2>&1 &
fi

if [ -f quantra_mcp.py ] && ! pgrep -f "quantra_mcp.py" >/dev/null; then
  nohup python -u quantra_mcp.py > mcp.log 2>&1 &
fi

if command -v code-server >/dev/null && ! pgrep -f "code-server" >/dev/null; then
  nohup code-server --bind-addr 127.0.0.1:8082 > vscode.log 2>&1 &
fi

if command -v tailscale-cli >/dev/null; then
  tailscale-cli status >/dev/null 2>&1 || tailscale-cli up >/dev/null 2>&1 || true
  tailscale funnel --bg 8081 >/dev/null 2>&1 || true
  tailscale funnel --bg --set-path=/mcp http://127.0.0.1:8083/mcp >/dev/null 2>&1 || true
fi

sleep 4
echo "=== TRANG THAI ==="
pgrep -x sshd >/dev/null && echo "SSH: ON" || echo "SSH: OFF"
pgrep -f "python.*main.py" >/dev/null && echo "BOT (main.py + 8081): ON" || echo "BOT: OFF"
pgrep -f "quantra_mcp.py" >/dev/null && echo "MCP (8083): ON" || echo "MCP: OFF"
pgrep -f "code-server" >/dev/null && echo "VSCode (8082): ON" || echo "VSCode: OFF"
echo "MNG / DASH : https://tailscale-termux.tail34c42f.ts.net"
echo "MCP CLAUDE : https://tailscale-termux.tail34c42f.ts.net/mcp"
