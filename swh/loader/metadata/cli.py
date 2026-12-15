# Copyright (C) 2023-2026  The Software Heritage developers
# See the AUTHORS file at the top-level directory of this distribution
# License: GNU General Public License version 3, or any later version
# See top-level LICENSE file for more information

# WARNING: do not import unnecessary things here to keep cli startup time under
# control
import json
from typing import Any, cast

import click

from swh.core.cli import CONTEXT_SETTINGS, setup_config
from swh.core.cli import swh as swh_cli_group
from swh.loader.core import metadata_fetchers
from swh.model.model import Origin

# Forges that return repository metadata in JSON format.
LISTERS_WITH_JSON_METADATA: list[str] = ["github", "gitea", "forgejo", "gogs", "gitlab"]


@swh_cli_group.group(name="metadata-loader", context_settings=CONTEXT_SETTINGS)
@click.option(
    "--config-file",
    "-C",
    default=None,
    type=click.Path(
        exists=True,
        dir_okay=False,
    ),
    deprecated=True,
    help="Configuration file.",
)
@click.pass_context
def metadata_loader_cli_group(ctx, config_file):
    """Software Heritage Metadata Loader.

    The Indexer is used to mine the content of the archive and extract derived
    information from archive source code artifacts.

    """
    setup_config(ctx, config_file)


@metadata_loader_cli_group.command("run")
@click.pass_context
@click.option(
    "--lister-name",
    "-n",
    type=str,
    help="The lister name (github, etc.)",
)
@click.option(
    "--url",
    "-u",
    type=str,
    help="The origin URL",
)
def run_for_origin(ctx: click.Context, lister_name: str, url: str) -> None:
    """Fetches and prints the metadata for an origin."""

    fetcher_classes = metadata_fetchers.get_fetchers_for_lister(lister_name)

    if len(fetcher_classes) > 0:
        fetcher_class = fetcher_classes[0]

        fetcher = fetcher_class(
            origin=Origin(url=url),
            credentials=ctx.obj["config"].get("metadata_fetcher_credentials"),
            lister_name=lister_name,
            lister_instance_name=lister_name,
        )
    else:
        raise click.ClickException(f"No loader found for {lister_name}")

    metadata = fetcher.get_origin_metadata()
    printed_item = False

    for metadata_item in metadata:
        if printed_item:
            print()

        for key, value in metadata_item.to_dict().items():
            if key == "metadata" and lister_name in LISTERS_WITH_JSON_METADATA:
                json_obj: Any = json.loads(value)
                json_str: str = json.dumps(json_obj, indent=4)
                print(json_str)
            else:
                if key == "id":
                    value_repr = cast(bytes, value).hex()
                else:
                    value_repr = repr(value)

                print(key, ":", value_repr)

        printed_item = True


@metadata_loader_cli_group.command("journal-client")
@click.pass_context
@click.option(
    "--stop-after-objects",
    "-m",
    default=None,
    type=int,
    help="Maximum number of objects to replay. Default is to run forever.",
)
def journal_client(ctx, stop_after_objects: int) -> None:
    """Load metadata from origins not visited for a while.

    Required configuration keys:

    * ``scheduler``
    * ``journal``
    * ``storage``
    * ``reload_after_days``, the number of days such that, if there is already metadata
      less old than this, then metadata is not loaded again
    * ``metadata_fetcher_credentials``, in the same format as for loaders and listers,
      possibly empty
    """
    from swh.journal.client import get_journal_client
    from swh.loader.metadata.journal_client import JournalClient
    from swh.scheduler import get_scheduler
    from swh.storage import get_storage

    config = ctx.obj["config"]

    for key in ("scheduler", "journal", "storage", "reload_after_days"):
        if not config.get(key):
            raise ValueError(f"{key} not configured")
    for key in ("metadata_fetcher_credentials",):
        if key not in config:
            raise ValueError(f"{key} not configured")

    scheduler = get_scheduler(**config["scheduler"])
    storage = get_storage(**config["storage"])

    metadata_fetcher_credentials = config["metadata_fetcher_credentials"] or {}
    reload_after_days = int(config["reload_after_days"])

    journal_cfg = config["journal"]
    journal_cfg["stop_after_objects"] = stop_after_objects or journal_cfg.get(
        "stop_after_objects"
    )

    client = get_journal_client(
        cls="kafka",
        object_types=["origin"],
        **journal_cfg,
    )
    worker = JournalClient(
        scheduler=scheduler,
        storage=storage,
        metadata_fetcher_credentials=metadata_fetcher_credentials,
        reload_after_days=reload_after_days,
    )

    try:
        nb_messages = client.process(worker.process_journal_objects)
        print(f"Processed {nb_messages} message(s).")
    except KeyboardInterrupt:
        ctx.exit(0)
    else:
        print("Done.")
    finally:
        client.close()
