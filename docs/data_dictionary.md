# Atlas Retail — Data Dictionary

## 1. Sales — sales.csv

| Column | Type | Constraint | Description |
|---|---|---|---|
| line_id | String | Primary key | Unique sales line identifier |
| order_id | String | Not null | Order identifier |
| order_date | Date | YYYY-MM-DD | Order date |
| product_id | String | Foreign key | Product identifier |
| customer_id | String | Foreign key | Customer identifier |
| store_id | String | Foreign key | Store identifier |
| quantity | Integer | > 0 | Quantity purchased |
| unit_price_mad | Float | >= 0 | Unit selling price in MAD |
| discount_rate | Float | Between 0 and 1 | Discount applied |
| status | String | completed or cancelled | Order status |

## 2. Products — products.xlsx

| Column | Type | Constraint | Description |
|---|---|---|---|
| product_id | String | Primary key | Product identifier |
| product_name | String | Not null | Product name |
| category | String | Not null | Product category |
| unit_cost_mad | Float | >= 0 | Unit purchase cost in MAD |

## 3. Customers — customers.sqlite

Table: customers

| Column | Type | Constraint | Description |
|---|---|---|---|
| customer_id | String | Primary key | Customer identifier |
| customer_name | String | Not null | Synthetic customer name |
| segment | String | Regular, Premium or VIP | Customer segment |
| city | String | Not null | Customer residence |

## 4. Stores — stores.json

Endpoint: http://localhost:8000/stores.json

| Column | Type | Constraint | Description |
|---|---|---|---|
| store_id | String | Primary key | Store identifier |
| store_name | String | Not null | Store name |
| city | String | Not null | Store location |
| region | String | Not null | Administrative region |

## 5. Relationships

- sales.product_id → products.product_id
- sales.customer_id → customers.customer_id
- sales.store_id → stores.store_id

## 6. Business rules

- All monetary amounts are expressed in MAD.
- All lines belonging to an order share the same customer, date, store and status.
- Product costs are constant throughout the dataset period.
- Cancelled orders are valid operational records but must be excluded from analytical calculations.
- The clean dataset respects the logical constraints.
- The dirty dataset intentionally violates certain constraints to test data quality.