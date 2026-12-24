"""Files needed to show the results of groups, all from public sources."""

import hashlib
import http.client
import os
import shutil
import tarfile
import tempfile
import urllib.request
import xml.etree.ElementTree as ElementTree
from pathlib import Path

import nibabel as nib
import numpy as np

from . import destrieux
from .tools import (
    HEMISPHERES,
    OUTPUT_DIR,
    SPACE,
    grid,
    new_files,
    resample,
    run,
    run_all,
    template,
    write_json,
)

FOLDER = OUTPUT_DIR / "group-all" / "anat"

GITHUB = "https://raw.githubusercontent.com"
CIFTIFY = (
    f"{GITHUB}/edickie/ciftify/ce1876b22747ef76b797de5056ec38cab8fc5e66"
    "/ciftify/data/HCP_S1200_GroupAvg_v1"
)
HCP_UTILS = (
    f"{GITHUB}/rmldj/hcp-utils/41a3f1567dd1fa95da09113acc0a62dad4516fb2/hcp_utils/data"
)
COLE_ANTICEVIC = (
    f"{GITHUB}/ColeLab/ColeAnticevicNetPartition"
    "/e4ea9fd709ead8616843924b717c6abce62ea05c"
)
DIEDRICHSEN = (
    f"{GITHUB}/DiedrichsenLab/fs_LR_32/8ad85c20b95dcab5c8935a85eeb634b35db833ae"
)
FSL = (
    "https://fsl.fmrib.ox.ac.uk/fsldownloads/fslconda/public/noarch"
    "/fsl-data_atlases-2103.0-0.tar.bz2"
)
FSL_SHA256 = "3ac89f5f67de84054e1e576c9ad5f7ef6f562cef7b2504a3fa992c079cf72f8c"

# Average surfaces of the 1200 subjects of the Human Connectome Project
SURFACES = {
    "midthickness": f"{CIFTIFY}/S1200.{{}}.midthickness_MSMAll.32k_fs_LR.surf.gii",
    "white": f"{CIFTIFY}/S1200.{{}}.white_MSMAll.32k_fs_LR.surf.gii",
    "pial": f"{CIFTIFY}/S1200.{{}}.pial_MSMAll.32k_fs_LR.surf.gii",
    "inflated": f"{CIFTIFY}/S1200.{{}}.inflated_MSMAll.32k_fs_LR.surf.gii",
    "vinflated": f"{CIFTIFY}/S1200.{{}}.very_inflated_MSMAll.32k_fs_LR.surf.gii",
    "flat": f"{HCP_UTILS}/S1200.{{}}.flat.32k_fs_LR.surf.gii",
}
NETWORKS = f"{CIFTIFY}/RSN-networks.32k_fs_LR.dlabel.nii"
AREAS = f"{DIEDRICHSEN}/parcellations_VGD11b.32k_fs_LR.dlabel.nii"
# Name, file and, as some of them contain several maps, number of the map
CIFTI_FILES = {
    "space-fsLR_den-32k_sulc.dscalar.nii": (
        "Sulcal depth, HCP S1200",
        f"{CIFTIFY}/S1200.sulc_MSMAll.32k_fs_LR.dscalar.nii",
        1,
    ),
    "space-fsLR_seg-HCPMMP_den-32k_dseg.dlabel.nii": (
        "HCP multi-modal parcellation (Glasser et al., 2016)",
        f"{CIFTIFY}/Q1-Q6_RelatedValidation210.CorticalAreas_dil_Final_Final_Areas"
        "_Group_Colors.32k_fs_LR.dlabel.nii",
        1,
    ),
    "space-fsLR_seg-YeoRSN7_den-32k_dseg.dlabel.nii": (
        "7 resting-state networks (Yeo et al., 2011)",
        NETWORKS,
        1,
    ),
    "space-fsLR_seg-YeoRSN17_den-32k_dseg.dlabel.nii": (
        "17 resting-state networks (Yeo et al., 2011)",
        NETWORKS,
        2,
    ),
    "space-fsLR_seg-Power11_den-32k_dseg.dlabel.nii": (
        "Resting-state networks (Power et al., 2011)",
        NETWORKS,
        3,
    ),
    "space-fsLR_seg-Composite_den-32k_dseg.dlabel.nii": (
        "Composite parcellation (Van Essen et al., 2012)",
        AREAS,
        1,
    ),
    "space-fsLR_seg-Brodmann_den-32k_dseg.dlabel.nii": (
        "Brodmann areas (Van Essen et al., 2012)",
        AREAS,
        2,
    ),
    "space-fsLR_seg-Gordon333_den-32k_dseg.dlabel.nii": (
        "333 cortical parcels (Gordon et al., 2016) and subcortical structures",
        f"{DIEDRICHSEN}/Gordon333_FreesurferSubcortical.32k_fs_LR.dlabel.nii",
        1,
    ),
    "space-fsLR_seg-ColeAnticevic_den-32k_dseg.dlabel.nii": (
        "12 resting-state networks (Ji et al., 2019)",
        f"{COLE_ANTICEVIC}/CortexSubcortex_ColeAnticevic_NetPartition_wSubcorGSR"
        "_netassignments_LR.dlabel.nii",
        1,
    ),
}
HARVARD_OXFORD = {
    "HarvardOxfordCortical": ("Harvard-Oxford cortical atlas", "HOCPA"),
    "HarvardOxfordSubcortical": ("Harvard-Oxford subcortical atlas", "HOSPA"),
}
# Name, table, image, and what must be added to the numbers of the table, which
# are those of the image only if it is not derived from probabilities
JHU = {
    "JHULabels": ("JHU white-matter labels", "JHU-labels.xml", "JHU-ICBM-labels-1mm", 0),
    "JHUTracts": (
        "JHU white-matter tracts, probability > 25%",
        "JHU-tracts.xml",
        "JHU-ICBM-tracts-maxprob-thr25-1mm",
        1,
    ),
}


