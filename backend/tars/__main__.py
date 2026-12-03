"""Run the TARS core:  ``python -m tars``  (from the backend/ folder)."""
import logging
import os

import uvicorn


def main() -> None:
    logging.basicConfig(level=os.getenv("TARS_LOG", "INFO"),
                        format="%(asctime)s %(levelname).1s %(name)s: %(message)s", datefmt="%H:%M:%S")
    logging.getLogger("httpx").setLevel(logging.WARNING)   # hide the 5-second health-check lines
    from .config import Env
    env = Env()
    if env.host not in ("127.0.0.1", "localhost", "::1"):
        logging.getLogger("tars").warning("Binding to %s exposes TARS on your network!", env.host)
    uvicorn.run("tars.server:app", host=env.host, port=env.port, log_level="warning", ws_ping_interval=20)


if __name__ == "__main__":
    main()
