import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from retail_bi.transform import normalize, transform
from retail_bi.validate import quality_checks

RAW = Path("data/raw")
PROCESSED = Path("data/processed")
REJECTED = Path("data/rejected")
STAGING = Path("data/staging")

# Dernière extraction complète (les dossiers "_pending" sont ignorés)
runs = sorted(
    p.parent for p in RAW.glob("*/metadata.json")
    if not p.parent.name.endswith("_pending")
)
if not runs:
    raise SystemExit("Aucune extraction trouvée dans data/raw.")
run = runs[-1]

names = ["sales", "products", "customers", "stores"]
data = {n: pd.read_parquet(run / f"{n}.parquet") for n in names}
result = transform(**data)

checks = quality_checks(result.fact_sales, result.report, data["products"],
                        data["customers"], data["stores"])
report = {"run_id": run.name, **result.report, "checks": checks,
          "published": all(checks.values())}

report["timestamp"] = datetime.now(timezone.utc).isoformat()

# Les rejets et le rapport sont toujours conservés, même en cas d'échec
for folder in (PROCESSED, REJECTED, STAGING):
    folder.mkdir(parents=True, exist_ok=True)
result.rejected.to_parquet(REJECTED / "rejected_sales.parquet", index=False)
result.duplicates.to_parquet(REJECTED / "duplicate_sales.parquet", index=False)
text = json.dumps(report, indent=2)
(REJECTED / "quality_report.json").write_text(text, encoding="utf-8")
print(text)

if not report["published"]:
    raise SystemExit("Contrôle qualité en échec : données non publiées.")

# Écriture en zone temporaire, puis publication
tables = {"fact_sales": result.fact_sales, "cancelled_sales": result.cancelled}
for name in names[1:]:
    tables[f"dim_{name[:-1]}"] = normalize(data[name])
for name, df in tables.items():
    df.to_parquet(STAGING / f"{name}.parquet", index=False)
(STAGING / "quality_report.json").write_text(text, encoding="utf-8")
for path in STAGING.iterdir():
    os.replace(path, PROCESSED / path.name)
