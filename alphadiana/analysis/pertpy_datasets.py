"""Read the frozen public example assets used in pertpy 1.5.1 tutorials."""

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from anndata import AnnData
    from mudata import MuData

_BASE_URL = "https://exampledata.scverse.org/pertpy"
_BURCZYNSKI_URL = "https://exampledata.scverse.org/scanpy/GDS1615_full.soft.gz"
_ASSETS = {
    "aissa_2021": (
        "aissa_2021.h5ad",
        "b15a47195aae031dfcba94c6f7f080f1d7e5c69d46b070d49132ee2a1bb8bb99",
    ),
    "bhattacherjee": (
        "bhattacher_rna.h5ad",
        "c3615f6fe1b780d53f1a3add1ee64c8afc18030e5a041448dc2624ed314e1dbb",
    ),
    "burczynski_crohn": (
        "burczynski06.soft.gz",
        "86126c1a3c163ea20abb14c1a9711aaff34e6c492ef6dd86298bbaf18cc3f5f3",
    ),
    "cinemaot_example": (
        "cinemaot_example.h5ad",
        "0141b27c5f84acd7df0616e9cd03e7717a5057f9fb333064330f4a16336d330f",
    ),
    "dialogue_example": (
        "dialogue_example.h5ad",
        "f24fbedbd4e12b5e57b0db607aeed79317c80069b341be759ec890227720b233",
    ),
    "distance_example": (
        "distances_example_data.h5ad",
        "9eeec73fc7f8920bc261417f5e6ec452f1dd1ea5dcf9dac87cc5c2fb5c2f576c",
    ),
    "haber_2017_regions": (
        "haber_2017_regions.h5ad",
        "efcb49770529ec14e1ba6b45b3d0086b3829e4a63a85c02793f0d7ad90b6db21",
    ),
    "kang_2018": (
        "kang_2018.h5ad",
        "e6a5adac64dcdeb36eaba27db49b63e0c64bb0ed4a64c6705971506b41c39830",
    ),
    "papalexi_2021": (
        "papalexi_2021.h5mu",
        "fc67bd120c20fa8d8c4a5a7ba8a1ae98780e270fdab953d8594676dadb42b97b",
    ),
    "sc_sim_augur": (
        "sc_sim_augur.h5ad",
        "f6d7380213bc3cc1a8725be8b766b4eb6222d4ec1ba4f78250eddcac7d1c53af",
    ),
    "srivatsan_2020_sciplex2": (
        "srivatsan_2020_sciplex2.h5ad",
        "0adabca03632ac9421a769fc9eaa4178447d4d572f4c2c54e4fde93a81acde67",
    ),
    "tasccoda_example": (
        "tasccoda_smillie.h5ad",
        "e5f8ad156affee21f1cdd9994daa3667df7a5a78c14e1b34786c153effe9a745",
    ),
}


def available_pertpy_datasets() -> tuple[str, ...]:
    """List the pertpy dataset names with verified source assets."""
    return tuple(_ASSETS)


def load_pertpy_dataset(
    name: str,
    *,
    path: str | Path | None = None,
    cache_dir: str | Path | None = None,
) -> "AnnData | MuData":
    """Read a named reference and verify its SHA-256 before parsing it.

    Pass a local copy with `path`, or let Diana read or download the original
    bytes in `cache_dir`. The loader preserves the source axes and data slots.
    """
    if name not in _ASSETS:
        raise ValueError(f"Unknown pertpy reference dataset {name!r}")
    if path is not None and cache_dir is not None:
        raise ValueError("Choose a local path or a cache directory")

    try:
        import pooch
    except ImportError as error:
        raise ImportError(
            "Reference datasets require alphadiana[bio-reference-data]"
        ) from error
    filename, digest = _ASSETS[name]
    if path is None:
        if cache_dir is None:
            cache_dir = pooch.os_cache("alphadiana") / "pertpy"
        url = (
            _BURCZYNSKI_URL if name == "burczynski_crohn" else f"{_BASE_URL}/{filename}"
        )
        path = pooch.retrieve(
            url,
            known_hash=f"sha256:{digest}",
            path=cache_dir,
            fname=filename,
        )
    elif pooch.file_hash(path) != digest:
        raise ValueError(f"SHA-256 mismatch for {name!r} at {path}")

    if filename.endswith(".soft.gz"):
        from scanpy.io import read

        if not Path(path).name.endswith(".soft.gz"):
            raise ValueError("The local GEO file name must end in .soft.gz")
        return read(path)

    if filename.endswith(".h5mu"):
        from mudata import read_h5mu

        data = read_h5mu(path)
        # pertpy explicitly copies modality annotations onto the global axes.
        data.pull_obs()
        data.pull_var()
        return data

    from anndata import read_h5ad

    return read_h5ad(path)
