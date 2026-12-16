from http.server import HTTPServer, SimpleHTTPRequestHandler
from functools import partial

from retail_bi.config import config


if __name__ == "__main__":
    handler = partial(
        SimpleHTTPRequestHandler,
        directory=str(config.clean_dir)
    )

    server = HTTPServer(("127.0.0.1", 8000), handler)

    print("API running at http://127.0.0.1:8000/stores.json")

    server.serve_forever()