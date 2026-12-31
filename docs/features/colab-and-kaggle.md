# Recording runs from Colab and Kaggle

A person can download a ready-to-run `.ipynb` notebook for Google Colab or Kaggle that installs the `research-bridge` library, reads connection secrets safely, checks connectivity, and records a run live or to disk.

## How it works

- [notebook.py](../../src/research_bridge_server/runs/notebook.py) builds an `nbformat` 4.5 notebook for `colab` or `kaggle`.
- `GET /api/projects/{project_id}/notebook?ticket=&for=colab|kaggle` in [router.py](../../src/research_bridge_server/runs/router.py) returns the `.ipynb` file as an attachment.

## Colab setup

1. Open the **Secrets** panel (key icon in the left sidebar).
2. Add `RESEARCH_BRIDGE_URL` pointing to your public tunnel address (not `localhost`).
3. Add `RESEARCH_BRIDGE_KEY` with a script key created in Research Bridge.
4. Until `research-bridge` is published on PyPI, upload the package wheel/archive and install it from the local file.
5. **Runtime deletion warning:** when Colab deletes a runtime, numbers logged in the last seconds may be lost before finishing upload. Let the `with rb.start(...)` block finish before disconnecting.

Secrets are read with `google.colab.userdata.get(...)`.

## Kaggle setup

1. Open **Add-ons -> Secrets** and add `RESEARCH_BRIDGE_URL` and `RESEARCH_BRIDGE_KEY`.
2. Turn **Internet ON** in the notebook Settings to send runs live.
3. **Offline Kaggle notebooks:** when internet is turned off, the notebook writes the run to disk only. Pack it with:

```sh
python -m research_bridge pack <run-id> -o run.rbrun
```

Then import the `.rbrun` file on the project's runs page (`POST /api/projects/{project_id}/runs/import`).

Secrets are read with `kaggle_secrets.UserSecretsClient().get_secret(...)`.

## Rules and limits

- Generated notebooks never embed a script key in any cell.
- If `RESEARCH_BRIDGE_URL` is `localhost`, `127.0.0.1`, or unreachable, the first cell prints a plain warning and continues writing events to disk.
- Another organization gets `404` when requesting a notebook for a project it does not own.

## Checks

Covered by [tests/test_notebook.py](../../tests/test_notebook.py): valid `nbformat` 4.5 structure for both Colab and Kaggle, secret-reader calls, no embedded `rb_` keys, invalid platform refusal, and isolation between organizations.

Manual checks (with a person): run one notebook each on Colab and Kaggle through a tunnel, then repeat offline and import the `.rbrun` file, comparing points sent and saved.
