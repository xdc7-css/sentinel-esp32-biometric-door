#!/usr/bin/env python3
"""
==============================================================================
PROJECT: AUTHORIZED VOICE-CONTROLLED SMART DOOR SYSTEM
ENTRY POINT: run_web.py
ARCHITECTURE: FastAPI Backend + React 19 / TypeScript Web Interface
==============================================================================
"""

import argparse
import logging
import os
import sys
import webbrowser
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
os.environ["PYTHONPATH"] = str(PROJECT_ROOT) + os.pathsep + os.environ.get("PYTHONPATH", "")

def main():
    parser = argparse.ArgumentParser(description="Authorized Voice-Controlled Smart Door System — Web Server")
    parser.add_argument("--host", type=str, default="0.0.0.0", help="Host binding address (default: 0.0.0.0 for LAN access)")
    parser.add_argument("--port", type=int, default=8000, help="HTTP server port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    parser.add_argument("--no-browser", action="store_true", help="Do not automatically launch web browser")
    args = parser.parse_args()

    print("==================================================================")
    print("AUTHORIZED VOICE-CONTROLLED SMART DOOR SYSTEM — WEB PLATFORM")
    print(f"Host: {args.host} | Port: {args.port}")
    print(f"Web Interface: http://localhost:{args.port}/")
    print("==================================================================")

    # Automatically open default browser after a brief delay
    if not args.no_browser:
        def open_browser():
            import time
            time.sleep(1.2)
            webbrowser.open(f"http://localhost:{args.port}/")
        import threading
        threading.Thread(target=open_browser, daemon=True).start()

    import uvicorn
    uvicorn.run(
        "backend.app.main:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        app_dir=str(PROJECT_ROOT),
        log_level="info"
    )

if __name__ == "__main__":
    main()
