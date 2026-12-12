"""Inject timeline.json into index.html as render.html."""

import json
from pathlib import Path

HERE = Path(__file__).parent
timeline = json.loads((HERE / "timeline.json").read_text())
html = (HERE / "index.html").read_text().replace("/*TIMELINE*/null", json.dumps(timeline))
(HERE / "render.html").write_text(html)
print("total", timeline["total"])
