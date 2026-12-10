import click

from refcloud.config.constants import CURATED_DATASETS
from refcloud.config.database_engine import DatabaseEngine
from refcloud.handlers.dataset.curated import require_valid_curated_datasets
from refcloud.handlers.seed import require_database_seeded


def curated_init(dataset_id):
    """Add a curated dataset (click's choice of the curated ids has checked dataset_id) with its visa and tags"""
    require_valid_curated_datasets()
    database_engine = DatabaseEngine()

    # seed must be run before any dataset is created
    require_database_seeded(database_engine)

    if database_engine.get_dataset_by_id(dataset_id) is not None:
        click.echo(f"error: dataset with id ({dataset_id}) already exists in the database. exiting")
        raise SystemExit(1)

    dataset = CURATED_DATASETS[dataset_id]["dataset"]
    database_engine.insert_dataset(**dataset)

    visa = CURATED_DATASETS[dataset_id]["visa"]
    if visa is not None:
        visa["dataset_id"] = dataset["id"]
        database_engine.insert_passport_visa(**visa)

    for tag_name in CURATED_DATASETS[dataset_id].get("tags", []):
        tag = database_engine.get_tag(tag_name)
        if not tag:
            database_engine.insert_tag(tag=tag_name)
        tag = database_engine.get_tag(tag_name)
        if tag is None:
            click.echo(f"error: could not find or create tag ({tag_name}). exiting")
            raise SystemExit(1)
        database_engine.insert_dataset_tag(dataset_id=dataset["id"], tag_id=tag.id)

    click.echo(
        f"done: successfully added new dataset ({dataset_id}) to the database. "
        f"run 'refcloud dataset curated onboard -d {dataset_id}' to load its data"
    )
