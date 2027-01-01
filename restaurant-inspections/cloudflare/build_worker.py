"""Generate a single deployable script for Cloudflare dashboard Edit code."""
import json
from pathlib import Path
root=Path(__file__).resolve().parent
page=(root/'upload-page.html').read_text(encoding='utf-8')
worker=(root/'worker-template.mjs').read_text(encoding='utf-8')
(root/'worker.js').write_text('const PAGE = '+json.dumps(page,ensure_ascii=True)+';\n'+worker,encoding='utf-8')
