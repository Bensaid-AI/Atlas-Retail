"""Custom exceptions for the Atlas Retail analytics package."""

from __future__ import annotations


class AnalyticsError(Exception):
    """Base exception for all analytics module errors."""


class SchemaValidationError(AnalyticsError):
    """Raised when input data is missing required columns or contains invalid records."""


class InvalidFilterError(AnalyticsError):
    """Raised when filter parameters are invalid or mutually incompatible."""


class DataAccessError(AnalyticsError):
    """Raised when reading analytical data from the DuckDB warehouse fails."""


class InsufficientDataError(AnalyticsError):
    """Raised when an operation cannot run because there is not enough valid data."""
