from dataclasses import dataclass

import click

from refcloud.config.constants import CURATED_DATASETS, validate_curated_datasets

# a curated dataset's status in the database
NOT_INITIALIZED = "not initialized"
INITIALIZED = "initialized"
ONBOARDING_INCOMPLETE = "onboarding incomplete"
ONBOARDED = "onboarded"


@dataclass(frozen=True)
class CuratedDatasetStatus:
    status: str
    drs_objects: int
    # data connect tables registered, of those configured for the dataset
    data_connect_tables: int
    configured_data_connect_tables: int


def curated_dataset_status(database_engine, dataset_id):
    """A curated dataset's status in the database

    Onboarding commits each object as it goes, and registers the dataset's data connect tables only after every
    object is loaded. So objects without all the tables mean onboarding is still running, or failed.
    """
    configured = {table["table_type"] for table in CURATED_DATASETS[dataset_id]["data_connect_tables"]}

    if database_engine.get_dataset_by_id(dataset_id) is None:
        return CuratedDatasetStatus(NOT_INITIALIZED, 0, 0, len(configured))

    drs_objects = database_engine.count_drs_objects(dataset_id)
    registered = database_engine.get_data_connect_table_types(dataset_id) & configured
    if registered == configured:
        status = ONBOARDED
    elif drs_objects or registered:
        status = ONBOARDING_INCOMPLETE
    else:
        status = INITIALIZED
    return CuratedDatasetStatus(status, drs_objects, len(registered), len(configured))


def require_valid_curated_datasets():
    """Exit with an error if CURATED_DATASETS is misconfigured, before touching the database"""
    errors = validate_curated_datasets()
    if errors:
        for error in errors:
            click.echo(f"error: {error}")
        click.echo("error: invalid CURATED_DATASETS configuration. exiting")
        raise SystemExit(1)
