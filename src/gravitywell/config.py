"""Load your Pi-holes, from the saved files or the environment.

`gravitywell setup` saves any number of them, each with a name, in
`$GRAVITYWELL_CONFIG_DIR`, else `$XDG_CONFIG_HOME/gravitywell`, else
`~/.config/gravitywell`, unless a call names its own `directory=`:

    config.toml        each Pi-hole's URL and certificate check, in a section
    credentials.toml   each Pi-hole's password, in a section of the same name

`config.toml` has a section per Pi-hole, whose heading names it, with a `url`,
and a `verify` or a `key_pin`. `verify` is `true`, `false`, or a CA file to
check the certificate against, relative to the folder; `key_pin` is the pin of
the Pi-hole's key, which `gravitywell trust HOST` prints, as
`gravitywell.tls.pihole_key` takes:

    [upstairs]
    url = "https://192.168.1.2"
    key_pin = "e2TX6BOtt4lpKg72nUFCeZ03r6FZiZGM4rzTTKDlwFI="

    [garage]
    url = "http://pi-2.lan"
    verify = true

`credentials.toml` holds the passwords, readable only by you:

    [upstairs]
    password = "..."

    [garage]
    password = "..."

Example:
    from gravitywell import PiHole, PiHoleAuth
    from gravitywell.config import load_config

    config = load_config()["upstairs"]
    auth = PiHoleAuth(config.password)
    with PiHole(config.url, auth=auth, verify=config.verify) as api:
        print(api.dns.blocking().blocking)

`load_config()` returns a `PiHoleConfigs`, which holds each Pi-hole by its
name. Iterating over it yields each one, in the file's order.

`load_env()` returns the same from environment variables instead: `PIHOLE_URL`
and `PIHOLE_PASSWORD`, and `PIHOLE_SECONDARY_URL` and
`PIHOLE_SECONDARY_PASSWORD` for a secondary. They're named `primary` and
`secondary`.
"""

from gravitywell._config import PiHoleConfig, PiHoleConfigs, load_config, load_env

__all__ = ["PiHoleConfig", "PiHoleConfigs", "load_config", "load_env"]
