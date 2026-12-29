"""Publish the verified public build only, using a dedicated jailed FTPS login."""
import ftplib
import hashlib
import io
import os
from pathlib import Path
import ssl
import sys
import time
import unicodedata
import uuid

SERVER = "server15.hosting.reg.ru"
DIST = Path("dist")
ASSET_TYPES = {".jpg", ".jpeg", ".png", ".gif", ".jfif", ".svg", ".webp", ".avif",
               ".woff2", ".css", ".js", ".xml", ".html", ".pdf", ".pptx", ".txt", ".ico"}


def release():
    entries = {}
    for path in sorted(DIST.rglob("*")):
        if path.is_symlink():
            raise ValueError(f"Unexpected symlink {path}")
        if not path.is_file() or path.name == ".DS_Store":
            continue
        name = unicodedata.normalize("NFC", path.relative_to(DIST).as_posix())
        if name != ".htaccess" and (
            path.suffix.lower() not in ASSET_TYPES or
            any(s.startswith(".") for s in name.split("/")) or
            any(ord(c) < 32 for c in name) or name in entries
        ):
            raise ValueError(f"Check public file {name}")
        entries[name] = path
    for name in ("index.html", "404.html", "train/index.html", "robots.txt",
                 "sitemap-index.xml", "sitemap-0.xml", ".htaccess"):
        if not entries[name].stat().st_size:
            raise ValueError(f"Empty file {name}")
    if b"https://timestable.ru/sitemap-index.xml" not in entries["robots.txt"].read_bytes():
        raise ValueError("Unexpected sitemap domain")
    return entries


def read_file(ftp, name):
    data = io.BytesIO()
    try:
        ftp.retrbinary("RETR " + name, data.write, 65536)
    except ftplib.error_perm as e:
        if str(e).startswith("550"):
            return None
        raise
    return data.getvalue()


def upload(ftp, name, data):
    # Publish atomically in the destination directory. Keep old assets for cached pages.
    temp = (Path(name).parent / (".deploy-" + uuid.uuid4().hex)).as_posix()
    ftp.storbinary("STOR " + temp, io.BytesIO(data), 65536)
    if read_file(ftp, temp) != data:
        raise ValueError(f"Unverified upload {name}")
    ftp.rename(temp, name)
    if read_file(ftp, name) != data:
        raise ValueError(f"Unexpected server response {name}")


def order(name):
    if name in ("sitemap-index.xml", "robots.txt"):
        return 4
    if name.endswith(".xml"):
        return 3
    if name == "index.html":
        return 2
    return int(name.endswith(".html"))


def deploy(files):
    with ftplib.FTP_TLS(context=ssl.create_default_context(), timeout=35) as ftp:
        ftp.connect(SERVER, 21)
        ftp.login(os.environ["REG_FTP_USER"], os.environ["REG_FTP_PASSWORD"])
        ftp.prot_p()
        if ftp.pwd() != "/" or b"https://timestable.ru/sitemap-index.xml" not in (read_file(ftp, "robots.txt") or b""):
            raise ValueError("The FTPS account must start at the TimesTable document root")
        # Keep server redirects under explicit change control.
        if read_file(ftp, ".htaccess") != files[".htaccess"].read_bytes():
            raise ValueError("Review .htaccess on the server before deploying")
        changes = 0
        dirs = set()
        for i, name in enumerate(sorted(files, key=order), 1):
            if name == ".htaccess":
                continue
            data = files[name].read_bytes()
            if read_file(ftp, name) != data:
                for folder in reversed(Path(name).parents):
                    if folder == Path(".") or folder in dirs:
                        continue
                    try:
                        ftp.mkd(folder.as_posix())
                    except ftplib.error_perm as e:
                        if not str(e).startswith("550"):
                            raise
                    dirs.add(folder)
                upload(ftp, name, data)
                changes += 1
                print("Published", name, flush=True)
            if i % 50 == 0:
                print("Checked", i, "files", flush=True)
        print(f"Verified {len(files)} files, published {changes}")


if __name__ == "__main__":
    files = release()
    print("Verified build", len(files), "files. Rule checksum", hashlib.sha256(files[".htaccess"].read_bytes()).hexdigest(), flush=True)
    if "--check-only" not in sys.argv:
        for attempt in range(3):
            try:
                deploy(files)
                break
            except (OSError, EOFError, ftplib.error_temp) as error:
                print("Connection issue", type(error).__name__, flush=True)
                if attempt == 2:
                    raise
                time.sleep(5 * (attempt+1))
