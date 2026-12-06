import os

from clientx.tools import list_tools
from gravitywell import PiHole, PiHoleAuth

# Creating a client doesn't connect: the tools log in on their first call.
api = PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"]))

tools = [tool for tool in list_tools(api) if tool.read_only]
for tool in tools:
    print(f"{tool.name}: {tool.description.splitlines()[0]}")
# insights_explain_domain: Explain what the Pi-hole does with a domain, and why, in one call.
# insights_explain_client: Explain who a client is, which groups it's in, and what it asked for.
# insights_check_health: Check the Pi-hole's health in one call, and list what's wrong.
# ...
