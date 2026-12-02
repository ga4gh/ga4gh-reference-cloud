"""Allowlist workflow sources (D20): GitHub repositories, pinning refs to commits, and TRS descriptors.
git ls-remote and TRS requests are stubbed: nothing here reaches the network"""

import http.client
import subprocess
import urllib.error
from types import SimpleNamespace

import pytest

from refcloud.handlers.compute_platform import sources
from refcloud.handlers.compute_platform.sources import (
    SourceError,
    github_blob_url,
    github_repository,
    resolve_commit,
    resolve_trs,
)

REPO = "https://github.com/nf-core/demo"
SHA = "0123456789abcdef0123456789abcdef01234567"
TAG_OBJECT = "fedcba9876543210fedcba9876543210fedcba98"


# ---- GitHub repositories


@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/nf-core/demo",
        "https://github.com/nf-core/demo/",
        "https://github.com/nf-core/demo.git",
    ],
)
def test_github_repository(url):
    assert github_repository(url) == REPO


def test_names_with_dots_are_kept():
    assert github_repository("https://github.com/my.org/my.repo.git") == "https://github.com/my.org/my.repo"


@pytest.mark.parametrize(
    "url",
    [
        "https://gitlab.com/nf-core/demo",
        "http://github.com/nf-core/demo",  # https only
        "https://github.com/nf-core",
        "https://github.com/nf-core/demo/tree/main",
        "git@github.com:nf-core/demo.git",
        # "." and ".." aren't GitHub names; they used to be accepted, making workflow URLs that can't be fetched
        # (spec 0016, Task 2)
        "https://github.com/nf-core/..",
        "https://github.com/nf-core/.",
        "https://github.com/../demo",
    ],
)
def test_unsupported_repositories(url):
    with pytest.raises(SourceError):
        github_repository(url)


def test_blob_url():
    assert github_blob_url(REPO, SHA, "/main.nf") == f"{REPO}/blob/{SHA}/main.nf"


# ---- pinning a ref to a commit (git ls-remote stubbed)


@pytest.fixture
def ls_remote(monkeypatch):
    """Stubs git: set .stdout (ls-remote's output) or .error, and read .argv afterwards"""
    stub = SimpleNamespace(stdout="", error=None, argv=None, env=None)
    monkeypatch.setattr(sources.shutil, "which", lambda name: "/usr/bin/git")

    def run(argv, **kwargs):
        stub.argv, stub.env = argv, kwargs.get("env")
        if stub.error:
            raise stub.error
        return SimpleNamespace(stdout=stub.stdout)

    monkeypatch.setattr(sources.subprocess, "run", run)
    return stub


def test_a_full_sha_is_its_own_commit(ls_remote):
    assert resolve_commit(REPO, SHA) == SHA
    assert ls_remote.argv is None  # git isn't needed


def test_a_short_sha_is_refused(ls_remote):
    with pytest.raises(SourceError, match="short commit sha"):
        resolve_commit(REPO, SHA[:12])


def test_a_lightweight_tag(ls_remote):
    ls_remote.stdout = f"{SHA}\trefs/tags/1.0.2\n"
    assert resolve_commit(REPO, "1.0.2") == SHA
    assert ls_remote.argv == [
        "/usr/bin/git",
        "ls-remote",
        REPO,
        "refs/tags/1.0.2",
        "refs/tags/1.0.2^{}",
        "refs/heads/1.0.2",
    ]
    assert ls_remote.env["GIT_TERMINAL_PROMPT"] == "0"  # never prompts for credentials


def test_an_annotated_tag_resolves_to_its_commit(ls_remote):
    # the tag ref points at the tag object; the peeled ref (^{}) is the commit
    ls_remote.stdout = f"{TAG_OBJECT}\trefs/tags/1.0.2\n{SHA}\trefs/tags/1.0.2^{{}}\n"
    assert resolve_commit(REPO, "1.0.2") == SHA


def test_a_branch_is_refused(ls_remote):
    ls_remote.stdout = f"{SHA}\trefs/heads/main\n"
    with pytest.raises(SourceError, match=r"ref \(main\) is a branch"):
        resolve_commit(REPO, "main")


def test_a_ref_that_does_not_exist(ls_remote):
    with pytest.raises(SourceError, match=r"ref \(9.9.9\) was not found as a tag"):
        resolve_commit(REPO, "9.9.9")


def test_git_fails(ls_remote):
    ls_remote.error = subprocess.CalledProcessError(128, "git", stderr="fatal: repository not found\n")
    with pytest.raises(SourceError, match="git ls-remote failed for .*: fatal: repository not found$"):
        resolve_commit(REPO, "1.0.2")


