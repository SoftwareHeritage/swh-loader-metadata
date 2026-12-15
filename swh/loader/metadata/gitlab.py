# Copyright (C) 2022-2026  The Software Heritage developers
# See the AUTHORS file at the top-level directory of this distribution
# License: GNU General Public License version 3, or any later version
# See top-level LICENSE file for more information

"""Metadata loader for GitLab."""

import json
import logging
import random
import re
import urllib.parse

import requests
import requests.exceptions

from swh.model.model import Origin

from . import USER_AGENT
from .base import BaseMetadataFetcher, InvalidOrigin

HTTP_ACCEPT = "application/json"
"""HTTP header sent on all API requests to GitLab."""

logger = logging.getLogger(__name__)


class GitLabMetadataFetcher(BaseMetadataFetcher):
    FETCHER_NAME: str = "gitlab"
    SUPPORTED_LISTERS: set[str] = {"gitlab"}

    _session: requests.Session | None = None

    METADATA_FORMAT: str = "gitlab-repository-json"
    """Value of the ``format`` field of produced
    :class:`swh.model.model.RawExtrinsicMetadata` objects."""

    api_token: str | None

    def session(self) -> requests.Session:
        if self._session is None:
            self._session = requests.Session()
            if len(self.credentials) > 0:
                cred = random.choice(self.credentials)
                username = cred.get("username")
                self.api_token = cred["password"]
                logger.info("Using authentication credentials from user %s", username)
            else:
                self.on_anonymous_mode()
                self.api_token = None

            self._session = requests.Session()
            self._session.headers.update(
                {
                    "Accept": HTTP_ACCEPT,
                    "User-Agent": USER_AGENT,
                }
            )

            if self.api_token:
                self._session.headers["Authorization"] = f"Bearer {self.api_token}"

        return self._session

    def on_anonymous_mode(self) -> None:
        logger.warning(
            "No authentication token set in configuration, using anonymous mode"
        )

    def _check_origin(self) -> bool:
        scheme, _netloc, path, query, fragment = urllib.parse.urlsplit(self.origin.url)

        if scheme not in ("http", "https") or not re.match(
            r"/[^\s/]+/[^\s/]+(\.git)?", path
        ):
            raise InvalidOrigin(f"Unsupported GitLab URL: {self.origin.url}")

        if query != "" or fragment != "":
            raise InvalidOrigin(
                f"Unexpected end query or fragment in GitLab URL: {self.origin.url}"
            )

        return False

    def _api_url(self) -> str:
        scheme, netloc, path, _query, _fragment = urllib.parse.urlsplit(self.origin.url)
        path = urllib.parse.unquote(path).strip("/")

        # Remove the .git suffix from the origin URL.
        if path.endswith(".git"):
            path = path[0:-4]

        # TODO: We assume that the whole URL path is the project path. To make this work with
        # relative URL installations <https://docs.gitlab.com/install/relative_url/>, we'll need
        # the lister to pass the GitLab instance's base URL to the metadata loader, but for now
        # we don't support that type of installation.

        # URL-encode the path and include it as a single component in the API URL.
        project_path_urlencoded = urllib.parse.quote_plus(path)
        api_path = f"api/v4/projects/{project_path_urlencoded}"
        return urllib.parse.urlunsplit((scheme, netloc, api_path, "", ""))

    def _get_origin_metadata_bytes(self) -> list[tuple[str, bytes]]:
        try:
            api_url = self._api_url()
            response = self.session().get(api_url)

            if response.status_code != 200:
                logger.warning(
                    f"Got HTTP status code {response.status_code} for {api_url}"
                )
                # TODO: retry
                return []
        except requests.exceptions.ConnectionError:
            # TODO: retry
            return []

        metadata_bytes = response.content

        return [(self.METADATA_FORMAT, metadata_bytes)]

    def get_parent_origins(self) -> list[Origin]:
        parents: list[Origin] = []
        for metadata in self.get_origin_metadata():
            if metadata.format != self.METADATA_FORMAT:
                continue
            data = json.loads(metadata.metadata)
            parent = data.get("forked_from_project")
            if parent is not None:
                parents.append(Origin(url=parent["web_url"]))

        return parents
