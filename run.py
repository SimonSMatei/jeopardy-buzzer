"""Start the Jeopardy buzzer server.

Usage:  python run.py
"""

import socket

import uvicorn

PORT = 8000


def get_local_ip() -> str:
    """Find this laptop's IP address on the local network (e.g. 192.168.1.23).

    Connecting a UDP socket sends no data; it only makes Windows pick the network
    interface it would use, so this works even without internet.
    """
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"  # not connected to any network


def main() -> None:
    ip = get_local_ip()
    print()
    print("=" * 50)
    print("  Jeopardy Buzzer is starting")
    print(f"  On this laptop:   http://localhost:{PORT}")
    print(f"  On other devices: http://{ip}:{PORT}")
    print("  Press Ctrl+C to stop.")
    print("=" * 50)
    print()

    # 0.0.0.0 = accept connections from other devices, not just this laptop.
    uvicorn.run("src.server.main:app", host="0.0.0.0", port=PORT)


if __name__ == "__main__":
    main()
