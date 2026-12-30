import json
import random
import pandas as pd
import sqlite3
from datetime import date, timedelta

from retail_bi.config import config


def generate_stores():
    cities = {
        "Agadir": "Souss-Massa",
        "Casablanca": "Casablanca-Settat",
        "Marrakech": "Marrakech-Safi",
        "Rabat": "Rabat-Salé-Kénitra"
    }

    stores = []

    for city, region in cities.items():
        for number in range(1, 3):
            stores.append({
                "store_id": f"S{len(stores) + 1:03d}",
                "store_name": f"Atlas {city} {number}",
                "city": city,
                "region": region
            })

    config.clean_dir.mkdir(parents=True, exist_ok=True)

    with open(config.clean_dir / "stores.json", "w", encoding="utf-8") as file:
        json.dump(stores, file, indent=4, ensure_ascii=False)

    print(f"{len(stores)} stores generated successfully.")

def generate_products():
    random.seed(config.seed)

    categories = {
        "Electronics": {
            "names": ["Smartphone", "Laptop", "Tablet", "Monitor", "TV"],
            "min_cost": 500,
            "max_cost": 8000
        },
        "Furniture": {
            "names": ["Chair", "Desk", "Table", "Sofa", "Bed"],
            "min_cost": 200,
            "max_cost": 5000
        },
        "Clothing": {
            "names": ["T-shirt", "Jeans", "Jacket", "Shirt", "Sweater"],
            "min_cost": 30,
            "max_cost": 500
        },
        "Accessories": {
            "names": ["Bag", "Watch", "Belt", "Wallet", "Sunglasses"],
            "min_cost": 20,
            "max_cost": 400
        }
    }

    products = []

    for i in range(config.num_products):
        category = list(categories.keys())[i % len(categories)]
        info = categories[category]

        products.append({
            "product_id": f"P{i + 1:03d}",
            "product_name": f"{random.choice(info['names'])} {i + 1}",
            "category": category,
            "unit_cost_mad": round(
                random.uniform(info["min_cost"], info["max_cost"]), 2
            )
        })

    df = pd.DataFrame(products)

    df.to_excel(config.clean_dir / "products.xlsx", index=False)

    print(f"{len(products)} products generated successfully.")

def generate_customers():
    random.seed(config.seed)

    cities = ["Agadir", "Casablanca", "Marrakech", "Rabat"]

    segments = ["Regular", "Premium", "VIP"]

    customers = []

    for i in range(config.num_customers):
        customers.append({
            "customer_id": f"C{i + 1:04d}", 
            "customer_name": f"Customer {i + 1}",
            "segment": random.choice(segments),
            "city": random.choice(cities)
        })

    df = pd.DataFrame(customers)

    connection = sqlite3.connect(
        config.clean_dir / "customers.sqlite"
    )

    df.to_sql(
        "customers",
        connection,
        if_exists="replace",
        index=False
    )

    connection.close()

    print(f"{len(customers)} customers generated successfully.")

def generate_sales():
    random.seed(config.seed)

    # Load existing products
    products = pd.read_excel(
        config.clean_dir / "products.xlsx"
    ).to_dict("records")

    # Load existing stores
    with open(config.clean_dir / "stores.json", encoding="utf-8") as file:
        stores = json.load(file)

    # Load existing customers
    connection = sqlite3.connect(config.clean_dir / "customers.sqlite")
    customers = pd.read_sql("SELECT * FROM customers", connection)
    connection.close()

    customer_ids = customers["customer_id"].tolist()

    # Prepare dates
    start = date.fromisoformat(config.start_date)
    end = date.fromisoformat(config.end_date)

    dates = [
        start + timedelta(days=i)
        for i in range((end - start).days + 1)
    ]

    # Higher demand during summer and December
    weights = [
        2 if d.month in [7, 8, 12] else 1
        for d in dates
    ]

    sales = []

    for i in range(config.num_orders):

        order_id = f"O{i + 1:06d}"

        order_date = random.choices(dates, weights=weights)[0]
        customer_id = random.choice(customer_ids)
        store_id = random.choice(stores)["store_id"]

        status = random.choices(
            ["completed", "cancelled"],
            weights=[95, 5]
        )[0]

        # Distribute 50,000 lines across 20,000 orders
        num_lines = config.num_sales // config.num_orders

        if i < config.num_sales % config.num_orders:
            num_lines += 1

        category_weights = {
            "Electronics": 4,
            "Furniture": 1,
            "Clothing": 3,
            "Accessories": 2
        }

        product_weights = [
            category_weights[p["category"]]
            for p in products
        ]

        for product in random.choices(
            products, weights=product_weights, k=num_lines
        ):

            unit_price = round(
                product["unit_cost_mad"] * random.uniform(1.1, 1.6),
                2
            )
            # Deterministic clearance scenario: below-cost products in all four categories.
            # Keep the random draw above so other generated values stay reproducible.
            if product["product_id"] in config.clearance_product_ids:
                unit_price = round(product["unit_cost_mad"] * 0.98, 2)

            sales.append({
                "line_id": f"L{len(sales) + 1:06d}",
                "order_id": order_id,
                "order_date": order_date.isoformat(),
                "product_id": product["product_id"],
                "customer_id": customer_id,
                "store_id": store_id,
                "quantity": random.randint(1, 5),
                "unit_price_mad": unit_price,
                "discount_rate": random.choice([0, 0, 0.05, 0.10, 0.20]),
                "status": status
            })

    df = pd.DataFrame(sales)

    df.to_csv(config.clean_dir / "sales.csv", index=False)

    print(f"{len(df)} sales lines generated successfully.")
    print(f"{df['order_id'].nunique()} distinct orders generated.")

