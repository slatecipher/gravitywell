from gravitywell import PiHole, PiHoleAuth, replicate
from gravitywell.config import load_config

configs = load_config()
if configs.secondary is None:
    raise SystemExit("Save a secondary Pi-hole with `gravitywell setup` first.")
primary_config, secondary_config = configs.primary, configs.secondary

with (
    PiHole(
        primary_config.url, auth=PiHoleAuth(primary_config.password), verify=primary_config.verify
    ) as primary,
    PiHole(
        secondary_config.url,
        auth=PiHoleAuth(secondary_config.password),
        verify=secondary_config.verify,
    ) as secondary,
):
    report = replicate(primary, secondary)

print("Restored:", ", ".join(report.tables))
print("Changed:", ", ".join(report.changed) or "nothing")
print("Skipped:", ", ".join(report.skipped) or "nothing")
