# syntax=docker/dockerfile:1

FROM python:3.12-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app

# Dependencias del sistema para MariaDB, Pillow y WeasyPrint.
RUN apt-get update && apt-get upgrade -y --with-new-pkgs --no-remove && apt-get install -y --no-install-recommends \
    build-essential \
    pkg-config \
    default-libmysqlclient-dev \
    libmariadb3 \
    libpango-1.0-0 \
    libpangocairo-1.0-0 \
    libcairo2 \
    libgdk-pixbuf-2.0-0 \
    libffi-dev \
    shared-mime-info \
    fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt /app/requirements.txt

RUN python -m pip install --upgrade pip \
    && python -m pip install -r requirements.txt

COPY . /app

# No ejecutar el servidor como root.
RUN groupadd --system sipres \
    && useradd --system --gid sipres --home-dir /app sipres \
    && mkdir -p /app/staticfiles /app/media /app/staticfiles-curado /app/media-curado \
    && chown -R sipres:sipres /app

USER sipres

EXPOSE 8000

CMD ["gunicorn", "config.wsgi:application", \
     "--bind", "0.0.0.0:8000", \
     "--workers", "2", \
     "--timeout", "120", \
     "--access-logfile", "-", \
     "--error-logfile", "-"]

USER root
RUN python -m pip --isolated install --index-url https://pypi.org/simple --no-deps --only-binary=:all: --no-cache-dir setuptools==84.2.1
RUN <<'SEC06F_PURGE'
set -eu
export LC_ALL=C
pkgs="$(dpkg-query -W -f='${db:Status-Abbrev} ${binary:Package}\n' | awk '$1 == "ii" {print $2}' | grep -E '^(build-essential|dpkg-dev|pkg-config|pkgconf|pkgconf-bin|make|binutils(-[a-z0-9-]+)?|gcc(-[0-9]+)?|g\+\+(-[0-9]+)?|cpp(-[0-9]+)?|libc6-dev|libc-dev-bin|linux-libc-dev|default-libmysqlclient-dev|libmariadb-dev(-compat)?|libffi-dev|libgcc-[0-9]+-dev|libstdc\+\+-[0-9]+-dev|zlib1g-dev|libcrypt-dev|libnsl-dev|libtirpc-dev|libxcrypt-dev|libexpat1-dev|libssl-dev|libsqlite3-dev|libxml2-dev|libgmp-dev|liblzma-dev|libbz2-dev|uuid-dev|libncurses-dev|libreadline-dev|libgdbm-dev|libgdbm-compat-dev)(:[a-z0-9]+)?$' || true)"
[ -n "$pkgs" ]
# shell splitting is intentional: package names were matched by a fixed allowlist.
apt-get -o APT::Get::AutomaticRemove=false -s purge $pkgs > /tmp/sec06f-apt-plan
cat /tmp/sec06f-apt-plan
awk '$1 == "Remv" || $1 == "Purg" {print $2}' /tmp/sec06f-apt-plan > /tmp/sec06f-removed
[ -s /tmp/sec06f-removed ]
if grep -Ev '^((build-essential|dpkg-dev|pkg-config|pkgconf|pkgconf-bin|make|binutils(-[a-z0-9-]+)?|gcc(-[0-9]+)?|g\+\+(-[0-9]+)?|cpp(-[0-9]+)?|libc6-dev|libc-dev-bin|linux-libc-dev|default-libmysqlclient-dev|libmariadb-dev(-compat)?|libffi-dev|libgcc-[0-9]+-dev|libstdc\+\+-[0-9]+-dev|zlib1g-dev|libcrypt-dev|libnsl-dev|libtirpc-dev|libxcrypt-dev|libexpat1-dev|libssl-dev|libsqlite3-dev|libxml2-dev|libgmp-dev|liblzma-dev|libbz2-dev|uuid-dev|libncurses-dev|libreadline-dev|libgdbm-dev|libgdbm-compat-dev)|libgprofng0|libctf0|libbinutils)(:[a-z0-9]+)?$' /tmp/sec06f-removed; then echo 'El plan retira paquetes no autorizados'; exit 1; fi
if grep -Eq '^Inst ' /tmp/sec06f-apt-plan; then echo 'El plan instala paquetes no autorizados'; exit 1; fi
DEBIAN_FRONTEND=noninteractive apt-get -o APT::Get::AutomaticRemove=false purge -y $pkgs
rm -f /tmp/sec06f-apt-plan /tmp/sec06f-removed
apt-get clean
rm -rf /var/lib/apt/lists/*
SEC06F_PURGE
USER sipres
