# Installation

Install AlphaDiana **0.2.4** in a clean Python 3.12 Conda environment by
installing `alphacore` and `alphacore-cli[evaluation]` from the public
[AlphaCore](https://github.com/tmlr-group/AlphaCore) repository before
installing AlphaDiana:

```bash
conda create -n alphadiana python=3.12 -y
conda activate alphadiana
python -m pip install --upgrade pip
python -m pip install \
  "alphacore @ git+https://github.com/tmlr-group/AlphaCore.git" \
  "alphacore-cli[evaluation] @ git+https://github.com/tmlr-group/AlphaCore.git#subdirectory=alphacore/interfaces/cli"
python -m pip install -e ".[cli,analysis,benchmarks,agents]"
python -m pip check
```

Use the [AlphaDiana installation guide](docs/getting-started/installation.md)
for additional extras (`dashboard`, `workspace`, `bio`, `robotics`, `apollo`),
live harness setup, and the optional offline/wheelhouse installation path.

After installation, run the [offline Quickstart](docs/getting-started/offline-quick-start.md)
to score a fixture task and inspect its saved result.
