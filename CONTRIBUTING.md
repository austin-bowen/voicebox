# Contributing

## Setup

Install [uv](https://docs.astral.sh/uv/) and the system dependencies:

```bash
sudo apt install -y espeak-ng libportaudio2
```

After cloning the repo, create the virtual environment and install all dependencies:

```bash
uv sync
uv run python -m nltk.downloader punkt_tab -d .venv/nltk_data
```

Parler TTS is not on PyPI, so it must be installed separately. It is only needed
for its integration test, and `uv sync` will remove it again:

```bash
uv pip install git+https://github.com/huggingface/parler-tts.git
```

Activate the virtual environment:

```bash
source .venv/bin/activate
```

## Scripts

| Script                 | What it does                                                             |
|------------------------|--------------------------------------------------------------------------|
| `bin/format`           | Auto-fixes lint issues and formats all code with ruff                    |
| `bin/check`            | Runs lint check, format check, and unit tests; reports overall pass/fail |
| `bin/test`             | Runs unit and integration tests with coverage                            |
| `bin/unit-test`        | Runs only unit tests with coverage                                       |
| `bin/integration-test` | Runs only integration tests with coverage                                |
| `bin/docs`             | Regenerates the API docs and builds the HTML docs                        |
| `bin/build`            | Clears `dist/` and builds the distribution package (`uv build`)          |
| `bin/publish`          | Publishes the package to PyPI (`uv publish`)                             |

The integration tests call real TTS services, so they need API credentials (in
`.env`), audio hardware, and downloaded models, and may cost money. For that
reason, `bin/check` and CI do not run them.

## Managing Dependencies

### Add a dependency

```bash
uv add [--dev] <package>
```

### Remove a dependency

```bash
uv remove <package>
```

### Update dependencies

Update all dependencies to their latest allowed versions:

```bash
uv sync --upgrade
```

Update a specific dependency:

```bash
uv sync --upgrade-package <package>
```

## Publishing

### First-time setup

Create a [PyPI API token](https://pypi.org/manage/account/token/) and provide it
through the environment. Note that `uv publish` does not read `.pypirc` files.

```bash
export UV_PUBLISH_TOKEN=pypi-<your-token>
```

### Release steps

1. Update the version in `pyproject.toml`
2. Commit and tag the release: `git tag v<version>`
3. Build the package: `bin/build`
4. Optionally, do a trial run on [TestPyPI](https://test.pypi.org) (needs a TestPyPI token):
   `bin/publish --publish-url https://test.pypi.org/legacy/`
5. Publish to PyPI: `bin/publish`