def test_git_times_out(ls_remote):
    ls_remote.error = subprocess.TimeoutExpired("git", 60)
    with pytest.raises(SourceError, match="timed out"):
        resolve_commit(REPO, "1.0.2")


def test_git_is_missing(monkeypatch):
    monkeypatch.setattr(sources.shutil, "which", lambda name: None)
    with pytest.raises(SourceError, match="git command was not found"):
        resolve_commit(REPO, "1.0.2")


# ---- TRS descriptors (requests stubbed)

DOCKSTORE = "https://dockstore.org/api/ga4gh/trs/v2"
DESCRIPTOR = f"{DOCKSTORE}/tools/%23workflow%2Fgithub.com%2Fnf-core%2Fdemo/versions/1.0.2/NFL/descriptor"


@pytest.fixture
def trs(monkeypatch):
    stub = SimpleNamespace(descriptor={"url": "https://raw.githubusercontent.com/nf-core/demo/1.0.2/main.nf"}, urls=[])

    def fetch(url):
        stub.urls.append(url)
        return stub.descriptor

    monkeypatch.setattr(sources, "_fetch_json", fetch)
    monkeypatch.setattr(sources, "resolve_commit", lambda repository, ref: SHA)
    return stub


def test_a_trs_descriptor(trs):
    assert resolve_trs(DESCRIPTOR, "NFL") == (
        DESCRIPTOR,
        DOCKSTORE,
        "#workflow/github.com/nf-core/demo",
        "1.0.2",
        REPO,
        SHA,
    )


def test_the_descriptor_url_is_made_canonical(trs):
    # "#" and "/" in the tool id are encoded one way, so the URL a researcher copies always matches exactly
    loose = f"{DOCKSTORE}/tools/%23workflow%2Fgithub.com%2Fnf-core%2Fdemo/versions/1.0.2/NFL/descriptor"
    canonical, *_ = resolve_trs(loose.replace("%2F", "%2f"), "NFL")
    assert canonical == DESCRIPTOR
    assert trs.urls == [DESCRIPTOR]


@pytest.mark.parametrize(
    "url",
    [
        "https://dockstore.org/api/ga4gh/trs/v2/tools/x/versions/1/NFL",  # not .../descriptor
        "http://dockstore.org/api/ga4gh/trs/v2/tools/x/versions/1/NFL/descriptor",  # https only
        "https://example.org/tools/x/versions/1/NFL/descriptor",  # no /ga4gh/trs/v2
    ],
)
def test_not_a_trs_descriptor_url(trs, url):
    with pytest.raises(SourceError, match="is not a TRS descriptor URL"):
        resolve_trs(url, "NFL")


def test_the_descriptor_type_must_match_the_platform(trs):
    with pytest.raises(SourceError, match="descriptor type is CWL, but this platform runs NFL workflows"):
        resolve_trs(DESCRIPTOR.replace("/NFL/", "/CWL/"), "NFL")


def test_only_github_hosted_tools(trs):
    trs.descriptor = {"url": "https://gitlab.com/raw/nf-core/demo/main.nf"}
    with pytest.raises(SourceError, match="is not hosted on GitHub"):
        resolve_trs(DESCRIPTOR, "NFL")


# ---- TRS requests


def test_only_https_is_fetched():
    with pytest.raises(SourceError, match="refusing to fetch a non-https url"):
        sources._fetch_json("http://dockstore.org/api/ga4gh/trs/v2/tools")


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (
            urllib.error.HTTPError("https://x", 404, "Not Found", http.client.HTTPMessage(), None),
            r"TRS request failed \(404\)",
        ),
        (urllib.error.URLError("no route"), "TRS request failed for"),
        (TimeoutError("timed out"), "TRS request failed for"),
        # a server closing the connection mid-response isn't wrapped in URLError: it used to escape as a traceback
        # (spec 0016, Task 2)
        (http.client.RemoteDisconnected("Remote end closed connection without response"), "TRS request failed for"),
        (http.client.IncompleteRead(b"{"), "TRS request failed for"),
    ],
)
def test_failed_requests_are_source_errors(monkeypatch, error, message):
    def urlopen(request, timeout):
        raise error

    monkeypatch.setattr(sources.urllib.request, "urlopen", urlopen)
    with pytest.raises(SourceError, match=message):
        sources._fetch_json("https://dockstore.org/api/ga4gh/trs/v2/tools/x")
