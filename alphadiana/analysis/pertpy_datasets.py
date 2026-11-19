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
    "adamson_2016_upr_perturb_seq": (
        "adamson_2016_upr_perturb_seq.h5ad",
        "e70fcd49808cab8d724de8d5a332940911206e1c8ef44cc7b568d048ed795c85",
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
    "chang_2021": (
        "chang_2021.h5ad",
        "79101d91992404772f590439d4ac5bd825c25866682c7ef439189f577613ca04",
    ),
    "cinemaot_example": (
        "cinemaot_example.h5ad",
        "0141b27c5f84acd7df0616e9cd03e7717a5057f9fb333064330f4a16336d330f",
    ),
    "combosciplex": (
        "combosciplex.h5ad",
        "56943cf1c66c0e7d6f67dcc2d9d4cb6b6f13ac01417ad8be1e58be2d1215234d",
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
    "dixit_2016": (
        "dixit_2016.h5ad",
        "dfe239d29abd55c2058444a46c5d8e18d8108c0428c1e612c581236405aa5cc9",
    ),
    "dixit_2016_raw": (
        "dixit_2016_raw.h5ad",
        "068c283585d6ff021f4cad1969ccf102228494c9a6aedaf6621b9960b3ced742",
    ),
    "dong_2023": (
        "dong_2023.h5ad",
        "e5ba60ba4e4e99b6515e82aaa390faf3bd1cdc90bc11d4457abec7791e1adeba",
    ),
    "frangieh_2021": (
        "frangieh_2021.h5ad",
        "9370338b038595501552d5eba4aed1cd663a9016fa5f9f43a15870c3773cb81f",
    ),
    "frangieh_2021_protein": (
        "frangieh_2021_protein.h5ad",
        "1f85827b5afad11a30d8ac99399772231110a1c3723bed6ecf7981a12cc3dbcc",
    ),
    "frangieh_2021_raw": (
        "frangieh_2021_raw.h5ad",
        "068c283585d6ff021f4cad1969ccf102228494c9a6aedaf6621b9960b3ced742",
    ),
    "frangieh_2021_rna": (
        "frangieh_2021_rna.h5ad",
        "cc42ef38bcf703a00e0c77c7945dd53159b12d814c438ae8afeaed9bc71f48d1",
    ),
    "gasperini_2019_atscale": (
        "gasperini_2019_atscale.h5ad",
        "6933c9312ea4a38d0225212a7bc940282c48f70baebf0441fa02108cad0ab9ee",
    ),
    "gasperini_2019_highmoi": (
        "gasperini_2019_highmoi.h5ad",
        "b342ca237496764066a8b96115d551c48411049f52e3a7d9e89d864ece4ab90b",
    ),
    "gasperini_2019_lowmoi": (
        "gasperini_2019_lowmoi.h5ad",
        "e5d43d9c0ea12299ca2880dece131db07d766a9779ac0f9ba792ed7b7d85a213",
    ),
    "gehring_2019": (
        "gehring_2019.h5ad",
        "3f3a3968f0d20a3635619971da17049e2ac1b94b9c1ab6c61280caf70855ba3d",
    ),
    "haber_2017_regions": (
        "haber_2017_regions.h5ad",
        "efcb49770529ec14e1ba6b45b3d0086b3829e4a63a85c02793f0d7ad90b6db21",
    ),
    "hagai_2018": (
        "hagai_2018.h5ad",
        "41b98069fe5d88193cec2b1dcb0eb43843e4de83c8aa22ea29cef1bb65ba064e",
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
    "norman_2019_raw": (
        "norman_2019_raw.h5ad",
        "32cc993abad41336eb0f3635f97e802e13fe5721dd9277c1c55e7c13853782e0",
    ),
    "papalexi_2021": (
        "papalexi_2021.h5mu",
        "fc67bd120c20fa8d8c4a5a7ba8a1ae98780e270fdab953d8594676dadb42b97b",
    ),
    "replogle_2022_k562_essential": (
        "replogle_2022_k562_essential.h5ad",
        "412fd0df8c4ccea9f4db91cd88033c49200838b29d40945e48574be588b48789",
    ),
    "replogle_2022_k562_gwps": (
        "replogle_2022_k562_gwps.h5ad",
        "d3269d9c863d96555eba768b42ab330cc1b57493cd33b4ac8fe7fbab8278f104",
    ),
    "replogle_2022_rpe1": (
        "replogle_2022_rpe1.h5ad",
        "12d6a0cf9378c4f09411e27f0ce07b59f1d97731bd576d6fadf112f6f088d1a4",
    ),
    "sc_sim_augur": (
        "sc_sim_augur.h5ad",
        "f6d7380213bc3cc1a8725be8b766b4eb6222d4ec1ba4f78250eddcac7d1c53af",
    ),
    "schiebinger_2019_16day": (
        "schiebinger_2019_16day.h5ad",
        "fcc4da2d1f24566d926e5c61a7bf1dc8a362b7aa4d07e1061434dab2e2845ff9",
    ),
    "schiebinger_2019_18day": (
        "Schiebinger_2019_18day.h5ad",
        "393f4a8a171c5aadc38ed37f69bcccd03777d4d4175e5476fa363d49c4277144",
    ),
    "schraivogel_2020_tap_screen_chr11": (
        "schraivogel_2020_tap_screen_chr11.h5ad",
        "3fa86ab3ff23232da931e8adebb38c985c906982b8a84e83ddba96557c14cd61",
    ),
    "schraivogel_2020_tap_screen_chr8": (
        "schraivogel_2020_tap_screen_chr8.h5ad",
        "63b02470db1c0adfba35356cf4d788484142324ee5b6a4dff4d4b5dc38330517",
    ),
    "sciplex3_raw": (
        "sciplex3.h5ad",
        "5bd40a1a05ae5758b26119dab306ff0f4f5ffeb45ec9a74bdacb3bdc0f2b890d",
    ),
    "sciplex_gxe1": (
        "sciPlexGxE_1_GSM7056148.h5ad",
        "3c2c0a709699dbf66c2cb707f7bf00151dd40a6819d0760304b7dea0cb7eba1c",
    ),
    "shifrut_2018": (
        "shifrut_2018.h5ad",
        "73c92a61ccc49d3a8c1bfc18ebfd002c2439294c98eb11b3ca8a2c2d7e3d1b19",
    ),
    "smillie_2019": (
        "smillie_2019.h5ad.zip",
        "cea3261e9d3f611b120b9f5fcedda6b65a85684102f8265197a170be93440f4a",
    ),
    "srivatsan_2020_sciplex2": (
        "srivatsan_2020_sciplex2.h5ad",
        "0adabca03632ac9421a769fc9eaa4178447d4d572f4c2c54e4fde93a81acde67",
    ),
    "srivatsan_2020_sciplex3": (
        "srivatsan_2020_sciplex3.h5ad",
        "603ed16c5e25401c8a7f5bb0b2b045179701017d65dcfc6aeea71722a66cd10a",
    ),
    "srivatsan_2020_sciplex4": (
        "srivatsan_2020_sciplex4.h5ad",
        "29db0c7a1372d96b70200946c11651aa62905b1d3091f89947bc19795d236b9f",
    ),
    "stephenson_2021_subsampled": (
        "stephenson_2021_subsampled.h5ad",
        "2345f3c512552892bb8327f4779dc69972faccac3b00dcf90c0e9d9ae5ab738e",
    ),
    "tasccoda_example": (
        "tasccoda_smillie.h5ad",
        "e5f8ad156affee21f1cdd9994daa3667df7a5a78c14e1b34786c153effe9a745",
    ),
    "tian_2019_day7neuron": (
        "tian_2019_day7neuron.h5ad",
        "e5883ffef02c0da955b8d6f1dd3c92ee1dc4d73f43d6a1ed9562444097fca5df",
    ),
    "tian_2019_ipsc": (
        "tian_2019_iPSC.h5ad",
        "9a3157e15abc3c739a545581d4196eed7717217598344192b1a3dafd370dabf9",
    ),
    "tian_2021_crispra": (
        "tian_2021_crispra.h5ad",
        "0f9f8845a77861025175242a8f4e67ff3c3b40ac997a9955ff5accb309e6760f",
    ),
    "tian_2021_crispri": (
        "tian_2021_crispri.h5ad",
        "7ea6689359964e23da78f93bb54c4eb08d9cd95c16ee769375fc5ac7edb62fa9",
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
    "zhao_2021": (
        "zhaoSims2021.h5ad",
        "5d5d3c403453e9813d0f0babd1504c09e5e3061eba5dd09098917cc8c81f06d1",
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

    if filename.endswith(".h5ad.zip"):
        from shutil import copyfileobj
        from tempfile import TemporaryDirectory
        from zipfile import ZipFile

        member = filename.removesuffix(".zip")
        with TemporaryDirectory() as directory, ZipFile(path) as archive:
            extracted = Path(directory) / member
            with archive.open(member) as source, extracted.open("wb") as target:
                copyfileobj(source, target)
            return read_h5ad(extracted)

    return read_h5ad(path)
