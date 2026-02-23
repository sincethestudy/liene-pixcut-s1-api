#!/usr/bin/env python3
"""
Slack Print Bot for Liene PixCut S1.

Keeps the printer awake via periodic Bluetooth status pings and accepts
print jobs via Slack @mentions.

Environment variables:
  SLACK_BOT_TOKEN      xoxb-... Bot User OAuth Token (required)
  SLACK_APP_TOKEN      xapp-... App-Level Token for Socket Mode (required)
  PRINTER_ADDR         Bluetooth address (default: F0-13-C1-68-03-73)
  KEEPALIVE_INTERVAL   Seconds between keep-alive pings (default: 60)
  DEFAULT_COPIES       Default number of stacked copies (default: 3)
"""

import os
import sys
import re
import logging
import subprocess
import tempfile
import time
import threading
from pathlib import Path

from slack_bolt import App
from slack_bolt.adapter.socket_mode import SocketModeHandler

# ── Load .env file ──

_env_path = Path(__file__).resolve().parent / ".env"
if _env_path.exists():
    with open(_env_path) as _f:
        for _line in _f:
            _line = _line.strip()
            if _line and not _line.startswith("#") and "=" in _line:
                _key, _, _val = _line.partition("=")
                os.environ.setdefault(_key.strip(), _val.strip())

# ── Configuration ──

SLACK_BOT_TOKEN = os.environ.get("SLACK_BOT_TOKEN", "")
SLACK_APP_TOKEN = os.environ.get("SLACK_APP_TOKEN", "")
PRINTER_ADDR = os.environ.get("PRINTER_ADDR", "F0-13-C1-68-03-73")
KEEPALIVE_INTERVAL = int(os.environ.get("KEEPALIVE_INTERVAL", "60"))
DEFAULT_COPIES = int(os.environ.get("DEFAULT_COPIES", "3"))

SCRIPT_DIR = Path(__file__).resolve().parent
LIENE_PRINT = SCRIPT_DIR / "liene_print"
STACK_PHOTOS = SCRIPT_DIR / "stack_photos.py"

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
)
log = logging.getLogger("print_bot")

# ── Printer lock ──
# Ensures keep-alive and print jobs never hit the printer simultaneously.

printer_lock = threading.Lock()

# ── Keep-alive thread ──


