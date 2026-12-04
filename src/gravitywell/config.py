"""Load the Pi-holes saved on this computer.

A primary Pi-hole, and optionally a secondary, are saved in
`$XDG_CONFIG_HOME/gravitywell`, else `~/.config/gravitywell`:

    config.toml     each Pi-hole's URL and certificate check, in a section
    primary.env     PIHOLE_PASSWORD='...'
    secondary.env   only with a secondary

`config.toml` has a section per Pi-hole, with both keys. `verify` is `true`,
`false`, or a CA file to check the certificate against, relative to the folder:

    [primary]
    url = "https://pi.hole"
    verify = "ca.pem"

    [secondary]
    url = "http://pi-2.lan"
    verify = true

Example:
    from gravitywell import PiHole, PiHoleAuth
    from gravitywell.config import load_config

    config = load_config("secondary")
    auth = PiHoleAuth(config.password)
    with PiHole(config.url, auth=auth, verify=config.verify) as api:
        print(api.dns.blocking().blocking)

`load_pi_holes()` loads both at once, as a `PiHolesConfig`, whose `secondary`
is `None` when none is saved.
"""

from gravitywell._config import PiHoleConfig, PiHoleName, PiHolesConfig, load_config, load_pi_holes

__all__ = ["PiHoleConfig", "PiHoleName", "PiHolesConfig", "load_config", "load_pi_holes"]
