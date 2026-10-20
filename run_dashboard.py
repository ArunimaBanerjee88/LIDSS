"""EY LIDSS Enterprise Web Dashboard Launcher.

Starts the production-ready FastAPI web server on http://localhost:8000 and opens the dashboard in the browser.
Supports --go-live for LAN / multi-device network hosting.
"""

import sys
import os
import socket
import webbrowser
import uvicorn
from pathlib import Path

# Ensure project root in sys.path
PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.database import init_db


def get_lan_ip():
    """Get machine's LAN IP address for network hosting."""
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        return "127.0.0.1"


def main():
    go_live = "--go-live" in sys.argv or os.getenv("LIDSS_GO_LIVE", "false").lower() == "true"
    os.environ["LIDSS_GO_LIVE"] = "true"

    print("=" * 75)
    print(" EY LIDSS ENTERPRISE WEB DASHBOARD (v3.0)")
    print("    Location Intelligence Decision Support System")
    print("=" * 75)
    print("[*] Initializing Database, YAML Metadata & Master Metadata...")
    init_db(force_reload=False)

    lan_ip = get_lan_ip()
    port = 8000
    host = "0.0.0.0"

    local_url = f"http://localhost:{port}"
    lan_url = f"http://{lan_ip}:{port}"

    print(f"[*] Server Status:  🟢 GO-LIVE ACTIVE")
    print(f"[*] Local Access:   {local_url}")
    print(f"[*] Network Access: {lan_url}  (Share with colleagues on same network)")
    print("[*] Press CTRL+C to stop the server.")
    print("=" * 75)

    try:
        webbrowser.open(local_url)
    except Exception:
        pass

    uvicorn.run("src.server:app", host=host, port=port, log_level="info", reload=False)


if __name__ == "__main__":
    main()
