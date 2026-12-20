#!/usr/bin/env python3
"""Opt-in Stage 0 connectivity checks for the geographic providers.

This is a developer verification script, not an installed SeisCanvas module.
It uses only the Python standard library, downloads into a TemporaryDirectory,
and removes that directory when it exits.  It downloads the three small
Natural Earth coastline archives and a small ETOPO 2022 subset (a few MiB in
total).  ETOPO and GEBCO global grids are checked with HEAD and short Range
requests only.

Usage:
    python3 scripts/verify_geo_providers.py

Exit status is 0 only when every expected HTTP, size, checksum, container, and
basic format check succeeds.  This is a point-in-time check, not a licence
grant or a guarantee that an upstream URL will remain unchanged.
"""

import datetime as dt
import hashlib
import os
import struct
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

USER_AGENT = "SeisCanvas-Stage0/0.1 (+geo-provider-verification)"
SOCKET_TIMEOUT_SECONDS = 120

NATURAL_EARTH = [
    {
        "resolution": "110m",
        "url": "https://naturalearth.s3.amazonaws.com/110m_physical/ne_110m_coastline.zip",
        "version_id": "bfe13oET4y5D2LgIT1XQFxya38nMaYlc",
        "bytes": 85352,
        "sha256": "664449b39070027e882abb295974d182afec18ca21107273d17e9e8bf6f64817",
        "page_version": "4.1.0",
        "archive_version": "4.1.0",
    },
    {
        "resolution": "50m",
        "url": "https://naturalearth.s3.amazonaws.com/50m_physical/ne_50m_coastline.zip",
        "version_id": "JGeWjMtk0ugHfGFxdAGHgiLeEltMQ2.D",
        "bytes": 455936,
        "sha256": "640f805509b822f57f4840a2e18d9ff2412cf1cf6976124701c2789436166fde",
        "page_version": "4.0.0",
        "archive_version": "4.1.0",
    },
    {
        "resolution": "10m",
        "url": "https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_coastline.zip",
        "version_id": "Ejm2Yg2h6.L.NWzjo_620Oh1FTAlvlri",
        "bytes": 3069451,
        "sha256": "bfa04cdbcbef07ef90dfca1dabb48062eca29900a113df0f389303e255484017",
        "page_version": "4.1.0",
        "archive_version": "5.0.0-pre9",
    },
]

ETOPO_60S_SURFACE_URL = (
    "https://www.ngdc.noaa.gov/mgg/global/relief/ETOPO2022/data/60s/"
    "60s_surface_elev_gtif/ETOPO_2022_v1_60s_N90W180_surface.tif"
)
ETOPO_60S_BYTES = 465969062
ETOPO_60S_FIRST_512_SHA256 = (
    "8d5f421bd1c1d186239d6bdbd3a8b2c312599b02837fb6d9787183ba65f40ab2"
)
ETOPO_15S_SUBSET = (
    "https://oceanwatch.pifsc.noaa.gov/erddap/griddap/"
    "ETOPO_2022_v1_15s.nc?"
    + urllib.parse.quote(
        "z[(33.0):1:(33.5)][(112.0):1:(112.5)]", safe=""
    )
)

GEBCO_2026_NETCDF_URL = (
    "https://dap.ceda.ac.uk/bodc/gebco/global/gebco_2026/"
    "ice_surface_elevation/netcdf/GEBCO_2026.nc?download=1"
)
GEBCO_2026_BYTES = 7466018396


def utc_now():
    # Keep this standalone verification script runnable with the system Python 3.9.
    return dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")  # noqa: UP017


def request(url, method="GET", extra_headers=None):
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers, method=method)
    return urllib.request.urlopen(req, timeout=SOCKET_TIMEOUT_SECONDS)


def header(response, name):
    value = response.headers.get(name)
    return value.strip() if value else None


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def print_response(kind, url, response, measured_bytes=None, sha256=None):
    final_url = response.geturl()
    fields = [
        "time=" + utc_now(),
        kind,
        "url=" + url,
        "status=" + str(response.status),
        "content_type=" + str(header(response, "Content-Type")),
    ]
    if final_url != url:
        fields.append("final_url=" + final_url)
    if measured_bytes is not None:
        fields.append("bytes=" + str(measured_bytes))
    else:
        fields.append("content_length=" + str(header(response, "Content-Length")))
    if sha256:
        fields.append("sha256=" + sha256)
    if header(response, "Content-Range"):
        fields.append("content_range=" + header(response, "Content-Range"))
    if header(response, "Last-Modified"):
        fields.append("last_modified=" + header(response, "Last-Modified"))
    print("  " + "\n  ".join(fields))


def check(condition, message, failures):
    if not condition:
        failures.append(message)
        print("  CHECK FAILED: " + message)
    return condition


