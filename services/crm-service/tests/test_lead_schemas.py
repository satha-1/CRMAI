import uuid

import pytest
from pydantic import ValidationError

from app.schemas.leads import LeadIn, LeadUpdate, LeadQuery


def valid_lead():
    return {
        "customer_id": str(uuid.uuid4()),
        "title": "Premium Package",
        "product_name": "Premium",
        "interest_summary": "Customer interested in package",
        "source_channel": "website",
        "estimated_value": 50000,
    }


def test_valid_lead():
    assert LeadIn(**valid_lead()).title == "Premium Package"


@pytest.mark.parametrize("field,value", [
    ("title", "AB"),
    ("interest_summary", ""),
    ("estimated_value", -100),
    ("source_channel", "invalid"),
])
def test_invalid_lead(field, value):
    data = valid_lead()
    data[field] = value

    with pytest.raises(ValidationError):
        LeadIn(**data)


def test_partial_update():
    assert LeadUpdate(status="qualified").model_dump(
        exclude_unset=True
    ) == {"status": "qualified"}


def test_invalid_status():
    with pytest.raises(ValidationError):
        LeadUpdate(status="invalid")


def test_invalid_pagination():
    with pytest.raises(ValidationError):
        LeadQuery(limit=101)