def complete():
    run_all(
        (
            add_surfaces,
            add_cifti_files,
            add_destrieux,
            add_harvard_oxford,
            add_jhu,
            add_colin27,
        )
    )


def missing(names):
    return [name for name in names if not (FOLDER / name).exists()]


def download(url, path, attempts=3):
    for attempt in range(1, attempts + 1):
        try:
            with urllib.request.urlopen(url, timeout=60) as response:
                path.write_bytes(response.read())
            return
        except (OSError, http.client.HTTPException) as error:
            if attempt == attempts:
                raise RuntimeError(f"Cannot download {url}: {error}") from error


def describe(path, name, source):
    """Write the JSON file that goes with an image or a surface."""
    base = path.name.split(".")[0]
    write_json(path.with_name(f"{base}.json"), {"Name": name, "Sources": [source]})


def add_surfaces():
    for kind, url in SURFACES.items():
        for hemisphere in HEMISPHERES:
            file = f"hemi-{hemisphere}_space-{SPACE}_den-32k_{kind}.surf.gii"
            if missing([file]):
                print(f"Downloading {file}")
                with new_files(FOLDER) as temporary:
                    source = url.format(hemisphere)
                    download(source, temporary / file)
                    describe(temporary / file, f"HCP S1200, {kind}", source)


def add_cifti_files():
    for file, (name, url, column) in CIFTI_FILES.items():
        if missing([file]):
            print(f"Downloading {file}")
            with new_files(FOLDER) as temporary:
                original = temporary / f"original.{file.split('.', 1)[1]}"
                download(url, original)
                # Some of them are in the first version of the format
                convert = ("wb_command", "-file-convert", "-cifti-version-convert")
                run(*convert, original, 2, original)
                run(
                    *("wb_command", "-cifti-merge", temporary / file),
                    *("-cifti", original, "-column", column),
                )
                original.unlink()
                describe(temporary / file, name, url)


def sphere(name, hemisphere, density, space=None):
    return template(
        name,
        space=space,
        hemi=hemisphere,
        density=density,
        suffix="sphere",
        extension=".surf.gii",
    )


def vertex_areas(name, hemisphere, density):
    return template(
        name,
        hemi=hemisphere,
        density=density,
        desc="vaavg",
        suffix="midthickness",
        extension=".shape.gii",
    )


def add_destrieux():
    """The one of the average subject of FreeSurfer, which is in the image."""
    file = "space-fsLR_seg-Destrieux2009_den-32k_dseg.dlabel.nii"
    if not missing([file]):
        return
    print(f"Importing {file} from FreeSurfer")
    annotations = Path(os.environ["FREESURFER_HOME"]) / "subjects/fsaverage/label"
    labels = {}
    with tempfile.TemporaryDirectory() as name, new_files(FOLDER) as temporary:
        work = Path(name)
        for hemisphere in HEMISPHERES:
            original = work / f"{hemisphere}.label.gii"
            resampled = work / f"{hemisphere}_32k.label.gii"
            destrieux.import_annotation(
                annotations / f"{hemisphere.lower()}h.aparc.a2009s.annot",
                original,
                hemisphere,
            )
            run(
                *("wb_command", "-label-resample", original),
                sphere("fsaverage", hemisphere, "164k"),
                sphere("fsLR", hemisphere, "32k", space="fsaverage"),
                *("ADAP_BARY_AREA", resampled, "-largest", "-area-metrics"),
                vertex_areas("fsaverage", hemisphere, "164k"),
                vertex_areas("fsLR", hemisphere, "32k"),
            )
            labels[hemisphere] = nib.load(resampled).darrays[0].data
        destrieux.save_cifti(temporary / file, labels)
        describe(
            temporary / file,
            "Destrieux atlas (Destrieux et al., 2010), on the average subject",
            "freesurfer:fsaverage/label/?h.aparc.a2009s.annot",
        )