def download_exact(url, destination, expected_bytes, failures):
    """Download a GET body with a hard byte cap; return (status, sha256)."""
    with request(url) as response:
        length = header(response, "Content-Length")
        if length is not None and int(length) != expected_bytes:
            check(
                False,
                f"Content-Length {length} != expected {expected_bytes}; refusing body",
                failures,
            )
            return response.status, None
        digest = hashlib.sha256()
        received = 0
        with open(destination, "wb") as output:
            while True:
                chunk = response.read(1024 * 1024)
                if not chunk:
                    break
                received += len(chunk)
                if received > expected_bytes:
                    check(False, "response exceeded expected byte cap", failures)
                    break
                output.write(chunk)
                digest.update(chunk)
        print_response(
            "GET", url, response, measured_bytes=received, sha256=digest.hexdigest()
        )
        return response.status, digest.hexdigest()


def check_coastlines(temp_dir, failures):
    print("\n== Natural Earth coastlines ==")
    for item in NATURAL_EARTH:
        resolution = item["resolution"]
        pinned_url = (
            item["url"] + "?versionId=" + urllib.parse.quote(item["version_id"], safe=".")
        )
        destination = os.path.join(temp_dir, f"ne_{resolution}_coastline.zip")
        try:
            status, actual_sha = download_exact(
                pinned_url, destination, item["bytes"], failures
            )
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            check(False, f"{resolution} download failed: {exc}", failures)
            continue
        check(status == 200, f"{resolution} HTTP status is not 200", failures)
        check(
            actual_sha == item["sha256"],
            f"{resolution} SHA-256 differs from the Stage 0 pin",
            failures,
        )
        try:
            with zipfile.ZipFile(destination) as archive:
                bad_member = archive.testzip()
                names = sorted(archive.namelist())
                stem = f"ne_{resolution}_coastline"
                required = sorted(
                    stem + suffix
                    for suffix in (
                        ".README.html",
                        ".VERSION.txt",
                        ".cpg",
                        ".dbf",
                        ".prj",
                        ".shp",
                        ".shx",
                    )
                )
                check(bad_member is None, f"{resolution} ZIP CRC failure", failures)
                check(names == required, f"{resolution} ZIP members differ", failures)
                version_bytes = archive.read(stem + ".VERSION.txt")
                archive_version = version_bytes.decode("utf-8-sig").strip()
                projection = archive.read(stem + ".prj").decode("utf-8")
                print(
                    f"  zip_members={len(names)} archive_version={archive_version} "
                    f"page_version={item['page_version']}"
                )
                print("  prj=" + projection)
                if archive_version != item["page_version"]:
                    print(
                        "  NOTE: download-page version and archive VERSION.txt disagree;"
                        " the SHA-256 pin is authoritative for this script."
                    )
        except (zipfile.BadZipFile, KeyError, UnicodeDecodeError) as exc:
            check(False, f"{resolution} ZIP validation failed: {exc}", failures)


def check_etopo(failures):
    print("\n== ETOPO 2022: global 60s surface GeoTIFF (HEAD + Range) ==")
    try:
        with request(ETOPO_60S_SURFACE_URL, method="HEAD") as response:
            print_response("HEAD", ETOPO_60S_SURFACE_URL, response)
            check(response.status == 200, "ETOPO 60s HEAD status is not 200", failures)
            check(
                header(response, "Content-Length") == str(ETOPO_60S_BYTES),
                "ETOPO 60s Content-Length differs from the Stage 0 observation",
                failures,
            )
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        check(False, f"ETOPO 60s HEAD failed: {exc}", failures)

    try:
        with request(
            ETOPO_60S_SURFACE_URL, extra_headers={"Range": "bytes=0-511"}
        ) as response:
            # Do not read a global body if a server ignores Range and returns 200.
            if not check(
                response.status == 206,
                "ETOPO 60s Range request did not return 206; body not read",
                failures,
            ):
                return
            body = response.read(513)
            digest = hashlib.sha256(body).hexdigest()
            print_response(
                "GET_RANGE bytes=0-511",
                ETOPO_60S_SURFACE_URL,
                response,
                measured_bytes=len(body),
                sha256=digest,
            )
            check(len(body) == 512, "ETOPO first Range returned != 512 bytes", failures)
            check(
                digest == ETOPO_60S_FIRST_512_SHA256,
                "ETOPO first-512-byte SHA-256 differs",
                failures,
            )
            check(body[:4] == b"II*\x00", "ETOPO range is not a little-endian TIFF", failures)
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        check(False, f"ETOPO 60s Range failed: {exc}", failures)

