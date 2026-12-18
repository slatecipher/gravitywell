"""Load the Pi-holes saved on this computer.

A primary Pi-hole, and optionally a secondary, are saved in
`$GRAVITYWELL_CONFIG_DIR`, else `$XDG_CONFIG_HOME/gravitywell`, else
`~/.config/gravitywell`, unless a call names its own `directory=`:

    config.toml        each Pi-hole's URL and certificate check, in a section
    credentials.toml   each Pi-hole's password, in a section of the same name

`config.toml` has a section per Pi-hole, with a `url`, and a `verify` or a
`key_pin`. `verify` is `true`, `false`, or a CA file to check the certificate
against, relative to the folder; `key_pin` is the pin of the Pi-hole's key,
which `gravitywell trust HOST` prints, as `gravitywell.tls.pihole_key` takes:

    [primary]
    url = "https://192.168.1.2"
    key_pin = "SPrzwT0c/K2z38GILZ68pcT6cCLeKBXAgvPwhpC61YQ="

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
