"""
Add what fMRIPrep does not create to a dataset it has already processed:

    fmripostprep [PARTICIPANT ...]      all of them, if not specified

Only missing files are created. See README.md.
"""

import argparse
import sys

from . import group, participant
from .tools import FMRIPREP_DIR, OUTPUT_DIR, write_json


def write_dataset_files():
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    write_json(
        OUTPUT_DIR / "dataset_description.json",
        {
            "Name": "fmripostprep",
            "BIDSVersion": "1.9.0",
            "DatasetType": "derivative",
            "GeneratedBy": [{"Name": "fmripostprep"}],
            "SourceDatasets": [{"URL": "../fmriprep"}],
        },
    )
    (OUTPUT_DIR / ".bidsignore").write_text("*.surf.gii\ngroup-*/\n")


def main():
    parser = argparse.ArgumentParser(prog="fmripostprep", description=__doc__)
    parser.add_argument("participants", nargs="*", metavar="PARTICIPANT")
    names = {name.removeprefix("sub-") for name in parser.parse_args().participants}
    if not FMRIPREP_DIR.is_dir():
        sys.exit(f"Error: {FMRIPREP_DIR} does not exist")

    anatomies = participant.find_anatomies()
    unknown = names - {anatomy.participant for anatomy in anatomies}
    write_dataset_files()

    failed = [f"sub-{name}: no anatomy preprocessed by fMRIPrep" for name in unknown]
    if not anatomies and not names:
        failed.append(
            "No participant: there is no readable "
            f"{FMRIPREP_DIR}/sub-*/[ses-*/]anat/*_desc-preproc_T1w.nii.gz"
        )
    steps = [
        (anatomy.name, anatomy.complete)
        for anatomy in anatomies
        if not names or anatomy.participant in names
    ]
    # A failure does not prevent the others from being processed
    for name, complete in [*steps, ("group-all", group.complete)]:
        print(f"== {name}")
        try:
            complete()
        except Exception as error:
            print(f"Error: {error}")
            failed.append(f"{name}: {str(error).splitlines()[0]}")
    participant.remove_old_tables()

    if failed:
        sys.exit("\nNot completed:\n" + "\n".join(failed))


if __name__ == "__main__":
    main()
