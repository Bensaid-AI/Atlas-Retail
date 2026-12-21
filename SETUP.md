# Atlas Retail — Setup Guide

## 1. Clone the project

Open CMD. Replace `<repository-url>` with the Git repository URL.

```cmd
git clone <repository-url>
cd Atlas-Retail
```

If you already have the project, open CMD in its folder.

## 2. Set up Python

Use Python 3.12 or 3.11.

```cmd
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
python -m pip install -r requirements.txt
python -m pip install -e .
```

If you have Python 3.11, use `py -3.11` instead of `py -3.12`.

## 3. Generate the data

```cmd
python scripts/generate_data.py
```

## 4. Start the local API

```cmd
python scripts/serve_api.py
```

Keep this terminal open.

## 5. Run data extraction

Open a second CMD terminal in the project folder.

```cmd
.venv\Scripts\activate.bat
python scripts/run_extraction.py
```

Expected output:

```text
sales: 50150 rows extracted.
products: 100 rows extracted.
customers: 1000 rows extracted.
stores: 8 rows extracted.
```

The extracted files are in `data/raw/<run_id>/`.

## 6. Run the tests

Keep the API running.

```cmd
python -m pytest tests/test_extract.py -v
```

Expected result: `7 passed`.

## 7. Run  the Streamlit dashboard: 

.\.venv\Scripts\streamlit.exe run dashboard/app.py