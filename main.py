
#!/usr/bin/env python3
"""
FastCP Pro
Copy / Move utility with progress, speed, ETA, multithreading,
resume, checksum, exclude, dry-run and metadata preservation.

Install:
    pip install rich

Usage:
    python main.py cp -r source/ destination/
    python main.py mv source/ destination/
"""




"""
============================================================
                 FASTCP PRO - COMMAND GUIDE
============================================================

INSTALLATION:
    pip install rich

============================================================
1. COPY FILE
============================================================

# Copy satu file ke direktori tujuan
python main.py cp /home/user/file.iso /mnt/backup/


============================================================
2. COPY DIRECTORY (RECURSIVE)
============================================================

# Copy direktori beserta seluruh isi dan subdirektorinya
python main.py cp -r /home/user/data /mnt/backup/


============================================================
3. COPY MULTITHREADING
============================================================

# Copy menggunakan 8 worker paralel
python main.py cp -r --threads 8 /home/user/data /mnt/backup/


============================================================
4. COPY VERBOSE
============================================================

# Menampilkan detail file yang sedang diproses
python main.py cp -r -v /home/user/data /mnt/backup/


============================================================
5. COPY RESUME
============================================================

# Melanjutkan transfer dari file .fastcp.part
python main.py cp -r --resume /home/user/data /mnt/backup/


============================================================
6. COPY CHECKSUM SHA256
============================================================

# Memverifikasi integritas file menggunakan SHA-256
python main.py cp -r --checksum /home/user/data /mnt/backup/


============================================================
7. COPY PRESERVE METADATA
============================================================

# Mempertahankan permission dan timestamp
python main.py cp -r --preserve /home/user/data /mnt/backup/


============================================================
8. COPY NO-CLOBBER
============================================================

# Tidak menimpa file yang sudah ada di tujuan
python main.py cp -r --no-clobber /home/user/data /mnt/backup/


============================================================
9. COPY EXCLUDE
============================================================

# Mengecualikan file .tmp
python main.py cp -r --exclude "*.tmp" /home/user/data /mnt/backup/


# Mengecualikan beberapa ekstensi sekaligus
python main.py cp -r \
    --exclude "*.tmp" \
    --exclude "*.log" \
    --exclude "*.cache" \
    /home/user/data /mnt/backup/


============================================================
10. COPY KOMBINASI FITUR
============================================================

# 8 worker + resume + checksum + preserve
python main.py cp -r \
    --threads 8 \
    --resume \
    --checksum \
    --preserve \
    /home/user/data /mnt/backup/


============================================================
11. DRY RUN
============================================================

# Simulasi proses copy tanpa menyalin file
python main.py cp -r --dry-run /home/user/data /mnt/backup/


============================================================
12. MOVE FILE
============================================================

# Memindahkan satu file
python main.py mv /home/user/file.iso /mnt/backup/


============================================================
13. MOVE DIRECTORY
============================================================

# Memindahkan direktori beserta seluruh isinya
python main.py mv -r /home/user/data /mnt/backup/


============================================================
14. MOVE MULTITHREADING
============================================================

# Memindahkan direktori menggunakan 8 worker
python main.py mv -r --threads 8 /home/user/data /mnt/backup/


============================================================
15. MOVE CHECKSUM + PRESERVE
============================================================

# Move dengan verifikasi checksum dan preservasi metadata
python main.py mv -r \
    --threads 8 \
    --checksum \
    --preserve \
    /home/user/data /mnt/backup/


============================================================
16. COPY MULTIPLE FILES
============================================================

# Copy beberapa file sekaligus
python main.py cp \
    /home/user/file1.iso \
    /home/user/file2.iso \
    /home/user/file3.iso \
    /mnt/backup/


============================================================
17. INSTALL AS LINUX COMMAND
============================================================

# Berikan permission executable
chmod +x main.py

# Install sebagai command fastcp
sudo cp main.py /usr/local/bin/fastcp


============================================================
18. FASTCP COMMAND USAGE
============================================================

# Copy file
fastcp cp /home/user/file.iso /mnt/backup/

# Copy directory
fastcp cp -r /home/user/data /mnt/backup/

# Copy dengan 8 worker
fastcp cp -r --threads 8 /home/user/data /mnt/backup/

# Move file
fastcp mv /home/user/file.iso /mnt/backup/

# Move directory
fastcp mv -r /home/user/data /mnt/backup/

# Copy dengan resume dan checksum
fastcp cp -r --resume --checksum /home/user/data /mnt/backup/


============================================================
                 END OF COMMAND GUIDE
============================================================
"""
















import argparse
import fnmatch
import hashlib
import os
import shutil
import sys
import time

from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

from rich.console import Console
from rich.progress import (
    Progress,
    BarColumn,
    TextColumn,
    TaskProgressColumn,
    TransferSpeedColumn,
    TimeRemainingColumn,
    DownloadColumn,
)

console = Console()

CHUNK_SIZE = 4 * 1024 * 1024


# ============================================================
# FILE SCANNER
# ============================================================

