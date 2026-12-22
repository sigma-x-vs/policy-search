"""Starts the real server as a separate process and talks to it as an assistant would."""

import sys
from pathlib import Path

import anyio
from mcp import Client, StdioServerParameters, stdio_client

ROOT = Path(__file__).resolve().parents[1]


def test_server_over_standard_input_and_output():
    command = StdioServerParameters(
        command=sys.executable,
        args=["-m", "policy_search", "--policies", str(ROOT / "data" / "pdf"), "mcp"],
        env={"PYTHONPATH": str(ROOT / "src")},
        cwd=str(ROOT),
    )

    async def talk():
        with anyio.fail_after(40):
            async with Client(stdio_client(command)) as client:
                tools = (await client.list_tools()).tools
                assert {t.name for t in tools} == {"search_policies", "read_page", "list_policies", "check_quote"}
                assert all(t.annotations.read_only_hint for t in tools)

                async def call(name, **arguments):
                    return await client.call_tool(name, arguments)

                found = (
                    await call(
                        "search_policies",
                        question="gifts for one employee and one supplier in a calendar year",
                        country="India",
                        on="2025-12-31",
                    )
                ).structured_content
                top = found["passages"][0]
                assert top["file"] == "PUR-06_v3.pdf"
                right = await call("check_quote", file=top["file"], page=top["page"], quote="India EUR 25 EUR 30")
                wrong = await call("check_quote", file=top["file"], page=top["page"], quote="India EUR 99 EUR 30")
                assert right.structured_content == {"on_page": True} and wrong.structured_content == {"on_page": False}
                old = (await call("list_policies", on="2024-05-01")).structured_content["policies"]
                assert ("PUR-01", "3.0") in {(p["number"], p["version"]) for p in old}
                missing = await call("read_page", file="../secret.pdf", page=1)
                assert missing.is_error and "no such page" in missing.content[0].text
                assert (await call("search_policies", question="x" * 400)).is_error

    anyio.run(talk)
