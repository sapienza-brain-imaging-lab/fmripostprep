# fmripostprep

Adds what fMRIPrep does not create to a dataset it has already processed. The image is
based on that of fMRIPrep, which provides ANTs, Connectome Workbench and TemplateFlow,
but it is not meant to preprocess data.

```bash
docker run --rm \
    -v /path/to/bids:/in \
    -v /path/to/work:/work \
    -v /path/to/templateflow:/templateflow \
    -v /path/to/freesurfer_license.txt:/run/secrets/freesurfer_license:ro \
    ghcr.io/sapienza-brain-imaging-lab/fmripostprep [PARTICIPANT ...]
```

Without participants, the whole dataset is processed. Only missing files are created, so
it can be launched again at any time, e.g. when there are new participants. If something
fails, everything else is completed anyway, and the failures are listed at the end.

The network is needed the first time, for TemplateFlow and for the group files.

## In `derivatives/fmriprep`

If there is no T1w image in MNI152NLin6Asym at 1 mm, fMRIPrep is launched to create its
standard anatomical outputs from the existing ones (`--derivatives`): the normalization
is only computed if its transforms are missing. fMRIPrep writes elsewhere, and only the
new files are copied, so that its reports are not replaced.

## In `derivatives/fmripostprep`

For each participant, or session, with the same names as fMRIPrep:

| Files                                                     | Contents                              |
| --------------------------------------------------------- | ------------------------------------- |
| `space-MNI152NLin6Asym_res-1_desc-brain_mask`             | only if fMRIPrep did not create it    |
| `space-MNI152NLin6Asym_res-1_desc-preproc_T2w`            | without the skull, like the T1w       |
| `space-MNI152NLin6Asym_res-1_desc-head_{T1w,T2w}`         | with the skull                        |
| `hemi-?_space-fsLR_den-32k_{inflated,vinflated}`          | inflated surfaces, native coordinates |
| `hemi-?_space-MNI152NLin6Asym_den-32k_*.surf.gii`         | all surfaces, standard coordinates    |
| `desc-destrieux2009_dseg.nii.gz`                          | Destrieux atlas, native space         |
| `space-MNI152NLin6Asym_res-{1,2}_desc-destrieux2009_dseg` | same, standard space                  |
| `hemi-?_desc-destrieux2009_dseg.label.gii`                | same, native surface                  |
| `space-fsLR_den-91k_desc-destrieux2009_dseg.dlabel.nii`   | same, fsLR 32k surface                |

The surfaces that fMRIPrep calls `space-fsLR` have the vertices of fsLR, but the
coordinates of the T1w image. Those called `space-MNI152NLin6Asym` have the same vertices,
so they can show the same maps, and the coordinates of the volumetric part of CIFTI files.
The average surfaces of the group have these coordinates too, and hence the same name.

The atlas needs the FreeSurfer outputs, in `derivatives/fmriprep/sourcedata/freesurfer`
or in `derivatives/freesurfer`.

In `group-all/anat`, what is needed to show the results of groups. Nothing is included in
this image: everything is downloaded from public sources, at fixed versions, except for the
Destrieux atlas, which comes with the FreeSurfer of fMRIPrep.

| Files                                     | Contents                                                                               | Source                        |
| ----------------------------------------- | -------------------------------------------------------------------------------------- | ----------------------------- |
| `space-MNI152NLin6Asym_desc-Colin27_T1w`  | Colin27, normalized with ANTs                                                          | TemplateFlow                  |
| `seg-HarvardOxford{Cortical,Subcortical}` | Harvard-Oxford, threshold 25%                                                          | TemplateFlow                  |
| `seg-JHU{Labels,Tracts}`                  | JHU white matter, threshold 25%                                                        | FSL                           |
| `hemi-?_space-MNI152NLin6Asym_den-32k_*`  | HCP S1200 average surfaces, fsLR                                                       | [ciftify], [hcp-utils] (flat) |
| `sulc`                                    | HCP S1200 average sulcal depth                                                         | [ciftify]                     |
| `seg-{HCPMMP,YeoRSN7,YeoRSN17,Power11}`   | cortical parcellations                                                                 | [ciftify]                     |
| `seg-{Brodmann,Composite,Gordon333}`      | cortical parcellations                                                                 | [fs_LR_32]                    |
| `seg-ColeAnticevic`                       | cortical and subcortical networks                                                      | [ColeAnticevicNetPartition]   |
| `seg-Destrieux2009`                       | Destrieux atlas of `fsaverage`, with the numbers, names and colors of the participants | FreeSurfer                    |

The original files have their own terms of use, in particular those of HCP and FSL.
