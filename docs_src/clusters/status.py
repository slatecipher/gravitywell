import os

from gravitywell import PiHole, PiHoleAuth

with PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"])) as api:
    cluster = api.cluster.status().cluster
    print(f"Led by {cluster.leader}")
    for peer in cluster.peers:
        print(peer.url, "up" if peer.reachable else f"down: {peer.error}", peer.last_seen)
