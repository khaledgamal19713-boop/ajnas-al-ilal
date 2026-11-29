#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
DATA="$ROOT/data"
mkdir -p "$DATA/shamela" "$DATA"

command -v hf >/dev/null 2>&1 || {
  echo "Missing Hugging Face CLI. Install: pip install -U huggingface_hub" >&2
  exit 2
}

hf download AuthenticIlm/Shamela4_Full_DB \
  --repo-type dataset \
  --include "09__العلل-والسؤلات-الحديثية/**" \
            "06__كتب-السنة/**" \
            "07__شروح-الحديث/**" \
            "08__التخريج-والأطراف/**" \
            "10__علوم-الحديث/**" \
            "26__التراجم-والطبقات/**" \
            "27__الأنساب/**" \
            "29__كتب-اللغة/**" \
            "30__الغريب-والمعاجم/**" \
            "31__النحو-والصرف/**" \
  --local-dir "$DATA/shamela"

hf download emadjumaah/hadith-kg hadith-kg.db \
  --repo-type dataset \
  --local-dir "$DATA"

echo "Downloads complete. Verify revisions and files before ingestion."
echo "Expected graph database: $DATA/hadith-kg.db"
