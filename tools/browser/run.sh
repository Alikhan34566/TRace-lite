#!/usr/bin/env bash
# Проверки экрана в настоящем браузере. Нужен playwright-cli. Запуск из корня проекта: bash tools/browser/run.sh
# Поднимает временные серверы на портах 8018-8030: на одном сработал бы лимит загрузок в минуту.
export GEMINI_API_KEY= GROQ_API_KEY= # настоящих запросов к LLM здесь нет: пустой ключ важнее .env
root="$(pwd)"; work="$(mktemp -d)"; mkdir "$work/shots"; cp "$root"/tools/browser/files/*.csv "$work"; pids=
trap 'kill $pids 2>/dev/null' EXIT
for port in 8018 8019 8020 8021 8022 8023 8024 8025 8026 8027 8028 8029 8030; do python -m uvicorn backend.main:app --port $port >"$work/$port.log" 2>&1 & pids="$pids $!"; done
for port in 8018 8019 8020 8021 8022 8023 8024 8025 8026 8027 8028 8029 8030; do curl -s --retry 30 --retry-connrefused --retry-delay 1 -o /dev/null "http://127.0.0.1:$port/"; done
cd "$work"
check() { # имя, порт, ширина, высота, файл проверки
  sed "s#BASE#http://127.0.0.1:$2/#g" "$root/tools/browser/$5.js" > "$1.js"
  playwright-cli -s="$1" open about:blank >/dev/null 2>&1; playwright-cli -s="$1" resize "$3" "$4" >/dev/null 2>&1
  timeout 110 playwright-cli -s="$1" --raw run-code --filename="$1.js" > "$1.txt" 2>&1; playwright-cli -s="$1" close >/dev/null 2>&1
}
runs=
check laptop 8018 1366 768 main & runs="$runs $!"; check projector 8019 1920 1080 main & runs="$runs $!"
check failures 8020 1366 768 failures & runs="$runs $!"; check explain 8023 1366 768 explain & runs="$runs $!"; check path 8024 1366 768 path & runs="$runs $!"; check path-stop 8026 1366 768 path-stop & runs="$runs $!"; check path-wide 8025 1920 1080 path & runs="$runs $!"; check narrow 8022 390 800 narrow & runs="$runs $!"
wait $runs
runs= # отдельно: вместе с остальными браузеры тормозят, и проверки по времени ошибаются
check motion 8021 1366 768 motion & runs="$runs $!"; check quality 8027 1366 768 quality & runs="$runs $!"; check quality-wide 8028 1920 1080 quality & runs="$runs $!"; check evidence 8029 1366 768 evidence & runs="$runs $!"; check evidence-wide 8030 1920 1080 evidence & runs="$runs $!"
wait $runs
bad=0
for name in laptop projector failures motion explain path path-stop path-wide quality quality-wide evidence evidence-wide; do
  passed=$(grep -o 'ok   ' "$name.txt" | wc -l); echo "$name: прошло $passed"
  if [ "$passed" = 0 ] || grep -qE 'FAIL |### Error' "$name.txt"; then bad=1; grep -oE 'FAIL [^\\]*' "$name.txt" || head -5 "$name.txt"; fi
done
echo "narrow: $(cat narrow.txt)"; grep -q 'upload overflow 0; main overflow 0' narrow.txt || bad=1
echo "Скриншоты: $work/shots"; exit $bad
