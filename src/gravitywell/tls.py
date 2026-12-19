"""Trust a Pi-hole's own HTTPS certificate, without turning the check off.

A Pi-hole serves a certificate it signed itself, for `pi.hole`, which Python
refuses. Pin its public key instead, with the pin `gravitywell trust HOST`
prints, and pass the context as `verify=`:

Example:
    import os

    from gravitywell import PiHole, PiHoleAuth
    from gravitywell.tls import pihole_key

    auth = PiHoleAuth(os.environ["PIHOLE_PASSWORD"])
    verify = pihole_key(os.environ["PIHOLE_KEY_PIN"])
    with PiHole("https://192.168.1.2", auth=auth, verify=verify) as api:
        print(api.dns.blocking().blocking)

A Pi-hole renews the certificate it makes itself every 45 days by default,
with a new key, which a pin then refuses: `pihole_key` explains how to keep
one key.
"""

from gravitywell._tls import key_pin, pihole_certificate, pihole_key

__all__ = ["key_pin", "pihole_certificate", "pihole_key"]
