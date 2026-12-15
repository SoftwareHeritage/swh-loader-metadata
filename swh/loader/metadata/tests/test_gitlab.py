# Copyright (C) 2022-2026  The Software Heritage developers
# See the AUTHORS file at the top-level directory of this distribution
# License: GNU General Public License version 3, or any later version
# See top-level LICENSE file for more information

import datetime
from importlib.metadata import entry_points
from pathlib import Path

from swh.loader.core.metadata_fetchers import MetadataFetcherProtocol
from swh.loader.metadata import __version__
from swh.loader.metadata.gitlab import GitLabMetadataFetcher
from swh.model.model import (
    MetadataAuthority,
    MetadataAuthorityType,
    MetadataFetcher,
    Origin,
    RawExtrinsicMetadata,
)

from .test_base import DummyLoader

ORIGIN = Origin(url="https://gitlab.softwareheritage.org/swh/devel/swh-loader-metadata")
FORKED_ORIGIN = Origin(
    url="https://gitlab.softwareheritage.org/benjamingeer/swh-loader-metadata"
)

METADATA_AUTHORITY = MetadataAuthority(
    type=MetadataAuthorityType.FORGE, url="https://gitlab.softwareheritage.org"
)

CREDENTIALS = {
    "gitlab": {
        "gitlab": [
            {
                "username": "foo",
                "password": "bar",
            }
        ]
    }
}


def expected_metadata(dt, datadir) -> RawExtrinsicMetadata:
    data_file_path = (
        Path(datadir)
        / "https_gitlab.softwareheritage.org/api_v4_projects_swh_devel_swh-loader-metadata"
    )
    with data_file_path.open("rb") as fd:
        expected_metadata_bytes = fd.read()
    return RawExtrinsicMetadata(
        target=ORIGIN.swhid(),
        discovery_date=dt,
        authority=METADATA_AUTHORITY,
        fetcher=MetadataFetcher(name="swh.loader.metadata.gitlab", version=__version__),
        format="gitlab-repository-json",
        metadata=expected_metadata_bytes,
    )


def test_type() -> None:
    # check with mypy
    fetcher_cls: type[MetadataFetcherProtocol]
    fetcher_cls = GitLabMetadataFetcher
    print(fetcher_cls)

    # check at runtime
    fetcher = GitLabMetadataFetcher(
        ORIGIN,
        credentials=CREDENTIALS,
        lister_name="gitlab",
        lister_instance_name="gitlab",
    )

    assert isinstance(fetcher, MetadataFetcherProtocol)


def test_gitlab_metadata(datadir, requests_mock_datadir, mocker):
    now = datetime.datetime.now(tz=datetime.UTC)
    mocker.patch("swh.loader.metadata.base._now", return_value=now)

    fetcher = GitLabMetadataFetcher(
        ORIGIN,
        credentials=CREDENTIALS,
        lister_name="gitlab",
        lister_instance_name="gitlab",
    )

    assert fetcher.get_origin_metadata()[0] == expected_metadata(now, datadir)
    assert fetcher.get_origin_metadata() == [expected_metadata(now, datadir)]
    assert fetcher.get_parent_origins() == []

    # Need to make sure '/' in the project ID was encoded as %2F; as
    # requests_mock_datadir does not tell the difference (because it uses urlunquote,
    # which decodes it)
    assert len(requests_mock_datadir.request_history) == 1
    assert (
        requests_mock_datadir.request_history[0].url
        == "https://gitlab.softwareheritage.org/"
        + "api/v4/projects/swh%2Fdevel%2Fswh-loader-metadata"
    )


def test_gitlab_metadata_fork(datadir, requests_mock_datadir, mocker):
    now = datetime.datetime.now(tz=datetime.UTC)
    mocker.patch("swh.loader.metadata.base._now", return_value=now)

    fetcher = GitLabMetadataFetcher(
        FORKED_ORIGIN,
        credentials=CREDENTIALS,
        lister_name="gitlab",
        lister_instance_name="gitlab",
    )

    assert fetcher.get_parent_origins() == [ORIGIN]


def test_gitlab_metadata_from_loader(
    swh_storage, mocker, datadir, requests_mock_datadir
):
    # Fail early if this package is not fully installed
    assert "gitlab" in {
        entry_point.name
        for entry_point in entry_points().select(group="swh.loader.metadata")
    }

    now = datetime.datetime.now(tz=datetime.UTC)
    mocker.patch("swh.loader.metadata.base._now", return_value=now)

    loader = DummyLoader(
        storage=swh_storage,
        origin_url=ORIGIN.url,
        lister_name="gitlab",
        lister_instance_name="gitlab",
    )
    loader.load()

    assert swh_storage.raw_extrinsic_metadata_get(
        ORIGIN.swhid(), METADATA_AUTHORITY
    ).results == [expected_metadata(now, datadir)]
