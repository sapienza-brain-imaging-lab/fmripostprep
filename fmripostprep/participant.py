"""What is added to each anatomy preprocessed by fMRIPrep."""

import csv
import os
import re
import shutil
from pathlib import Path

import nibabel as nib
import numpy as np
from nibabel import freesurfer, gifti

from .tools import (
    FMRIPREP_DIR,
    HEMISPHERES,
    INPUT_DIR,
    OUTPUT_DIR,
    SPACE,
    WORK_DIR,
    grid,
    new_files,
    resample,
    run,
    run_all,
    save_labels,
    template,
    write_json,
)

STANDARD = f"space-{SPACE}_res-1"
# Surfaces that have the coordinates of a brain, unlike the inflated ones
FOLDED = ("white", "pial", "midthickness")
ATLAS = "desc-destrieux2009_dseg"
ATLAS_TABLE = Path(__file__).parent / f"{ATLAS}.tsv"
# In the table, the regions of each hemisphere follow the order of FreeSurfer
ATLAS_OFFSET = {"L": 11100, "R": 12100}


def find_anatomies():
    """Usually one per participant, or one per session."""
    pattern = "anat/*_desc-preproc_T1w.nii.gz"
    paths = [*FMRIPREP_DIR.glob(f"sub-*/{pattern}")]
    paths += FMRIPREP_DIR.glob(f"sub-*/ses-*/{pattern}")
    return [Anatomy(path) for path in sorted(paths) if "_space-" not in path.name]


def remove_old_tables():
    """Those of freeimport, when no segmentation needs them any more."""
    if any(FMRIPREP_DIR.glob("sub-*/**/anat/*destrieux2009*")):
        return
    for table in FMRIPREP_DIR.glob("*destrieux2009_dseg.tsv"):
        table.unlink()