def scan_source(source, excludes):
    """Collect files, directories and symlinks without following links."""

    items = []

    def excluded(path, relative):
        return any(
            fnmatch.fnmatch(str(relative), pattern)
            or fnmatch.fnmatch(path.name, pattern)
            for pattern in excludes
        )

    def walk(path, relative):
        if excluded(path, relative):
            return

        st = path.lstat()

        if path.is_symlink():
            items.append({
                "src": path,
                "rel": relative,
                "type": "symlink",
                "size": 0,
            })

        elif path.is_file():
            items.append({
                "src": path,
                "rel": relative,
                "type": "file",
                "size": st.st_size,
            })

        elif path.is_dir():
            items.append({
                "src": path,
                "rel": relative,
                "type": "dir",
                "size": 0,
            })

            for child in sorted(path.iterdir()):
                walk(child, relative / child.name)

        else:
            raise ValueError(f"Unsupported file type: {path}")

    walk(source, Path("."))
    return items


# ============================================================
# CHECKSUM
# ============================================================

def sha256_file(path):
    digest = hashlib.sha256()

    with open(path, "rb") as f:
        while True:
            data = f.read(CHUNK_SIZE)
            if not data:
                break
            digest.update(data)

    return digest.hexdigest()


# ============================================================
# FILE COPY
# ============================================================

def copy_file(src, dst, progress, global_task,
              checksum=False, resume=False, preserve=False,
              no_clobber=False):

    dst.parent.mkdir(parents=True, exist_ok=True)

    if no_clobber and dst.exists():
        progress.update(global_task, advance=src.stat().st_size)
        return "skipped"

    temp = dst.with_name(dst.name + ".fastcp.part")

    if resume and temp.exists():
        offset = temp.stat().st_size

        if offset > src.stat().st_size:
            temp.unlink()
            offset = 0
    else:
        offset = 0

        if temp.exists():
            temp.unlink()

    task = progress.add_task(
        src.name,
        total=src.stat().st_size,
        completed=offset,
    )

    try:
        with open(src, "rb") as source_file:
            if offset:
                source_file.seek(offset)

            mode = "ab" if offset else "wb"

            with open(temp, mode) as dest_file:
                while True:
                    chunk = source_file.read(CHUNK_SIZE)

                    if not chunk:
                        break

                    dest_file.write(chunk)

                    progress.update(
                        task,
                        advance=len(chunk),
                    )

                    progress.update(
                        global_task,
                        advance=len(chunk),
                    )

        if checksum:
            source_hash = sha256_file(src)
            destination_hash = sha256_file(temp)

            if source_hash != destination_hash:
                raise IOError(f"Checksum mismatch: {src}")

        if preserve:
            shutil.copystat(src, temp)

        os.replace(temp, dst)

        return "copied"

    finally:
        progress.remove_task(task)


# ============================================================
# SYMLINK COPY
# ============================================================

def copy_symlink(src, dst, no_clobber=False):

    dst.parent.mkdir(parents=True, exist_ok=True)

    if no_clobber and (dst.exists() or dst.is_symlink()):
        return "skipped"

    if dst.exists() or dst.is_symlink():
        if dst.is_dir() and not dst.is_symlink():
            shutil.rmtree(dst)
        else:
            dst.unlink()

    os.symlink(os.readlink(src), dst)

    return "copied"


# ============================================================
# REMOVE SOURCE
# ============================================================

def remove_source(path):

    if path.is_symlink() or path.is_file():
        path.unlink()

    elif path.is_dir():
        shutil.rmtree(path)


# ============================================================
# MAIN TRANSFER ENGINE
# ============================================================