def parse_classic_netcdf_dimensions(data):
    """Read dimension sizes from a NetCDF classic-format header (CDF\\x01)."""
    if data[:4] != b"CDF\x01":
        return None
    position = 8  # magic + numrecs
    while position + 8 <= len(data):
        tag, count = struct.unpack_from(">II", data, position)
        position += 8
        if tag == 0:
            return None
        if tag == 10:  # NC_DIMENSION
            dimensions = []
            for _ in range(count):
                name_length = struct.unpack_from(">I", data, position)[0]
                position += 4 + name_length + ((4 - name_length % 4) % 4)
                size = struct.unpack_from(">I", data, position)[0]
                position += 4
                dimensions.append(size)
            return dimensions
        if tag == 12:  # NC_ATTRIBUTE
            for _ in range(count):
                name_length = struct.unpack_from(">I", data, position)[0]
                position += 4 + name_length + ((4 - name_length % 4) % 4)
                value_type = struct.unpack_from(">I", data, position)[0]
                position += 4
                values_length = struct.unpack_from(">I", data, position)[0]
                position += 4
                type_sizes = {1: 1, 2: 1, 3: 2, 4: 4, 5: 4, 6: 8}
                value_bytes = values_length * type_sizes.get(value_type, 1)
                position += value_bytes + ((4 - value_bytes % 4) % 4)
            continue
        return None
    return None


def check_etopo_subset(temp_dir, failures):
    print("\n== ETOPO 2022: 15s ice-surface subset via NOAA ERDDAP ==")
    destination = os.path.join(temp_dir, "etopo_2022_15s_subset.nc")
    try:
        with request(ETOPO_15S_SUBSET) as response:
            with open(destination, "wb") as output:
                received = 0
                while True:
                    chunk = response.read(1024 * 1024)
                    if not chunk:
                        break
                    received += len(chunk)
                    if received > 2 * 1024 * 1024:
                        check(False, "ETOPO subset exceeded 2 MiB cap", failures)
                        break
                    output.write(chunk)
            digest = sha256_file(destination)
            print_response(
                "GET", ETOPO_15S_SUBSET, response, measured_bytes=received, sha256=digest
            )
            print(
                "  NOTE: the ERDDAP response contains an access-time metadata field,"
                " so this SHA-256 is per-response evidence, not a dataset version pin."
            )
            check(response.status == 200, "ETOPO subset status is not 200", failures)
            with open(destination, "rb") as observed:
                header_bytes = observed.read(4096)
            check(header_bytes[:4] == b"CDF\x01", "subset is not NetCDF classic", failures)
            dimensions = parse_classic_netcdf_dimensions(header_bytes)
            print("  netcdf_classic_dimensions=" + repr(dimensions))
            check(
                dimensions == [121, 121],
                "ETOPO subset dimensions are not [121, 121]",
                failures,
            )
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        check(False, f"ETOPO subset download failed: {exc}", failures)


def check_gebco(failures):
    print("\n== GEBCO_2026 Grid: global NetCDF (HEAD + Range; candidate, not chosen) ==")
    try:
        with request(GEBCO_2026_NETCDF_URL, method="HEAD") as response:
            print_response("HEAD", GEBCO_2026_NETCDF_URL, response)
            check(response.status == 200, "GEBCO HEAD status is not 200", failures)
            check(
                header(response, "Content-Length") == str(GEBCO_2026_BYTES),
                "GEBCO Content-Length differs from the Stage 0 observation",
                failures,
            )
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        check(False, f"GEBCO HEAD failed: {exc}", failures)

    try:
        with request(
            GEBCO_2026_NETCDF_URL, extra_headers={"Range": "bytes=0-63"}
        ) as response:
            if not check(
                response.status == 206,
                "GEBCO Range request did not return 206; body not read",
                failures,
            ):
                return
            body = response.read(65)
            digest = hashlib.sha256(body).hexdigest()
            print_response(
                "GET_RANGE bytes=0-63",
                GEBCO_2026_NETCDF_URL,
                response,
                measured_bytes=len(body),
                sha256=digest,
            )
            check(len(body) == 64, "GEBCO Range returned != 64 bytes", failures)
            check(
                body[:8] == b"\x89HDF\r\n\x1a\n",
                "GEBCO bytes are not an HDF5/NetCDF4 signature",
                failures,
            )
    except (urllib.error.URLError, OSError, TimeoutError) as exc:
        check(False, f"GEBCO Range failed: {exc}", failures)


def main():
    failures = []
    print("SeisCanvas Stage 0 geographic-provider verification")
    print("utc_start=" + utc_now())
    with tempfile.TemporaryDirectory(prefix="seiscanvas-geo-verify-") as temp_dir:
        print("temporary_directory=" + temp_dir)
        check_coastlines(temp_dir, failures)
        check_etopo(failures)
        check_etopo_subset(temp_dir, failures)
        check_gebco(failures)
    print("\nutc_end=" + utc_now())
    if failures:
        print(f"RESULT=FAIL ({len(failures)} checks)")
        for failure in failures:
            print("  - " + failure)
        return 1
    print("RESULT=PASS")
    return 0


if __name__ == "__main__":
    if any(argument in ("-h", "--help") for argument in sys.argv[1:]):
        print(__doc__)
        sys.exit(0)
    if len(sys.argv) != 1:
        print("Usage: python3 scripts/verify_geo_providers.py", file=sys.stderr)
        sys.exit(2)
    sys.exit(main())
