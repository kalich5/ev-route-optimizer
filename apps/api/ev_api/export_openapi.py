"""Write the OpenAPI schema for the web client: python -m ev_api.export_openapi <path>."""

import json
import sys
from pathlib import Path

from ev_api.main import app

if __name__ == "__main__":
    schema = json.dumps(app.openapi(), indent=2, ensure_ascii=False) + "\n"
    Path(sys.argv[1]).write_text(schema, encoding="utf-8", newline="\n")
