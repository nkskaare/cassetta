"""Run a command-line tool without blocking."""
from __future__ import annotations

import asyncio


async def run(*command: str, timeout: float = 10) -> tuple[int, str]:
    """Returns (exit code, output). A missing tool gives 127, a timeout 124."""
    try:
        process = await asyncio.create_subprocess_exec(
            *command, stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    except FileNotFoundError:
        return 127, f"{command[0]} is not installed"
    try:
        out, _ = await asyncio.wait_for(process.communicate(), timeout)
    except TimeoutError:
        process.kill()
        await process.wait()
        return 124, "timed out"
    except asyncio.CancelledError:
        if process.returncode is None:
            process.kill()  # or it could still act after we moved on
            await process.wait()
        raise
    return process.returncode or 0, out.decode(errors="replace")
