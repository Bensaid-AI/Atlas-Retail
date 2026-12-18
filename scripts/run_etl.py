"""Lance le pipeline ETL : extraction, puis nettoyage et validation."""

import runpy
from pathlib import Path

from retail_bi.extract import extract_all
from retail_bi.load import load_and_publish

def main() -> None:
    # 1. Extraction : crée un nouveau dossier dans data/raw/
    extract_all()

    # 2. Nettoyage, contrôle qualité et publication dans data/processed/
    #    (arrêt avec une erreur si le contrôle qualité échoue)
    script = Path(__file__).with_name("run_transform.py")
    runpy.run_path(str(script), run_name="__main__")

    # 3. Chargement dans DuckDB : à ajouter par le responsable de load.py
    manifest = load_and_publish()
    print(f"Published snapshot : {manifest.snapshot_path}")
    print(f"Run ID             : {manifest.run_id}")
    print(f"Table counts       : {manifest.table_counts}")
    print(f"Total net_revenue  : {manifest.total_net_revenue:,.2f} MAD")
    print(f"Total cost         : {manifest.total_cost:,.2f} MAD")
    print(f"Total gross_profit : {manifest.total_gross_profit:,.2f} MAD")

if __name__ == "__main__":
    main()