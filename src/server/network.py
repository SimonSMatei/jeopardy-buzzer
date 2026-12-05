"""Find the addresses other devices can use to reach this computer.

Nothing here is hard-coded: the addresses are looked up every time the server starts,
so the app works on any laptop and any network.
"""

import ipaddress
import socket


def get_local_ips() -> list[str]:
    """All of this computer's local network addresses, most likely one first.

    A laptop can have several (Wi-Fi, Ethernet, a phone hotspot, virtual adapters from
    tools like VirtualBox), and only the one on the same network as the phones works.
    Returns an empty list if the computer isn't connected to any network.
    """
    ips: list[str] = []

    # Most likely: the connection Windows would use to reach another network.
    # Connecting a UDP socket sends no data; it only makes Windows pick the network
    # connection it would use, so this works even without internet. The address is
    # just a placeholder that no real device needs to have.
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ips.append(s.getsockname()[0])
    except OSError:
        pass  # no network connection with a route out

    # Then every other IPv4 address this computer has.
    try:
        infos = socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
        ips += [info[4][0] for info in infos]
    except OSError:
        pass

    # Drop addresses phones can't use, and duplicates (keeping the order).
    usable = []
    for ip in ips:
        addr = ipaddress.ip_address(ip)
        # loopback = 127.x (this computer only); link-local = 169.254.x (an adapter
        # that didn't get a real address from the network)
        if not addr.is_loopback and not addr.is_link_local and ip not in usable:
            usable.append(ip)
    return usable


if __name__ == "__main__":
    print(get_local_ips())
