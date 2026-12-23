#!/bin/zsh
# 双击启动：虚构示例文库，可随便试。关掉这个终端窗口就是退出。
cd "$(dirname "$0")"
URL="http://127.0.0.1:8781"
if curl -s -o /dev/null "$URL/api/voices"; then echo "已经在运行，直接打开 $URL"; open "$URL"; exit 0; fi
( for i in {1..30}; do curl -s -o /dev/null "$URL/api/voices" && open "$URL" && break; sleep 0.5; done ) &
echo "朗读小站运行中。用的时候别关这个窗口，关掉就是退出。"
.venv/bin/python server.py --demo --port 8781
