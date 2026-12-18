# Atlas Retail BI — Warehouse Data Dictionary

Analytical warehouse implemented in **DuckDB** using a **Star Schema**.
All monetary values are in **MAD** (Moroccan Dirham).
The grain of `fact_sales` is **one valid completed order line** (cancelled and rejected lines are excluded).

## Tables Overview

| Table | Role | Primary Key | Description |
| :--- | :--- | :--- | :--- |
| `dim_date` | Dimension | `date_id` | Continuous daily calendar covering the entire dataset period |
| `dim_product` | Dimension | `product_id` | Product catalog and constant unit cost |
| `dim_customer` | Dimension | `customer_id` | Customer attributes and city of residence |
| `dim_store` | Dimension | `store_id` | Store branch details, city, and region |
| `fact_sales` | Fact | `line_id` | Valid completed order lines with precomputed financials |

## `dim_date`

| Column | Type | Constraint | Description |
| :--- | :--- | :--- | :--- |
| `date_id` | `INT32` | **PK**, NOT NULL | Integer surrogate key (`YYYYMMDD`) |
| `date` | `DATE` | NOT NULL | Calendar date |
| `year` | `INT16` | NOT NULL | Calendar year |
| `quarter` | `INT8` | NOT NULL | Quarter (`1`–`4`) |
| `month` | `INT8` | NOT NULL | Month (`1`–`12`) |
| `day` | `INT8` | NOT NULL | Day of month (`1`–`31`) |
| `weekday` | `VARCHAR` | NOT NULL | Full weekday name |

## `dim_product`

| Column | Type | Constraint | Description |
| :--- | :--- | :--- | :--- |
| `product_id` | `VARCHAR` | **PK**, NOT NULL | Unique product identifier |
| `product_name` | `VARCHAR` | NOT NULL | Product name |
| `category` | `VARCHAR` | NOT NULL | Standardized product category |
| `unit_cost_mad` | `DOUBLE` | NOT NULL, >= 0 | Constant unit cost in MAD |

## `dim_customer`

| Column | Type | Constraint | Description |
| :--- | :--- | :--- | :--- |
| `customer_id` | `VARCHAR` | **PK**, NOT NULL | Unique synthetic customer identifier |
| `customer_name` | `VARCHAR` | NOT NULL | Synthetic customer name |
| `segment` | `VARCHAR` | NOT NULL | Customer segment |
| `city` | `VARCHAR` | NOT NULL | Customer city of residence |

## `dim_store`

| Column | Type | Constraint | Description |
| :--- | :--- | :--- | :--- |
| `store_id` | `VARCHAR` | **PK**, NOT NULL | Unique store identifier |
| `store_name` | `VARCHAR` | NOT NULL | Branch name |
| `city` | `VARCHAR` | NOT NULL | Store city (distinct from customer residence city) |
| `region` | `VARCHAR` | NOT NULL | Administrative region |

## `fact_sales`

| Column | Type | Constraint | Description |
| :--- | :--- | :--- | :--- |
| `line_id` | `VARCHAR` | **PK**, NOT NULL | Unique order line identifier |
| `order_id` | `VARCHAR` | NOT NULL | Order identifier (shared by lines in the same order) |
| `date_id` | `INT32` | **FK** -> `dim_date.date_id` | Order date key (`YYYYMMDD`) |
| `product_id` | `VARCHAR` | **FK** -> `dim_product.product_id` | Product sold |
| `customer_id` | `VARCHAR` | **FK** -> `dim_customer.customer_id` | Purchasing customer |
| `store_id` | `VARCHAR` | **FK** -> `dim_store.store_id` | Store where the sale occurred |
| `quantity` | `INT64` | NOT NULL, > 0 | Units sold |
| `unit_price_mad` | `DOUBLE` | NOT NULL, >= 0 | Unit selling price in MAD |
| `discount_rate` | `DOUBLE` | NOT NULL, 0–1 | Discount fraction applied to the line |
| `unit_cost_mad` | `DOUBLE` | NOT NULL, >= 0 | Unit cost at transaction time |
| `net_revenue` | `DOUBLE` | NOT NULL | `round(quantity * unit_price_mad * (1 - discount_rate), 2)` |
| `cost` | `DOUBLE` | NOT NULL | `round(quantity * unit_cost_mad, 2)` |
| `gross_profit` | `DOUBLE` | NOT NULL | `net_revenue - cost` |