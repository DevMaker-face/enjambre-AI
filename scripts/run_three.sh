#!/usr/bin/env bash
# ============================================================
# MUR — demo de tres instancias independientes (Linux/macOS)
# ============================================================
set -euo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

if [ ! -x ".venv/bin/python" ]; then
    echo "Creando entorno virtual..."
    python3 -m venv .venv
    .venv/bin/python -m pip install --upgrade pip
    .venv/bin/python -m pip install -e ".[dev]"
fi
PY="$ROOT/.venv/bin/python"

start_node() {
    local name="$1" port="$2" caps="$3"
    local data_dir="$ROOT/data-node${port}"
    mkdir -p "$data_dir"
    nohup "$PY" -m mur_node \
        --data-dir "$data_dir" \
        --host 127.0.0.1 \
        --port "$port" \
        --name "$name" \
        --capabilities "$caps" \
        > "$data_dir/node.out" 2>&1 &
    echo "Nodo $name -> http://127.0.0.1:$port  (datos: $data_dir)"
    sleep 0.4
}

start_node MUR-01 8101 summarization
start_node MUR-02 8102 translation
start_node MUR-03 8103 review

echo ""
echo "Tokens de API: archivo api_token en cada data-dir."
echo "Guía de la demo: docs/THREE_MUR_GUIDE.md"
echo "Para detener:  pkill -f 'mur_node'"