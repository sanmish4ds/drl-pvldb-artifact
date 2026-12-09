#!/bin/bash
# Fetch BEAVER (gated HF datasets beaverbench/beaver-query + beaver-table) with $HF_TOKEN (never printed),
# then run hint-free router recall (scripts/router_recall.py beaver). Requires access granted on both HF pages.
set -u; cd "$(dirname "$0")/.."; D=data/beaver; mkdir -p "$D"
get() { code=$(curl -s -L -w '%{http_code}' -H "Authorization: Bearer $HF_TOKEN" -o "$2.part" "https://huggingface.co/datasets/beaverbench/$1");
        if [ "$code" = 200 ]; then mv "$2.part" "$2"; echo "ok $1"; else rm -f "$2.part"; echo "HTTP $code $1"; return 1; fi; }
ok=1
for s in dw nova neutron dw_real; do get "beaver-query/resolve/main/data/$s-00000-of-00001.parquet" "$D/q_$s.parquet" || ok=0; done
for s in dw nova neutron; do get "beaver-table/resolve/main/data/$s-00000-of-00001.parquet" "$D/t_$s.parquet" || ok=0; done
get "beaver-table/resolve/main/beaver_db.zip" "$D/beaver_db.zip" || ok=0
[ $ok = 1 ] || { echo "BEAVER still gated: request access at https://huggingface.co/datasets/beaverbench/beaver-query and .../beaver-table"; exit 2; }
python3 -c "import pandas as pd; [print(s, list(pd.read_parquet(f'$D/{p}_{s}.parquet').columns)) for p in ('q','t') for s in ('dw','nova','neutron')]"
python3 scripts/router_recall.py beaver
