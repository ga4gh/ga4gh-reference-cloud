from refcloud.config.constants import CURATED_DATASETS
from refcloud.config.database_engine import DatabaseEngine
from refcloud.handlers.dataset.curated import curated_dataset_status, require_valid_curated_datasets
from refcloud.handlers.visa import echo_table


def curated_list():
    # only reads, so it works before 'seed'
    require_valid_curated_datasets()
    database_engine = DatabaseEngine()

    rows = []
    for dataset_id, config in CURATED_DATASETS.items():
        status = curated_dataset_status(database_engine, dataset_id)
        rows.append(
            [
                dataset_id,
                config["dataset"]["name"],
                config["visa"]["id"] if config["visa"] is not None else "none",
                status.status,
                status.drs_objects,
                f"{status.data_connect_tables}/{status.configured_data_connect_tables}",
            ]
        )
    echo_table(["DATASET ID", "NAME", "VISA ID", "STATUS", "DRS OBJECTS", "DATA CONNECT TABLES"], rows)
