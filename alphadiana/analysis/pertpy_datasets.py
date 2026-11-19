"""Read the frozen public example assets used in pertpy 1.5.1 tutorials."""

from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from anndata import AnnData
    from mudata import MuData

_BASE_URL = "https://exampledata.scverse.org/pertpy"
_BURCZYNSKI_URL = "https://exampledata.scverse.org/scanpy/GDS1615_full.soft.gz"
_ASSETS = {
    "adamson_2016_pilot": (
        "adamson_2016_pilot.h5ad",
        "119e3c1cf7dede4e13f887b86f9bcd797a9dc29213ee57d36aa80012d93f1c1c",
    ),
    "adamson_2016_upr_epistasis": (
        "adamson_2016_upr_epistasis.h5ad",
        "6c6eca0f53f8887b86597e2a4ff512ff2b2d3d9c78ee7deec9a6e7d6ae859d01",
    ),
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
    "datlinger_2017": (
        "datlinger_2017.h5ad",
        "2ee8b95ef1b2567ce5cbf83fc3a20bf4318f32dc007e1228f064fe428125f7da",
    ),
    "datlinger_2021": (
        "datlinger_2021.h5ad",
        "9f8c35058d71442a904391dabf6574bbb24ae31ed00cef5d4e4ed498828f3592",
    ),
    "dialogue_example": (
        "dialogue_example.h5ad",
        "f24fbedbd4e12b5e57b0db607aeed79317c80069b341be759ec890227720b233",
    ),
    "distance_example": (
        "distances_example_data.h5ad",
        "9eeec73fc7f8920bc261417f5e6ec452f1dd1ea5dcf9dac87cc5c2fb5c2f576c",
    ),
    "dong_2023": (
        "dong_2023.h5ad",
        "e5ba60ba4e4e99b6515e82aaa390faf3bd1cdc90bc11d4457abec7791e1adeba",
    ),
    "frangieh_2021_protein": (
        "frangieh_2021_protein.h5ad",
        "1f85827b5afad11a30d8ac99399772231110a1c3723bed6ecf7981a12cc3dbcc",
    ),
    "gehring_2019": (
        "gehring_2019.h5ad",
        "3f3a3968f0d20a3635619971da17049e2ac1b94b9c1ab6c61280caf70855ba3d",
    ),
    "haber_2017_regions": (
        "haber_2017_regions.h5ad",
        "efcb49770529ec14e1ba6b45b3d0086b3829e4a63a85c02793f0d7ad90b6db21",
    ),
    "kang_2018": (
        "kang_2018.h5ad",
        "e6a5adac64dcdeb36eaba27db49b63e0c64bb0ed4a64c6705971506b41c39830",
    ),
    "mcfarland_2020": (
        "mcfarland_2020.h5ad",
        "94a7240047b9ce6822dc2aa1e7a66c1fd8b00be842e5a95fc72cbeb6f2834d2c",
    ),
    "norman_2019": (
        "norman_2019.h5ad",
        "b679c157fea550ef5be4dad91da9dff1f5d8287313ad3f3537f6cf14d4bcd434",
    ),
    "papalexi_2021": (
        "papalexi_2021.h5mu",
        "fc67bd120c20fa8d8c4a5a7ba8a1ae98780e270fdab953d8594676dadb42b97b",
    ),
    "sc_sim_augur": (
        "sc_sim_augur.h5ad",
        "f6d7380213bc3cc1a8725be8b766b4eb6222d4ec1ba4f78250eddcac7d1c53af",
    ),
    "schraivogel_2020_tap_screen_chr11": (
        "schraivogel_2020_tap_screen_chr11.h5ad",
        "3fa86ab3ff23232da931e8adebb38c985c906982b8a84e83ddba96557c14cd61",
    ),
    "schraivogel_2020_tap_screen_chr8": (
        "schraivogel_2020_tap_screen_chr8.h5ad",
        "63b02470db1c0adfba35356cf4d788484142324ee5b6a4dff4d4b5dc38330517",
    ),
    "srivatsan_2020_sciplex2": (
        "srivatsan_2020_sciplex2.h5ad",
        "0adabca03632ac9421a769fc9eaa4178447d4d572f4c2c54e4fde93a81acde67",
    ),
    "tasccoda_example": (
        "tasccoda_smillie.h5ad",
        "e5f8ad156affee21f1cdd9994daa3667df7a5a78c14e1b34786c153effe9a745",
    ),
    "tian_2021_crispra": (
        "tian_2021_crispra.h5ad",
        "0f9f8845a77861025175242a8f4e67ff3c3b40ac997a9955ff5accb309e6760f",
    ),
    "weinreb_2020": (
        "weinreb_2020.h5ad",
        "51b70f06df6fd6a22a2b1d6f7b2e1616f1dac1a77985ec4568107f1b5f5726c3",
    ),
    "xie_2017": (
        "xie_2017.h5ad",
        "3a9a4532786652613a8dbb5ba864c35f278233be0c26e2b91a2a471082918353",
    ),
    "zhang_2021": (
        "zhang_2021.h5ad",
        "d7568793f9097826ae113089194b80746981b4172b0ae15960eb524ed97b093e",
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
