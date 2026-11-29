"""Batch pre-fetch official PNG logos for all seeded Indian CS/IT recruiters into assets/logos/."""

from __future__ import annotations

import asyncio
import logging

from src.config import load_org_master
from src.thumbnails.logo_fetcher import ASSETS_LOGOS_DIR, fetch_org_logo_data_uri

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger(__name__)


async def main() -> None:
    orgs = load_org_master()
    sem = asyncio.Semaphore(5)
    ok = 0

    async def pull_one(org: dict) -> bool:
        async with sem:
            uri = await fetch_org_logo_data_uri(org["org_name"], org["careers_url"])
            status = "OK" if uri else "MISS"
            logger.info("[%s] %s (%s)", status, org["org_id"], org["org_name"])
            return bool(uri)

    results = await asyncio.gather(*(pull_one(o) for o in orgs))
    ok = sum(1 for r in results if r)
    logger.info("Done! Cached %d/%d organization logos inside %s", ok, len(orgs), ASSETS_LOGOS_DIR)


if __name__ == "__main__":
    asyncio.run(main())
