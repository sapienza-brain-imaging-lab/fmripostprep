"""What both the participants and the group need."""

import json
import os
import subprocess
import tempfile
from contextlib import contextmanager
from pathlib import Path

import nibabel as nib
import numpy as np
from nibabel import cifti2
from templateflow import api as templateflow

INPUT_DIR = Path(os.environ["FMRIPREP_INPUT_DIR"])
FMRIPREP_DIR = Path(os.environ["FMRIPREP_OUTPUT_DIR"])
OUTPUT_DIR = Path(os.environ["FMRIPOSTPREP_OUTPUT_DIR"])
WORK_DIR = Path(os.environ["FMRIPREP_WORK_DIR"])

SPACE = "MNI152NLin6Asym"
HEMISPHERES = {"L": "CIFTI_STRUCTURE_CORTEX_LEFT", "R": "CIFTI_STRUCTURE_CORTEX_RIGHT"}


def run_all(steps):
    """A failure does not prevent the other steps from being completed."""
    errors = []
    for step in steps:
        try:
            step()
        except Exception as error:
            errors.append(str(error))
    if errors:
        raise RuntimeError("\n".join(errors))


def run(*command):
    """Run a program, whose output is only shown if it fails."""
    command = [str(part) for part in command]
    result = subprocess.run(
        command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True
    )
    if result.returncode:
        output = result.stdout.strip()[-3000:]
        reason = output.rsplit("\n", 1)[-1].strip()
        # The first line is also shown in the final summary
        raise RuntimeError(
            f"{command[0]} failed: {reason}\n{' '.join(command)}\n{output}"
        )


@contextmanager
def new_files(folder):
    """
    A temporary folder, whose files are moved to the given one at the end: if
    anything fails, no incomplete file is left there.
    """
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".fmripostprep-") as name:
        temporary = Path(name)
        yield temporary
        for file in sorted(temporary.iterdir()):
            file.chmod(0o644)
            file.replace(folder / file.name)


def write_json(path, content):
    path.write_text(json.dumps(content, indent=2) + "\n")


def template(name, **entities):
    """A file of TemplateFlow, which is downloaded the first time."""
    entities = {"desc": None, "atlas": None, "extension": ".nii.gz", **entities}
    path = templateflow.get(name, raise_empty=True, **entities)
    if isinstance(path, list):
        raise RuntimeError(f"Several files of {name} match {entities}")
    return path


def grid(resolution):
    return template(SPACE, resolution=resolution, suffix="T1w")


def resample(source, target, transforms, reference, interpolation, data_type):
    """The transforms are in the order of ANTs: the last one is applied first."""
    command = ["antsApplyTransforms", "-d", "3", "-i", source, "-r", reference]
    for transform in transforms:
        command += ["-t", transform]
    run(*command, "-n", interpolation, "-u", data_type, "-o", target)


def cortex(hemisphere):
    """The vertices of the 32k mesh that belong to CIFTI files."""
    path = template(
        "fsLR",
        hemi=hemisphere,
        density="32k",
        desc="nomedialwall",
        suffix="dparc",
        extension=".label.gii",
    )
    return nib.load(path).darrays[0].data > 0


def save_labels(path, name, labels, table):
    """
    Save a CIFTI file with the labels of the 32k mesh of each hemisphere. The table
    gives the name and the RGBA color (0-1) of each label.
    """
    masks = {hemisphere: cortex(hemisphere) for hemisphere in HEMISPHERES}
    left, right = (
        cifti2.BrainModelAxis.from_mask(masks[hemisphere], name=structure)
        for hemisphere, structure in HEMISPHERES.items()
    )
    data = np.concatenate([labels[hemisphere][masks[hemisphere]] for hemisphere in "LR"])
    axes = (cifti2.LabelAxis([name], [table]), left + right)
    image = cifti2.Cifti2Image(data[np.newaxis].astype(np.float32), axes)
    image.nifti_header.set_intent("NIFTI_INTENT_CONNECTIVITY_DENSE_LABELS")
    image.to_filename(path)
