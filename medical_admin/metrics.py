"""Read-side classification of stored personnel grades."""
from .schema import SCHEMAS

GRADE_LEVELS = tuple(next(field['options'] for field in SCHEMAS['people']['fields']
                          if field['key'] == 'grade'))


def grade_bucket(value):
    """Preserve the five exact registered grades and group all other values as missing."""
    return value if value in GRADE_LEVELS else '待补充'
