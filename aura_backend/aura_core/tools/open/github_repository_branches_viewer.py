from __future__ import annotations

import difflib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Mapping, Optional, Sequence

_REPO_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")
_GITHUB_URL_RE = re.compile(
    r"^(?:https?://(?:www\.)?github\.com/|git@github\.com:)([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+?)(?:\.git)?(?:/.*)?$",
    re.I,
)
_MAX_BRANCHES_LIMIT = 500


def _validate_base_url(api_base_url: str) -> str:
    """Restrict GitHub API base URL to HTTPS api.github.com (or *.ghe.com / loopback for tests)."""
    parsed = urllib.parse.urlparse(api_base_url.strip().rstrip("/"))
    host = (parsed.hostname or "").lower()
    if parsed.scheme == "https" and host:
        if host == "api.github.com" or host.endswith(".ghe.com"):
            return api_base_url.strip().rstrip("/")
    if parsed.scheme in {"http", "https"} and host in {"localhost", "127.0.0.1"}:
        return api_base_url.strip().rstrip("/")
    raise ValueError(
        f"Disallowed GitHub API base URL {api_base_url!r}; only https://api.github.com "
        "(or *.ghe.com / loopback for tests) is permitted."
    )


def _headers(access_token: str) -> Dict[str, str]:
    token = (access_token or "").strip()
    if not token or any(ch.isspace() for ch in token):
        raise ValueError("A valid non-empty GitHub access token is required.")
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "AURA-github-branches-viewer",
    }


