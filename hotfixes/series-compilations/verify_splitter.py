"""Verify the appliance splitter before enabling non-keyframe publication."""
import hashlib
import json
from pathlib import Path
import os
import subprocess
import sys
import tempfile
import time


def main():
    if sys.platform != "linux":
        raise SystemExit("Run the verifier on the Linux PCGA appliance.")
    sources = Path(__file__).resolve().parent
    module = Path("/usr/local/sbin/smart_split.py")
    if module.read_text() != (sources / module.name).read_text():
        raise ValueError("The installed splitter differs from the test source.")
    content = module.read_bytes()
    subprocess.run([sys.executable, "-B", str(sources / "test_smart_split.py")],
                   check=True, timeout=300)
    if module.read_bytes() != content:
        raise ValueError("The installed splitter changed during verification.")
    marker = Path("/var/lib/pcga-dialogue/smart-split-verified.json")
    marker.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=marker.parent, delete=False) as out:
        pending = Path(out.name)
        try:
            json.dump({"sha256": hashlib.sha256(content).hexdigest(), "verified": time.time()}, out)
            out.flush()
            os.fchmod(out.fileno(), 0o644)
            os.fsync(out.fileno())
            os.replace(pending, marker)
        finally:
            pending.unlink(missing_ok=True)
    print("Installed exact-frame splitter verified.")


if __name__ == "__main__":
    main()