def add_harvard_oxford():
    for segmentation, (name, atlas) in HARVARD_OXFORD.items():
        base = f"space-{SPACE}_seg-{segmentation}_res-1_dseg"
        if missing([f"{base}.nii.gz"]):
            print(f"Downloading {base}")
            image = template(SPACE, atlas=atlas, resolution=1, desc="th25", suffix="dseg")
            table = template(
                SPACE, atlas=atlas, resolution=None, suffix="dseg", extension=".tsv"
            )
            with new_files(FOLDER) as temporary:
                shutil.copyfile(image, temporary / f"{base}.nii.gz")
                shutil.copyfile(table, temporary / f"{base}.tsv")
                describe(temporary / f"{base}.nii.gz", name, f"templateflow:{image.name}")


def add_jhu():
    bases = {name: f"space-{SPACE}_seg-{name}_res-1_dseg" for name in JHU}
    if not missing([f"{base}.nii.gz" for base in bases.values()]):
        return
    print("Downloading the JHU atlases")
    with tempfile.TemporaryDirectory() as name, new_files(FOLDER) as temporary:
        archive = Path(name) / "atlases.tar.bz2"
        download(FSL, archive)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != FSL_SHA256:
            raise RuntimeError(f"{FSL} is not the expected file")
        with tarfile.open(archive) as files:

            def read(path):
                return files.extractfile(f"data/atlases/{path}").read()

            for segmentation, (title, table, image, offset) in JHU.items():
                path = temporary / f"{bases[segmentation]}.nii.gz"
                path.write_bytes(read(f"JHU/{image}.nii.gz"))
                rows = ["index\tname"]
                for label in ElementTree.fromstring(read(table)).iter("label"):
                    index = int(label.get("index")) + offset
                    if index > 0:
                        rows.append(f"{index}\t{label.text.strip()}")
                path.with_name(f"{bases[segmentation]}.tsv").write_text(
                    "\n".join(rows) + "\n"
                )
                describe(path, title, FSL)


def add_colin27():
    """
    A single brain, as the average ones are blurred. Its original space is another
    one, although it is often called MNI too.
    """
    file = f"space-{SPACE}_res-1_desc-Colin27_T1w.nii.gz"
    if not missing([file]):
        return
    print(f"Normalizing Colin27 to {SPACE}: it takes a while")
    with tempfile.TemporaryDirectory() as name, new_files(FOLDER) as temporary:
        work = Path(name)
        # Only brains are aligned, but the whole head is transformed
        # Colin27 has a single resolution, which is not specified: 1 mm
        for space, resolution in (("MNIColin27", None), (SPACE, 1)):
            entities = {"resolution": resolution}
            image = nib.load(template(space, suffix="T1w", **entities))
            mask = nib.load(template(space, desc="brain", suffix="mask", **entities))
            data = image.get_fdata(dtype=np.float32) * (np.asanyarray(mask.dataobj) > 0)
            nib.Nifti1Image(data, image.affine).to_filename(work / f"{space}.nii.gz")
        run(
            *("antsRegistrationSyN.sh", "-d", "3", "-t", "s", "-n", os.cpu_count()),
            *("-f", work / f"{SPACE}.nii.gz", "-m", work / "MNIColin27.nii.gz"),
            *("-o", work / "colin27_"),
        )
        original = template("MNIColin27", resolution=None, suffix="T1w")
        resampled = work / file
        resample(
            original,
            resampled,
            [work / "colin27_1Warp.nii.gz", work / "colin27_0GenericAffine.mat"],
            grid(1),
            "LanczosWindowedSinc",
            "float",
        )
        # The interpolation creates negative values around the edges
        image = nib.load(resampled)
        data = np.clip(image.get_fdata(dtype=np.float32), 0, None)
        nib.Nifti1Image(data, image.affine, image.header).to_filename(temporary / file)
        describe(
            temporary / file,
            f"Colin27, normalized to {SPACE} with ANTs",
            f"templateflow:{original.name}",
        )