def ping_printer():
    """Try to reach the printer. Returns True if successful."""
    try:
        result = subprocess.run(
            [str(LIENE_PRINT), "--status", "--addr", PRINTER_ADDR],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode == 0:
            log.info("Printer: %s", result.stdout.strip())
            return True
        else:
            log.warning(
                "Printer: exit %d — %s",
                result.returncode,
                result.stderr.strip() or result.stdout.strip(),
            )
            return False
    except subprocess.TimeoutExpired:
        log.warning("Printer: timed out (may be off)")
        return False


printer_connected = threading.Event()


def keepalive_loop():
    """Continuously try to reach the printer, then keep it awake."""
    # Phase 1: retry until the printer is reachable
    while not printer_connected.is_set():
        log.info("Waiting for printer at %s...", PRINTER_ADDR)
        with printer_lock:
            if ping_printer():
                printer_connected.set()
                log.info("Printer connected!")
                break
        time.sleep(10)

    # Phase 2: keep it awake forever
    while True:
        time.sleep(KEEPALIVE_INTERVAL)
        try:
            with printer_lock:
                if not ping_printer():
                    # Lost contact — go back to retry mode
                    printer_connected.clear()
                    log.warning("Printer lost, retrying...")
                    while not printer_connected.is_set():
                        time.sleep(10)
                        if ping_printer():
                            printer_connected.set()
                            log.info("Printer reconnected!")
                            break
        except Exception:
            log.exception("Keep-alive: unexpected error (continuing)")


# ── Message parsing ──


def parse_message(text: str) -> dict:
    """Parse copies count and cut preference from a Slack message.

    Examples:
      "@bot"                -> {"copies": 3, "cut": True}
      "@bot copies:5"       -> {"copies": 5, "cut": True}
      "@bot nocut"          -> {"copies": 3, "cut": False}
      "@bot copies:2 nocut" -> {"copies": 2, "cut": False}
    """
    copies = DEFAULT_COPIES
    cut = True

    m = re.search(r"copies\s*:\s*(\d+)", text, re.IGNORECASE)
    if m:
        copies = max(1, min(int(m.group(1)), 10))

    if re.search(r"\bnocut\b", text, re.IGNORECASE):
        cut = False

    return {"copies": copies, "cut": cut}


# ── Image download ──


def download_slack_image(url_private: str, dest_path: str):
    """Download a Slack file using url_private + auth header."""
    import urllib.request

    req = urllib.request.Request(url_private)
    req.add_header("Authorization", f"Bearer {SLACK_BOT_TOKEN}")
    with urllib.request.urlopen(req) as resp, open(dest_path, "wb") as out:
        out.write(resp.read())


# ── Print job ──


def execute_print_job(image_path: str, copies: int, cut: bool) -> str:
    """Stack copies via stack_photos.py, then print via liene_print.

    Returns a human-readable status message.
    """
    image_path = Path(image_path)
    work_dir = image_path.parent

    stacked_path = work_dir / f"{image_path.stem}_x{copies}.jpg"
    plt_path = work_dir / f"{image_path.stem}_x{copies}.plt"

    # Stack copies + generate PLT
    log.info("Stacking %d copies of %s...", copies, image_path.name)
    result = subprocess.run(
        [
            sys.executable,
            str(STACK_PHOTOS),
            str(image_path),
            str(copies),
            "--output",
            str(stacked_path),
            "--plt",
            str(plt_path),
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if result.returncode != 0:
        return f"Failed to stack images: {result.stderr}"
    log.info("stack_photos: %s", result.stdout.strip())

    # Print (and optionally cut)
    cmd = [str(LIENE_PRINT), str(stacked_path), "--addr", PRINTER_ADDR]
    if cut:
        cmd += ["--cut", str(plt_path)]

    log.info("Sending to printer: %s", " ".join(cmd))
    result = subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=300,
    )
    if result.returncode != 0:
        return f"Print failed (exit {result.returncode}): {result.stderr}\n{result.stdout}"

    log.info("Printer output:\n%s", result.stdout)
    mode = "with cut" if cut else "no cut"
    return f"Printed {copies} {'copy' if copies == 1 else 'copies'} ({mode})."


# ── Slack app ──

app = App(token=SLACK_BOT_TOKEN)


@app.event("message")
def handle_message(event):
    """Ignore regular messages — we only care about app_mention."""
    pass


@app.event("app_mention")
def handle_mention(event, say, client):
    """Handle @bot mentions — download attached image and print it."""
    channel = event["channel"]
    thread_ts = event.get("thread_ts", event["ts"])
    user = event.get("user", "someone")
    text = event.get("text", "")

    opts = parse_message(text)

    # Find image attachments
    files = event.get("files", [])
    image_files = [f for f in files if f.get("mimetype", "").startswith("image/")]

    if not image_files:
        say(
            text=(
                f"Hey <@{user}>, attach an image to print! "
                f"Options: `copies:N` (default {DEFAULT_COPIES}), `nocut`"
            ),
            thread_ts=thread_ts,
        )
        return

    file_info = image_files[0]
    file_name = file_info.get("name", "image.jpg")

    mode = "with cut" if opts["cut"] else "no cut"
    say(
        text=f"Printing `{file_name}` — {opts['copies']} {'copy' if opts['copies'] == 1 else 'copies'}, {mode}. Hang tight...",
        thread_ts=thread_ts,
    )

    try:
        client.reactions_add(channel=channel, name="printer", timestamp=event["ts"])
    except Exception:
        pass

    try:
        with tempfile.TemporaryDirectory(prefix="liene_") as tmpdir:
            ext = Path(file_name).suffix or ".jpg"
            local_path = os.path.join(tmpdir, f"input{ext}")

            log.info("Downloading %s...", file_name)
            download_slack_image(file_info["url_private"], local_path)
            log.info("Downloaded %s (%d bytes)", file_name, os.path.getsize(local_path))

            with printer_lock:
                result_msg = execute_print_job(local_path, opts["copies"], opts["cut"])

        say(text=f"<@{user}> {result_msg}", thread_ts=thread_ts)
        try:
            client.reactions_add(
                channel=channel, name="white_check_mark", timestamp=event["ts"]
            )
        except Exception:
            pass

    except Exception as exc:
        log.exception("Print job failed")
        say(text=f"<@{user}> Print failed: {exc}", thread_ts=thread_ts)
        try:
            client.reactions_add(channel=channel, name="x", timestamp=event["ts"])
        except Exception:
            pass


# ── Entry point ──


def main():
    if not SLACK_BOT_TOKEN or not SLACK_APP_TOKEN:
        print("Error: SLACK_BOT_TOKEN and SLACK_APP_TOKEN environment variables are required.")
        print("")
        print("  export SLACK_BOT_TOKEN='xoxb-...'")
        print("  export SLACK_APP_TOKEN='xapp-...'")
        sys.exit(1)

    if not LIENE_PRINT.exists():
        print(f"Error: liene_print binary not found at {LIENE_PRINT}")
        print("Run: bash build.sh")
        sys.exit(1)

    # Start keep-alive thread
    t = threading.Thread(target=keepalive_loop, daemon=True, name="keepalive")
    t.start()
    log.info(
        "Keep-alive started (interval: %ds, addr: %s)", KEEPALIVE_INTERVAL, PRINTER_ADDR
    )

    # Start Slack bot (blocks forever)
    log.info("Starting Slack bot in Socket Mode...")
    handler = SocketModeHandler(app, SLACK_APP_TOKEN)
    handler.start()


if __name__ == "__main__":
    main()
