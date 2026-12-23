FROM nipreps/fmriprep:26.0.0
LABEL maintainer="Gaspare Galati <gaspare.galati@uniroma1.it>"

COPY fmripostprep /opt/fmripostprep/fmripostprep

VOLUME [ "/in", "/work", "/templateflow" ]

ENV PYTHONPATH=/opt/fmripostprep \
	PYTHONUNBUFFERED=1 \
	MAX_MEMORY_MB=50000 \
	TEMPLATEFLOW_HOME=/templateflow \
	FMRIPREP_INPUT_DIR=/in \
	FMRIPREP_OUTPUT_DIR=/in/derivatives/fmriprep \
	FMRIPOSTPREP_OUTPUT_DIR=/in/derivatives/fmripostprep \
	FMRIPREP_WORK_DIR=/work \
	FS_LICENSE=/run/secrets/freesurfer_license

ENTRYPOINT [ "python", "-m", "fmripostprep" ]
