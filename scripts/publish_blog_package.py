#!/usr/bin/env python3
"""Validate one saved article package and, only with --publish, push it to main.

Package layout mirrors the repository: src/content/blog/SLUG.md and
public/images/blog/SLUG/{cover.webp,diagram.svg,...}. Supply a package outside
the checkout. No package files or source checkout files are modified.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

POSTS = Path("src/content/blog")
ASSETS = Path("public/images/blog")

def run(cwd, *args, data=None, capture=True, check=True):
    return subprocess.run(args, cwd=cwd, input=data, check=check,
                          stdout=subprocess.PIPE if capture else sys.stderr,
                          stderr=None)

def git(cwd, *args, **kw):
    return run(cwd, "git", "-c", "core.autocrlf=false", *args, **kw)

def report(status, post, sha=None, **kw):
    print(json.dumps(dict(status=status, article=post.as_posix(), sha=sha, **kw),
                     ensure_ascii=False), flush=True)

def payload(package):
    pages, assets, files = [], [], {}
    for entry in sorted(package.rglob("*")):
        if entry.is_symlink() or not (entry.is_file() or entry.is_dir()):
            raise ValueError(f"unsupported package entry: {entry}")
        if entry.is_dir():
            continue
        path = entry.relative_to(package)
        if path.parent == POSTS and path.suffix == ".md":
            pages.append(path)
        elif path.parent.parent == ASSETS and path.suffix in (".webp", ".svg"):
            assets.append(path)
        else:
            raise ValueError(f"unexpected package file: {path}")
        files[path] = entry.read_bytes()
        if not files[path]:
            raise ValueError(f"empty package file: {path}")
    if len(pages) != 1:
        raise ValueError("package must contain exactly one Markdown article")
    post = pages[0]
    if any(p.parent.name != post.stem for p in assets):
        raise ValueError("asset folder must exactly match the Markdown filename stem")
    if sum(p.suffix == ".webp" for p in assets) != 1 or not 1 <= sum(
            p.suffix == ".svg" for p in assets) <= 3:
        raise ValueError("package requires one WebP and one to three SVGs")
    md = files[post].decode("utf-8")
    local = set(re.findall(r"""(/images/blog/[^"'\s<>)]+)""", md))
    expected = {"/" + p.relative_to("public").as_posix() for p in assets}
    if expected != local:
        raise ValueError("all package assets must be referenced, with no outside local images")
    return post, files

def oid(data):
    import hashlib
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()

def existing(repo, base, path):
    r = git(repo, "ls-tree", "-z", base, "--", ":(literal)" + path.as_posix())
    if not r.stdout:
        return None
    return r.stdout.split(b"\t", 1)[0].split()[-1].decode()

def fetch(repo):
    git(repo, "fetch", "--no-tags", "origin", "refs/heads/main", capture=False)
    return git(repo, "rev-parse", "FETCH_HEAD").stdout.strip().decode()

def execute(package, repo, publish):
    post, files = payload(package)
    if git(repo, "rev-parse", "--show-object-format").stdout.strip() != b"sha1":
        raise ValueError("expected a SHA-1 repository")
    base = fetch(repo)
    found = {p: existing(repo, base, p) for p in files}
    if all(found[p] == oid(b) for p, b in files.items()):
        sha = git(repo, "log", "-1", "--format=%H", base, "--",
                  ":(literal)" + post.as_posix()).stdout.strip().decode()
        report("already_present_check_production", post, sha)
        return
    if any(found.values()):
        raise ValueError("package overlaps remote main; will not overwrite")
    with tempfile.TemporaryDirectory(prefix="blog-publish-") as tmp:
        work = Path(tmp).resolve() / "checkout"
        git(repo, "worktree", "add", "--detach", str(work), base, capture=False)
        try:
            for p, b in files.items():
                dst = work / p
                if dst.exists() or dst.is_symlink() or work not in dst.resolve().parents:
                    raise ValueError(f"unsafe destination: {p}")
                dst.parent.mkdir(parents=True, exist_ok=True)
                dst.write_bytes(b)
            for checker in ("check_blog_post.py", "validate_blog_assets.py"):
                run(work, sys.executable, "scripts/" + checker, post.as_posix(), capture=False)
            npm = shutil.which("npm.cmd" if os.name == "nt" else "npm")
            if not npm:
                raise ValueError("npm is required")
            run(work, npm, "ci", "--no-audit", "--no-fund", capture=False)
            run(work, npm, "run", "build", capture=False)
            if not publish:
                report("validated_no_push", post, base=base)
                return
            for p, b in files.items():
                git(work, "add", "--", ":(literal)" + p.as_posix())
                actual = git(work, "rev-parse", ":" + p.as_posix()).stdout.strip().decode()
                if actual != oid(b):
                    raise ValueError(f"staged bytes differ from saved package: {p}")
            staged = set(git(work, "diff", "--cached", "--name-only", "-z").stdout
                         .decode("utf-8").rstrip("\0").split("\0"))
            if staged != {p.as_posix() for p in files}:
                raise ValueError("staged paths differ from saved package")
            git(work, "commit", "-m", "blog: publish " + post.stem, capture=False)
            sha = git(work, "rev-parse", "HEAD").stdout.strip().decode()
            report("push_pending", post, sha)
            result = git(work, "push", "origin", "HEAD:refs/heads/main", capture=False, check=False)
            remote = fetch(work)
            if git(work, "merge-base", "--is-ancestor", sha, remote, check=False).returncode:
                raise RuntimeError(f"publishing SHA {sha} is not on origin/main; push exit {result.returncode}; keep package and investigate")
            report("pushed_check_production", post, sha,
                   checks=f"https://github.com/Sggg5/blog/commit/{sha}/checks")
        finally:
            git(repo, "worktree", "remove", "--force", str(work), capture=False)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("package", type=Path)
    p.add_argument("--publish", action="store_true", help="allow one fast-forward push to origin/main")
    a = p.parse_args()
    repo = Path(__file__).resolve().parents[1]
    package = a.package.resolve(strict=True)
    if not package.is_dir() or repo == package or repo in package.parents or package in repo.parents:
        p.error("provide a package directory outside this checkout")
    try:
        execute(package, repo, a.publish)
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as exc:
        sys.exit(f"BLOG_NOT_RELEASED: {exc}")

if __name__ == "__main__":
    main()