def transfer(args):

    sources = [Path(s).absolute() for s in args.sources]
    destination = Path(args.destination).absolute()

    for src in sources:
        if not src.exists() and not src.is_symlink():
            raise FileNotFoundError(f"Source not found: {src}")

    if len(sources) > 1 and not destination.is_dir():
        raise ValueError(
            "Multiple sources require an existing destination directory."
        )

    if args.operation == "cp" and len(sources) == 1:
        if destination.is_dir():
            destination = destination / sources[0].name

    plans = []

    for src in sources:

        if len(sources) > 1:
            target = destination / src.name

        elif args.operation == "mv" and destination.is_dir():
            target = destination / src.name

        else:
            target = destination

        if src == target:
            raise ValueError("Source and destination are identical.")

        if src.is_dir() and not src.is_symlink():
            if target == src or target.is_relative_to(src):
                raise ValueError(
                    f"Cannot copy directory into itself: {src}"
                )

        items = scan_source(src, args.exclude)

        plans.append({
            "source": src,
            "target": target,
            "items": items,
        })

    total_size = sum(
        item["size"]
        for plan in plans
        for item in plan["items"]
    )

    console.print()
    console.print("[bold cyan]FastCP Pro[/bold cyan]")
    console.print(f"Operation : {args.operation.upper()}")
    console.print(f"Sources   : {len(sources)}")
    console.print(f"Threads   : {args.threads}")
    console.print(f"Total     : {total_size:,} bytes")
    console.print(f"Target    : {destination}")
    console.print()

    if args.dry_run:
        for plan in plans:
            console.print(
                f"[yellow]DRY-RUN[/yellow] "
                f"{plan['source']} -> {plan['target']}"
            )
        return

    start = time.time()

    copied_sources = []
    file_jobs = []
    directories = []

    for plan in plans:

        src = plan["source"]
        target = plan["target"]

        # Create directory structure.
        for item in plan["items"]:

            rel = item["rel"]

            dst = target if rel == Path(".") else target / rel

            if item["type"] == "dir":
                dst.mkdir(parents=True, exist_ok=True)

                directories.append(
                    (item["src"], dst)
                )

            elif item["type"] == "file":
                file_jobs.append(
                    (item["src"], dst, item["size"])
                )

            elif item["type"] == "symlink":
                file_jobs.append(
                    (item["src"], dst, 0)
                )

        copied_sources.append(src)

    stats = {
        "copied": 0,
        "skipped": 0,
        "errors": 0,
    }

    with Progress(
        TextColumn("[bold cyan]{task.description}"),
        BarColumn(bar_width=None),
        TaskProgressColumn(),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
        refresh_per_second=10,
    ) as progress:

        global_task = progress.add_task(
            "TOTAL",
            total=max(total_size, 1),
        )

        def worker(job):

            src, dst, size = job

            if src.is_symlink():
                result = copy_symlink(
                    src,
                    dst,
                    args.no_clobber,
                )

                return result

            return copy_file(
                src,
                dst,
                progress,
                global_task,
                checksum=args.checksum,
                resume=args.resume,
                preserve=args.preserve,
                no_clobber=args.no_clobber,
            )

        with ThreadPoolExecutor(
            max_workers=args.threads
        ) as executor:

            futures = {
                executor.submit(worker, job): job
                for job in file_jobs
            }

            for future in as_completed(futures):

                try:
                    result = future.result()
                    stats[result] += 1

                    if args.verbose:
                        src, dst, _ = futures[future]
                        console.print(
                            f"[green]{result}[/green] "
                            f"{src} -> {dst}"
                        )

                except Exception as error:
                    stats["errors"] += 1
                    console.print(
                        f"[red]ERROR: {error}[/red]"
                    )

        # Preserve directory metadata after file operations.
        if args.preserve and stats["errors"] == 0:
            for src, dst in reversed(directories):
                shutil.copystat(src, dst)

    # Move: delete source only if all copies succeeded.
    if args.operation == "mv" and stats["errors"] == 0:

        console.print("\n[cyan]Removing source files...[/cyan]")

        for src in copied_sources:
            remove_source(src)

    elapsed = time.time() - start

    console.print()
    console.print("[bold green]Transfer summary[/bold green]")
    console.print(f"Copied : {stats['copied']}")
    console.print(f"Skipped: {stats['skipped']}")
    console.print(f"Errors : {stats['errors']}")
    console.print(f"Time   : {elapsed:.2f} seconds")

    if elapsed > 0:
        console.print(
            f"Average: {total_size / elapsed / 1024 / 1024:.2f} MB/s"
        )

    if stats["errors"]:
        raise RuntimeError("Transfer completed with errors.")


# ============================================================
# ARGUMENT PARSER
# ============================================================

def main():

    parser = argparse.ArgumentParser(
        prog="fastcp",
        description="FastCP Pro - Advanced Copy and Move Utility",
    )

    subparsers = parser.add_subparsers(
        dest="operation",
        required=True,
    )

    for operation in ("cp", "mv"):

        sub = subparsers.add_parser(operation)

        sub.add_argument(
            "-r", "--recursive",
            action="store_true",
            help="Recursive directory transfer",
        )

        sub.add_argument(
            "-v", "--verbose",
            action="store_true",
            help="Show individual file operations",
        )

        sub.add_argument(
            "--threads",
            type=int,
            default=4,
            help="Number of parallel workers (default: 4)",
        )

        sub.add_argument(
            "--resume",
            action="store_true",
            help="Resume incomplete .fastcp.part files",
        )

        sub.add_argument(
            "--checksum",
            action="store_true",
            help="Verify files using SHA-256",
        )

        sub.add_argument(
            "--preserve",
            action="store_true",
            help="Preserve permission and timestamps",
        )

        sub.add_argument(
            "--exclude",
            action="append",
            default=[],
            help="Exclude files using glob patterns",
        )

        sub.add_argument(
            "--no-clobber",
            action="store_true",
            help="Never overwrite existing files",
        )

        sub.add_argument(
            "--dry-run",
            action="store_true",
            help="Preview without transferring",
        )

        sub.add_argument(
            "sources",
            nargs="+",
            help="Source files or directories",
        )

        sub.add_argument(
            "destination",
            help="Destination path",
        )

    args = parser.parse_args()

    if args.threads < 1:
        parser.error("--threads must be at least 1")

    try:
        transfer(args)

    except KeyboardInterrupt:
        console.print(
            "\n[red]Interrupted. Incomplete .part files may remain.[/red]"
        )
        sys.exit(130)

    except Exception as error:
        console.print(f"\n[bold red]ERROR: {error}[/bold red]")
        sys.exit(1)


if __name__ == "__main__":
    main()
