from pathlib import Path
import pandas as pd

RAW = Path("data/raw")

files = list(RAW.rglob("*.parquet"))
if not files:
    raise SystemExit("Aucun fichier Parquet : lancez d'abord l'extraction.")

# Dossier de la dernière extraction
latest = max(files, key=lambda p: p.stat().st_mtime).relative_to(RAW).parts[0]

for path in sorted((RAW / latest).rglob("*.parquet")):
    df = pd.read_parquet(path)
    print(f"\n========== {path} ==========")
    print("Lignes, colonnes :", df.shape)
    print("\nTypes :", df.dtypes, sep="\n")
    print("\nAperçu :", df.head().to_string(), sep="\n")
    print("\nValeurs manquantes :", df.isna().sum(), sep="\n")
    print("\nDoublons exacts :", df.duplicated().sum())

    if "line_id" in df.columns:
        print("line_id répétés :", df["line_id"].duplicated().sum())
        print("\nStatuts :", df["status"].value_counts(dropna=False), sep="\n")
        for col in ["quantity", "unit_price_mad", "discount_rate"]:
            print(f"\n{col} :")
            print(pd.to_numeric(df[col], errors="coerce").describe())