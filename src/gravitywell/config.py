"""Load the Pi-holes saved on this computer.

A primary Pi-hole, and optionally a secondary, are saved in
`$GRAVITYWELL_CONFIG_DIR`, else `$XDG_CONFIG_HOME/gravitywell`, else
`~/.config/gravitywell`, unless a call names its own `directory=`:

    config.toml        each Pi-hole's URL and certificate check, in a section
    credentials.toml   each Pi-hole's password, in a section of the same name

`config.toml` has a section per Pi-hole, with both keys. `verify` is `true`,
`false`, or a CA file to check the certificate against, relative to the folder:

    [primary]
    url = "https://pi.hole"
    verify = "ca.pem"

    [secondary]
    url = "http://pi-2.lan"
    verify = true

`credentials.toml` holds the passwords, readable only by you:

    [primary]
    password = "..."

    [secondary]
    password = "..."

Example:
    from gravitywell import PiHole, PiHoleAuth
    from gravitywell.config import load_config

    config = load_config().primary
    auth = PiHoleAuth(config.password)
    with PiHole(config.url, auth=auth, verify=config.verify) as api:
        print(api.dns.blocking().blocking)

`load_config()` returns a `PiHoleConfigs`, whose `secondary` is `None` when
none is saved. Iterating over it yields each saved Pi-hole.
"""

from gravitywell._config import PiHoleConfig, PiHoleConfigs, PiHoleName, load_config

__all__ = ["PiHoleConfig", "PiHoleName", "PiHoleConfigs", "load_config"]
