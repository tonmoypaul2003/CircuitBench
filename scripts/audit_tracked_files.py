"""Report identical tracked files without changing the workspace."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
from subprocess import check_output


def main():
    root = Path(__file__).resolve().parents[1]
    entries = check_output(["git", "ls-files", "-z", "--cached"], cwd=root)
    candidates = defaultdict(list)
    for entry in set(entries.split(b"\0")) - {b""}:
        path = root / entry.decode("utf-8")
        if path.is_file() and not path.is_symlink():
            candidates[path.stat().st_size].append(path)

    duplicates = []
    for same_size in candidates.values():
        if len(same_size) < 2:
            continue
        hashes = defaultdict(list)
        for path in sorted(same_size):
            digest = sha256()
            with path.open("rb") as source:
                for chunk in iter(lambda: source.read(1024 * 1024), b""):
                    digest.update(chunk)
            hashes[digest.hexdigest()].append(path.relative_to(root))
        duplicates.extend(group for group in hashes.values() if len(group) > 1)
    for group in sorted(duplicates):
        print("Identical:", *(path.as_posix() for path in group), sep="\n  ")
    print(f"{len(duplicates)} duplicate groups among {sum(map(len, candidates.values()))} tracked files.")


if __name__ == "__main__":
    main()