def generate_dirty_data():
    random.seed(config.seed)

    df = pd.read_csv(config.clean_dir / "sales.csv")

    manifest = {}

    # Select different rows for each anomaly
    indices = random.sample(list(df.index), 350)

    # 1. Missing dates
    df.loc[indices[0:50], "order_date"] = None
    manifest["missing_dates"] = 50

    # 2. Invalid quantities
    df.loc[indices[50:100], "quantity"] = -1
    manifest["invalid_quantities"] = 50

    # 3. Unknown products
    df.loc[indices[100:150], "product_id"] = "P999"
    manifest["unknown_products"] = 50

    # 4. Unknown customers
    df.loc[indices[150:200], "customer_id"] = "C9999"
    manifest["unknown_customers"] = 50

    # 5. Unknown stores
    df.loc[indices[200:250], "store_id"] = "S999"
    manifest["unknown_stores"] = 50

    # 6. Invalid discounts
    df.loc[indices[250:300], "discount_rate"] = 1.5
    manifest["invalid_discounts"] = 50

    # 7. Conflicting IDs
    conflicts = df.loc[indices[300:350]].copy()
    conflicts["quantity"] += 10
    manifest["conflicting_ids"] = 50

    # 8. Exact duplicates
    valid_indices = df.index.difference(indices)
    duplicates = df.loc[
        random.sample(list(valid_indices), 100)
    ].copy()

    manifest["exact_duplicates"] = 100

    # Combine all records
    df = pd.concat(
        [df, conflicts, duplicates],
        ignore_index=True
    )

    config.dirty_dir.mkdir(parents=True, exist_ok=True)

    df.to_csv(config.dirty_dir / "sales.csv", index=False)

    # Save anomaly manifest
    with open(
        config.dirty_dir / "anomaly_manifest.json", "w"
    ) as file:
        json.dump(manifest, file, indent=4)

    print(f"{len(df)} dirty sales lines generated.")
    print("Anomaly manifest generated successfully.")


if __name__ == "__main__":
    import argparse
    from dataclasses import replace
    from pathlib import Path
    parser = argparse.ArgumentParser(description="Generate reproducible synthetic retail sources")
    parser.add_argument("--output", type=Path, default=config.source_dir,
                        help="Source root containing clean/ and dirty/")
    parser.add_argument("--legacy-pricing", action="store_true",
                        help="Reproduce the original dataset without designated clearance products")
    args = parser.parse_args()
    config = replace(config, source_dir=args.output.resolve(),
                     clean_dir=args.output.resolve() / "clean",
                     dirty_dir=args.output.resolve() / "dirty",
                     clearance_product_ids=() if args.legacy_pricing else config.clearance_product_ids)
    generate_stores()
    generate_products()
    generate_customers()
    generate_sales()
    generate_dirty_data()
    (config.source_dir / "generation_config.json").write_text(json.dumps({
        "seed": config.seed, "clearance_product_ids": config.clearance_product_ids,
        "clearance_price_cost_ratio": 0.98, "start_date": config.start_date,
        "end_date": config.end_date,
    }, indent=2), encoding="utf-8")
