from gravitywell import AsyncPiHole, PiHoleAuth
from gravitywell.config import load_config
from gravitywell.mcp import create_server

api, *others = [
    AsyncPiHole(
        config.url, auth=PiHoleAuth(config.password), name=config.name, verify=config.verify
    )
    for config in load_config()
]
server = create_server(api, others=others)

if __name__ == "__main__":
    server.run()
