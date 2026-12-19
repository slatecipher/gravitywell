import os

from clientx.tools import list_tools
from gravitywell import PiHole, PiHoleAuth

api = PiHole("http://pi.hole", auth=PiHoleAuth(os.environ["PIHOLE_PASSWORD"]))

areas = {"insights", "stats", "queries"}
tools = [tool for tool in list_tools(api) if tool.read_only and tool.tags[0] in areas]
