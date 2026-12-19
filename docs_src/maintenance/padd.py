import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    padd = api.padd.summary()
    print(f"Blocking {padd.blocking}, {padd.queries.percent_blocked:.1f}% of queries blocked")
    print(f"Top blocked: {padd.top_blocked}, CPU at {padd.sensors.cpu_temp}")
