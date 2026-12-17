import math

import click
from flask.cli import AppGroup
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.sql.sqltypes import Boolean, Float, Integer, Numeric
from sqlalchemy import BigInteger, SmallInteger

from art12.models import db
import pandas as pd


def get_model(self, name):
    return self.Model._sa_registry._class_registry.get(name, None)


SQLAlchemy.get_model = get_model

import_new_data_v2 = AppGroup("import_new_data_v2")


def set_correct_values_for_boolean_fields(data, field):
    if field in data:
        if data[field] in [True, "true", "TRUE", "True", 1, "1"]:
            data[field] = True
        else:
            data[field] = False
    return data


def set_correct_values_for_float_fields(data, field):
    if field in data:
        if data[field] in [math.nan, "nan", "NaN", "NAN", None, "", "NULL"]:
            data[field] = None
        else:
            try:
                data[field] = float(data[field])
            except ValueError:
                data[field] = None
    return data


def set_correct_values_for_integer_fields(data, field):
    if field in data:
        if data[field] in [math.nan, "nan", "NaN", "NAN", None, "", "NULL"]:
            data[field] = None
        else:
            try:
                data[field] = int(data[field])
            except ValueError:
                data[field] = None
    return data


FIELD_CLEANERS = {
    Boolean: set_correct_values_for_boolean_fields,
    Float: set_correct_values_for_float_fields,
    Numeric: set_correct_values_for_float_fields,
    Integer: set_correct_values_for_integer_fields,
    BigInteger: set_correct_values_for_integer_fields,
    SmallInteger: set_correct_values_for_integer_fields,
}


def clear_nan(data, field):
    """NaN (an empty cell in the spreadsheet): None for numbers"""
    try:
        if math.isnan(data[field]):
            data[field] = None if isinstance(data[field], (float, int)) else ""
    except TypeError:
        # not a number: kept as it is
        pass


def clean_data(model, data):
    # Get the SQLAlchemy field type for each field in the model
    def get_field_type(model, field):
        lower_field = field.lower()
        if hasattr(model, "__table__") and lower_field in model.__table__.columns:
            return type(model.__table__.columns[lower_field].type)
        return None

    for field in data:
        cleaner = FIELD_CLEANERS.get(get_field_type(model, field))
        if cleaner:
            cleaner(data, field)
        clear_nan(data, field)


@import_new_data_v2.command("run")
@click.option("-f", "--file", "file")
@click.option("-m", "--model", "model")
@click.option(
    "-s",
    "--sheet",
    "sheet",
    default=0,
    required=False,
    help="Excel sheet name or index",
)
@click.option(
    "--replace",
    is_flag=True,
    default=False,
    help="Delete the existing rows of the imported datasets before importing",
)
def run(**kwargs):
    """
    Model options:
        EtcDataBird
        EtcBirdsEu
    """
    df = pd.read_excel(kwargs["file"], sheet_name=kwargs["sheet"])
    df = df.where(pd.notnull(df), "")  # Replace all NaN with None
    data = df.to_dict(orient="records")
    model_class = db.get_model(kwargs["model"])

    model_fields = {attr.key for attr in model_class.__mapper__.column_attrs}
    skipped = [column for column in df.columns if column not in model_fields]
    if skipped:
        print(f"Skipping columns not in {kwargs['model']}: {', '.join(skipped)}")

    if kwargs["replace"]:
        dataset_ids = {row["dataset_id"] for row in data}
        deleted = model_class.query.filter(
            model_class.dataset_id.in_(dataset_ids)
        ).delete(synchronize_session=False)
        print(f"Deleted {deleted} existing rows for datasets {sorted(dataset_ids)}")

    for data_object in data:
        # Filter data_object to only include keys that are actual model columns
        filtered_data = {k: v for k, v in data_object.items() if k in model_fields}
        clean_data(model_class, filtered_data)

        try:
            # Fields to exclude from import
            # Use in development to exclude fields that are causing issues
            pop_data = []
            for field in pop_data:
                filtered_data.pop(field, None)

            # Special handling for EtcBirdsEu - generate id if not provided
            if kwargs["model"] == "EtcBirdsEu" and "id" not in filtered_data:
                # Get the maximum id and increment
                max_id = db.session.query(db.func.max(model_class.id)).scalar() or 0
                filtered_data["id"] = max_id + 1

            new_object = model_class(**filtered_data)
            db.session.add(new_object)
            db.session.flush()
        except Exception as e:
            db.session.rollback()
            print(f"Error: {e}")
            print("Problematic data:")
            for k, v in filtered_data.items():
                print(f"  {k}: {v} ({type(v)})")
            raise

    db.session.commit()
    print(f"Imported {len(data)} rows")
