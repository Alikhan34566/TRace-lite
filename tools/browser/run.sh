#!/usr/bin/env bash
# Проверки экрана в настоящем браузере. Нужен playwright-cli. Запуск из корня проекта: bash tools/browser/run.sh
# Поднимает временные серверы на портах 8018-8034: на одном сработал бы лимит загрузок в минуту.
export GEMINI_API_KEY= GROQ_API_KEY= # настоящих запросов к LLM здесь нет: пустой ключ важнее .env
root="$(pwd)"; work="$(mktemp -d)"; mkdir "$work/shots"; cp "$root"/tools/browser/files/*.csv "$work"; pids=
trap 'kill $pids 2>/dev/null' EXIT
for port in 8018 8019 8020 8021 8022 8023 8024 8025 8026 8027 8028 8029 8030 8031 8032 8033 8034; do python -m uvicorn backend.main:app --port $port >"$work/$port.log" 2>&1 & pids="$pids $!"; done
for port in 8018 8019 8020 8021 8022 8023 8024 8025 8026 8027 8028 8029 8030 8031 8032 8033 8034; do curl -s --retry 30 --retry-connrefused --retry-delay 1 -o /dev/null "http://127.0.0.1:$port/"; done
cd "$work"
check() { # имя, порт, ширина, высота, файл проверки
  sed "s#BASE#http://127.0.0.1:$2/#g" "$root/tools/browser/$5.js" > "$1.js"
  playwright-cli -s="$1" open about:blank >/dev/null 2>&1; playwright-cli -s="$1" resize "$3" "$4" >/dev/null 2>&1
  timeout 110 playwright-cli -s="$1" --raw run-code --filename="$1.js" > "$1.txt" 2>&1; playwright-cli -s="$1" close >/dev/null 2>&1
}
runs= count=0 # по три: когда все браузеры шли разом, проверки по времени ошибались
while read -r name port width height file; do
  check "$name" "$port" "$width" "$height" "$file" </dev/null & runs="$runs $!"; count=$((count + 1))
  if [ $((count % 3)) = 0 ]; then wait $runs; runs=; fi
done <<LIST
laptop 8018 1366 768 main
projector 8019 1920 1080 main
failures 8020 1366 768 failures
explain 8023 1366 768 explain
path 8024 1366 768 path
path-stop 8026 1366 768 path-stop
path-wide 8025 1920 1080 path
quality 8027 1366 768 quality
quality-wide 8028 1920 1080 quality
evidence 8029 1366 768 evidence
evidence-wide 8030 1920 1080 evidence
report 8031 1366 768 report
report-wide 8032 1920 1080 report
crypto 8033 1366 768 crypto
crypto-wide 8034 1920 1080 crypto
narrow 8022 390 800 narrow
LIST
[ -z "$runs" ] || wait $runs # wait без номеров ждал бы и серверы, а они сами не закончатся
check motion 8021 1366 768 motion # одна: мерит время анимаций
bad=0
for name in laptop projector failures motion explain path path-stop path-wide quality quality-wide evidence evidence-wide report report-wide crypto crypto-wide; do
  passed=$(grep -o 'ok   ' "$name.txt" | wc -l); echo "$name: прошло $passed"
  if [ "$passed" = 0 ] || grep -qE 'FAIL |### Error' "$name.txt"; then bad=1; grep -oE 'FAIL [^\\]*' "$name.txt" || head -5 "$name.txt"; fi
done
echo "narrow: $(cat narrow.txt)"; grep -q 'upload overflow 0; main overflow 0' narrow.txt || bad=1
echo "Скриншоты: $work/shots"; exit $bad
