"""One-shot test companion sharing only the isolated gateway's loopback."""
import asyncio
import unittest

from tests.gateway_smoke import main


if __name__ == "__main__":
    suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
    if not suite.countTestCases() or not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
        raise SystemExit(1)
    asyncio.run(asyncio.wait_for(main(), timeout=60))
    print("PASS - isolated gateway received mock play and stop commands", flush=True)
