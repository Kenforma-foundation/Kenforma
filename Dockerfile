# Kenforma headless CAD + OpenCASCADE 8.0.1.2 container
FROM condaforge/miniforge3:latest

WORKDIR /workspace/kenforma

# Install OpenCASCADE 8.0.1.2 and core scientific dependencies from conda-forge
COPY docker/environment-occ.yml /tmp/environment-occ.yml
RUN mamba create -y -n kenforma-occ -c conda-forge \
        python=3.12 \
        pythonocc-core=8.0.1.2 \
        numpy scipy sympy pint fonttools pytest pip \
    && mamba clean -afy

ENV PATH="/opt/conda/envs/kenforma-occ/bin:${PATH}"
ENV MPLCONFIGDIR="/tmp/mpl"
ENV QT_QPA_PLATFORM="offscreen"

COPY . /workspace/kenforma
RUN pip install --no-deps --no-build-isolation -e .

ENTRYPOINT ["kenforma"]
CMD ["--help"]
