#!/usr/bin/env bash
# start.sh [DATA] [WEB_PORT] [SWAP_PORT]: the same setup without containers. Started by `nix run`, which provides
# llama-swap, open-webui, llama-server and python3. Uses the same settings file as ./webui-local.
set -euo pipefail
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
share=${XDG_DATA_HOME:-$HOME/.local/share}/webui-local conf=${WEBUI_LOCAL_CONFIG:-${XDG_CONFIG_HOME:-$HOME/.config}/webui-local}
set -a
# shellcheck disable=SC1091
[ ! -f "$conf/config" ] || . "$conf/config"
: "${MODELS:=$share/models}" "${CTX:=32768}"
PRESETS=$here/models.json:$conf/models.json
set +a
data=${1:-$share} port=${2:-${WEB_PORT:-8082}} swap=${3:-${SWAP_PORT:-9293}}
umask 077
mkdir -p "$data"/{webui,static,logs} "$MODELS"
[ -s "$data/secret" ] || head -c 32 /dev/urandom | base64 > "$data/secret"
trap 'kill $(jobs -p) 2>/dev/null; wait' EXIT
trap 'exit 0' INT TERM

python3 "$here/server/models.py" config "$data/llama-swap.json" >&2
LOAD_TIMES="$data/load-times.jsonl" \
  llama-swap -config "$data/llama-swap.json" -listen "127.0.0.1:$swap" > "$data/logs/llama-swap.log" 2>&1 &

while IFS= read -r line; do
  case $line in ''|'#'*) ;; *) export "${line?}" ;; esac
done < "$here/webui.env"
WEBUI_SECRET_KEY=$(cat "$data/secret")
WEBUI_BANNERS=$(printf '[{"id":"links","type":"info","title":"","dismissible":true,"timestamp":0,"content":"%s"}]' \
  "[Model load times](http://127.0.0.1:$swap/load-times) · [Unload models](http://127.0.0.1:$swap/unload)")
export WEBUI_SECRET_KEY WEBUI_BANNERS DATA_DIR="$data/webui" STATIC_DIR="$data/static" DEFAULT_MODELS="${DEFAULT_MODEL:-}"
export OPENAI_API_BASE_URL="http://127.0.0.1:$swap/v1" CORS_ALLOW_ORIGIN="http://127.0.0.1:$port;http://localhost:$port"
export CONTEXT_COMPACTION_TOKEN_THRESHOLD=$((CTX * 3 / 4))
open-webui serve --host 127.0.0.1 --port "$port" > "$data/logs/open-webui.log" 2>&1 &
for _ in $(seq 120); do curl -fs "http://127.0.0.1:$port/health" > /dev/null && break; sleep 1; done
curl -fs "http://127.0.0.1:$port/health" > /dev/null || { echo "failed to start, see $data/logs" >&2; exit 1; }
python3 "$here/server/settings.py" "http://127.0.0.1:$port" "$data/applied.json" || echo "could not pass on changed settings" >&2
echo "Ready: http://127.0.0.1:$port (Ctrl+C to stop)"
wait -n
