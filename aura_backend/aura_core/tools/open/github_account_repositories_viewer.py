"""Viewer, filter, and report formatter for repositories in a linked GitHub account (ADR-036)."""

from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Mapping, Optional, Sequence

_VALID_VISIBILITIES = frozenset({"all", "public", "private"})
_VALID_SORTS = frozenset({"created", "updated", "pushed", "full_name"})
_VALID_AFFILIATIONS = frozenset({"owner", "collaborator", "organization_member"})
_MAX_FETCH_LIMIT = 500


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
        "User-Agent": "AURA-github-repositories-viewer",
    }


class GitHubAccountRepositoriesViewer:
    """Tool for listing, filtering, summarizing, and formatting all repositories in a linked GitHub account."""

    @staticmethod
    def normalize_repository_entry(entry: Mapping[str, Any]) -> Dict[str, Any]:
        """Convert a raw GitHub REST API repository JSON object into a clean normalized dictionary."""
        full_name = str(entry.get("full_name") or "").strip()
        owner_raw = entry.get("owner")
        owner_login = (
            str(owner_raw.get("login") or "")
            if isinstance(owner_raw, Mapping)
            else full_name.partition("/")[0]
        )
        name = str(entry.get("name") or full_name.partition("/")[2] or full_name)
        return {
            "id": entry.get("id"),
            "name": name,
            "full_name": full_name or (f"{owner_login}/{name}" if owner_login else name),
            "owner": owner_login,
            "private": bool(entry.get("private", False)),
            "visibility": str(
                entry.get("visibility") or ("private" if entry.get("private") else "public")
            ),
            "description": str(entry.get("description") or ""),
            "html_url": str(
                entry.get("html_url") or (f"https://github.com/{full_name}" if full_name else "")
            ),
            "clone_url": str(entry.get("clone_url") or ""),
            "default_branch": str(entry.get("default_branch") or "main"),
            "language": str(entry.get("language") or ""),
            "stargazers_count": int(entry.get("stargazers_count") or 0),
            "forks_count": int(entry.get("forks_count") or 0),
            "open_issues_count": int(entry.get("open_issues_count") or 0),
            "fork": bool(entry.get("fork", False)),
            "archived": bool(entry.get("archived", False)),
            "topics": list(entry.get("topics") or []),
            "updated_at": str(entry.get("updated_at") or entry.get("pushed_at") or ""),
        }

    @classmethod
    def _build_repos_query_params(
        cls,
        *,
        visibility: str,
        affiliation: str,
        sort: str,
        per_page: int,
        page: int,
    ) -> str:
        vis = (visibility or "all").strip().lower()
        if vis not in _VALID_VISIBILITIES:
            raise ValueError(f"visibility must be one of {sorted(_VALID_VISIBILITIES)}, got {visibility!r}")

        sort_key = (sort or "updated").strip().lower()
        if sort_key not in _VALID_SORTS:
            raise ValueError(f"sort must be one of {sorted(_VALID_SORTS)}, got {sort!r}")

        aff_parts = [p.strip().lower() for p in (affiliation or "").split(",") if p.strip()]
        if not aff_parts or any(p not in _VALID_AFFILIATIONS for p in aff_parts):
            raise ValueError(
                f"affiliation must be a comma-separated subset of {sorted(_VALID_AFFILIATIONS)}"
            )

        return urllib.parse.urlencode(
            {
                "visibility": vis,
                "affiliation": ",".join(dict.fromkeys(aff_parts)),
                "sort": sort_key,
                "direction": "asc" if sort_key == "full_name" else "desc",
                "per_page": per_page,
                "page": page,
            }
        )

    @classmethod
    async def fetch_authenticated_account_info_async(
        cls,
        access_token: str,
        *,
        api_base_url: str = "https://api.github.com",
        timeout_seconds: float = 15.0,
        client: Any = None,
    ) -> Dict[str, Any]:
        """Fetch basic profile metadata for the linked GitHub account asynchronously."""
        try:
            base = _validate_base_url(api_base_url)
            hdrs = _headers(access_token)
        except ValueError as exc:
            return {"success": False, "error": str(exc), "account": None}

        import httpx

        owns_client = client is None
        http_client = client or httpx.AsyncClient(timeout=timeout_seconds)
        try:
            resp = await http_client.get(f"{base}/user", headers=hdrs)
            if resp.status_code >= 400:
                return {
                    "success": False,
                    "status_code": resp.status_code,
                    "error": f"GitHub API /user returned HTTP {resp.status_code}",
                    "account": None,
                }
            payload = resp.json()
            return {
                "success": True,
                "account": {
                    "id": payload.get("id"),
                    "login": payload.get("login", ""),
                    "name": payload.get("name") or "",
                    "html_url": payload.get("html_url") or "",
                    "public_repos": int(payload.get("public_repos") or 0),
                    "total_private_repos": int(payload.get("total_private_repos") or 0),
                },
            }
        except Exception as exc:
            return {
                "success": False,
                "error": f"{type(exc).__name__}: failed to query GitHub account profile",
                "account": None,
            }
        finally:
            if owns_client:
                await http_client.aclose()

    @classmethod
    async def fetch_account_repositories_async(
        cls,
        access_token: str,
        *,
        visibility: str = "all",
        affiliation: str = "owner,collaborator,organization_member",
        sort: str = "updated",
        max_repos: int = 100,
        api_base_url: str = "https://api.github.com",
        timeout_seconds: float = 20.0,
        client: Any = None,
    ) -> Dict[str, Any]:
        """Fetch all accessible repositories for the linked GitHub account asynchronously."""
        try:
            base = _validate_base_url(api_base_url)
            hdrs = _headers(access_token)
            capped = max(1, min(int(max_repos), _MAX_FETCH_LIMIT))
            per_page = min(100, capped)
            cls._build_repos_query_params(
                visibility=visibility,
                affiliation=affiliation,
                sort=sort,
                per_page=per_page,
                page=1,
            )
        except ValueError as exc:
            return {
                "success": False,
                "error": str(exc),
                "total_count": 0,
                "repositories": [],
            }

        import httpx

        owns_client = client is None
        http_client = client or httpx.AsyncClient(timeout=timeout_seconds)
        repos: List[Dict[str, Any]] = []
        page = 1

        try:
            while len(repos) < capped:
                qs = cls._build_repos_query_params(
                    visibility=visibility,
                    affiliation=affiliation,
                    sort=sort,
                    per_page=per_page,
                    page=page,
                )
                resp = await http_client.get(f"{base}/user/repos?{qs}", headers=hdrs)
                if resp.status_code >= 400:
                    return {
                        "success": False,
                        "status_code": resp.status_code,
                        "error": f"GitHub API /user/repos returned HTTP {resp.status_code}",
                        "total_count": len(repos),
                        "repositories": repos,
                    }
                batch = resp.json()
                if not isinstance(batch, list) or not batch:
                    break

                for item in batch:
                    if isinstance(item, Mapping):
                        repos.append(cls.normalize_repository_entry(item))
                        if len(repos) >= capped:
                            break

                if len(batch) < per_page:
                    break
                page += 1

            return {
                "success": True,
                "total_count": len(repos),
                "repositories": repos,
            }
        except Exception as exc:
            return {
                "success": False,
                "error": f"{type(exc).__name__}: failed to fetch GitHub repositories",
                "total_count": len(repos),
                "repositories": repos,
            }
        finally:
            if owns_client:
                await http_client.aclose()

    @classmethod
    def fetch_account_repositories(
        cls,
        access_token: str,
        *,
        visibility: str = "all",
        affiliation: str = "owner,collaborator,organization_member",
        sort: str = "updated",
        max_repos: int = 100,
        api_base_url: str = "https://api.github.com",
        timeout_seconds: float = 20.0,
    ) -> Dict[str, Any]:
        """Synchronous counterpart of :meth:`fetch_account_repositories_async` using stdlib urllib."""
        try:
            base = _validate_base_url(api_base_url)
            hdrs = _headers(access_token)
            capped = max(1, min(int(max_repos), _MAX_FETCH_LIMIT))
            per_page = min(100, capped)
            cls._build_repos_query_params(
                visibility=visibility,
                affiliation=affiliation,
                sort=sort,
                per_page=per_page,
                page=1,
            )
        except ValueError as exc:
            return {
                "success": False,
                "error": str(exc),
                "total_count": 0,
                "repositories": [],
            }

        repos: List[Dict[str, Any]] = []
        page = 1
        try:
            while len(repos) < capped:
                qs = cls._build_repos_query_params(
                    visibility=visibility,
                    affiliation=affiliation,
                    sort=sort,
                    per_page=per_page,
                    page=page,
                )
                req = urllib.request.Request(f"{base}/user/repos?{qs}", headers=hdrs, method="GET")
                with urllib.request.urlopen(req, timeout=timeout_seconds) as resp:
                    batch = json.loads(resp.read().decode("utf-8"))
                if not isinstance(batch, list) or not batch:
                    break
                for item in batch:
                    if isinstance(item, Mapping):
                        repos.append(cls.normalize_repository_entry(item))
                        if len(repos) >= capped:
                            break
                if len(batch) < per_page:
                    break
                page += 1

            return {
                "success": True,
                "total_count": len(repos),
                "repositories": repos,
            }
        except urllib.error.HTTPError as exc:
            return {
                "success": False,
                "status_code": exc.code,
                "error": f"GitHub API /user/repos returned HTTP {exc.code}",
                "total_count": len(repos),
                "repositories": repos,
            }
        except Exception as exc:
            return {
                "success": False,
                "error": f"{type(exc).__name__}: failed to fetch GitHub repositories",
                "total_count": len(repos),
                "repositories": repos,
            }

    @staticmethod
    def filter_repositories(
        repositories: Sequence[Mapping[str, Any]],
        *,
        query: Optional[str] = None,
        language: Optional[str] = None,
        private_only: Optional[bool] = None,
        owner: Optional[str] = None,
        include_forks: bool = True,
        include_archived: bool = True,
    ) -> List[Dict[str, Any]]:
        """Filter normalized repository records by search query, language, owner, and status flags."""
        needle = (query or "").strip().lower()
        lang_filter = (language or "").strip().lower()
        owner_filter = (owner or "").strip().lower()

        matched: List[Dict[str, Any]] = []
        for repo in repositories:
            if not include_forks and repo.get("fork"):
                continue
            if not include_archived and repo.get("archived"):
                continue
            if private_only is not None and bool(repo.get("private")) != private_only:
                continue
            if lang_filter and str(repo.get("language") or "").strip().lower() != lang_filter:
                continue
            if owner_filter and str(repo.get("owner") or "").strip().lower() != owner_filter:
                continue
            if needle:
                topics = " ".join(str(t) for t in (repo.get("topics") or []))
                haystack = (
                    f"{repo.get('full_name', '')} {repo.get('description', '')} "
                    f"{repo.get('language', '')} {topics}"
                ).lower()
                if needle not in haystack:
                    continue
            matched.append(dict(repo))
        return matched

    @staticmethod
    def summarize_repositories(repositories: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
        """Aggregate counts by visibility, fork/archive state, owner, and primary programming language."""
        languages: Dict[str, int] = {}
        owners: Dict[str, int] = {}
        private_count = 0
        fork_count = 0
        archived_count = 0
        total_stars = 0

        for repo in repositories:
            if repo.get("private"):
                private_count += 1
            if repo.get("fork"):
                fork_count += 1
            if repo.get("archived"):
                archived_count += 1
            total_stars += int(repo.get("stargazers_count") or 0)

            lang = str(repo.get("language") or "").strip() or "Unspecified"
            languages[lang] = languages.get(lang, 0) + 1

            owner_name = str(repo.get("owner") or "").strip() or "unknown"
            owners[owner_name] = owners.get(owner_name, 0) + 1

        total = len(repositories)
        return {
            "total_repositories": total,
            "public_count": total - private_count,
            "private_count": private_count,
            "forks_count": fork_count,
            "archived_count": archived_count,
            "total_stars": total_stars,
            "by_language": dict(sorted(languages.items(), key=lambda kv: (-kv[1], kv[0]))),
            "by_owner": dict(sorted(owners.items(), key=lambda kv: (-kv[1], kv[0]))),
        }

    @classmethod
    def format_markdown_report(
        cls,
        repositories: Sequence[Mapping[str, Any]],
        *,
        account_login: Optional[str] = None,
    ) -> str:
        """Render a clean Markdown overview table of linked GitHub repositories."""
        summary = cls.summarize_repositories(repositories)
        header_title = (
            f"# Linked GitHub Repositories (`@{account_login}`)"
            if account_login
            else "# Linked GitHub Repositories"
        )
        lines = [
            header_title,
            "",
            f"- **Total Repositories:** {summary['total_repositories']} "
            f"({summary['public_count']} public, {summary['private_count']} private)",
            f"- **Forks:** {summary['forks_count']} | **Archived:** {summary['archived_count']}",
            "",
        ]
        if not repositories:
            lines.append("_No repositories found for this account._")
            return "\n".join(lines)

        lines.extend([
            "| Repository | Visibility | Language | Default Branch | Description |",
            "|---|---|---|---|---|",
        ])
        for repo in repositories:
            full_name = str(repo.get("full_name") or repo.get("name") or "-")
            url = str(repo.get("html_url") or "")
            repo_cell = f"[`{full_name}`]({url})" if url else f"`{full_name}`"
            vis = "Private" if repo.get("private") else "Public"
            lang = str(repo.get("language") or "-")
            branch = str(repo.get("default_branch") or "main")
            desc = str(repo.get("description") or "-").replace("\n", " ").replace("|", "\\|").strip()
            if len(desc) > 100:
                desc = desc[:97] + "..."
            lines.append(f"| {repo_cell} | {vis} | {lang} | `{branch}` | {desc} |")

        return "\n".join(lines)

    @staticmethod
    def format_agent_listing(repositories: Sequence[Mapping[str, Any]], *, query: str | None = None) -> str:
        """Compact textual listing consumed by ``github_list_repositories`` in ``tools/coding.py``."""
        if not repositories:
            qualifier = f" matching {query!r}" if query else ""
            return f"No GitHub repositories found{qualifier} for this connected account."

        lines = [f"Found {len(repositories)} repository(ies):"]
        for r in repositories:
            badges = ["private" if r.get("private") else "public"]
            if r.get("language"):
                badges.append(str(r["language"]))
            badges.append(f"default:{r.get('default_branch') or 'main'}")
            if r.get("fork"):
                badges.append("fork")
            if r.get("archived"):
                badges.append("archived")
            desc = str(r.get("description") or "").replace("\n", " ").strip()
            if len(desc) > 140:
                desc = desc[:137] + "..."
            url = r.get("html_url") or f"https://github.com/{r.get('full_name', '')}"
            line = f"- {r.get('full_name')} [{', '.join(badges)}] — {url}"
            if desc:
                line += f"\n  {desc}"
            lines.append(line)
        return "\n".join(lines)
