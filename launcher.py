from __future__ import annotations

import tempfile
import traceback
from pathlib import Path

if __name__ == "__main__":
    try:
        from pindou.app import main
        raise SystemExit(main())
    except SystemExit:
        raise
    except Exception:
        log = Path(tempfile.gettempdir()) / "pindou_startup_error.log"
        log.write_text(traceback.format_exc(), encoding="utf-8")
        raise
