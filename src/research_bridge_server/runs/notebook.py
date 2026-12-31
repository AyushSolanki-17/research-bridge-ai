"""Generate Colab and Kaggle .ipynb notebooks that record runs safely."""

import json
from collections.abc import Iterable
from typing import Any

from research_bridge_server.runs.exceptions import RunInvalid

# What differs between the two platforms: how to add secrets, and how to read them.
_INTRO = {
    "colab": (
        "# Research Bridge run notebook (Colab)",
        "",
        "1. Open the **Secrets** panel (key icon on the left).",
        "2. Add `RESEARCH_BRIDGE_URL` (public tunnel address, not `localhost`).",
        "3. Add `RESEARCH_BRIDGE_KEY` (a script key created in Research Bridge).",
        "",
        "> **Note:** When Colab deletes this runtime, numbers logged in the last",
        "> seconds may be lost before they finish uploading. Finish your `with rb.start(...)`",
        "> block and wait for it to flush before disconnecting.",
    ),
    "kaggle": (
        "# Research Bridge run notebook (Kaggle)",
        "",
        "1. Open **Add-ons -> Secrets** in the notebook editor.",
        "2. Add `RESEARCH_BRIDGE_URL` (public tunnel address, not `localhost`).",
        "3. Add `RESEARCH_BRIDGE_KEY` (a script key created in Research Bridge).",
        "4. Turn **Internet ON** in Settings to send live.",
        "",
        "> **Offline Kaggle notebooks:** If internet is turned off, this notebook writes",
        "> your run to disk. At the end, run `python -m research_bridge pack <run-id>`",
        "> to create a `.rbrun` file and upload it on the project's runs page.",
    ),
}
_READ_SECRET = {
    "colab": (
        "from google.colab import userdata",
        "",
        "def read_secret(name):",
        "    try:",
        "        return userdata.get(name)",
        "    except Exception:",
        "        return None",
    ),
    "kaggle": (
        "from kaggle_secrets import UserSecretsClient",
        "",
        "_secrets = UserSecretsClient()",
        "",
        "def read_secret(name):",
        "    try:",
        "        return _secrets.get_secret(name)",
        "    except Exception:",
        "        return None",
    ),
}

_INSTALL = (
    "# Until the package is published, upload the research-bridge wheel or",
    "# source archive to this notebook and install it from the local file:",
    "# %pip install ./research_bridge-0.1.0-py3-none-any.whl",
    "%pip install -q research-bridge",
)
_CONNECT = (
    "",
    "import urllib.request",
    "from urllib.parse import urlparse",
    "",
    'server_url = (read_secret("RESEARCH_BRIDGE_URL") or "").strip()',
    'script_key = (read_secret("RESEARCH_BRIDGE_KEY") or "").strip()',
    "",
    "def check_connection(url):",
    "    if not url:",
    '        print("No server address set. Runs will be written to disk only.")',
    "        return False",
    "    host = (urlparse(url).hostname or '').lower()",
    '    if host in ("localhost", "127.0.0.1", "::1"):',
    '        print("localhost cannot be reached from a cloud notebook. "',
    '              "Use a tunnel address, or import the .rbrun file afterwards.")',
    "        return False",
    "    try:",
    '        probe = url.rstrip("/") + "/api/reachable"',
    "        with urllib.request.urlopen(probe, timeout=5) as resp:",
    "            if resp.status == 200:",
    '                print("Connected to Research Bridge.")',
    "                return True",
    "    except Exception as error:",
    '        print(f"Could not reach server ({error}). Writing to disk only.")',
    "    return False",
    "",
    "can_send_live = check_connection(server_url)",
)
_OFFLINE = (
    "## Offline fallback (`.rbrun` file)",
    "",
    "If the notebook ran without internet or the server was unreachable,",
    "pack the run folder and import the file into Research Bridge:",
    "",
    "```python",
    "# !python -m research_bridge pack {run_id} -o run.rbrun",
    "```",
)
_METADATA = {
    "kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
    "language_info": {"name": "python", "version": "3.10"},
}


def build_notebook(
    *,
    platform: str,
    ticket_key: str,
    settings: dict[str, Any] | None = None,
    seed: int = 42,
) -> dict[str, Any]:
    """Build a valid nbformat 4.5 notebook for Colab or Kaggle.

    Never writes a script key into any cell.
    """
    name = platform.strip().lower()
    if name not in _INTRO:
        raise RunInvalid("Choose 'colab' or 'kaggle' for the notebook platform.")
    ticket = ticket_key.strip() or "TICKET-1"
    title, *steps = _INTRO[name]
    return {
        "nbformat": 4,
        "nbformat_minor": 5,
        "metadata": _METADATA,
        "cells": [
            _markdown_cell([f"{title} for {ticket}", *steps]),
            _code_cell(_INSTALL),
            _code_cell([*_READ_SECRET[name], *_CONNECT]),
            _code_cell(_run_lines(ticket, settings or {"lr": 0.001, "epochs": 3}, seed)),
            _markdown_cell(_OFFLINE),
        ],
    }


def _run_lines(clean_ticket: str, settings: dict[str, Any], seed: int) -> list[str]:
    """Return the cell that records a run. What a person typed goes in as quoted text only."""
    config_json = json.dumps(settings, indent=2)
    return [
        "import research_bridge as rb",
        "",
        f"config = {config_json}",
        f"seed = {int(seed)}",
        "",
        f"with rb.start({json.dumps(clean_ticket)}, config=config, seed=seed, "
        "url=server_url if can_send_live else None, key=script_key or None) as run:",
        "    for step in range(5):",
        "        run.log({'loss': 1.0 / (step + 1)}, step=step)",
        "    run.result('accuracy', 0.85, unit='share', correct_count=85, total_count=100)",
        "    run_id = run.id",
        "",
        "print('Finished run:', run_id)",
    ]


def _markdown_cell(lines: Iterable[str]) -> dict[str, Any]:
    return {"cell_type": "markdown", "metadata": {}, "source": [f"{line}\n" for line in lines]}


def _code_cell(lines: Iterable[str]) -> dict[str, Any]:
    return {
        "cell_type": "code",
        "execution_count": None,
        "metadata": {},
        "outputs": [],
        "source": [f"{line}\n" for line in lines],
    }
