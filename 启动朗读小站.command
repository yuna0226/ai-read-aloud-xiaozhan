#!/bin/zsh
# 双击启动：打开你自己的文库（~/Documents/朗读小站文库）。关掉这个终端窗口就是退出。
cd "$(dirname "$0")"
for PORT in 8780 8790 8791; do      # 端口被旧版或别的程序占着时，换下一个
  URL="http://127.0.0.1:$PORT"
  if curl -s -m 2 "$URL/api/version" | grep -q '"version": 6'; then echo "已经在运行，直接打开 $URL"; open "$URL"; exit 0; fi
  if ! curl -s -m 2 -o /dev/null "$URL"; then break; fi
done
( for i in {1..30}; do curl -s -o /dev/null "$URL/api/voices" && open "$URL" && break; sleep 0.5; done ) &
echo "朗读小站运行中：$URL 。用的时候别关这个窗口，关掉就是退出。"
.venv/bin/python server.py --port $PORT
