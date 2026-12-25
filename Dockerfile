FROM ubuntu:22.04

# 1. Install Build Tools & BLAS/LAPACK (FAISS Dependencies)
RUN apt-get update && apt-get install -y \
    build-essential \
    cmake \
    wget \
    git \
    libopenblas-dev \
    ca-certificates \
    libgtest-dev \
    python3 \
    python3-pip \
    # Compiles gtest static library from source installed by libgtest-dev
    && cd /usr/src/googletest/googletest && cmake . && make && cp lib/*.a /usr/lib \
    && rm -rf /var/lib/apt/lists/*

# --- NEW FIX: UPGRADE CMAKE TO 3.28 ---
# FAISS requires CMake >= 3.24, but Ubuntu 22.04 only has 3.22.1
WORKDIR /tmp
RUN ARCH=$(uname -m) && \
    if [ "$ARCH" = "x86_64" ]; then \
    CMAKE_FILE="cmake-3.28.0-linux-x86_64.tar.gz"; \
    elif [ "$ARCH" = "aarch64" ]; then \
    CMAKE_FILE="cmake-3.28.0-linux-aarch64.tar.gz"; \
    else \
    echo "Unsupported architecture: $ARCH" && exit 1; \
    fi && \
    wget -q https://github.com/Kitware/CMake/releases/download/v3.28.0/$CMAKE_FILE && \
    tar -xzf $CMAKE_FILE --strip-components=1 -C /usr/local && \
    rm $CMAKE_FILE

# 2. Install FAISS from Source (C++ Native)
WORKDIR /faiss_build
RUN git clone --depth 1 https://github.com/facebookresearch/faiss.git .
RUN cmake -DFAISS_ENABLE_GPU=OFF \
    -DFAISS_ENABLE_PYTHON=OFF \
    -DBUILD_SHARED_LIBS=ON \
    -DBUILD_TESTING=OFF \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX=/usr/local \
    . && \
    make -j$(nproc) && \
    make install && \
    ldconfig

# 3. Install Python dependencies (cached independently of source edits)
WORKDIR /workspace
COPY api/requirements.txt /workspace/api/requirements.txt
RUN pip3 install --no-cache-dir -r /workspace/api/requirements.txt

# 4. Build C++ Core and Unit Tests (cached unless CMakeLists.txt, src/, or tests/ change)
COPY CMakeLists.txt /workspace/CMakeLists.txt
COPY src/ /workspace/src/
COPY tests/ /workspace/tests/
RUN cmake . && make -j$(nproc) && make install && ldconfig

# 5. Copy Python API and Pre-index Scripts
COPY api/ /workspace/api/
COPY scripts/ /workspace/scripts/

# 6. Runtime environment (writable HOME/cache for non-root hosts like Hugging Face Spaces)
ENV PYTHONPATH=/workspace
ENV FIN_INDEX_PATH=/app/nifty.faiss
ENV PYTHONUNBUFFERED=1
ENV HOME=/tmp
ENV XDG_CACHE_HOME=/tmp/.cache

# Switch to /app for execution
WORKDIR /app

# 7. Pre-index 5y Nifty 50 (^NSEI), Bank Nifty (^NSEBANK), and Nifty 50 constituents
RUN cd /workspace && python3 scripts/pre_index.py && \
    mv /workspace/nifty.faiss /workspace/nifty.faiss.meta /workspace/nifty.faiss.prices.csv /app/ && \
    chmod -R a+rX /app /workspace

EXPOSE 7860 8000

# Default command: start API server (HF Spaces uses PORT=7860; Railway/compose override PORT)
CMD ["sh", "-c", "uvicorn api.main:app --host 0.0.0.0 --port ${PORT:-7860}"]
