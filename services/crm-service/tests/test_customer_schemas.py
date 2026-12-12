
import pytest
from pydantic import ValidationError

from app.schemas.customers import (
    CustomerIn,
    CustomerUpdate,
    CustomerQuery,
)


# Check whether valid customer details are accepted.
def test_create_valid_customer():
    customer = CustomerIn(
        full_name="Nimal Perera",
        primary_email="nimal@example.com",
        primary_phone="0771234567",
        company_name="ABC Company",
        preferred_channel="website",
        status="active",
        notes="Interested in our products",
    )

    assert customer.full_name == "Nimal Perera"
    assert customer.primary_email == "nimal@example.com"
    assert customer.status == "active"
    assert customer.notes == "Interested in our products"


# Customer name is required.
def test_missing_customer_name():
    with pytest.raises(ValidationError):
        CustomerIn()


# An empty customer name must be rejected.
def test_empty_customer_name():
    with pytest.raises(ValidationError):
        CustomerIn(full_name="")


# Customer name cannot exceed 160 characters.
def test_customer_name_too_long():
    with pytest.raises(ValidationError):
        CustomerIn(full_name="A" * 161)


# Check invalid email validation.
def test_invalid_email():
    with pytest.raises(ValidationError):
        CustomerIn(
            full_name="Nimal Perera",
            primary_email="invalid-email",
        )


# Check all supported customer statuses.
@pytest.mark.parametrize(
    "status",
    ["active", "inactive", "provisional"],
)
def test_valid_customer_status(status):
    customer = CustomerIn(
        full_name="Nimal Perera",
        status=status,
    )

    assert customer.status == status


# An unknown status must be rejected.
def test_invalid_customer_status():
    with pytest.raises(ValidationError):
        CustomerIn(
            full_name="Nimal Perera",
            status="unknown",
        )


# Status and notes are optional fields.
def test_optional_status_and_notes():
    customer = CustomerIn(
        full_name="Nimal Perera",
    )

    assert "status" not in customer.model_fields_set
    assert "notes" not in customer.model_fields_set


# Empty notes are allowed.
def test_empty_notes():
    customer = CustomerIn(
        full_name="Nimal Perera",
        notes="",
    )

    assert customer.notes == ""


# Notes must be a string when provided.
def test_invalid_notes():
    with pytest.raises(ValidationError):
        CustomerIn(
            full_name="Nimal Perera",
            notes=123,
        )


# Check partial customer updates.
def test_partial_customer_update():
    customer = CustomerUpdate(status="inactive")

    assert customer.model_dump(exclude_unset=True) == {
        "status": "inactive"
    }


# Check the documented default pagination limit.
def test_default_pagination():
    query = CustomerQuery()

    assert query.limit == 20


# Pagination limit must be between 1 and 100.
@pytest.mark.parametrize("limit", [0, 101])
def test_invalid_pagination_limit(limit):
    with pytest.raises(ValidationError):
        CustomerQuery(limit=limit)


# Reject names containing only whitespace.
def test_whitespace_customer_name():
    with pytest.raises(ValidationError):
        CustomerIn(full_name="   ")


# Accept the maximum allowed name length.
def test_maximum_customer_name_length():
    customer = CustomerIn(full_name="A" * 160)

    assert len(customer.full_name) == 160


# Reject an unsupported communication channel.
def test_invalid_preferred_channel():
    with pytest.raises(ValidationError):
        CustomerIn(
            full_name="Nimal Perera",
            preferred_channel="unknown",
        )


# Optional status and notes cannot be explicitly null.
@pytest.mark.parametrize("field", ["status", "notes"])
def test_null_create_fields(field):
    with pytest.raises(ValidationError):
        CustomerIn(
            full_name="Nimal Perera",
            **{field: None},
        )


# Required customer values cannot be cleared during updates.
@pytest.mark.parametrize(
    "field",
    ["full_name", "status", "notes"],
)
def test_null_update_fields(field):
    with pytest.raises(ValidationError):
        CustomerUpdate(**{field: None})


# Optional owner assignment can be cleared.
def test_remove_customer_owner():
    customer = CustomerUpdate(owner_user_id=None)

    assert customer.model_dump(exclude_unset=True) == {
        "owner_user_id": None
    }


# Accept both boundaries of the pagination limit.
@pytest.mark.parametrize("limit", [1, 100])
def test_valid_pagination_boundaries(limit):
    query = CustomerQuery(limit=limit)

    assert query.limit == limit


# Reject an unsupported customer status filter.
def test_invalid_status_filter():
    with pytest.raises(ValidationError):
        CustomerQuery(status="unknown")
