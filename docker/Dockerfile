# PHY6220 YoC 构建镜像（Linux x86_64）
#
# 说明：C-SKY 工具链为官方 x86_64 Linux 二进制、体积大且受授权约束，
#       不随镜像/仓库分发。请将其解压到宿主机目录后挂载到 /opt/csky_toolchain，
#       或在构建前 COPY 到镜像中（见 README）。
FROM python:3.11-slim

ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
        git openssh-client make xxd ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# 构建工具链：yoctools + SCons（固定版本，避免 imp/布局问题）
RUN pip install --no-cache-dir "yoctools==2.1.11" "scons==3.1.2" pyserial

# C-SKY 工具链（运行时挂载到此处）
ENV PATH="/opt/csky_toolchain/bin:${PATH}"
ENV CSKY_TOOLCHAIN_DIR=/opt/csky_toolchain
# 容器内直接用系统 Python，无需 venv
ENV YOC_WORKSPACE=/yoc_workspace
ENV YOC_VENV=/usr/local

WORKDIR /work
CMD ["bash"]