class GitHubRepositoryBranchesViewer:
    """Tool for listing, filtering, and selecting working branches in a linked GitHub repository.

    Allows users and agents to inspect every branch in a repository (marking the default branch,
    branch protection rules, and head commit SHA) and select/validate the exact branch the model
    should operate on.
    """

    @staticmethod
    def normalize_repo_slug(repo: str) -> str:
        """Extract 'owner/name' from a slug or GitHub URL and reject traversal segments."""
        raw = (repo or "").strip()
        match = _GITHUB_URL_RE.match(raw)
        slug = f"{match.group(1)}/{match.group(2)}" if match else raw.strip("/")
        if slug.endswith(".git"):
            slug = slug[:-4]
        owner, _, name = slug.partition("/")
        if not _REPO_SLUG_RE.match(slug) or owner in {".", ".."} or name in {".", ".."}:
            raise ValueError(
                f"Invalid repository reference {repo!r}; expected 'owner/name' or a GitHub URL."
            )
        return f"{urllib.parse.quote(owner, safe='')}/{urllib.parse.quote(name, safe='')}"

    @staticmethod
    def normalize_branch_entry(
        entry: Mapping[str, Any], *, default_branch: str = ""
    ) -> Dict[str, Any]:
        """Convert a raw GitHub REST API branch object into a clean normalized dictionary."""
        name = str(entry.get("name") or "").strip()
        commit_raw = entry.get("commit")
        sha = str(commit_raw.get("sha") or "") if isinstance(commit_raw, Mapping) else ""
        commit_url = str(commit_raw.get("url") or "") if isinstance(commit_raw, Mapping) else ""
        return {
            "name": name,
            "commit_sha": sha,
            "short_sha": sha[:7] if sha else "",
            "commit_url": commit_url,
            "protected": bool(entry.get("protected", False)),
            "is_default": bool(default_branch and name == default_branch),
        }

    @classmethod
    async def fetch_repository_branches_async(
        cls,
        access_token: str,
        repo: str,
        *,
        protected_only: Optional[bool] = None,
        max_branches: int = 100,
        api_base_url: str = "https://api.github.com",
        timeout_seconds: float = 20.0,
        client: Any = None,
    ) -> Dict[str, Any]:
        """Fetch all branches for ``repo`` asynchronously, identifying its default branch."""
        try:
            base = _validate_base_url(api_base_url)
            hdrs = _headers(access_token)
            safe_slug = cls.normalize_repo_slug(repo)
            capped = max(1, min(int(max_branches), _MAX_BRANCHES_LIMIT))
            per_page = min(100, capped)
        except ValueError as exc:
            return {
                "success": False,
                "error": str(exc),
                "repository": repo,
                "default_branch": None,
                "total_count": 0,
                "branches": [],
            }

        import httpx

        owns_client = client is None
        http_client = client or httpx.AsyncClient(timeout=timeout_seconds)
        branches: List[Dict[str, Any]] = []
        default_branch = ""
        page = 1

        try:
            repo_resp = await http_client.get(f"{base}/repos/{safe_slug}", headers=hdrs)
            if repo_resp.status_code < 400:
                repo_json = repo_resp.json()
                if isinstance(repo_json, Mapping):
                    default_branch = str(repo_json.get("default_branch") or "")

            while len(branches) < capped:
                params: Dict[str, Any] = {"per_page": per_page, "page": page}
                if protected_only is not None:
                    params["protected"] = "true" if protected_only else "false"
                qs = urllib.parse.urlencode(params)
                resp = await http_client.get(
                    f"{base}/repos/{safe_slug}/branches?{qs}", headers=hdrs
                )
                if resp.status_code >= 400:
                    return {
                        "success": False,
                        "status_code": resp.status_code,
                        "error": f"GitHub API /repos/{safe_slug}/branches returned HTTP {resp.status_code}",
                        "repository": safe_slug,
                        "default_branch": default_branch or None,
                        "total_count": len(branches),
                        "branches": branches,
                    }
                batch = resp.json()
                if not isinstance(batch, list) or not batch:
                    break

                for item in batch:
                    if isinstance(item, Mapping) and item.get("name"):
                        branches.append(
                            cls.normalize_branch_entry(item, default_branch=default_branch)
                        )
                        if len(branches) >= capped:
                            break

                if len(batch) < per_page:
                    break
                page += 1

            branches.sort(key=lambda b: (not b["is_default"], b["name"].lower()))
            return {
                "success": True,
                "repository": safe_slug,
                "default_branch": default_branch or None,
                "total_count": len(branches),
                "branches": branches,
            }
        except Exception as exc:
            return {
                "success": False,
                "error": f"{type(exc).__name__}: failed to fetch repository branches",
                "repository": safe_slug,
                "default_branch": default_branch or None,
                "total_count": len(branches),
                "branches": branches,
            }
        finally:
            if owns_client:
                await http_client.aclose()

    @classmethod
    def fetch_repository_branches(
        cls,
        access_token: str,
        repo: str,
        *,
        protected_only: Optional[bool] = None,
        max_branches: int = 100,
        api_base_url: str = "https://api.github.com",
        timeout_seconds: float = 20.0,
    ) -> Dict[str, Any]:
        """Synchronous counterpart of :meth:`fetch_repository_branches_async` using stdlib urllib."""
        try:
            base = _validate_base_url(api_base_url)
            hdrs = _headers(access_token)
            safe_slug = cls.normalize_repo_slug(repo)
            capped = max(1, min(int(max_branches), _MAX_BRANCHES_LIMIT))
            per_page = min(100, capped)
        except ValueError as exc:
            return {
                "success": False,
                "error": str(exc),
                "repository": repo,
                "default_branch": None,
                "total_count": 0,
                "branches": [],
            }

        branches: List[Dict[str, Any]] = []
        default_branch = ""
        page = 1

        try:
            repo_req = urllib.request.Request(
                f"{base}/repos/{safe_slug}", headers=hdrs, method="GET"
            )
            try:
                with urllib.request.urlopen(repo_req, timeout=timeout_seconds) as repo_resp:
                    repo_json = json.loads(repo_resp.read().decode("utf-8"))
                    if isinstance(repo_json, Mapping):
                        default_branch = str(repo_json.get("default_branch") or "")
            except urllib.error.HTTPError:
                pass

            while len(branches) < capped:
                params: Dict[str, Any] = {"per_page": per_page, "page": page}
                if protected_only is not None:
                    params["protected"] = "true" if protected_only else "false"
                qs = urllib.parse.urlencode(params)
                req = urllib.request.Request(
                    f"{base}/repos/{safe_slug}/branches?{qs}", headers=hdrs, method="GET"
                )
                with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                    batch = json.loads(resp.read().decode("utf-8"))
                if not isinstance(batch, list) or not batch:
                    break
                for item in batch:
                    if isinstance(item, Mapping) and item.get("name"):
                        branches.append(
                            cls.normalize_branch_entry(item, default_branch=default_branch)
                        )
                        if len(branches) >= capped:
                            break
                if len(batch) < per_page:
                    break
                page += 1

            branches.sort(key=lambda b: (not b["is_default"], b["name"].lower()))
            return {
                "success": True,
                "repository": safe_slug,
                "default_branch": default_branch or None,
                "total_count": len(branches),
                "branches": branches,
            }
        except urllib.error.HTTPError as exc:
            return {
                "success": False,
                "status_code": exc.code,
                "error": f"GitHub API /repos/{safe_slug}/branches returned HTTP {exc.code}",
                "repository": safe_slug,
                "default_branch": default_branch or None,
                "total_count": len(branches),
                "branches": branches,
            }
        except Exception as exc:
            return {
                "success": False,
                "error": f"{type(exc).__name__}: failed to fetch repository branches",
                "repository": safe_slug,
                "default_branch": default_branch or None,
                "total_count": len(branches),
                "branches": branches,
            }

    @staticmethod
    def filter_branches(
        branches: Sequence[Mapping[str, Any]],
        *,
        query: Optional[str] = None,
        protected_only: Optional[bool] = None,
        exclude_default: bool = False,
    ) -> List[Dict[str, Any]]:
        """Filter branch records by substring query, protection flag, or default status."""
        needle = (query or "").strip().lower()
        out: List[Dict[str, Any]] = []
        for b in branches:
            if exclude_default and b.get("is_default"):
                continue
            if protected_only is not None and bool(b.get("protected")) != protected_only:
                continue
            if needle and needle not in str(b.get("name") or "").lower():
                continue
            out.append(dict(b))
        return out

    @staticmethod
    def resolve_working_branch(
        branches: Sequence[Mapping[str, Any]],
        requested_branch: Optional[str] = None,
    ) -> Dict[str, Any]:
        """Validate or resolve the target branch the model should work on.

        - If ``requested_branch`` is omitted, selects the repository's default branch (or first branch).
        - If ``requested_branch`` exists, returns its metadata and notes whether direct commits are
          safe (non-default & unprotected) or require a feature branch + PR.
        - If ``requested_branch`` does not exist, returns ``valid=False`` with close branch-name suggestions.
        """
        if not branches:
            return {
                "valid": False,
                "selected_branch": None,
                "error": "Repository has no branches.",
                "suggestions": [],
            }

        by_name = {str(b.get("name") or ""): dict(b) for b in branches if b.get("name")}
        target = (requested_branch or "").strip().removeprefix("refs/heads/")

        if not target:
            chosen = next((b for b in by_name.values() if b.get("is_default")), None) or next(
                iter(by_name.values())
            )
            return {
                "valid": True,
                "selected_branch": chosen["name"],
                "branch_info": chosen,
                "requires_feature_branch_for_writes": bool(
                    chosen.get("is_default") or chosen.get("protected")
                ),
                "suggestions": [],
            }

        if target in by_name:
            chosen = by_name[target]
            return {
                "valid": True,
                "selected_branch": chosen["name"],
                "branch_info": chosen,
                "requires_feature_branch_for_writes": bool(
                    chosen.get("is_default") or chosen.get("protected")
                ),
                "suggestions": [],
            }

        suggestions = difflib.get_close_matches(target, list(by_name.keys()), n=5, cutoff=0.4)
        return {
            "valid": False,
            "selected_branch": None,
            "requested_branch": target,
            "error": f"Branch {target!r} does not exist in this repository.",
            "suggestions": suggestions,
        }

    @staticmethod
    def format_agent_listing(
        repo: str, branches: Sequence[Mapping[str, Any]], *, query: Optional[str] = None
    ) -> str:
        """Compact text listing consumed by ``github_list_branches`` in ``tools/coding.py``."""
        if not branches:
            qualifier = f" matching {query!r}" if query else ""
            return f"No branches found{qualifier} in {repo}."
        lines = [f"Branches in {repo} ({len(branches)}):"]
        for b in branches:
            flags = [f for f, on in (("default", b.get("is_default")), ("protected", b.get("protected"))) if on]
            flag_str = f" [{', '.join(flags)}]" if flags else ""
            sha = str(b.get("commit_sha") or "")[:7]
            lines.append(f"- {b.get('name')}{flag_str}" + (f" ({sha})" if sha else ""))
        return "\n".join(lines)

    @staticmethod
    def format_branches_markdown_report(
        repo: str,
        branches: Sequence[Mapping[str, Any]],
        *,
        selected_branch: Optional[str] = None,
    ) -> str:
        """Render a clean Markdown table of branches for ``repo``."""
        lines = [
            f"# Branches in `{repo}`",
            "",
            f"- **Total Branches:** {len(branches)}",
        ]
        if selected_branch:
            lines.append(f"- **Active Working Branch:** `{selected_branch}`")
        lines.append("")

        if not branches:
            lines.append("_No branches found in this repository._")
            return "\n".join(lines)

        lines.extend([
            "| Branch | Default | Protected | Head Commit | Active |",
            "|---|---|---|---|---|",
        ])
        for b in branches:
            name = str(b.get("name") or "-")
            is_def = "Yes" if b.get("is_default") else "-"
            is_prot = "Protected" if b.get("protected") else "No"
            sha = str(b.get("short_sha") or str(b.get("commit_sha") or "")[:7] or "-")
            active = "Selected" if selected_branch and name == selected_branch else ""
            lines.append(f"| `{name}` | {is_def} | {is_prot} | `{sha}` | {active} |")

        return "\n".join(lines)
