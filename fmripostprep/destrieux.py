"""The surfaces of the Destrieux atlas, as FreeSurfer annotates them."""

import csv
from pathlib import Path

import numpy as np
from nibabel import freesurfer, gifti

from .tools import save_labels

NAME = "Destrieux 2009"
TABLE = Path(__file__).parent / "desc-destrieux2009_dseg.tsv"
# In the table, the regions of each hemisphere follow the order of FreeSurfer
OFFSET = {"L": 11100, "R": 12100}


def read_table():
    """The name and the RGBA color (0-1) of each region of the cortex."""
    table = {0: ("???", (0.0, 0.0, 0.0, 0.0))}
    with TABLE.open() as file:
        for row in csv.DictReader(file, delimiter="\t"):
            index = int(row["index"])
            if index > OFFSET["L"]:
                color = bytes.fromhex(row["color"].removeprefix("#"))
                table[index] = (row["name"], (*(c / 255 for c in color), 1.0))
    return table


def import_annotation(annotation, target, hemisphere):
    """Save the annotation of a hemisphere as GIFTI, with the numbers of the table."""
    offset = OFFSET[hemisphere]
    table = {
        key: value
        for key, value in read_table().items()
        if key == 0 or offset < key < offset + 100
    }
    # The first two are the unknown regions, with or without a label
    indices = freesurfer.read_annot(annotation)[0]
    labels = np.where(indices > 0, indices + offset, 0)
    # Not in the table: the medial wall
    labels[~np.isin(labels, [*table])] = 0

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
        meta=gifti.GiftiMetaData(Name=NAME),
    )
    gifti.GiftiImage(
        darrays=[data],
        labeltable=label_table,
        meta=gifti.GiftiMetaData(AnatomicalStructurePrimary=structure),
    ).to_filename(target)


def save_cifti(path, labels):
    """From those of the 32k mesh of each hemisphere."""
    save_labels(path, NAME, labels, read_table())
