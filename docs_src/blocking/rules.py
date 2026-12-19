import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    api.domains.add("deny", "exact", "ads.example.com", comment="Banner ads")
    api.domains.add("deny", "regex", r"(\.|^)tracker\.example$")

    for rule in api.domains.list().domains:
        print(rule.type, rule.kind, rule.domain)
