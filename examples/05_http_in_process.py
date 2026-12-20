"""Call the OpenAI-compatible endpoint of a THROVEX app without opening a network port.

Run it:  python examples/05_http_in_process.py
"""

import asyncio
import tempfile

import httpx

from throvex.config import config_from_dict
from throvex.runtime import build_runtime


async def main() -> None:
    with tempfile.TemporaryDirectory() as out:
        config = config_from_dict(
            {
                "backend": {"name": "fake", "options": {"slots": 2}},
                "scheduler": {"name": "priority"},
                "run": {"output_dir": out},
            }
        )
        runtime = build_runtime(config)
        await runtime.start()  # under uvicorn the app's startup hook does this for you
        try:
            transport = httpx.ASGITransport(app=runtime.app)
            async with httpx.AsyncClient(transport=transport, base_url="http://thx") as client:
                response = await client.post(
                    "/v1/chat/completions",
                    json={
                        "model": "x",
                        "messages": [{"role": "user", "content": "hi"}],
                        "max_tokens": 3,
                    },
                    headers={"X-Throvex-Priority": "1"},
                )
            print(response.status_code, response.headers["x-request-id"][:4] + "...")
            print(response.json()["choices"][0]["message"]["content"])
            print("trace written:", runtime.trace_path.exists())
        finally:
            await runtime.stop()


if __name__ == "__main__":
    asyncio.run(main())