class Anatomy:
    def __init__(self, t1w):
        self.t1w = t1w
        self.source = t1w.parent
        self.prefix = t1w.name.removesuffix("_desc-preproc_T1w.nii.gz")
        folders = self.source.relative_to(FMRIPREP_DIR).parts[:-1]
        self.participant = folders[0].removeprefix("sub-")
        self.session = folders[1].removeprefix("ses-") if len(folders) > 1 else None
        self.name = "_".join(folders)
        self.target = OUTPUT_DIR.joinpath(*folders, "anat")

    def complete(self):
        run_all((self.add_volumes, self.add_surfaces, self.add_atlas))

    def preprocessed(self, name):
        """A file of fMRIPrep."""
        return self.source / f"{self.prefix}_{name}"

    def required(self, name):
        path = self.preprocessed(name)
        if not path.exists() or path.stat().st_size == 0:
            raise RuntimeError(f"{path} is missing or empty")
        return path

    def missing(self, names):
        """Those that neither fMRIPrep nor this program have created."""
        return [
            name
            for name in names
            if not (self.target / f"{self.prefix}_{name}").exists()
            and not self.is_from_fmriprep(name)
        ]

    def is_from_fmriprep(self, name):
        """Unlike fMRIPrep, freeimport did not describe its standard images."""
        path = self.preprocessed(name)
        return path.exists() and Path(f"{str(path).split('.nii')[0]}.json").exists()

    def remove_old(self, *patterns):
        """Files that freeimport added to those of fMRIPrep, once replaced."""
        for pattern in patterns:
            for path in self.source.glob(f"{self.prefix}_{pattern}"):
                if not self.is_from_fmriprep(path.name[len(self.prefix) + 1 :]):
                    print(f"Removing {path.name}, created by freeimport")
                    path.unlink()

    # --- Volumes ---

    def normalize(self):
        """Let fMRIPrep create its standard outputs, from what it has already done."""
        if self.is_from_fmriprep(f"{STANDARD}_desc-preproc_T1w.nii.gz"):
            return
        self.required("desc-preproc_T1w.nii.gz")
        print(f"Running fMRIPrep to create the images in {SPACE}")
        # Not in its own folder, where it would replace the reports
        folder = WORK_DIR / "fmripostprep" / self.name
        output, work = folder / "out", folder / "work"
        command = ["fmriprep", INPUT_DIR, output, "participant"]
        command += ["--participant-label", self.participant]
        if self.session:
            command += ["--session-label", self.session]
            command += ["--subject-anatomical-reference", "sessionwise"]
        command += ["--anat-only", "--fs-no-reconall", "--ignore", "t2w"]
        command += ["--derivatives", f"fmriprep={FMRIPREP_DIR}"]
        command += ["--output-spaces", f"{SPACE}:res-1"]
        command += ["--skip-bids-validation", "--notrack", "--work-dir", work]
        command += ["--mem", os.environ["MAX_MEMORY_MB"]]
        run(*command, "--fs-license-file", os.environ["FS_LICENSE"])

        # The transforms are only there if they were missing
        created = output / self.source.relative_to(FMRIPREP_DIR)
        files = [*created.glob(f"*{SPACE}*")]
        if not any(file.name.endswith("_desc-preproc_T1w.nii.gz") for file in files):
            raise RuntimeError(f"fMRIPrep did not create any image in {SPACE}")
        with new_files(self.source) as temporary:
            for file in files:
                # Taken from the name of the T1w image, when it is not a raw one
                name = re.sub(r"_desc-preproc(_dseg|_probseg)", r"\1", file.name)
                shutil.copyfile(file, temporary / name)
        shutil.rmtree(folder)

    def add_volumes(self):
        """The standard images, including those that fMRIPrep does not create."""
        self.normalize()
        native_mask = self.required("desc-brain_mask.nii.gz")
        mask = f"{STANDARD}_desc-brain_mask"
        if self.missing([f"{mask}.nii.gz"]):
            print("Creating the brain mask")
            with new_files(self.target) as temporary:
                path = temporary / f"{self.prefix}_{mask}"
                self.to_standard(native_mask, f"{path}.nii.gz", "MultiLabel", "uchar")
                write_json(Path(f"{path}.json"), {"Type": "Brain"})

        # It may come from another acquisition, hence have another name
        t2w = next(
            (
                path
                for path in sorted(self.source.glob("*_desc-preproc_T2w.nii.gz"))
                if "_space-" not in path.name
            ),
            None,
        )
        # fMRIPrep only creates the T1w image, and without the skull
        self.add_image(self.t1w, f"{STANDARD}_desc-head_T1w")
        if t2w:
            self.add_image(t2w, f"{STANDARD}_desc-head_T2w")
            self.add_image(t2w, f"{STANDARD}_desc-preproc_T2w", native_mask)
        self.remove_old(f"{mask}.nii.gz", f"{STANDARD}_desc-preproc_T2w.nii.gz")

    def add_image(self, source, name, mask=None):
        if not self.missing([f"{name}.nii.gz"]):
            return
        print(f"Creating {name}")
        image = nib.load(source)
        data = image.get_fdata(dtype=np.float32)
        if mask:
            data = data * (np.asanyarray(nib.load(mask).dataobj) > 0)
        with new_files(self.target) as temporary:
            native = temporary / "native.nii.gz"
            nib.Nifti1Image(data, image.affine).to_filename(native)
            path = temporary / f"{self.prefix}_{name}"
            self.to_standard(native, f"{path}.nii.gz", "LanczosWindowedSinc", "float")
            native.unlink()
            write_json(Path(f"{path}.json"), {"SkullStripped": mask is not None})

    def to_standard(self, source, target, *options, resolution=1, first=()):
        transform = self.required(f"from-T1w_to-{SPACE}_mode-image_xfm.h5")
        resample(source, target, [transform, *first], grid(resolution), *options)

    # --- Surfaces ---

    def add_surfaces(self):
        """
        Those of fMRIPrep have the coordinates of the T1w image, although they are
        called fsLR because of their vertices. They are also created in standard
        space: the mesh is the same, and `space` refers to the coordinates.
        """
        for hemisphere in HEMISPHERES:
            native = f"hemi-{hemisphere}_space-fsLR_den-32k"
            self.inflate(native, lambda kind: self.surface(hemisphere, kind))

            standard = f"hemi-{hemisphere}_space-{SPACE}_den-32k"
            files = [f"{standard}_{kind}.surf.gii" for kind in FOLDED]
            if self.missing(files):
                print(f"Creating the surfaces of hemisphere {hemisphere} in {SPACE}")
                with new_files(self.target) as temporary:
                    for kind, file in zip(FOLDED, files):
                        self.normalize_surface(
                            self.surface(hemisphere, kind),
                            temporary / f"{self.prefix}_{file}",
                        )
            self.inflate(
                standard,
                lambda kind: self.target / f"{self.prefix}_{standard}_{kind}.surf.gii",
            )
        self.remove_old("hemi-?_space-fsLR_den-32k_*inflated.surf.gii")

    def inflate(self, name, find):
        files = [f"{name}_{kind}.surf.gii" for kind in ("inflated", "vinflated")]
        if not self.missing(files):
            return
        print(f"Inflating {name}")
        with new_files(self.target) as temporary:
            run(
                *("wb_command", "-surface-generate-inflated", find("midthickness")),
                *(temporary / f"{self.prefix}_{file}" for file in files),
                *("-iterations-scale", "0.75"),
            )

    def normalize_surface(self, source, target):
        # Points are transformed in the opposite direction to images
        transform = self.required(f"from-{SPACE}_to-T1w_mode-image_xfm.h5")
        image = nib.load(source)
        (points,) = image.get_arrays_from_intent("NIFTI_INTENT_POINTSET")
        # The axes of ANTs are LPS
        flip = np.array([-1, -1, 1])
        before, after = (target.with_suffix(f".{n}.csv") for n in ("before", "after"))
        table = np.column_stack([points.data * flip, np.zeros(len(points.data))])
        options = {"delimiter": ",", "header": "x,y,z,t", "comments": ""}
        np.savetxt(before, table, fmt="%.5f", **options)
        command = ("antsApplyTransformsToPoints", "-d", "3")
        run(*command, "-i", before, "-o", after, "-t", transform)
        moved = np.loadtxt(after, delimiter=",", skiprows=1)[:, :3] * flip
        before.unlink()
        after.unlink()
        points.data = moved.astype(np.float32)
        points.coordsys = gifti.GiftiCoordSystem(
            "NIFTI_XFORM_MNI_152", "NIFTI_XFORM_MNI_152", np.eye(4)
        )
        image.to_filename(target)

    def surface(self, hemisphere, kind):
        name = f"hemi-{hemisphere}_space-fsLR_den-32k"
        # Older versions of fMRIPrep have a description
        old = self.preprocessed(f"{name}_desc-preproc_{kind}.surf.gii")
        return old if old.exists() else self.required(f"{name}_{kind}.surf.gii")

    # --- Destrieux atlas ---

    def add_atlas(self):
        volumes = [
            f"{ATLAS}.nii.gz",
            f"space-{SPACE}_res-1_{ATLAS}.nii.gz",
            f"space-{SPACE}_res-2_{ATLAS}.nii.gz",
        ]
        surfaces = [f"hemi-{hemisphere}_{ATLAS}.label.gii" for hemisphere in HEMISPHERES]
        cifti = f"space-fsLR_den-91k_{ATLAS}.dlabel.nii"
        names = [*volumes, *surfaces, cifti]
        if any(not (self.target / f"{self.prefix}_{name}").exists() for name in names):
            print("Importing the Destrieux atlas from FreeSurfer")
            folder = self.find_freesurfer()
            with new_files(self.target) as temporary:
                paths = [temporary / f"{self.prefix}_{name}" for name in names]
                self.import_volumes(folder, temporary, paths[:3])
                self.import_surfaces(folder, temporary, paths[3:5], paths[5])
            shutil.copyfile(ATLAS_TABLE, OUTPUT_DIR / ATLAS_TABLE.name)
        self.remove_old("*destrieux2009*")

    def find_freesurfer(self):
        names = [f"sub-{self.participant}"]
        if self.session:
            names.insert(0, f"{names[0]}_ses-{self.session}")
        # The second one is that of older versions of fMRIPrep
        roots = ("sourcedata/freesurfer", "../freesurfer")
        for folder in (FMRIPREP_DIR / root / name for root in roots for name in names):
            if (folder / "mri/aparc.a2009s+aseg.mgz").exists():
                return folder
        raise RuntimeError(f"No complete FreeSurfer reconstruction of {self.name}")

    def import_volumes(self, folder, temporary, targets):
        source = nib.load(folder / "mri/aparc.a2009s+aseg.mgz")
        image = temporary / "atlas.nii.gz"
        data = np.asanyarray(source.dataobj).astype(np.int16)
        nib.Nifti1Image(data, source.affine).to_filename(image)
        to_t1w = self.required("from-fsnative_to-T1w_mode-image_xfm.txt")
        options = ("GenericLabel", "short")
        resample(image, targets[0], [to_t1w], self.t1w, *options)
        for resolution, target in enumerate(targets[1:], 1):
            self.to_standard(
                image, target, *options, resolution=resolution, first=[to_t1w]
            )
        image.unlink()

    def import_surfaces(self, folder, temporary, targets, cifti):
        with ATLAS_TABLE.open() as file:
            rows = [*csv.DictReader(file, delimiter="\t")]
        table = {0: ("???", (0.0, 0.0, 0.0, 0.0))}
        for row in rows:
            color = bytes.fromhex(row["color"].removeprefix("#"))
            table[int(row["index"])] = (row["name"], (*(c / 255 for c in color), 1.0))

        resampled = {}
        for (hemisphere, offset), target in zip(ATLAS_OFFSET.items(), targets):
            annotation = f"label/{hemisphere.lower()}h.aparc.a2009s.annot"
            # The first two are the unknown regions, with or without a label
            indices = freesurfer.read_annot(folder / annotation)[0]
            labels = np.where(indices > 0, indices + offset, 0)
            # Not in the table: the medial wall
            labels[~np.isin(labels, [*table])] = 0
            regions = {
                key: value
                for key, value in table.items()
                if key == 0 or offset < key < offset + 100
            }
            save_surface_labels(target, labels, regions, hemisphere)

            output = temporary / f"{hemisphere}.label.gii"
            run(
                *("wb_command", "-label-resample", target),
                self.sphere(hemisphere),
                template(
                    "fsLR",
                    space=None,
                    hemi=hemisphere,
                    density="32k",
                    suffix="sphere",
                    extension=".surf.gii",
                ),
                *("ADAP_BARY_AREA", output, "-largest", "-area-surfs"),
                self.required(f"hemi-{hemisphere}_midthickness.surf.gii"),
                self.surface(hemisphere, "midthickness"),
            )
            resampled[hemisphere] = nib.load(output).darrays[0].data
            output.unlink()
        cortical = {key: value for key, value in table.items() if key == 0 or key > 11100}
        save_labels(cifti, "Destrieux 2009", resampled, cortical)

    def sphere(self, hemisphere):
        name = f"hemi-{hemisphere}_space-fsLR_desc"
        msm = self.preprocessed(f"{name}-msmsulc_sphere.surf.gii")
        return msm if msm.exists() else self.required(f"{name}-reg_sphere.surf.gii")


def save_surface_labels(path, labels, table, hemisphere):
    label_table = gifti.GiftiLabelTable()
    for key, (name, color) in table.items():
        label = gifti.GiftiLabel(key, *color)
        label.label = name
        label_table.labels.append(label)
    structure = {"L": "CortexLeft", "R": "CortexRight"}[hemisphere]
    data = gifti.GiftiDataArray(
        labels.astype(np.int32),
        intent="NIFTI_INTENT_LABEL",
        datatype="NIFTI_TYPE_INT32",
        meta=gifti.GiftiMetaData(Name="Destrieux 2009"),
    )
    gifti.GiftiImage(
        darrays=[data],
        labeltable=label_table,
        meta=gifti.GiftiMetaData(AnatomicalStructurePrimary=structure),
    ).to_filename(path)
