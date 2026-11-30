import datetime
from operator import itemgetter

import boto3
import click
from botocore import UNSIGNED
from botocore.config import Config

from refcloud.config.constants import CURATED_DATASETS, data_connect_table_name
from refcloud.config.database_engine import DatabaseEngine
from refcloud.handlers.dataset.curated import (
    INITIALIZED,
    NOT_INITIALIZED,
    ONBOARDED,
    curated_dataset_status,
    require_valid_curated_datasets,
)
from refcloud.handlers.seed import require_database_seeded


def curated_onboard(dataset_id):
    """Load a curated dataset's objects (click's choice of the curated ids has checked dataset_id)"""
    require_valid_curated_datasets()
    database_engine = DatabaseEngine()

    # seed must be run first, as dataset data connect tables reference the seeded table types
    require_database_seeded(database_engine)

    # onboarding isn't idempotent (re-inserting hits duplicate keys), so it only runs on an initialized dataset
    require_initialized(database_engine, dataset_id)

    data_source = CURATED_DATASETS[dataset_id]["data_source"]
    if data_source["type"] == "s3":
        s3_client = boto3.client("s3", config=Config(signature_version=UNSIGNED))
        onboarding_fn = data_source["s3info"]["custom_onboarding_function"]

        for drs_object_set in onboarding_fn(
            s3_client
        ):  # load drs objects and sub-objects (aliases, checksums, aws s3 access objects) into db
            if len(drs_object_set["file_keys"]) > 0:
                all_meta_objects = [drs_object_set["file_objs"][file_key] for file_key in drs_object_set["file_keys"]]
                if "manifest_obj" in drs_object_set:
                    all_meta_objects += [drs_object_set["manifest_obj"]]

                for meta_obj in all_meta_objects:
                    # unpack
                    drs_object, aliases, checksums, aws_s3_access_objects = itemgetter(
                        "drs_object", "aliases", "checksums", "aws_s3_access_objects"
                    )(meta_obj)

                    # add drs object
                    drs_object["dataset_id"] = dataset_id
                    database_engine.insert_drs_object(**drs_object)

                    # add aliases
                    for alias in aliases:
                        alias_obj = {"drs_object_id": drs_object["id"], "alias": alias}
                        database_engine.insert_drs_object_alias(**alias_obj)

                    # add checksums
                    for checksum in checksums:
                        checksum["drs_object_id"] = drs_object["id"]
                        database_engine.insert_drs_object_checksum(**checksum)

                    # add aws s3 access object
                    for aws_s3_access_object in aws_s3_access_objects:
                        aws_s3_access_object["drs_object_id"] = drs_object["id"]
                        database_engine.insert_aws_s3_access_object(**aws_s3_access_object)

                    # add refget sequence metadata if present, will lead to object being available by Refget API
                    if "refget_sequence" in meta_obj.keys():
                        refget_sequence = meta_obj["refget_sequence"]
                        refget_sequence["drs_object_id"] = drs_object["id"]
                        database_engine.insert_refget_sequence(**refget_sequence)

                    if "refget_sequence_aliases" in meta_obj.keys():
                        for refget_sequence_alias in meta_obj["refget_sequence_aliases"]:
                            refget_sequence_alias["refget_sequence_id"] = drs_object["id"]
                            database_engine.insert_refget_sequence_alias(**refget_sequence_alias)

    # register dataset data connect tables only after all drs objects are loaded, so tables never point at partial data
    now = datetime.datetime.now(datetime.UTC)
    tables = [
        {
            "table_name": data_connect_table_name(dataset_id, table["table_type"]),
            "dataset_id": dataset_id,
            "table_type": table["table_type"],
            "description": table["description"],
            "created_at": now,
            "updated_at": now,
        }
        for table in CURATED_DATASETS[dataset_id].get("data_connect_tables", [])
    ]
    database_engine.upsert_data_connect_tables(tables)
    for table in tables:
        click.echo(f"added data connect table: {table['table_name']}")
    click.echo(f"done: successfully onboarded dataset ({dataset_id})")


def require_initialized(database_engine, dataset_id):
    """Exit with an error unless the dataset exists and has no data yet"""
    status = curated_dataset_status(database_engine, dataset_id)
    if status.status == INITIALIZED:
        return

    if status.status == NOT_INITIALIZED:
        click.echo(
            f"error: dataset with id ({dataset_id}) does not exist in the database. "
            f"run 'refcloud dataset curated init -d {dataset_id}' first. exiting"
        )
    elif status.status == ONBOARDED:
        click.echo(
            f"error: dataset ({dataset_id}) is already onboarded ({status.drs_objects} drs objects). "
            f"to onboard it again, run 'refcloud dataset reset -d {dataset_id}' first. exiting"
        )
    else:
        click.echo(
            f"error: dataset ({dataset_id}) is partially onboarded ({status.drs_objects} drs objects, "
            f"{status.data_connect_tables} of {status.configured_data_connect_tables} data connect tables): "
            "onboarding is still running, or failed. "
            f"if it isn't running, run 'refcloud dataset reset -d {dataset_id}', then onboard it again. exiting"
        )
    raise SystemExit(1)
